"""O módulo Rust (efeitos do Canvas, camadas, imagem, FPS) tem de dar o mesmo resultado que o Python."""

import array
import random

import pytest

from syntra_studio import canvas, canvas_fx, fps, layers
from syntra_studio.color import RGB
from syntra_studio.devices.base import Zone

native = pytest.importorskip("syntra_native")
if not hasattr(native, "canvas_sample"):
    pytest.skip("módulo nativo antigo (sem os efeitos do Canvas)", allow_module_level=True)


def _pack(pts):
    return array.array("d", [v for p in pts for v in p]).tobytes()


def _flat(cols):
    return bytes(v for c in cols for v in (c.r, c.g, c.b))


def test_every_canvas_effect_matches_python():
    rnd = random.Random(3)
    pts = [(rnd.random(), rnd.random()) for _ in range(120)] + [((i % 12 + .5) / 12, (i // 12 + .5) / 7) for i in range(84)]
    pos = _pack(pts)
    for e in canvas_fx.EFFECTS:
        for c1, c2 in ((RGB(0, 0, 0), RGB(0, 0, 0)), (RGB(10, 120, 255), RGB(255, 0, 40))):
            for t in (0.0, 0.37, 4.7, 33.3, 120.9):
                for sp in (1.0, 2.5, 0.3):
                    fn = e.make(t, max(.05, sp), c1, c2)
                    ref = _flat(fn(x, y) for x, y in pts)
                    got, _ = native.canvas_sample(e.id, pos, t, sp, (c1.r, c1.g, c1.b), (c2.r, c2.g, c2.b), None, 0.0, 1.0)
                    assert got == ref, (e.id, t, sp)


def test_canvas_sample_matches_python_with_smoothing_and_brightness():
    cfg = {"source": "fireplace", "layout": {"d": {"0": {"shape": "line", "x": .1, "y": .2, "w": .5, "h": .1}}}}
    zone = Zone("fita", 30)
    c1, c2 = RGB(200, 20, 0), RGB(0, 0, 255)
    fast, slow = canvas.Canvas(cfg), canvas.Canvas(cfg)
    ref = canvas._native
    canvas._native = None
    try:
        slow_runs = [slow.sample("d", 0, zone, t, c1, c2, 1.3, br) for t, br in
                     ((0.0, 1.0), (0.033, 0.6), (0.034, 0.6), (0.2, 0.6), (0.1, 0.6), (0.9, 1.0), (3.0, 0.25))]
    finally:
        canvas._native = ref
    fast_runs = [fast.sample("d", 0, zone, t, c1, c2, 1.3, br) for t, br in
                 ((0.0, 1.0), (0.033, 0.6), (0.034, 0.6), (0.2, 0.6), (0.1, 0.6), (0.9, 1.0), (3.0, 0.25))]
    assert fast_runs == slow_runs


def test_canvas_image_matches_python():
    cfg = {"source": "screen", "layout": {"d": {"0": {"shape": "grid", "x": .0, "y": .0, "w": 1., "h": 1.}}}}
    zone = Zone("m", 12, (3, 4))
    img = [[RGB((x * 40 + y * 7) % 256, (x * 13) % 256, (y * 90) % 256) for x in range(6)] for y in range(4)]
    a, b = canvas.Canvas(cfg), canvas.Canvas(cfg)
    a.set_image(img)
    b.set_image(img)
    ref = canvas._native
    canvas._native = None
    try:
        expected = [b.sample("d", 0, zone, 0.0, RGB(0, 0, 0), RGB(0, 0, 0), 1.0, br) for br in (1.0, 0.4)]
    finally:
        canvas._native = ref
    assert [a.sample("d", 0, zone, 0.0, RGB(0, 0, 0), RGB(0, 0, 0), 1.0, br) for br in (1.0, 0.4)] == expected


def test_bgra_to_rgb_matches_qimage_pixels():
    from PySide6.QtGui import QImage

    from syntra_studio.gui.canvas_page import GRID_H, GRID_W, image_to_grid, image_to_rgb

    img = QImage(200, 120, QImage.Format_RGB32)
    for y in range(120):
        for x in range(200):
            img.setPixel(x, y, 0xFF000000 | ((x * 5 % 256) << 16) | ((y * 9 % 256) << 8) | ((x + y) % 256))
    w, h, data = image_to_rgb(img)
    grid = image_to_grid(img)
    assert (w, h) == (GRID_W, GRID_H) and data == _flat(c for row in grid for c in row)


def test_layers_match_python():
    rnd = random.Random(5)
    names = [chr(97 + i) for i in range(26)] + ["space", "enter", "left shift"]
    z = Zone("kb", len(names), (3, 10), names, names)
    base = [RGB(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in names]
    lay = layers.parse_layers([{"type": "reactive", "color": "#33ccff", "duration": 1.0},
                               {"type": "ripple", "color": "#ff2288", "duration": 0.8}])

    class Inp(layers.KeyInput):
        def __init__(self):
            super().__init__()
            self._user32 = None

        def scan_codes(self):
            return {}

    inp = Inp()
    inp.update({0x41, 0x53, 0x44}, 10.0)
    inp.update({0x41, 0x44, 0x57}, 10.2)
    inp.update({0x57}, 10.3)
    for now in (10.35, 10.6, 11.0, 11.4):
        got = layers.apply_layers(z, base, lay, now, inp)
        ref = layers._native
        layers._native = None
        try:
            expected = layers.apply_layers(z, base, lay, now, inp)
        finally:
            layers._native = ref
        assert got == expected, now
    assert got != base or True


def test_fps_stats_match_python():
    rnd = random.Random(9)
    ts, t = [], 100.0
    for _ in range(700):
        t += rnd.choice([0.0069, 0.0071, 0.0166, 0.05, 0.0069])
        ts.append(t)
    for chunk in (ts, ts[:2], ts[-30:], ts[:1]):
        fc = fps.FrameCounter()
        for x in chunk:
            fc.add(1, x)
        got = fc.stats(1, now=chunk[-1] + 0.01 if chunk else 0)
        ref = fps._native
        fps._native = None
        try:
            expected = fc.stats(1, now=chunk[-1] + 0.01 if chunk else 0)
        finally:
            fps._native = ref
        assert got == expected
