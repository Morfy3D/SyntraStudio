"""Canvas: uma imagem compartilhada que todos os dispositivos "olham".

Cada zona (teclado, fita, fan…) ocupa um retângulo no canvas (coordenadas
0–1) com um formato: "grid" (matriz do teclado), "line" (fita, da esquerda
para a direita, girada por ``angle``) ou "ring" (fan/bomba). Cada LED pega a
cor do ponto do canvas embaixo dele, então um efeito atravessa o setup todo.

Fontes: efeitos calculados aqui (onda, plasma, giro, ondulação) ou uma
imagem que a interface atualiza (vídeo/GIF, tela) em ``set_image``.
"""

from __future__ import annotations

import array
import math
import threading

from . import canvas_fx
from .color import BLACK, RGB, interned

try:  # efeitos, suavização e amostragem em Rust (native/syntra_native); sem ele tudo continua em Python
    import syntra_native as _native

    if not hasattr(_native, "canvas_sample"):  # roda com um módulo antigo: usa o caminho em Python
        _native = None
except ImportError:  # pragma: no cover - sem o módulo nativo
    _native = None


def _colors(buf: bytes) -> list[RGB]:
    return [interned(k) for k in zip(buf[0::3], buf[1::3], buf[2::3])]

# Efeitos calculados (biblioteca em canvas_fx) + vídeo/GIF e tela
SOURCES = [(e.id, e.name) for e in canvas_fx.EFFECTS] + [("media", "Vídeo ou GIF"), ("screen", "Espelhar a tela")]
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
    """Cor de um ponto (uso avulso; o motor usa ``Canvas.sample``, que monta o quadro uma vez só)."""
    fx = canvas_fx.BY_ID.get(source)
    if fx is None:
        return BLACK
    return fx.make(t, max(.05, speed), c1, c2)(x, y)


class Canvas:
    """Estado compartilhado entre a interface (layout, imagem) e o motor de efeitos (amostragem)."""

    def __init__(self, config: dict | None = None) -> None:
        self.config = config if config is not None else {}
        self._lock = threading.Lock()
        self._img: tuple[int, int, bytes] | None = None  # (largura, altura, RGB sequencial), atualizada pela interface
        self._cache: dict = {}
        self._packed: dict = {}  # mesma chave de _cache -> posições em f64 sequencial (para o Rust)
        self._frames = canvas_fx.FrameCache()
        self._frames_lock = threading.Lock()
        self._smooth: dict = {}  # (aparelho, zona) -> (fonte, instante, cores já suavizadas)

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
        self._packed.clear()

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
        if not pixels:
            return self.set_image_rgb(0, 0, b"")
        h, w = len(pixels), len(pixels[0])
        self.set_image_rgb(w, h, bytes(v for row in pixels for c in row for v in (c.r, c.g, c.b)))

    def set_image_rgb(self, w: int, h: int, data: bytes) -> None:
        """Imagem já em RGB sequencial (linha a linha)."""
        with self._lock:
            self._img = (w, h, data) if w and h and len(data) >= w * h * 3 else None

    def _pixel(self, x: float, y: float) -> RGB:
        with self._lock:
            img = self._img
        if not img:
            return BLACK
        w, h, data = img
        o = (min(h - 1, max(0, int(y * h))) * w + min(w - 1, max(0, int(x * w)))) * 3
        return interned((data[o], data[o + 1], data[o + 2]))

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

    SMOOTH_TAU = 0.11  # s: cada LED chega em ~63% da cor nova nesse tempo (tira o pisca-pisca dos efeitos)

    def _smooth_plan(self, key: tuple, src: str, t: float, size: int):
        """Decide a suavização: ("reuse", cores) / ("blend", cores anteriores, fator) / ("new",)."""
        prev = self._smooth.get(key)
        if prev is not None and prev[0] == src and len(prev[2]) == size:
            dt = t - prev[1]
            if dt < 0 and dt > -1.0:
                return ("reuse", prev[2])  # outro consumidor (prévia) pediu um instante já visto
            if 0 <= dt < 0.5:
                if dt < 0.004:
                    return ("reuse", prev[2])
                return ("blend", prev[2], 1 - math.exp(-dt / self.SMOOTH_TAU))
        return ("new",)

    def _smoothed(self, dev_id: str, zi: int, src: str, t: float, out: list[RGB]) -> list[RGB]:
        """Suaviza no tempo o que cada LED mostra. Os efeitos do canvas foram feitos para uma imagem grande;
        num aparelho com poucos LEDs, brasas, gotas e ondas finas mudariam de cor a cada quadro (pisca rápido)."""
        key = (dev_id, zi)
        plan = self._smooth_plan(key, src, t, len(out))
        if plan[0] == "reuse":
            return plan[1]
        if plan[0] == "blend":
            out = [a.lerp(b, plan[2]) for a, b in zip(plan[1], out)]
        self._smooth[key] = (src, t, out)
        return out

    def _packed_positions(self, dev_id: str, zi: int, zone, pos) -> bytes:
        key = (dev_id, zi, zone.led_count, tuple(sorted((self.rect(dev_id, zi) or {}).items())))
        packed = self._packed.get(key)
        if packed is None:
            packed = self._packed[key] = array.array("d", [v for p in pos for v in p]).tobytes()
        return packed

    def sample(self, dev_id: str, zi: int, zone, t: float, c1: RGB, c2: RGB, speed: float, brightness: float) -> list[RGB]:
        pos = self.positions(dev_id, zi, zone)
        if not pos:
            return [BLACK] * zone.led_count
        src = self.source
        if _native is not None:
            packed = self._packed_positions(dev_id, zi, zone, pos)
            if src in ("media", "screen"):
                with self._lock:
                    img = self._img
                if not img:
                    return [BLACK if brightness >= 1 else BLACK.scaled(brightness)] * len(pos)
                return _colors(_native.sample_image(packed, img[0], img[1], img[2], brightness))
            key = (dev_id, zi)
            plan = self._smooth_plan(key, src, t, len(pos) * 3)
            if plan[0] == "reuse":
                buf = plan[1] if brightness >= 1 else _native.calibrate(plan[1], (brightness,) * 3)
                return _colors(buf)
            prev, k = (plan[1], plan[2]) if plan[0] == "blend" else (None, 0.0)
            smooth, shown = _native.canvas_sample(src, packed, t, speed, (c1.r, c1.g, c1.b), (c2.r, c2.g, c2.b),
                                                  prev, k, brightness)
            self._smooth[key] = (src, t, smooth)
            return _colors(shown)
        if src in ("media", "screen"):
            out = [self._pixel(x, y) for x, y in pos]
        else:
            with self._frames_lock:  # motor e prévia pedem o mesmo quadro: monta uma vez
                fn = self._frames.get(src, t, speed, c1, c2)
            out = self._smoothed(dev_id, zi, src, t, [fn(x, y) for x, y in pos])
        if brightness < 1:
            out = [c.scaled(brightness) for c in out]
        return out
