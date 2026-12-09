"""Luz dos jogos pelo serviço do Razer Chroma (Razer Synapse), sem DLL na pasta do jogo e sem risco.

O jogo usa a DLL oficial e assinada da Razer; o serviço "RzSDKService" publica cada efeito numa memória
compartilhada do Windows (o recurso usado pelo "Chroma Emulator" da Razer). O Syntra se apresenta como esse
emulador (os mesmos "mutexes" que ele cria) e lê o teclado de lá. Funciona sem nenhum aparelho Razer ligado.

Formato e nomes vêm do RazerSdkReader (Aytackydln, licença MIT), que o projeto Aurora usa; código próprio em Python.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes

from .color import RGB

log = logging.getLogger(__name__)

KB_MAP = r"Global\{74164FAD-E73C-4FA1-A9AA-70813315ED9C}"
KB_EVENT = r"Global\{45C97C2C-2D50-4F30-B50E-AFBB1CE22E93}"
KB_SIZE = 40088
SYNAPSE_EVENT = r"Global\{89811F96-91C2-4C19-8E0A-54469F491550}"
MUTEXES = (r"Global\{08B4F43A-DA51-4120-B388-CE0F8CE6F61A}",   # Synapse online
           r"Global\{B1570C3F-8B14-45B0-BCEB-C57ED1F5C589}",   # Synapse antigo online
           r"Global\{D7B0F094-74E7-4055-BE84-F447B722DEB7}",   # versão do Synapse antigo
           r"Global\{5606D98C-C0DC-43E1-9A14-D992B52750F7}")   # Chroma Emulator
# CChromaKeyboard: WriteIndex, Padding, Data[10] (2968 bytes cada), Device[10]
DATA_OFF, DATA_SIZE = 8, 2968
EFFECT_TYPE = 4            # dentro de cada Data
STATIC_COLOR = 72          # Effect.Static.Color (Wave 12 + Breathing 16 + Reactive 12 + Starlight 20 + dwParam 4)
CUSTOM = 76                # Effect.Custom.Color[6][22]
CUSTOM2_COLOR, CUSTOM2_KEY = 604, 1132
T_STATIC, T_CUSTOM, T_CUSTOM_KEY = 6, 7, 8
SERVICE_CHECK_S = 5.0  # conferir o serviço lista todos os processos do Windows: não a cada espera


def decode_keyboard(buf: bytes) -> list[list[RGB]] | None:
    """Grade 6x22 do efeito mais recente do teclado, ou ``None`` se o efeito não for de cores (onda, ciclo...).

    O serviço "embaralha" cada cor com um XOR pela cor estática do mesmo efeito (descoberto pelo RazerSdkReader)."""
    if len(buf) < KB_SIZE:
        return None
    wi = int.from_bytes(buf[0:4], "little", signed=True)
    idx = 9 if wi == 0 else wi - 1
    if not 0 <= idx < 10:
        return None
    base = DATA_OFF + idx * DATA_SIZE
    kind = int.from_bytes(buf[base + EFFECT_TYPE:base + EFFECT_TYPE + 4], "little")
    if kind not in (T_STATIC, T_CUSTOM, T_CUSTOM_KEY):
        return None
    st = buf[base + STATIC_COLOR:base + STATIC_COLOR + 4]
    cells = []
    for i in range(132):
        if kind == T_CUSTOM_KEY:
            o = base + CUSTOM2_KEY + i * 4
            c = buf[o:o + 4]
            if c == st:
                o = base + CUSTOM2_COLOR + i * 4
                c = buf[o:o + 4]
        else:
            o = base + CUSTOM + i * 4
            c = buf[o:o + 4]
        cells.append(RGB(c[0] ^ st[0], c[1] ^ st[1], c[2] ^ st[2]))
    return [cells[r * 22:(r + 1) * 22] for r in range(6)]


def service_running() -> bool:
    if sys.platform != "win32":
        return False
    from .games import running_processes

    return "rzsdkservice.exe" in running_processes()


class RazerReader:
    """Thread que espera o aviso do serviço e entrega cada grade nova do teclado para ``on_grid``."""

    def __init__(self, on_grid) -> None:
        self.on_grid = on_grid
        self.last_at = 0.0
        self.error = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def receiving(self) -> bool:
        return time.monotonic() - self.last_at < 10

    def start(self) -> None:
        if sys.platform != "win32" or (self._thread is not None and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="razer-sdk", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            if not service_running():
                self.error = "serviço da Razer (RzSDKService) não encontrado"
                self._stop.wait(5.0)
                continue
            try:
                self._session()
            except OSError as exc:
                self.error = str(exc)
                log.warning("Razer Chroma: %s", exc)
                self._stop.wait(5.0)

    def _session(self) -> None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        for fn, res, args in (
            ("CreateMutexW", wintypes.HANDLE, [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]),
            ("OpenEventW", wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]),
            ("CreateEventW", wintypes.HANDLE, [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]),
            ("OpenFileMappingW", wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]),
            ("CreateFileMappingW", wintypes.HANDLE, [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                                     wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR]),
            ("MapViewOfFile", ctypes.c_void_p, [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                                ctypes.c_size_t]),
        ):
            f = getattr(k, fn)
            f.restype, f.argtypes = res, args
        k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.ResetEvent.argtypes = [wintypes.HANDLE]
        k.PulseEvent.argtypes = [wintypes.HANDLE]
        k.ReleaseMutex.argtypes = [wintypes.HANDLE]

        # descritor que deixa o serviço (outra conta) abrir o que for criado aqui
        sd = ctypes.create_string_buffer(64)
        adv.InitializeSecurityDescriptor(sd, 1)
        adv.SetSecurityDescriptorDacl(sd, True, None, False)

        class SA(ctypes.Structure):
            _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                        ("bInheritHandle", wintypes.BOOL)]

        sa = SA(ctypes.sizeof(SA), ctypes.cast(sd, ctypes.c_void_p), False)
        handles: list = []
        mutexes: list = []
        addr = None
        try:
            for name in MUTEXES:  # o serviço passa a publicar a luz como faz para o Chroma Emulator
                h = k.CreateMutexW(ctypes.byref(sa), True, name)
                if h:
                    mutexes.append(h)
                ev = k.OpenEventW(0x0002, False, SYNAPSE_EVENT)  # EVENT_MODIFY_STATE
                if ev:
                    k.PulseEvent(ev)
                    k.CloseHandle(ev)
            event = k.OpenEventW(0x00100000 | 0x0002, False, KB_EVENT) or \
                k.CreateEventW(ctypes.byref(sa), True, False, KB_EVENT)
            if not event:
                raise OSError(f"não consegui abrir o aviso do teclado (erro {ctypes.get_last_error()})")
            handles.append(event)
            mapping = k.OpenFileMappingW(0x0004, False, KB_MAP) or \
                k.CreateFileMappingW(wintypes.HANDLE(-1), ctypes.byref(sa), 0x04, 0, KB_SIZE, KB_MAP)
            if not mapping:
                raise OSError(f"não consegui abrir a memória do teclado (erro {ctypes.get_last_error()})")
            handles.append(mapping)
            addr = k.MapViewOfFile(mapping, 0x0004, 0, 0, KB_SIZE)
            if not addr:
                raise OSError(f"não consegui ler a memória do teclado (erro {ctypes.get_last_error()})")
            self.error = ""
            log.info("Razer Chroma: escutando o serviço da Razer")
            next_check = time.monotonic() + SERVICE_CHECK_S
            while not self._stop.is_set():
                if k.WaitForSingleObject(event, 500) != 0:  # WAIT_OBJECT_0
                    if time.monotonic() >= next_check:
                        next_check = time.monotonic() + SERVICE_CHECK_S
                        if not service_running():
                            return
                    continue
                grid = decode_keyboard(ctypes.string_at(addr, KB_SIZE))
                k.ResetEvent(event)
                if grid is not None:
                    if not self.receiving:
                        log.info("Razer Chroma: recebendo a luz do jogo")
                    self.last_at = time.monotonic()
                    self.on_grid("keyboard", grid)
        finally:
            if addr:
                k.UnmapViewOfFile(addr)
            for h in handles:
                k.CloseHandle(h)
            for m in mutexes:
                k.ReleaseMutex(m)
                k.CloseHandle(m)
