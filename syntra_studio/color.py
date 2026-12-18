"""Tipos e utilitários de cor."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RGB:
    """Cor de 8 bits por canal. ``slots``: milhares destas por quadro (30 quadros/s), menos memória e criação mais barata."""

    r: int
    g: int
    b: int

    def __post_init__(self) -> None:
        if not (0 <= self.r <= 255 and 0 <= self.g <= 255 and 0 <= self.b <= 255):  # caminho rápido: quase sempre vale
            for v in (self.r, self.g, self.b):
                if not 0 <= v <= 255:
                    raise ValueError(f"componente de cor fora de 0-255: {v}")

    @classmethod
    def from_hex(cls, value: str) -> "RGB":
        s = value.strip().lstrip("#")
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        if len(s) != 6:
            raise ValueError(f"cor hex inválida: {value!r}")
        return cls(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))

    @classmethod
    def from_hsv(cls, h: float, s: float = 1.0, v: float = 1.0) -> "RGB":
        r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
        return cls(round(r * 255), round(g * 255), round(b * 255))

    @classmethod
    def hue(cls, h: float) -> "RGB":
        """Mesma cor de ``from_hsv(h)`` (saturação e brilho máximos), sem passar pelo ``colorsys``: é o arco-íris por LED."""
        x = (h % 1.0) * 6.0
        i = int(x)
        f = x - i
        q, t = 1.0 - f, 1.0 - (1.0 - f)  # mesmas contas do colorsys: o arredondamento sai igual
        i %= 6
        if i == 0:
            r, g, b = 255, round(t * 255), 0
        elif i == 1:
            r, g, b = round(q * 255), 255, 0
        elif i == 2:
            r, g, b = 0, 255, round(t * 255)
        elif i == 3:
            r, g, b = 0, round(q * 255), 255
        elif i == 4:
            r, g, b = round(t * 255), 0, 255
        else:
            r, g, b = 255, 0, round(q * 255)
        return cls(r, g, b)

    def to_hex(self) -> str:
        return f"#{self.r:02x}{self.g:02x}{self.b:02x}"

    def scaled(self, factor: float) -> "RGB":
        f = max(0.0, min(1.0, factor))
        return RGB(round(self.r * f), round(self.g * f), round(self.b * f))

    def lerp(self, other: "RGB", t: float) -> "RGB":
        t = max(0.0, min(1.0, t))
        return RGB(
            round(self.r + (other.r - self.r) * t),
            round(self.g + (other.g - self.g) * t),
            round(self.b + (other.b - self.b) * t),
        )

    def __str__(self) -> str:  # pragma: no cover - conveniência
        return self.to_hex()


_INTERNED: dict[tuple[int, int, int], RGB] = {}


def interned(key: tuple[int, int, int]) -> RGB:
    """RGB compartilhado e sem revalidar (vale só para valores já garantidos em 0-255, como os do cálculo de efeitos)."""
    c = _INTERNED.get(key)
    if c is None:
        if len(_INTERNED) > 65536:
            _INTERNED.clear()
        c = object.__new__(RGB)
        for name, v in zip("rgb", key):  # RGB é frozen (com slots): só object.__setattr__ escreve
            object.__setattr__(c, name, v)
        _INTERNED[key] = c
    return c


BLACK = RGB(0, 0, 0)
WHITE = RGB(255, 255, 255)


def calibrate(colors: list[RGB], gains) -> list[RGB]:
    """Corrige o tom de um aparelho: cada canal é multiplicado pelo ganho dele. Sem ganhos, nada muda."""
    if not gains:
        return colors
    r, g, b = gains
    if r == g == b == 1.0:  # ganho neutro: o resultado seria idêntico, sem refazer cada cor
        return colors
    memo: dict[tuple[int, int, int], RGB] = {}
    out = []
    for c in colors:
        k = (c.r, c.g, c.b)
        v = memo.get(k)
        if v is None:
            v = memo[k] = interned((min(255, round(c.r * r)), min(255, round(c.g * g)), min(255, round(c.b * b))))
        out.append(v)
    return out
