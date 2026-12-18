"""Miniaturas dos efeitos: cada bloco mostra o efeito de verdade (e anima ao passar o mouse ou quando escolhido)."""

from __future__ import annotations

import math
import random

from PySide6.QtGui import QImage

from .. import canvas_fx
from ..color import RGB

W, H = 40, 22
CYAN, VIOLET, PINK, DARK = RGB.from_hex("#38C8FF"), RGB.from_hex("#B46BFF"), RGB.from_hex("#FF3FAE"), RGB(8, 10, 22)


def _scale(c: RGB, k: float) -> RGB:
    k = max(0.0, min(1.0, k))
    return RGB(int(c.r * k), int(c.g * k), int(c.b * k))


def _static(t):
    return lambda x, y: CYAN


def _breathing(t):
    k = .25 + .75 * (math.sin(t * 2.2) + 1) / 2
    return lambda x, y: _scale(VIOLET, k)


def _gradient(t):
    return lambda x, y: CYAN.lerp(PINK, min(1, max(0, x * .8 + y * .2)))


def _rainbow(t):
    return lambda x, y: RGB.hue((x * .9 + y * .1) % 1)


def _spectrum(t):
    return lambda x, y: RGB.hue((t * .18) % 1)


def _color_wave(t):
    return lambda x, y: CYAN.lerp(VIOLET, (math.sin(x * 9 - t * 3.2 + y * 2) + 1) / 2)


def _starlight(t):
    rnd = random.Random(7)
    stars = [(rnd.random(), rnd.random(), rnd.random() * 6.28) for _ in range(26)]

    def f(x, y):
        v = 0.0
        for sx, sy, ph in stars:
            d = (x - sx) ** 2 * 2.6 + (y - sy) ** 2 * 7
            if d < .012:
                v = max(v, (1 - d / .012) * (.5 + .5 * math.sin(t * 3 + ph)))
        return DARK.lerp(RGB(255, 255, 255), v)
    return f


def _off(t):
    return lambda x, y: RGB(14, 16, 28)


def _screen(t):
    """Cena de tela: céu que muda de cor, sol e chão escuro (as cores da tela vão para os LEDs)."""
    sky = RGB.hue((.55 + .06 * math.sin(t * .8)) % 1)

    def f(x, y):
        if y > .68:
            return RGB(18, 22, 40).lerp(RGB(60, 30, 90), x)
        sun = math.hypot((x - (.3 + .4 * ((t * .08) % 1))) * 1.8, y - .34)
        return sky.lerp(RGB(255, 190, 90), max(0.0, 1 - sun * 2.4))
    return f


_CLASSIC = {"fx:screen": _screen, "static": _static, "breathing": _breathing, "gradient": _gradient, "rainbow": _rainbow,
            "spectrum": _spectrum, "color_wave": _color_wave, "starlight": _starlight, "off": _off,
            # mouse
            "m:steady": _static, "m:breathing": _breathing, "m:neon": _spectrum, "m:streaming": _color_wave,
            "m:off": _off}


def has_thumb(key: str) -> bool:
    return key in _CLASSIC or (key.startswith("fx:") and key[3:] in canvas_fx.BY_ID)


def render(key: str, t: float = 3.7) -> QImage | None:
    """Quadro W x H do efeito no instante ``t`` (ou None se o bloco não tem miniatura)."""
    if key in _CLASSIC:
        fn = _CLASSIC[key](t)
    elif key.startswith("fx:") and key[3:] in canvas_fx.BY_ID:
        fn = canvas_fx.BY_ID[key[3:]].make(t, 1.0, CYAN, PINK)
    else:
        return None
    img = QImage(W, H, QImage.Format_RGB32)
    for y in range(H):
        for x in range(W):
            c = fn((x + .5) / W, (y + .5) / H)
            img.setPixel(x, y, (255 << 24) | (c.r << 16) | (c.g << 8) | c.b)
    return img
