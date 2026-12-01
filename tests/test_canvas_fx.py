"""Biblioteca de efeitos do Canvas."""

import time

from syntra_studio import canvas_fx
from syntra_studio.canvas import Canvas
from syntra_studio.color import RGB
from syntra_studio.devices.base import Zone

PTS = [((i % 12 + .5) / 12, (i // 12 + .5) / 7) for i in range(84)]


def test_requested_effects_exist():
    for fid in ("fireplace", "bonfire", "saber_duel", "wither", "cyber_rain", "super_aura", "neon_sunset",
                "fire_ice", "pinwheel", "arctic", "electric_space", "biohazard", "magma"):
        assert fid in canvas_fx.BY_ID
    assert len(canvas_fx.EFFECTS) >= 30 and {e.group for e in canvas_fx.EFFECTS} <= set(canvas_fx.GROUPS)


def test_every_effect_gives_valid_animated_colors():
    for e in canvas_fx.EFFECTS:
        frames = []
        for t in (0.0, 1.3, 4.7, 9.1):
            fn = e.make(t, 1.0, RGB(0, 120, 255), RGB(255, 0, 40))
            cols = [fn(x, y) for x, y in PTS]
            assert all(0 <= v <= 255 for c in cols for v in (c.r, c.g, c.b)), e.id
            frames.append(cols)
        assert len({tuple(f) for f in frames}) > 1, f"{e.id} não anima"
        assert max(max(c.r, c.g, c.b) for f in frames for c in f) > 120, f"{e.id} apagado demais"


def test_cost_per_led_is_small():
    for e in canvas_fx.EFFECTS:
        fn = e.make(2.0, 1.0, RGB(255, 0, 0), RGB(0, 0, 255))
        t0 = time.perf_counter()
        for _ in range(3):
            for x, y in PTS:
                fn(x, y)
        per = (time.perf_counter() - t0) / (3 * len(PTS))
        assert per < 60e-6, f"{e.id}: {per * 1e6:.0f} us por LED"


def test_canvas_samples_new_effects_once_per_frame():
    cv = Canvas({"source": "magma"})
    z = Zone("Fita", 30)
    cv.set_rect("d", 0, {"shape": "line", "x": .1, "y": .5, "w": .8, "h": .05})
    a = cv.sample("d", 0, z, 1.0, RGB(1, 1, 1), RGB(0, 0, 0), 1.0, 1.0)
    b = cv.sample("d", 0, z, 1.0, RGB(1, 1, 1), RGB(0, 0, 0), 1.0, 1.0)
    assert a == b and len(a) == 30 and any(c != RGB(0, 0, 0) for c in a)
    assert Canvas({"source": "lixo"}).source == "wave"
