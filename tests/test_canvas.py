import math

from syntra_studio.canvas import Canvas, led_positions
from syntra_studio.color import RGB
from syntra_studio.config import Config
from syntra_studio.devices.base import Zone
from syntra_studio.devices.openrgb_fake import FakeBackend
from syntra_studio.manager import Manager


def test_positions_line_ring_grid():
    line = led_positions({"shape": "line", "x": 0, "y": .5, "w": 1, "h": .1, "angle": 0}, 4)
    assert [round(x, 3) for x, _ in line] == [.125, .375, .625, .875] and all(abs(y - .55) < 1e-9 for _, y in line)
    ring = led_positions({"shape": "ring", "x": 0, "y": 0, "w": 1, "h": 1}, 4)
    assert all(abs(math.hypot(x - .5, y - .5) - .5) < 1e-9 for x, y in ring)
    grid = led_positions({"shape": "grid", "x": 0, "y": 0, "w": 1, "h": 1}, 6, (2, 3))
    assert grid[0] == (1 / 6, .25) and grid[5] == (5 / 6, .75)


def test_sample_effect_and_image():
    cv = Canvas({"source": "spin"})
    cv.set_rect("d", 0, {"shape": "ring", "x": .2, "y": .2, "w": .6, "h": .6})
    cols = cv.sample("d", 0, Zone("fan", 12), 0.0, RGB(255, 0, 0), RGB(0, 0, 255), 1.0, 1.0)
    assert len(cols) == 12 and len(set(cols)) > 6  # o giro dá cores diferentes em volta do anel
    cv.config["source"] = "media"
    cv.set_image([[RGB(255, 0, 0), RGB(0, 255, 0)]])  # metade esquerda vermelha, direita verde
    cv.set_rect("d", 1, {"shape": "line", "x": 0, "y": 0, "w": 1, "h": 1})
    out = cv.sample("d", 1, Zone("fita", 2), 0.0, RGB(0, 0, 0), RGB(0, 0, 0), 1.0, 1.0)
    assert out == [RGB(255, 0, 0), RGB(0, 255, 0)]
    assert cv.sample("x", 0, Zone("sem lugar", 3), 0, RGB(0, 0, 0), RGB(0, 0, 0), 1, 1) == [RGB(0, 0, 0)] * 3


def test_engine_uses_canvas_for_canvas_effect(tmp_path):
    b = FakeBackend()
    cfg = Config(canvas={"source": "media"})
    m = Manager(cfg, tmp_path / "c.json", openrgb_backend=b)
    mouse = next(d for d in m.scan() if "G502" in d.name)
    m.canvas.auto_layout(m.devices)
    assert m.canvas.rect(mouse.id, 0) is not None
    m.canvas.set_image([[RGB(0, 200, 0)]])
    m.settings(mouse).mode = "sw:canvas"
    m.apply(mouse)
    m.engine.tick()
    assert b.calls("leds")[-1].args[0] == [RGB(0, 200, 0)] * 2


def test_canvas_smooths_flicker_between_frames(monkeypatch):
    from syntra_studio import canvas as canvas_mod

    monkeypatch.setattr(canvas_mod, "_native", None)  # o teste injeta uma função de efeito: vale só para o caminho em Python
    from syntra_studio.canvas import Canvas
    from syntra_studio.color import RGB
    from syntra_studio import canvas_fx
    from types import SimpleNamespace

    cv = Canvas({"source": "fireplace"})
    zone = SimpleNamespace(led_count=4, matrix=None)
    cv.set_rect("d", 0, {"shape": "line", "x": .1, "y": .5, "w": .2, "h": .05, "angle": 0})
    calls = iter([RGB(255, 0, 0), RGB(0, 0, 255)] * 2)
    cv._frames = SimpleNamespace(get=lambda *a: (lambda x, y, c=next(calls): c))
    a = cv.sample("d", 0, zone, 1.00, RGB(1, 1, 1), RGB(0, 0, 0), 1.0, 1.0)
    b = cv.sample("d", 0, zone, 1.033, RGB(1, 1, 1), RGB(0, 0, 0), 1.0, 1.0)
    assert a[0] == RGB(255, 0, 0)
    assert b[0].r > 150 and 0 < b[0].b < 100  # não pulou para o azul de uma vez
