import struct

import pytest

from prisma_rgb.color import RGB
from prisma_rgb.config import Config
from prisma_rgb.devices import openrgb as o
from prisma_rgb.devices import razer
from prisma_rgb.devices.openrgb_fake import FakeOpenRGBServer, mode, serialize_controller
from prisma_rgb.manager import Manager, same_device
from prisma_rgb.transport import FakeTransport


@pytest.fixture
def server():
    s = FakeOpenRGBServer()
    yield s
    s.close()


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


def test_client_handshake_and_listing(server):
    client = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        assert client.protocol == 4
        names = [c.name for c in client.controllers()]
        assert names == ["Logitech G502 HERO", "ASUS ROG STRIX B550-F", "Corsair Vengeance RGB PRO"]
        name_pkt = server.wait_for(o.PKT_SET_CLIENT_NAME)[0]
        assert name_pkt.payload == b"Prisma RGB\x00"
    finally:
        client.close()


def test_newer_server_negotiates_client_version(server):
    server.protocol = 6
    client = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        assert client.protocol == 4
        assert len(client.controllers()) == 3
    finally:
        client.close()


def test_device_frame_sets_direct_then_sends_colors(server):
    client = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        dev = o.OpenRGBDevice(client, client.controller(0))
        dev.set_frame({0: [RGB(10, 20, 30)], 1: [RGB(1, 2, 3)]})
        dev.set_frame({0: [RGB(10, 20, 30)], 1: [RGB(1, 2, 3)]})
        assert len(server.wait_for(o.PKT_SET_CUSTOM_MODE)) == 1  # só uma vez
        upd = server.wait_for(o.PKT_UPDATE_LEDS, 2)[-1]
        assert upd.dev_idx == 0
        size, n = struct.unpack_from("<IH", upd.payload)
        assert (size, n) == (len(upd.payload), 2)
        assert upd.payload[6:14] == bytes([10, 20, 30, 0, 1, 2, 3, 0])
    finally:
        client.close()


def test_matrix_grid_maps_to_led_order():
    c = o.ORGBController(0, 5, "K", "", "", "", "", "", 0, [mode("Direct")],
                         [o.ORGBZone("Teclas", o.ZONE_MATRIX, 3, 3, 3, (2, 2, [2, o.NO_LED, 0, 1]))],
                         ["Key: A", "Key: B", "Key: C"], [RGB(0, 0, 0)] * 3)

    class Spy:
        sent = None
        def set_custom_mode(self, i): pass
        def update_leds(self, i, colors): Spy.sent = colors

    dev = o.OpenRGBDevice(Spy(), c)
    z = dev.zones[0]
    assert z.matrix == (2, 2) and z.labels == ["C", "", "A", "B"]
    red, green, blue = RGB(255, 0, 0), RGB(0, 255, 0), RGB(0, 0, 255)
    dev.set_frame({0: [red, RGB(9, 9, 9), green, blue]})
    assert Spy.sent == [green, blue, red]


def test_hardware_mode_and_resize(server):
    client = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        mb = o.OpenRGBDevice(client, client.controller(1))
        effects = {e.name: e for e in mb.hardware_effects()}
        assert "Direct" not in effects and effects["Rainbow Wave"].has_direction
        mb.apply_hardware_effect(effects["Rainbow Wave"].id, speed=8, direction=2)
        pkt = server.wait_for(o.PKT_UPDATE_MODE)[0]
        size, idx = struct.unpack_from("<Ii", pkt.payload)
        sent = o.parse_mode(o._Reader(pkt.payload[8:]), 4)
        assert (size, idx, sent.name, sent.speed, sent.direction) == (len(pkt.payload), 1, "Rainbow Wave", 5, 1)

        assert mb.resizable_zones() == [(1, 0, 120)]
        mb.resize_zones({1: 30})
        assert struct.unpack("<ii", server.wait_for(o.PKT_RESIZE_ZONE)[0].payload) == (1, 30)
        assert mb.zones[1].led_count == 30 and mb.total_leds == 36
    finally:
        client.close()


def test_list_changed_notification(server):
    client = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        client.controllers()
        server.notify_list_changed()
        assert client.list_changed.wait(2)
    finally:
        client.close()


def test_dedupe_prefers_native_by_default(server):
    kb = razer.RazerKeyboard(FakeTransport(), razer.MODELS[0x024E], wait_s=0)
    kb.usb_ids = (0x1532, 0x024E)
    server.controllers.append(o.ORGBController(3, 5, "Razer Blackwidow V3", "Razer", "", "", "", 
                                               r"HID: \\?\hid#vid_1532&pid_024e&mi_03#7&abc", 0, [mode("Direct")],
                                               [o.ORGBZone("Keyboard", o.ZONE_LINEAR, 1, 1, 1)], ["x"], [RGB(0, 0, 0)]))
    cfg = Config(openrgb_port=server.port)
    m = Manager(cfg)
    m.openrgb = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        devs = m.merge_openrgb([kb], m.openrgb.controllers())
        assert devs[0] is kb and len(devs) == 4  # teclado nativo + 3 do OpenRGB (sem o Razer duplicado)
        cfg.prefer_openrgb = True
        devs = m.merge_openrgb([kb], m.openrgb.controllers())
        assert kb not in devs and any(d.name == "Razer Blackwidow V3" for d in devs)
    finally:
        m.openrgb.close()


def test_same_device_by_name():
    kb = razer.RazerKeyboard(FakeTransport(), razer.MODELS[0x024E], wait_s=0)
    c = o.ORGBController(0, 5, "Razer BlackWidow V3", "", "", "", "", "HID: /dev/hidraw9", 0, [], [], [], [])
    assert same_device(kb, c)


def test_saved_zone_sizes_restored(server):
    cfg = Config(openrgb_port=server.port)
    m = Manager(cfg)
    m.openrgb = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        ctrls = m.openrgb.controllers()
        mb = next(d for d in m.merge_openrgb([], ctrls) if "B550" in d.name)
        m.resize_zones(mb, {1: 44})
        assert cfg.zone_sizes[mb.id] == [6, 44]
        server.controllers[1].zones[1].leds_count = 0  # OpenRGB reiniciou e esqueceu
        mb2 = next(d for d in m.merge_openrgb([], m.openrgb.controllers()) if "B550" in d.name)
        assert mb2.zones[1].led_count == 44
    finally:
        m.openrgb.close()


def test_connect_returns_none_when_not_running():
    assert o.connect("127.0.0.1", 1) is None


def test_brightness_only_for_modes_that_support_it(server):
    server.controllers[0].modes.append(mode("Breathing", o.FLAG_HAS_BRIGHTNESS | o.FLAG_HAS_SPEED))
    client = o.OpenRGBClient("127.0.0.1", server.port)
    try:
        dev = o.OpenRGBDevice(client, client.controller(0))
        assert dev.set_brightness(0.5) is False  # modo direto: escala em software
        effects = {e.name: e for e in dev.hardware_effects()}
        assert effects["Breathing"].has_brightness and not effects["Static"].has_brightness
        dev.apply_hardware_effect(effects["Breathing"].id)
        assert dev.set_brightness(0.5) is True
        sent = o.parse_mode(o._Reader(server.wait_for(o.PKT_UPDATE_MODE, 2)[-1].payload[8:]), 4)
        assert sent.brightness == 50
        dev.on_software_mode()
        assert dev.set_brightness(0.5) is False
    finally:
        client.close()
