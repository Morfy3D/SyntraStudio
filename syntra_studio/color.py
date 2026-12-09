"""Tipos e utilitários de cor."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass


@dataclass(frozen=True)
class RGB:
    r: int
    g: int
    b: int

    def __post_init__(self) -> None:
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


BLACK = RGB(0, 0, 0)
WHITE = RGB(255, 255, 255)


def calibrate(colors: list[RGB], gains) -> list[RGB]:
    """Corrige o tom de um aparelho: cada canal é multiplicado pelo ganho dele. Sem ganhos, nada muda."""
    if not gains:
        return colors
    r, g, b = gains
    return [RGB(round(c.r * r), round(c.g * g), round(c.b * b)) for c in colors]
