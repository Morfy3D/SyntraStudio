"""Atalhos globais do Windows (RegisterHotKey) numa thread própria com laço de mensagens.

``RegisterHotKey`` avisa quando a combinação já é de outro programa e tira a combinação do caminho (a tecla não chega ao
programa em foco), por isso os macros usam isso e não leitura de teclas. Cada registro precisa viver na thread que recebe
as mensagens: ``apply`` manda o pedido para ela e espera o resultado.
"""

from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)

WM_HOTKEY, WM_APP, WM_QUIT = 0x0312, 0x8000, 0x0012
MOD_NOREPEAT = 0x4000  # segurar a combinação não dispara de novo
ERROR_HOTKEY_ALREADY_REGISTERED = 1409


class NullHotkeys:
    """Sem atalhos (fora do Windows ou se a thread não subir): ``apply`` diz que não deu para nenhum."""

    def __init__(self, reason: str = "Atalhos globais só existem no Windows.") -> None:
        self.reason = reason

    def start(self, on_hotkey) -> None:  # noqa: ARG002
        pass

    def apply(self, wanted: dict[str, tuple[int, int]]) -> dict[str, str]:
        return {k: self.reason for k in wanted}

    def stop(self) -> None:
        pass


class Win32Hotkeys:
    """``apply({id: (bits dos modificadores, VK)})`` registra e devolve ``{id: motivo}`` só dos que falharam."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()
        self._jobs: queue.Queue = queue.Queue()
        self._on_hotkey = None
        self._ids: dict[int, str] = {}  # número registrado -> id nosso
        self._u = None

    def start(self, on_hotkey) -> None:
        self._on_hotkey = on_hotkey
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="atalhos", daemon=True)
        self._thread.start()
        self._ready.wait(3)

    # -- thread dona dos registros -----------------------------------------------------------------------------
    def _load(self):
        u = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
        u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u.RegisterHotKey.restype = wintypes.BOOL
        u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u.UnregisterHotKey.restype = wintypes.BOOL
        u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u.GetMessageW.restype = ctypes.c_int
        u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u.PeekMessageW.restype = wintypes.BOOL
        u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.PostThreadMessageW.restype = wintypes.BOOL
        return u

    def _run(self) -> None:
        try:
            u = self._u = self._load()
            self._tid = int(ctypes.WinDLL("kernel32").GetCurrentThreadId())  # type: ignore[attr-defined]
            msg = wintypes.MSG()
            u.PeekMessageW(ctypes.byref(msg), None, 0x0400, 0x0400, 0)  # cria a fila de mensagens desta thread
        except Exception:  # noqa: BLE001
            log.exception("atalhos globais: não iniciou")
            self._ready.set()
            return
        self._ready.set()
        while True:
            got = u.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if got <= 0:
                break
            if msg.message == WM_HOTKEY:
                hid = self._ids.get(int(msg.wParam))
                if hid and self._on_hotkey:
                    try:
                        self._on_hotkey(hid)
                    except Exception:  # noqa: BLE001
                        log.exception("atalho %s", hid)
            elif msg.message == WM_APP:
                self._drain()
        self._unregister_all()

    def _unregister_all(self) -> None:
        for n in list(self._ids):
            self._u.UnregisterHotKey(None, n)
        self._ids.clear()

    def _drain(self) -> None:
        while True:
            try:
                wanted, result, done = self._jobs.get_nowait()
            except queue.Empty:
                return
            try:
                self._unregister_all()
                for n, (hid, (bits, vk)) in enumerate(wanted.items(), start=1):
                    if self._u.RegisterHotKey(None, n, bits | MOD_NOREPEAT, vk):
                        self._ids[n] = hid
                    else:
                        err = ctypes.get_last_error()
                        result[hid] = ("Esta combinação já é usada por outro programa." if err == ERROR_HOTKEY_ALREADY_REGISTERED
                                       else f"O Windows recusou a combinação (erro {err}).")
            except Exception as exc:  # noqa: BLE001
                log.exception("atalhos globais")
                result.update({k: f"Falha ao registrar: {exc}" for k in wanted})
            finally:
                done.set()

    # -- chamadas das outras threads ---------------------------------------------------------------------------
    def apply(self, wanted: dict[str, tuple[int, int]]) -> dict[str, str]:
        if self._thread is None or not self._tid:
            return {k: "Os atalhos globais não iniciaram." for k in wanted}
        result: dict[str, str] = {}
        done = threading.Event()
        self._jobs.put((dict(wanted), result, done))
        if not self._u.PostThreadMessageW(self._tid, WM_APP, 0, 0) or not done.wait(3):
            return {k: "O Windows não respondeu ao registrar os atalhos." for k in wanted}
        return result

    def stop(self) -> None:
        if self._thread is not None and self._tid and self._u is not None:
            self._u.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self._thread.join(2)
        self._thread = None


def default_backend():
    return Win32Hotkeys() if sys.platform == "win32" else NullHotkeys()
