"""Teclado no Windows: enviar teclas e cliques (SendInput), ler o estado das teclas e a Tecla de Aderência.

``Sender`` é a única parte que fala com o user32 (com ``argtypes``, senão valores de 64 bits estouram); o resto do app usa
só os métodos dele, o que deixa os testes trocarem tudo por um objeto falso. Fora do Windows ``supported()`` é falso e
nada é enviado.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSE_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}  # (apertar, soltar)
# teclas "estendidas" do teclado (setas, Home/End…): sem este bit o Windows entende a tecla do teclado numérico
EXTENDED = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x6F, 0x90})
LOCKS = {"num": 0x90, "caps": 0x14, "scroll": 0x91}
SPI_GETSTICKYKEYS, SPI_SETSTICKYKEYS = 0x3A, 0x3B
SKF_STICKYKEYSON = 0x1
SPIF_SAVE_AND_BROADCAST = 0x1 | 0x2


def supported() -> bool:
    return sys.platform == "win32"


if supported():
    _ULONG_PTR = ctypes.c_size_t

    class _KeyIn(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]

    class _MouseIn(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]

    class _Union(ctypes.Union):
        _fields_ = [("ki", _KeyIn), ("mi", _MouseIn)]

    class _Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _Union)]

    class _Sticky(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD)]


class Sender:
    """Teclado e mouse virtuais, mais a leitura do estado das teclas."""

    def __init__(self) -> None:
        self._dll = None

    def _u(self):
        if self._dll is None:
            u = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
            u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
            u.SendInput.restype = wintypes.UINT
            u.GetAsyncKeyState.argtypes = [ctypes.c_int]
            u.GetAsyncKeyState.restype = ctypes.c_short
            u.GetKeyState.argtypes = [ctypes.c_int]
            u.GetKeyState.restype = ctypes.c_short
            u.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
            u.MapVirtualKeyW.restype = wintypes.UINT
            u.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
            u.SystemParametersInfoW.restype = wintypes.BOOL
            self._dll = u
        return self._dll

    def _send(self, *items) -> bool:
        if not supported():
            return False
        arr = (_Input * len(items))(*items)
        return int(self._u().SendInput(len(items), arr, ctypes.sizeof(_Input))) == len(items)

    def key(self, vk: int, up: bool = False) -> bool:
        if not supported():
            return False
        flags = (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0) | (KEYEVENTF_KEYUP if up else 0)
        scan = int(self._u().MapVirtualKeyW(vk, 0))
        item = _Input(INPUT_KEYBOARD, _Union(ki=_KeyIn(vk, scan, flags, 0, 0)))
        return self._send(item)

    def unicode(self, char: str) -> bool:
        """Digita um caractere (qualquer idioma/emoji) sem depender do layout do teclado."""
        if not supported():
            return False
        data = char.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        items = []
        for unit in units:
            for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
                items.append(_Input(INPUT_KEYBOARD, _Union(ki=_KeyIn(0, unit, flags, 0, 0))))
        return self._send(*items)

    def click(self, button: str = "left") -> bool:
        """Aperta e solta o botão do mouse onde o ponteiro está."""
        down, up = MOUSE_FLAGS.get(button, MOUSE_FLAGS["left"])
        if not supported():
            return False
        return self._send(_Input(INPUT_MOUSE, _Union(mi=_MouseIn(0, 0, 0, down, 0, 0))),
                          _Input(INPUT_MOUSE, _Union(mi=_MouseIn(0, 0, 0, up, 0, 0))))

    def key_down(self, vk: int) -> bool:
        """A tecla está apertada agora?"""
        return supported() and bool(self._u().GetAsyncKeyState(vk) & 0x8000)

    def toggled(self, vk: int) -> bool | None:
        """Estado ligado/desligado de Num/Caps/Scroll Lock (``None`` fora do Windows)."""
        if not supported():
            return None
        return bool(self._u().GetKeyState(vk) & 1)

    # -- Tecla de Aderência ------------------------------------------------------------------------------------
    def sticky_flags(self) -> int | None:
        if not supported():
            return None
        st = _Sticky(ctypes.sizeof(_Sticky), 0)
        if not self._u().SystemParametersInfoW(SPI_GETSTICKYKEYS, st.cbSize, ctypes.byref(st), 0):
            return None
        return int(st.dwFlags)

    def set_sticky_flags(self, flags: int) -> bool:
        if not supported():
            return False
        st = _Sticky(ctypes.sizeof(_Sticky), flags)
        return bool(self._u().SystemParametersInfoW(SPI_SETSTICKYKEYS, st.cbSize, ctypes.byref(st), SPIF_SAVE_AND_BROADCAST))


class Keyboard:
    """Liga/desliga a Tecla de Aderência e o Num/Scroll/Caps Lock. ``api`` é um ``Sender`` (ou um falso nos testes)."""

    def __init__(self, api=None) -> None:
        self.api = api if api is not None else Sender()

    def sticky(self) -> bool | None:
        try:
            flags = self.api.sticky_flags()
        except Exception:  # noqa: BLE001
            log.debug("não leu a tecla de aderência", exc_info=True)
            return None
        return None if flags is None else bool(flags & SKF_STICKYKEYSON)

    def set_sticky(self, on: bool) -> bool:
        """Liga ou desliga só o recurso (o atalho do Shift 5x continua como estava)."""
        try:
            flags = self.api.sticky_flags()
            if flags is None:
                return False
            return bool(self.api.set_sticky_flags((flags | SKF_STICKYKEYSON) if on else (flags & ~SKF_STICKYKEYSON)))
        except Exception:  # noqa: BLE001
            log.debug("não mudou a tecla de aderência", exc_info=True)
            return False

    def lock(self, name: str) -> bool | None:
        vk = LOCKS.get(name)
        try:
            return None if vk is None else self.api.toggled(vk)
        except Exception:  # noqa: BLE001
            return None

    def set_lock(self, name: str, on: bool) -> bool:
        """Aperta a tecla uma vez se o estado for diferente do pedido (liga/desliga a luzinha do teclado também)."""
        vk = LOCKS.get(name)
        if vk is None:
            return False
        try:
            if self.api.toggled(vk) == on:
                return True
            return bool(self.api.key(vk) and self.api.key(vk, up=True))
        except Exception:  # noqa: BLE001
            log.debug("não mudou %s lock", name, exc_info=True)
            return False
