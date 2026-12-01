from syntra_studio.color import RGB
from syntra_studio.config import Config
from syntra_studio.devices import openrgb as o
from syntra_studio.devices.base import Zone
from syntra_studio.devices.openrgb_fake import FakeBackend, mode
from syntra_studio.effects import SOFTWARE_EFFECTS, render
from syntra_studio.manager import Manager


def test_all_effects_render_right_length():
    z = Zone("x", 40)
    m = Zone("kb", 12, (3, 4))
    for e in SOFTWARE_EFFECTS:
        for zone in (z, m):
            out = render(e.id, 0, zone, 1.23, [RGB(255, 0, 0), RGB(0, 0, 255)])
            assert len(out) == zone.led_count


def test_brightness_scaling():
    out = render("static", 0, Zone("x", 2), 0, [RGB(200, 100, 50)], brightness=0.5)
    assert out == [RGB(100, 50, 25)] * 2


def test_hex_roundtrip():
    assert RGB.from_hex("#0f8").to_hex() == "#00ff88"


def nollie_backend():
    """Uma Nollie 8CH como o OpenRGB a mostra: 8 canais de tamanho configurável."""
    zones = [o.ORGBZone(f"Channel {i + 1}", o.ZONE_LINEAR, 0, 126, 0) for i in range(8)]
    c = o.ORGBController(0, 4, "Nollie 8CH", "Nollie", "", "", "CDAB1F", "HID: x", 0,
                         [mode("Direct", o.FLAG_HAS_PER_LED_COLOR, color_mode=o.COLORS_PER_LED)], zones, [], [])
    return FakeBackend(controllers_data=[c])


def test_old_nollie_zone_sizes_migrated(tmp_path):
    cfg = Config(zone_sizes={"nollie:CDAB1F": [12, 30, 0, 0, 0, 0, 0, 0]})
    m = Manager(cfg, tmp_path / "c.json", openrgb_backend=nollie_backend())
    (dev,) = m.scan()
    assert [z.led_count for z in dev.zones[:2]] == [12, 30]
    assert "nollie:CDAB1F" not in cfg.zone_sizes and cfg.zone_sizes[dev.id][:2] == [12, 30]


def test_old_mode_without_prefix_and_static_not_resent(tmp_path):
    b = FakeBackend()
    m = Manager(Config(), tmp_path / "c.json", openrgb_backend=b)
    mouse = next(d for d in m.scan() if "G502" in d.name)
    m.settings(mouse).mode = "static"  # formato antigo
    m.settings(mouse).colors = ["#ff0000"]
    m.apply(mouse)
    m.engine.tick()
    assert b.calls("leds")[-1].args[0] == [RGB(255, 0, 0)] * 2
    n = len(b.calls("leds"))
    m.engine.tick()
    assert len(b.calls("leds")) == n  # estático só vai quando muda


def test_zone_with_own_effect(tmp_path):
    from syntra_studio.devices.openrgb_fake import FakeBackend

    b = FakeBackend()
    m = Manager(Config(), tmp_path / "c.json", openrgb_backend=b)
    mb = next(d for d in m.scan() if "B550" in d.name)
    m.resize_zones(mb, {1: 4})
    s = m.settings(mb)
    s.mode, s.colors = "sw:static", ["#ff0000"]
    s.zones = {"1": {"mode": "sw:static", "colors": ["#0000ff"], "brightness": 0.5}, "9": {"mode": "sw:static"}}
    m.apply(mb)
    m.engine.tick()
    leds = b.calls("leds")[-1].args[0]
    assert leds[:6] == [RGB(255, 0, 0)] * 6  # zona 0 segue o aparelho
    assert leds[6:] == [RGB(0, 0, 128)] * 4  # saída com cor e brilho próprios


def test_released_device_gets_nothing(tmp_path):
    from syntra_studio.devices.openrgb_fake import FakeBackend

    b = FakeBackend()
    m = Manager(Config(), tmp_path / "c.json", openrgb_backend=b)
    mouse = next(d for d in m.scan() if "G502" in d.name)
    m.settings(mouse).mode = "sw:static"
    m.settings(mouse).released = True
    n = len(b.calls("leds"))
    m.apply(mouse)
    m.engine.tick()
    assert len(b.calls("leds")) == n  # nada enviado


def test_identify_blinks_zone_then_restores(tmp_path):
    import time
    from syntra_studio.devices.openrgb_fake import FakeBackend

    b = FakeBackend()
    m = Manager(Config(), tmp_path / "c.json", openrgb_backend=b)
    mb = next(d for d in m.scan() if "B550" in d.name)
    m.resize_zones(mb, {1: 3})
    s = m.settings(mb)
    s.mode, s.colors = "sw:static", ["#ff0000"]
    m.apply(mb)
    m.engine.blink(mb, zone=1, seconds=0.2, on_done=lambda: m.apply(mb))
    m.engine._t0 = time.monotonic()  # fase "aceso" da piscada
    m.engine.tick()
    leds = b.calls("leds")[-1].args[0]
    assert leds[:6] == [RGB(0, 0, 0)] * 6 and leds[6:] == [RGB(255, 255, 255)] * 3  # só a saída 1 acende
    time.sleep(0.25)
    m.engine.tick()  # fim: callback reaplica
    m.engine.tick()
    assert b.calls("leds")[-1].args[0] == [RGB(255, 0, 0)] * 9


def test_icue_devices_replace_openrgb_corsair_copies(tmp_path, monkeypatch):
    from syntra_studio.color import RGB as _RGB
    from syntra_studio.config import Config as _Config
    from syntra_studio.devices import icue
    from syntra_studio.devices.base import Device as _Device, Zone as _Zone
    from syntra_studio.devices.openrgb_fake import FakeBackend as _Fake
    from syntra_studio.manager import Manager as _Manager

    sent = []

    class Fake(_Device):
        kind = "icue"

        def __init__(self):
            super().__init__(type("T", (), {"close": lambda s: None})(), "Commander Core XT", "x1")

        @property
        def zones(self):
            return [_Zone("LEDs", 3)]

        def set_frame(self, frame):
            sent.append(frame[0])

    monkeypatch.setattr(icue, "scan", lambda: [Fake()])
    m = _Manager(_Config(icue_enabled=True), tmp_path / "c.json", openrgb_backend=_Fake())
    devs = m.scan()
    assert any(d.kind == "icue" for d in devs)
    xt = next(d for d in devs if d.kind == "icue")
    m.settings(xt).mode, m.settings(xt).colors = "sw:static", ["#ff0000", "#000000"]
    m.apply(xt)
    m.engine.tick()
    assert sent and sent[-1][0] == _RGB(255, 0, 0)
    m_off = _Manager(_Config(), tmp_path / "d.json", openrgb_backend=_Fake())
    assert not any(d.kind == "icue" for d in m_off.scan())


def test_icue_split_memory_channels_and_fans():
    import math

    from syntra_studio.devices.icue import split_zones

    ram = [((8 << 16) | i, i * 1.0, 0.0) for i in range(48)]
    zs = split_zones(0x80, ram)
    assert [n for n, _ in zs] == ["Pente 1", "Pente 2", "Pente 3", "Pente 4"] and all(len(i) == 12 for _, i in zs)
    fans = []
    for f in range(3):  # 3 fans de 8 LEDs em anel, lado a lado, no canal 1; fita de 10 no canal 2
        for k in range(8):
            a = 2 * math.pi * k / 8
            fans.append(((11 << 16) | (f * 8 + k), f * 100 + 50 + 30 * math.cos(a), 50 + 30 * math.sin(a)))
    strip = [((12 << 16) | i, 400 + i * 3.0, 50.0) for i in range(10)]
    zs = split_zones(0x40, fans + strip)
    assert [n for n, _ in zs] == ["Canal 1 · Fan 1", "Canal 1 · Fan 2", "Canal 1 · Fan 3", "Canal 2"]
    assert [len(i) for _, i in zs] == [8, 8, 8, 10]
    # com o que o iCUE informa por canal, a divisão segue o iCUE (sem depender de posição)
    zs = split_zones(0x20, fans + strip, [[(8, 5), (16, 3)], [(10, 7)]])
    assert [(n, len(i)) for n, i in zs] == [("Canal 1 · Fan QL 1", 8), ("Canal 1 · Fan LL 1", 16), ("Canal 2 · Fita 1", 10)]
    # canal com LEDs reservados sobrando (Commander Core XT: 284 LEDs para 6 fans LL de 16)
    big = [((11 << 16) | i, float(i), 0.0) for i in range(284)]
    zs = split_zones(0x20, big, [[(16, 3)] * 6])
    assert [(n, len(i)) for n, i in zs] == [(f"Fan LL {k}", 16) for k in range(1, 7)]


def test_icue_zone_order_moves_leds_and_persists(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from syntra_studio.canvas import Canvas
    from syntra_studio.config import Config as _Config
    from syntra_studio.devices import icue

    info = SimpleNamespace(model=b"DOMINATOR", serial=b"x", id=b"d1", type=0x80)
    leds = [((8 << 16) | i, float(i), 0.0) for i in range(48)]
    d = icue.ICueDevice(SimpleNamespace(), info, leds)
    first = d.zone_ids[0]
    assert d.move_zone(0, 2) == [2, 1, 0, 3]
    assert d.zones[0].name == "Pente 1" and d.zone_ids[0] != first and d.zone_ids[2] == first
    d2 = icue.ICueDevice(SimpleNamespace(), info, leds)
    d2.set_order([2, 1, 0, 3])
    assert d2.zone_ids == d.zone_ids
    cfg = _Config(zone_order={"icue:x": [2, 1, 0, 3]})
    cfg.save(tmp_path / "c.json")
    assert _Config.load(tmp_path / "c.json").zone_order == {"icue:x": [2, 1, 0, 3]}
    # canvas: cada pente ganha um lugar próprio, sem cair em cima de quem já estava lá
    cv = Canvas({"layout": {"outro": {"0": {"shape": "line", "x": .06, "y": .08, "w": .12, "h": .06}}}})
    cv.auto_layout([d])
    spots = [(r["x"], r["y"]) for zones in cv.layout().values() for r in zones.values()]
    assert len(spots) == 5 and len(set(spots)) == 5
