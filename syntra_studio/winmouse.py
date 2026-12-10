"""Ajustes do mouse que são do próprio Windows: velocidade do ponteiro, precisão (aceleração), rolagem e duplo clique.

São os mesmos valores do Painel de Controle > Mouse (valem para todos os mouses e o Windows os guarda sozinho). Nada aqui
fala com o mouse em si: DPI, taxa de polling, luz, botões e perfis ficam no aparelho e dependem do protocolo dele.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

SPI_GETMOUSE, SPI_SETMOUSE = 0x0003, 0x0004
SPI_GETWHEELSCROLLLINES, SPI_SETWHEELSCROLLLINES = 0x0068, 0x0069
SPI_GETMOUSESPEED, SPI_SETMOUSESPEED = 0x0070, 0x0071
SPIF_SAVE_AND_BROADCAST = 0x01 | 0x02  # grava no perfil do usuário e avisa os programas

SPEED_RANGE = (1, 20)
SCROLL_RANGE = (1, 20)
DOUBLE_CLICK_RANGE = (200, 900)  # ms
DEFAULTS = {"speed": 10, "scroll": 3, "double_click": 500, "precision": True}
_PRECISION_ON, _PRECISION_OFF = (6, 10, 1), (0, 0, 0)


@dataclass
class MouseSettings:
    speed: int = 10          # 1–20 (10 = padrão do Windows)
    scroll: int = 3          # linhas por clique da roda
    double_click: int = 500  # ms
    precision: bool = True   # "Aprimorar a precisão do ponteiro" (aceleração)


def clamp(value: int, lo_hi: tuple[int, int]) -> int:
    return max(lo_hi[0], min(lo_hi[1], int(value)))


class _User32:
    """A user32.dll com os tipos declarados (sem isso, valores de 64 bits estouram)."""

    def __init__(self) -> None:
        self.dll = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
        self.dll.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        self.dll.SystemParametersInfoW.restype = ctypes.c_int
        self.dll.GetDoubleClickTime.restype = ctypes.c_uint
        self.dll.SetDoubleClickTime.argtypes = [ctypes.c_uint]
        self.dll.SetDoubleClickTime.restype = ctypes.c_int

    def spi(self, action: int, ui: int, pv, flags: int = 0) -> bool:
        return bool(self.dll.SystemParametersInfoW(action, ui, pv, flags))

    def get_double_click(self) -> int:
        return int(self.dll.GetDoubleClickTime())

    def set_double_click(self, ms: int) -> bool:
        return bool(self.dll.SetDoubleClickTime(ms))


def supported() -> bool:
    return sys.platform == "win32"


class WinMouse:
    """Lê e muda os ajustes. ``api`` existe só para os testes (um objeto com ``spi`` e ``*_double_click``)."""

    def __init__(self, api=None) -> None:
        self.api = api if api is not None else (_User32() if supported() else None)

    def read(self) -> MouseSettings:
        api = self.api
        if api is None:
            return MouseSettings()
        s = MouseSettings()
        speed = ctypes.c_int(0)
        if api.spi(SPI_GETMOUSESPEED, 0, ctypes.byref(speed)):
            s.speed = clamp(speed.value, SPEED_RANGE)
        lines = ctypes.c_uint(0)
        if api.spi(SPI_GETWHEELSCROLLLINES, 0, ctypes.byref(lines)):
            s.scroll = clamp(lines.value if lines.value < 1000 else 3, SCROLL_RANGE)  # 0xFFFFFFFF = uma tela por clique
        s.double_click = clamp(api.get_double_click(), DOUBLE_CLICK_RANGE)
        accel = (ctypes.c_int * 3)()
        if api.spi(SPI_GETMOUSE, 0, accel):
            s.precision = bool(accel[2])
        return s

    def set_speed(self, value: int) -> bool:
        return self.api is not None and self.api.spi(SPI_SETMOUSESPEED, 0, ctypes.c_void_p(clamp(value, SPEED_RANGE)),
                                                     SPIF_SAVE_AND_BROADCAST)

    def set_scroll(self, lines: int) -> bool:
        return self.api is not None and self.api.spi(SPI_SETWHEELSCROLLLINES, clamp(lines, SCROLL_RANGE), None,
                                                     SPIF_SAVE_AND_BROADCAST)

    def set_double_click(self, ms: int) -> bool:
        return self.api is not None and self.api.set_double_click(clamp(ms, DOUBLE_CLICK_RANGE))

    def set_precision(self, on: bool) -> bool:
        if self.api is None:
            return False
        values = (ctypes.c_int * 3)(*(_PRECISION_ON if on else _PRECISION_OFF))
        return self.api.spi(SPI_SETMOUSE, 0, values, SPIF_SAVE_AND_BROADCAST)

    def reset(self) -> bool:
        """Volta aos valores de fábrica do Windows."""
        d = DEFAULTS
        return all([self.set_speed(d["speed"]), self.set_scroll(d["scroll"]), self.set_double_click(d["double_click"]),
                    self.set_precision(d["precision"])])
