"""Overlay pelo RivaTuner Statistics Server (RTSS), quando ele estiver aberto.

O RTSS (o mesmo do MSI Afterburner) desenha dentro do jogo, inclusive em tela cheia exclusiva, DirectX 9-12, Vulkan
e OpenGL. Ele tem uma memória compartilhada documentada para outros programas mandarem texto ("RTSSSharedMemoryV2",
usada também por HWiNFO e AIDA64): o Syntra só escreve o texto lá; quem desenha no jogo é o RTSS.
"""

from __future__ import annotations

import ctypes
from contextlib import contextmanager
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

OWNER = b"SyntraStudio"
SIGNATURE = 0x52545353  # 'RTSS'
FILE_MAP_ALL_ACCESS = 0xF001F
# deslocamentos do cabeçalho RTSS_SHARED_MEMORY (DWORDs)
O_SIG, O_VER, O_OSD_SIZE, O_OSD_OFF, O_OSD_COUNT, O_FRAME, O_BUSY = 0, 4, 20, 24, 28, 32, 36
# RTSS_SHARED_MEMORY_OSD_ENTRY: szOSD[256], szOSDOwner[256], szOSDEx[4096] (v2.7+)
E_OSD, E_OWNER, E_OSDEX = 0, 256, 512


def to_tags(rows: list[tuple], cfg: dict) -> str:
    """Linhas do overlay no formato de texto do RTSS (<C=RRGGBB> muda a cor, <C> volta; <S=n> tamanho)."""
    colors = cfg.get("colors", {})
    val = colors.get("value", "#ffffff").lstrip("#").upper()
    unit = colors.get("unit", "#c8cdd7").lstrip("#").upper()
    size = max(50, min(200, round(float(cfg.get("scale", 1.0)) * 100)))
    sep = "  " if cfg.get("layout") == "horizontal" else "\n"
    parts = []
    for label, color, vals in rows:
        txt = f"<C={color.lstrip('#').upper()}>{label}<C> "
        for v, u, alarm in vals:
            c = (alarm or "#" + val).lstrip("#").upper()
            txt += f"<C={c}>{v}<C>"
            if cfg.get("units", True) and u:
                txt += f"<S=60><C={unit}>{u}<C><S> "
            else:
                txt += " "
        parts.append(txt.rstrip())
    # a fonte do RivaTuner não tem o travessão: sem leitura vira "-"
    return (f"<S={size}>" + sep.join(parts) + "<S>").replace("—", "-")


RTSS_PATHS = (r"C:\Program Files (x86)\RivaTuner Statistics Server\RTSS.exe",
              r"C:\Program Files\RivaTuner Statistics Server\RTSS.exe")
RTSS_KEYS = (r"SOFTWARE\WOW6432Node\Unwinder\RTSS", r"SOFTWARE\Unwinder\RTSS")


def exe_path():
    """Onde o RivaTuner está instalado (registro do instalador ou pastas padrão), ou None."""
    if sys.platform != "win32":
        return None
    import winreg
    from pathlib import Path

    for key in RTSS_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                p = Path(winreg.QueryValueEx(k, "InstallDir")[0]) / "RTSS.exe"
                if p.exists():
                    return p
        except OSError:
            continue
    return next((Path(p) for p in RTSS_PATHS if Path(p).exists()), None)


def installed() -> bool:
    return exe_path() is not None


def _set_ini(path, section: str, key: str, value: str, transform=None) -> bool:
    """Troca uma chave de um .ini do RivaTuner sem mexer no resto (formato dele: sem espaços)."""
    try:
        lines = path.read_text(encoding="latin-1").splitlines()
    except OSError:
        return False
    out, sec, done = [], "", False
    for ln in lines:
        if ln.startswith("[") and ln.endswith("]"):
            if sec == section and not done:
                out.append(f"{key}={value}")
                done = True
            sec = ln[1:-1]
        elif sec == section and ln.split("=", 1)[0] == key:
            old = ln.split("=", 1)[1]
            new = transform(old) if transform else value
            done = True
            if new == old:
                return False
            ln = f"{key}={new}"
        out.append(ln)
    if not done:
        if sec != section:
            out.append(f"[{section}]")
        out.append(f"{key}={value}")
    path.write_text("\r\n".join(out) + "\r\n", encoding="latin-1")
    return True


def configure() -> None:
    """Deixa o RivaTuner pronto para o overlay em qualquer PC: mostrar o OSD ligado, suporte a OSD e captura dos
    jogos ligados. Só com ele fechado (ele regrava os arquivos ao sair)."""
    p = exe_path()
    if p is None or running():
        return
    prof = p.parent / "Profiles"
    try:
        changed = _set_ini(prof / "Global", "OSD", "EnableOSD", "1")
        changed |= _set_ini(prof / "Global", "Hooking", "EnableHooking", "1")
        # [Shared] Flags, bit 0 = "Show On-Screen Display"
        changed |= _set_ini(prof / "Config", "Shared", "Flags", "00000001",
                            lambda v: f"{(int(v or '0', 16) | 1):08X}")
        if changed:
            log.info("RivaTuner configurado pelo Syntra (OSD ligado)")
    except (OSError, ValueError) as exc:
        log.warning("não consegui configurar o RivaTuner: %s", exc)


@contextmanager
def _without_bundle_dlls():
    """O executável empacotado aponta a busca de DLLs para a pasta dele e o programa filho herda isso
    (além do PATH). Desfaz só durante a abertura."""
    folder = getattr(sys, "_MEIPASS", "")
    if sys.platform != "win32" or not folder:
        yield
        return
    import ctypes

    ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetDllDirectoryW(folder)


def launch() -> bool:
    """Abre o RivaTuner (o Syntra já é administrador, que é o que ele pede)."""
    import subprocess

    configure()
    p = exe_path()
    if p is None:
        return False
    try:
        import os

        # PATH sem as pastas do Syntra empacotado: senão o RivaTuner carrega DLLs de lá e trava atualizações do app
        base = os.path.normcase(getattr(sys, "_MEIPASS", "") or os.path.dirname(sys.executable))
        env = dict(os.environ)
        env["PATH"] = os.pathsep.join(d for d in env.get("PATH", "").split(os.pathsep)
                                      if d and not os.path.normcase(d).startswith(base))
        with _without_bundle_dlls():
            subprocess.Popen([str(p)], cwd=str(p.parent), env=env, close_fds=True,
                             creationflags=0x08000000 | 0x00000008)  # sem janela, desvinculado do Syntra
        log.info("RivaTuner aberto pelo Syntra")
        return True
    except OSError as exc:
        log.warning("não consegui abrir o RivaTuner: %s", exc)
        return False


def install_with_winget() -> tuple[bool, str]:
    """Instala o pacote oficial (Guru3D.RTSS) pelo winget. Demora: rodar fora da thread da interface."""
    import subprocess

    try:
        r = subprocess.run(["winget", "install", "-e", "--id", "Guru3D.RTSS", "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=0x08000000, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"não foi possível rodar o winget: {exc}"
    if installed():
        return True, "RivaTuner instalado"
    lines = (r.stdout or r.stderr or "o winget não instalou").strip().splitlines()
    return False, (lines[-1] if lines else "o winget não instalou")[:200]


def running() -> bool:
    if sys.platform != "win32":
        return False
    from .games import running_processes

    return "rtss.exe" in running_processes()


class RtssOsd:
    """Escreve e limpa o nosso espaço de texto no RTSS (o primeiro fica para o Afterburner, como pede o SDK)."""

    def __init__(self) -> None:
        self.error = ""
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None
        if self._k32 is not None:
            self._k32.OpenFileMappingW.restype = wintypes.HANDLE
            self._k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
            self._k32.MapViewOfFile.restype = ctypes.c_void_p
            self._k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                                ctypes.c_size_t]
            self._k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.active = False

    def _open(self):
        if self._k32 is None:
            return None, None
        h = self._k32.OpenFileMappingW(FILE_MAP_ALL_ACCESS, False, "RTSSSharedMemoryV2")
        if not h:
            return None, None
        addr = self._k32.MapViewOfFile(h, FILE_MAP_ALL_ACCESS, 0, 0, 0)
        if not addr:
            self._k32.CloseHandle(h)
            return None, None
        return h, addr

    def _close(self, h, addr) -> None:
        self._k32.UnmapViewOfFile(addr)
        self._k32.CloseHandle(h)

    @staticmethod
    def _u32(addr: int, off: int) -> int:
        return ctypes.c_uint32.from_address(addr + off).value

    def _entries(self, addr: int):
        size, off, count = self._u32(addr, O_OSD_SIZE), self._u32(addr, O_OSD_OFF), self._u32(addr, O_OSD_COUNT)
        for i in range(1, count):  # a 1ª posição é do Afterburner/Precision
            yield addr + off + i * size

    def update(self, text: str) -> bool:
        h, addr = self._open()
        if addr is None:
            self.error = "RTSS não está aberto"
            self.active = False
            return False
        try:
            if self._u32(addr, O_SIG) != SIGNATURE or self._u32(addr, O_VER) < 0x00020000:
                self.error = "versão do RTSS não suportada"
                return False
            ver = self._u32(addr, O_VER)
            data = text.encode("cp1252", "replace")
            slot = None
            for passo in (0, 1):  # 1º: o nosso espaço de antes; 2º: o primeiro livre
                for e in self._entries(addr):
                    owner = ctypes.string_at(e + E_OWNER, 256).split(b"\0", 1)[0]
                    if passo == 1 and not owner:
                        ctypes.memmove(e + E_OWNER, OWNER + b"\0", len(OWNER) + 1)
                        owner = OWNER
                    if owner == OWNER:
                        slot = e
                        break
                if slot is not None:
                    break
            if slot is None:
                self.error = "o RTSS não tem espaço livre"
                return False
            ex = ver >= 0x00020007
            limit = 4095 if ex else 255
            buf = data[:limit] + b"\0"
            busy = ctypes.c_long.from_address(addr + O_BUSY) if ver >= 0x0002000E else None
            if busy is not None:
                if busy.value & 1:  # o RTSS está desenhando agora: tenta no próximo ciclo
                    return True
                busy.value |= 1
            ctypes.memmove(slot + (E_OSDEX if ex else E_OSD), buf, len(buf))
            if busy is not None:
                busy.value &= ~1
            frame = ctypes.c_uint32.from_address(addr + O_FRAME)
            frame.value = (frame.value + 1) & 0xFFFFFFFF
            self.active, self.error = True, ""
            return True
        finally:
            self._close(h, addr)

    def hooked_pids(self) -> set[int]:
        """Processos em que o RivaTuner está desenhando agora (lista de apps da memória dele)."""
        h, addr = self._open()
        if addr is None:
            return set()
        try:
            size, off, n = self._u32(addr, 8), self._u32(addr, 12), self._u32(addr, 16)
            return {p for p in (ctypes.c_uint32.from_address(addr + off + i * size).value for i in range(n)) if p}
        finally:
            self._close(h, addr)

    def release(self) -> None:
        """Tira o nosso texto do jogo (ao desligar o overlay ou fechar o app)."""
        h, addr = self._open()
        if addr is None:
            self.active = False
            return
        try:
            if self._u32(addr, O_SIG) != SIGNATURE:
                return
            for e in self._entries(addr):
                if ctypes.string_at(e + E_OWNER, 256).split(b"\0", 1)[0] == OWNER:
                    size = self._u32(addr, O_OSD_SIZE)
                    ctypes.memset(e, 0, min(size, 512 + 4096))
                    frame = ctypes.c_uint32.from_address(addr + O_FRAME)
                    frame.value = (frame.value + 1) & 0xFFFFFFFF
        finally:
            self._close(h, addr)
            self.active = False
