"""Canvas: uma imagem compartilhada que todos os dispositivos "olham".

Cada zona (teclado, fita, fan…) ocupa um retângulo no canvas (coordenadas
0–1) com um formato: "grid" (matriz do teclado), "line" (fita, da esquerda
para a direita, girada por ``angle``) ou "ring" (fan/bomba). Cada LED pega a
cor do ponto do canvas embaixo dele, então um efeito atravessa o setup todo.

Fontes: efeitos calculados aqui (onda, plasma, giro, ondulação) ou uma
imagem que a interface atualiza (vídeo/GIF, tela) em ``set_image``.
"""

from __future__ import annotations

import math
import threading

from .color import BLACK, RGB

SOURCES = [("wave", "Onda"), ("plasma", "Plasma"), ("spin", "Giro"), ("ripple", "Ondulação"),
           ("media", "Vídeo ou GIF"), ("screen", "Espelhar a tela")]
SHAPES = [("line", "Linha"), ("ring", "Anel"), ("grid", "Grade")]


def led_positions(rect: dict, count: int, matrix: tuple[int, int] | None = None) -> list[tuple[float, float]]:
    """(x, y) de cada LED dentro do retângulo da zona, conforme o formato."""
    x, y, w, h = (float(rect.get(k, d)) for k, d in (("x", .1), ("y", .1), ("w", .3), ("h", .1)))
    shape = rect.get("shape", "grid" if matrix else "line")
    if count <= 0:
        return []
    if shape == "grid" and matrix:
        rows, cols = matrix
        return [(x + (i % cols + .5) / cols * w, y + (i // cols + .5) / rows * h) for i in range(count)]
    if shape == "ring":
        cx, cy, rx, ry = x + w / 2, y + h / 2, w / 2, h / 2
        return [(cx + rx * math.cos(2 * math.pi * i / count - math.pi / 2),
                 cy + ry * math.sin(2 * math.pi * i / count - math.pi / 2)) for i in range(count)]
    ang = math.radians(float(rect.get("angle", 0)))
    cx, cy, half = x + w / 2, y + h / 2, w / 2
    out = []
    for i in range(count):
        f = (i + .5) / count * 2 - 1  # -1..1 ao longo da linha
        out.append((cx + f * half * math.cos(ang), cy + f * half * math.sin(ang)))
    return out


def _hsv(h: float, s: float = 1.0, v: float = 1.0) -> RGB:
    return RGB.from_hsv(h % 1.0, s, v)


def effect_color(source: str, x: float, y: float, t: float, c1: RGB, c2: RGB, speed: float = 1.0) -> RGB:
    s = max(.05, speed)
    if source == "wave":
        return _hsv(x * .8 + y * .3 - t * .2 * s)
    if source == "plasma":
        v = (math.sin(x * 9 + t * 1.3 * s) + math.sin(y * 7 - t * s) + math.sin((x + y) * 6 + t * .7 * s)) / 3
        return _hsv(.55 + v * .35)
    if source == "spin":
        return _hsv(math.atan2(y - .5, x - .5) / (2 * math.pi) + t * .15 * s)
    if source == "ripple":
        d = math.hypot(x - .5, (y - .5) * .6)
        k = (math.sin(d * 25 - t * 4 * s) + 1) / 2
        return c1.lerp(c2, k)
    return BLACK


class Canvas:
    """Estado compartilhado entre a interface (layout, imagem) e o motor de efeitos (amostragem)."""

    def __init__(self, config: dict | None = None) -> None:
        self.config = config if config is not None else {}
        self._lock = threading.Lock()
        self._img: list[list[RGB]] | None = None  # [linha][coluna], atualizada pela interface
        self._cache: dict = {}

    # -- configuração -------------------------------------------------------
    @property
    def source(self) -> str:
        src = self.config.get("source", "wave")
        return src if src in dict(SOURCES) else "wave"  # "game" saiu do canvas na 0.5

    def layout(self) -> dict:
        return self.config.setdefault("layout", {})

    def rect(self, dev_id: str, zi: int) -> dict | None:
        return (self.layout().get(dev_id) or {}).get(str(zi))

    def set_rect(self, dev_id: str, zi: int, rect: dict) -> None:
        self.layout().setdefault(dev_id, {})[str(zi)] = rect
        self._cache.clear()

    def auto_layout(self, devices) -> None:
        """Coloca no canvas quem ainda não tem lugar: teclado embaixo, o resto em colunas.

        Começa depois das peças que já têm lugar: antes as novas (ex.: Pente 2, 3, 4) caíam em cima delas.
        """
        col = sum(1 for zones in self.layout().values() for r in zones.values() if r.get("shape") != "grid")
        for d in devices:
            for zi, z in enumerate(d.zones):
                if self.rect(d.id, zi) is not None or not z.led_count:
                    continue
                if z.matrix:
                    r = {"shape": "grid", "x": .25, "y": .7, "w": .5, "h": .22}
                else:
                    cx = .06 + (col % 6) * .15
                    cy = .08 + (col // 6) * .2
                    r = {"shape": "line", "x": cx, "y": cy, "w": .12, "h": .06, "angle": 0}
                    col += 1
                self.set_rect(d.id, zi, r)

    # -- imagem (vídeo/GIF/tela) -------------------------------------------
    def set_image(self, pixels: list[list[RGB]] | None) -> None:
        with self._lock:
            self._img = pixels

    def _pixel(self, x: float, y: float) -> RGB:
        with self._lock:
            img = self._img
        if not img:
            return BLACK
        h, w = len(img), len(img[0])
        return img[min(h - 1, max(0, int(y * h)))][min(w - 1, max(0, int(x * w)))]

    # -- amostragem (thread do motor) ----------------------------------------
    def positions(self, dev_id: str, zi: int, zone) -> list[tuple[float, float]]:
        rect = self.rect(dev_id, zi)
        if rect is None:
            return []
        key = (dev_id, zi, zone.led_count, tuple(sorted(rect.items())))
        pos = self._cache.get(key)
        if pos is None:
            pos = led_positions(rect, zone.led_count, zone.matrix)
            self._cache[key] = pos
        return pos

    def sample(self, dev_id: str, zi: int, zone, t: float, c1: RGB, c2: RGB, speed: float, brightness: float) -> list[RGB]:
        pos = self.positions(dev_id, zi, zone)
        if not pos:
            return [BLACK] * zone.led_count
        src = self.source
        if src in ("media", "screen"):
            out = [self._pixel(x, y) for x, y in pos]
        else:
            out = [effect_color(src, x, y, t, c1, c2, speed) for x, y in pos]
        if brightness < 1:
            out = [c.scaled(brightness) for c in out]
        return out
