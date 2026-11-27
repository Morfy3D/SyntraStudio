from prisma_rgb.color import RGB
from prisma_rgb.config import Config
from prisma_rgb.devices import registry
from prisma_rgb.devices.base import Zone
from prisma_rgb.effects import SOFTWARE_EFFECTS, render
from prisma_rgb.manager import Manager
from prisma_rgb.transport import FakeTransport, HidInfo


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


def _infos():
    return [
        HidInfo(b"kb0", 0x1532, 0x024E, 0, 1, 6),  # interface de teclado comum: ignorar
        HidInfo(b"kb3", 0x1532, 0x024E, 3, 0x0C, 0x01, "BlackWidow V3", "KB1"),
        HidInfo(b"nl", 0x16D2, 0x1F01, 0, 0xFF00, 1, "Nollie8", "NL1"),
        HidInfo(b"mouse", 0x046D, 0xC077, 0, 1, 2),
    ]


def test_detect_and_apply(tmp_path):
    transports = {}

    def opener(info):
        transports[info.path] = FakeTransport()
        return transports[info.path]

    cfg = Config(nollie_led_counts={"nollie:NL1": [10, 0, 0, 0, 0, 0, 0, 0]})
    devs = registry.detect_devices(_infos(), opener, cfg.nollie_led_counts)
    assert [d.name for d in devs] == ["Razer BlackWidow V3", "Nollie 8CH"]
    assert devs[1].led_counts[0] == 10

    m = Manager(cfg, tmp_path / "c.json")
    m.devices = devs
    m.settings(devs[0]).mode = "hw:wave"
    m.settings(devs[1]).mode = "sw:static"
    m.settings(devs[1]).colors = ["#ff0000"]
    m.apply_all()
    m.engine.tick()
    assert transports[b"kb3"].features  # efeito de hardware enviado
    nl_writes = transports[b"nl"].writes
    assert nl_writes and nl_writes[-1][1] == 0xFF
    assert list(nl_writes[-2][2:5]) == [0, 255, 0]  # vermelho em GRB

    m.save()
    loaded = Config.load(tmp_path / "c.json")
    assert loaded.devices["razer:KB1"].mode == "hw:wave"
    assert loaded.nollie_led_counts["nollie:NL1"][0] == 10


def test_static_not_resent_every_tick(tmp_path):
    t = FakeTransport()
    cfg = Config()
    devs = registry.detect_devices([HidInfo(b"nl", 0x16D2, 0x1F01, 0, 0, 0, "", "S")], lambda i: t, {"nollie:S": [5]})
    m = Manager(cfg, tmp_path / "c.json")
    m.devices = devs
    m.apply_all()
    m.engine.tick()
    n = len(t.writes)
    m.engine.tick()
    assert len(t.writes) == n
