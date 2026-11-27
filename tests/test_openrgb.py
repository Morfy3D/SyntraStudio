import json
import os
import struct
import subprocess
import sys
import textwrap

import pytest

from prisma_rgb.color import RGB
from prisma_rgb.config import Config
from prisma_rgb.devices import openrgb as o
from prisma_rgb.devices import razer
from prisma_rgb.devices.openrgb_fake import FakeBackend, mode, serialize_controller
from prisma_rgb.manager import Manager, same_device
from prisma_rgb.transport import FakeTransport


def razer_kb():
    kb = razer.RazerKeyboard(FakeTransport(), razer.MODELS[0x024E], wait_s=0)
    kb.usb_ids = (0x1532, 0x024E)
    return kb


def manager(backend=None, **cfg):
    return Manager(Config(**cfg), openrgb_backend=backend or FakeBackend())


def test_parse_roundtrip_with_matrix():
    c = o.ORGBController(
        0, 5, "Teclado X", "Vendor", "desc", "1.0", "SN", "HID: x", 1,
        [mode("Direct", o.FLAG_HAS_PER_LED_COLOR), mode("Static", o.FLAG_HAS_MODE_SPECIFIC_COLOR, 1, o.COLORS_MODE_SPECIFIC)],
        [o.ORGBZone("Teclas", o.ZONE_MATRIX, 3, 3, 3, (2, 2, [0, 1, o.NO_LED, 2]))],
        ["Key: A", "Key: B", "Key: C"], [RGB(1, 2, 3)] * 3,
    )
    for proto in (1, 3, 4):
        p = o.parse_controller(serialize_controller(c, proto), 0, proto)
        assert (p.name, p.serial, p.active_mode) == ("Teclado X", "SN", 1)
        assert p.zones[0].matrix == (2, 2, [0, 1, o.NO_LED, 2])
        assert p.modes[1].colors == [RGB(255, 0, 0)]
        assert p.led_names == ["Key: A", "Key: B", "Key: C"] and p.colors[0] == RGB(1, 2, 3)


def test_payload_formats():
    data = o.leds_payload([RGB(10, 20, 30), RGB(1, 2, 3)])
    assert struct.unpack_from("<IH", data) == (len(data), 2)
    assert data[6:] == bytes([10, 20, 30, 0, 1, 2, 3, 0])
    m = mode("Wave", o.FLAG_HAS_SPEED)
    data = o.mode_payload(3, m)
    assert struct.unpack_from("<Ii", data) == (len(data), 3)
    assert o.parse_mode(o._Reader(data[8:]), 4).name == "Wave"


def test_scan_lists_embedded_devices_next_to_native():
    m = manager()
    devs = m.scan(native=[razer_kb()])
    assert [d.name for d in devs] == ["Razer BlackWidow V3", "Logitech G502 HERO", "ASUS ROG STRIX B550-F",
                                      "Corsair Vengeance RGB PRO"]
    assert m.openrgb_status == "3 dispositivo(s)"


def test_waits_for_detection_then_signals_change():
    b = FakeBackend(detecting=True)
    m = manager(b)
    m.scan(native=[])
    assert m.devices == [] and m.openrgb_status.startswith("procurando")
    assert not m.openrgb_list_changed()
    b.detecting = False
    b.rescan()
    assert m.openrgb_list_changed()
    m.scan(native=[])
    assert len(m.devices) == 3 and not m.openrgb_list_changed()


def test_device_frame_sets_direct_once_then_sends_colors():
    b = FakeBackend()
    m = manager(b)
    mouse = next(d for d in m.scan(native=[]) if "G502" in d.name)
    mouse.set_frame({0: [RGB(10, 20, 30)], 1: [RGB(1, 2, 3)]})
    mouse.set_frame({0: [RGB(10, 20, 30)], 1: [RGB(1, 2, 3)]})
    assert len(b.calls("custom")) == 1
    assert b.calls("leds")[-1].args[0] == [RGB(10, 20, 30), RGB(1, 2, 3)]


def test_matrix_grid_maps_to_led_order():
    c = o.ORGBController(0, 5, "K", "", "", "", "", "", 0, [mode("Direct")],
                         [o.ORGBZone("Teclas", o.ZONE_MATRIX, 3, 3, 3, (2, 2, [2, o.NO_LED, 0, 1]))],
                         ["Key: A", "Key: B", "Key: C"], [RGB(0, 0, 0)] * 3)
    b = FakeBackend(controllers_data=[c])
    b.start()
    dev = o.OpenRGBDevice(b, b.controller(0))
    z = dev.zones[0]
    assert z.matrix == (2, 2) and z.labels == ["C", "", "A", "B"]
    red, green, blue = RGB(255, 0, 0), RGB(0, 255, 0), RGB(0, 0, 255)
    dev.set_frame({0: [red, RGB(9, 9, 9), green, blue]})
    assert b.calls("leds")[-1].args[0] == [green, blue, red]


def test_hardware_mode_brightness_and_resize():
    b = FakeBackend()
    b.controllers_data[1].modes.append(mode("Breathing", o.FLAG_HAS_BRIGHTNESS | o.FLAG_HAS_SPEED))
    m = manager(b)
    mb = next(d for d in m.scan(native=[]) if "B550" in d.name)
    effects = {e.name: e for e in mb.hardware_effects()}
    assert "Direct" not in effects and effects["Rainbow Wave"].has_direction
    mb.apply_hardware_effect(effects["Rainbow Wave"].id, speed=8, direction=2)
    idx, sent = b.calls("mode")[-1].args
    assert (idx, sent.name, sent.speed, sent.direction) == (1, "Rainbow Wave", 5, 1)

    assert mb.set_brightness(0.5) is False  # Rainbow Wave não tem brilho
    mb.apply_hardware_effect(effects["Breathing"].id)
    assert mb.set_brightness(0.5) is True and b.calls("mode")[-1].args[1].brightness == 50
    mb.on_software_mode()
    assert mb.set_brightness(0.5) is False

    assert mb.resizable_zones() == [(1, 0, 120)]
    m.resize_zones(mb, {1: 30})
    assert b.calls("resize")[-1].args == (1, 30)
    assert mb.zones[1].led_count == 30 and mb.total_leds == 36
    assert m.config.zone_sizes[mb.id] == [6, 30]


def test_saved_zone_sizes_restored_on_scan():
    b = FakeBackend()
    m = manager(b)
    mb = next(d for d in m.scan(native=[]) if "B550" in d.name)
    m.resize_zones(mb, {1: 44})
    b.controllers_data[1].zones[1].leds_count = 0  # núcleo reiniciado
    mb2 = next(d for d in m.scan(native=[]) if "B550" in d.name)
    assert mb2.zones[1].led_count == 44


def test_dedupe_prefers_native_by_default():
    b = FakeBackend()
    b.controllers_data.append(o.ORGBController(3, 5, "Razer Blackwidow V3", "Razer", "", "", "",
                                               r"HID: \\?\hid#vid_1532&pid_024e&mi_03#7&abc", 0, [mode("Direct")],
                                               [o.ORGBZone("Keyboard", o.ZONE_LINEAR, 1, 1, 1)], ["x"], [RGB(0, 0, 0)]))
    kb = razer_kb()
    m = manager(b)
    devs = m.scan(native=[kb])
    assert devs[0] is kb and len(devs) == 4
    m.config.prefer_openrgb = True
    kb2 = razer_kb()
    devs = m.scan(native=[kb2])
    assert kb2 not in devs and any(d.name == "Razer Blackwidow V3" for d in devs)


def test_same_device_by_name():
    c = o.ORGBController(0, 5, "Razer BlackWidow V3", "", "", "", "", "HID: /dev/hidraw9", 0, [], [], [], [])
    assert same_device(razer_kb(), c)


def test_disabled_detectors_written_for_native_devices(tmp_path):
    o.write_openrgb_settings(tmp_path, o.detectors_for([razer_kb()]), {"DebugDevices": {"devices": []}})
    s = json.loads((tmp_path / "OpenRGB.json").read_text())
    det = s["Detectors"]["detectors"]
    assert det["Razer Blackwidow V3"] is False and det["Nollie 8CH"] is True
    assert "DebugDevices" in s
    # preserva outras chaves já existentes
    o.write_openrgb_settings(tmp_path, [])
    s = json.loads((tmp_path / "OpenRGB.json").read_text())
    assert det and s["Detectors"]["detectors"]["Razer Blackwidow V3"] is True and "DebugDevices" in s


def test_openrgb_disabled():
    m = manager(enabled := FakeBackend(), openrgb_enabled=False)
    assert m.scan(native=[]) == [] and m.openrgb_status == "desativado" and not enabled.connected


INTEGRATION = textwrap.dedent("""
    import json, sys, time
    from pathlib import Path
    T0 = time.time()
    def stage(name):
        print(f"[{time.time() - T0:6.1f}s] {name}", file=sys.stderr, flush=True)
    from prisma_rgb.color import RGB
    from prisma_rgb.devices import openrgb as o

    cfg = Path(sys.argv[1])
    o.write_openrgb_settings(cfg, [], {"DebugDevices": {"devices": [
        {"type": "keyboard", "keyboard": True, "underglow": True},
        {"type": "argb", "single": False, "linear": False, "resizable": True},
        {"type": "mouse"}]}})
    stage("carregando biblioteca")
    core = o.EmbeddedOpenRGB(o.find_library(), cfg)
    stage("iniciando núcleo")
    core.start()
    stage("núcleo iniciado; aguardando detecção")
    t0 = time.time()
    while core.is_detecting() and time.time() - t0 < 60:
        time.sleep(0.5)
        stage(f"detectando {core.detection_percent()}%")
    stage(f"detecção terminou={not core.is_detecting()}, {core.controller_count()} controladores")
    ctrls = core.controllers()
    stage(f"lidos: {[c.name for c in ctrls]}")
    names = [c.name for c in ctrls]
    kb = next(c for c in ctrls if c.type == 5)
    kbd = o.OpenRGBDevice(core, kb)
    matrix_zone = next((z for z in kbd.zones if z.matrix), None)
    dev = o.OpenRGBDevice(core, kb)
    frame = {zi: [RGB(255, 0, 0)] * z.led_count for zi, z in enumerate(dev.zones)}
    dev.set_frame(frame)
    stage("cores enviadas")
    time.sleep(0.5)
    after = core.controller(kb.index)
    effects = dev.hardware_effects()
    if effects:
        dev.apply_hardware_effect(effects[0].id, [RGB(0, 0, 255)])
    argb = next((o.OpenRGBDevice(core, c) for c in ctrls if c.type == 4), None)
    resized = None
    if argb and argb.resizable_zones():
        zi, lo, hi = argb.resizable_zones()[0]
        argb.resize_zones({zi: min(hi, 12)})
        resized = argb.zones[zi].led_count
    print(json.dumps({"names": names, "zones": [(z.name, z.led_count, z.matrix) for z in kbd.zones],
                      "esc": "Esc" in (matrix_zone.labels if matrix_zone else []),
                      "red": sum(c == RGB(255, 0, 0) for c in after.colors), "leds": len(after.colors),
                      "modes": [e.name for e in effects], "resized": resized, "version": core.version}), flush=True)
    stage("encerrando núcleo")
    core.shutdown()
    stage("núcleo encerrado; saindo do processo")
""")


@pytest.mark.skipif(o.find_library() is None, reason="biblioteca do OpenRGB não compilada (veja native/)")
def test_real_embedded_core_with_debug_devices(tmp_path):
    script = tmp_path / "run.py"
    script.write_text(INTEGRATION, encoding="utf-8")
    try:
        out = subprocess.run([sys.executable, str(script), str(tmp_path / "cfg")], capture_output=True,
                             encoding="utf-8", errors="replace", timeout=180, cwd=os.getcwd(),
                             env={**os.environ, "PYTHONPATH": os.getcwd(), "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f"travou. stdout:\n{(exc.stdout or '')[-4000:]}\nstderr:\n{(exc.stderr or '')[-4000:]}")
    print(out.stderr[-4000:])
    assert out.returncode == 0, out.stderr[-4000:]
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert any("Debug Keyboard" in n for n in r["names"]), r
    assert r["leds"] > 0 and r["red"] == r["leds"], r  # todas as teclas ficaram vermelhas no núcleo
    assert r["version"] == "1.1"
    assert any(m for _n, _c, m in r["zones"]) and r["esc"], r  # teclado em matriz com nomes das teclas
    assert r["resized"] == 12, r  # zona ARGB redimensionada pelo núcleo
    print(r)
