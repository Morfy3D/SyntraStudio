"""Método avançado (opcional, com risco): DLL do Syntra no lugar da RzChromaSDK64.dll da Razer, na pasta do jogo.

O jogo procura a DLL do Razer Chroma primeiro na própria pasta; com a nossa lá, cada efeito que ele manda para o
"Chroma" vai para a memória compartilhada "Local\\SyntraStudioChroma", e o Syntra mostra nos aparelhos dele.

RISCO: o jogo passa a carregar uma DLL que não é da Razer. Anti-cheats de jogos online podem tratar isso como
modificação e banir a conta. Por isso fica desligado e só é instalado com confirmação explícita, com backup e
botão para desfazer. A DLL é própria (native/chroma_wrapper); a ideia é a do wrapper do projeto Aurora (MIT).
"""

from __future__ import annotations

import ctypes
import logging
import shutil
import sys
import threading
from ctypes import wintypes
from pathlib import Path

from .color import RGB

log = logging.getLogger(__name__)

DLL_NAME = "RzChromaSDK64.dll"
BACKUP_SUFFIX = ".syntra-backup"
MAPPING = "Local\\SyntraStudioChroma"
MARKER = "SyntraStudioChroma".encode("utf-16-le")  # está dentro da nossa DLL: separa a nossa da original
MAGIC = 0x52435953
# (nome no Syntra, linhas, colunas, quantos valores a DLL guarda)
DEVICES = [("keyboard", 6, 22, 132), ("mouse", 9, 7, 63), ("mousepad", 1, 15, 20), ("headset", 1, 5, 5),
           ("keypad", 4, 5, 20), ("chromalink", 1, 5, 5)]
RISK = ("Coloca uma DLL na pasta do jogo para receber a luz que ele manda ao Razer Chroma. Em jogos online, o "
        "anti-cheat pode ver isso como modificação do jogo, então fica a seu critério. Dá para desfazer quando quiser.")


class Shared(ctypes.Structure):
    _fields_ = [("magic", ctypes.c_uint32), ("version", ctypes.c_uint32), ("seq", ctypes.c_long * 6),
                ("kb", ctypes.c_uint32 * 132), ("mouse", ctypes.c_uint32 * 63), ("pad", ctypes.c_uint32 * 20),
                ("headset", ctypes.c_uint32 * 5), ("keypad", ctypes.c_uint32 * 20), ("link", ctypes.c_uint32 * 5),
                ("app", ctypes.c_char * 260)]


FIELDS = ["kb", "mouse", "pad", "headset", "keypad", "link"]


def bundled_dll() -> Path | None:
    """A DLL que vai junto com o Syntra (no app empacotado) ou a do build local."""
    base = Path(getattr(sys, "_MEIPASS", "")) / "chroma" / DLL_NAME
    if base.exists():
        return base
    dev = Path(__file__).resolve().parent.parent / "native" / "out" / "chroma" / DLL_NAME
    return dev if dev.exists() else None


def is_ours(path: Path) -> bool:
    try:
        return MARKER in path.read_bytes()
    except OSError:
        return False


def install(game_dir: Path) -> str:
    """Copia a DLL para a pasta do jogo; a original que estiver lá vira backup. Devolve a mensagem para a tela."""
    src = bundled_dll()
    if src is None:
        raise FileNotFoundError("a DLL do Syntra não está neste build")
    game_dir = Path(game_dir)
    target = game_dir / DLL_NAME
    backup = game_dir / (DLL_NAME + BACKUP_SUFFIX)
    if target.exists() and not is_ours(target) and not backup.exists():
        shutil.copy2(target, backup)
    shutil.copy2(src, target)
    log.info("DLL do Chroma instalada em %s", game_dir)
    return f"Instalada em {game_dir}" + (" (a DLL que estava lá foi guardada como backup)" if backup.exists() else "")


def uninstall(game_dir: Path) -> str:
    """Tira a nossa DLL e devolve a original, se havia uma."""
    game_dir = Path(game_dir)
    target = game_dir / DLL_NAME
    backup = game_dir / (DLL_NAME + BACKUP_SUFFIX)
    if target.exists() and is_ours(target):
        target.unlink()
    if backup.exists():
        shutil.move(str(backup), str(target))
        log.info("DLL do Chroma removida de %s (original restaurada)", game_dir)
        return f"Removida de {game_dir}; a DLL original foi restaurada"
    log.info("DLL do Chroma removida de %s", game_dir)
    return f"Removida de {game_dir}"


def log_path() -> Path:
    """Registro que a DLL escreve quando o jogo a carrega (SyntraStudioChroma.log na pasta temporária)."""
    import tempfile

    return Path(tempfile.gettempdir()) / "SyntraStudioChroma.log"


def loaded_since(when: float) -> bool:
    """O jogo carregou a nossa DLL depois da instalação?"""
    p = log_path()
    try:
        return p.stat().st_mtime >= when - 1
    except OSError:
        return False


def installed_in(game_dir: Path) -> bool:
    return is_ours(Path(game_dir) / DLL_NAME)


def process_dir(exe_names: tuple[str, ...]) -> Path | None:
    """Pasta do jogo aberto (pelo nome do executável), para instalar sem precisar procurar."""
    if sys.platform != "win32" or not exe_names:
        return None
    k = ctypes.windll.kernel32

    class PROCESSENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]

    want = {n.lower() for n in exe_names}
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    try:
        e = PROCESSENTRY32()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32)
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.decode("latin-1", "ignore").lower() in want:
                h = k.OpenProcess(0x1000, False, e.th32ProcessID)  # PROCESS_QUERY_LIMITED_INFORMATION
                if h:
                    try:
                        buf = ctypes.create_unicode_buffer(1024)
                        size = wintypes.DWORD(1024)
                        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                            return Path(buf.value).parent
                    finally:
                        k.CloseHandle(h)
            ok = k.Process32Next(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return None


def to_grid(values, rows: int, cols: int) -> list[list[RGB]]:
    """0x00BBGGRR (RZCOLOR) -> linhas de RGB."""
    vals = list(values)[: rows * cols]
    vals += [0] * (rows * cols - len(vals))
    return [[RGB(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF) for v in vals[r * cols:(r + 1) * cols]]
            for r in range(rows)]


class WrapperReader:
    """Lê a memória que a DLL escreve (~30 vezes por segundo) e entrega cada grade nova para ``on_grid``."""

    def __init__(self, on_grid) -> None:
        self.on_grid = on_grid
        self.app = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive() or sys.platform != "win32":
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="chroma-dll", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenFileMappingW.restype = wintypes.HANDLE
        k.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        k.MapViewOfFile.restype = ctypes.c_void_p
        k.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
        k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        h = addr = None
        seen = [None] * 6
        while not self._stop.is_set():
            if addr is None:
                h = k.OpenFileMappingW(0x4, False, MAPPING)  # FILE_MAP_READ: só existe com o jogo aberto
                if h:
                    addr = k.MapViewOfFile(h, 0x4, 0, 0, ctypes.sizeof(Shared))
                if not addr:
                    if h:
                        k.CloseHandle(h)
                    h = addr = None
                    self._stop.wait(2.0)
                    continue
                seen = [None] * 6
            mem = Shared.from_address(addr)
            if mem.magic != MAGIC:
                self._stop.wait(1.0)
                continue
            app = mem.app.decode("latin-1", "ignore")
            if app != self.app:
                self.app = app
                log.info("DLL do Chroma: recebendo luz de %s", app)
            for i, (name, rows, cols, _n) in enumerate(DEVICES):
                s = mem.seq[i]
                if s != seen[i]:
                    seen[i] = s
                    if s:
                        try:
                            self.on_grid(name, to_grid(getattr(mem, FIELDS[i]), rows, cols))
                        except Exception as exc:  # pragma: no cover - não pode derrubar a leitura
                            log.debug("chroma dll: %s", exc)
            # enquanto o Syntra segura a memória, ela continua existindo: o jogo reaberto escreve na mesma
            self._stop.wait(1 / 30)
