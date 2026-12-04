import zlib

from syntra_studio import gamepad as gp
from syntra_studio.gamepads import GamepadService, Pad


def _ds_usb(buttons0=0x08, buttons1=0, buttons2=0, lx=128, ly=128, l2=0, r2=0, status=0x05, touch=None):
    r = bytearray(64)
    r[0] = 0x01
    d = memoryview(r)[1:]
    d[0], d[1], d[2], d[3], d[4], d[5] = lx, ly, 128, 128, l2, r2
    d[7], d[8], d[9] = buttons0, buttons1, buttons2
    d[32] = 0x80
    if touch:
        x, y = touch
        d[32] = 0x01
        d[33] = x & 0xFF
        d[34] = (x >> 8) & 0x0F | (y & 0x0F) << 4
        d[35] = y >> 4
    d[52] = status
    return bytes(r)


def test_dualsense_usb_buttons_axes_battery():
    s = gp.parse_dualsense(_ds_usb(buttons0=0x20 | 0x02, buttons1=0x01 | 0x20, buttons2=0x01, lx=255, l2=128,
                                   status=0x15, touch=(1919, 0)))
    assert {"south", "right", "l1", "start", "home"} <= s.buttons
    assert s.lx > 0.99 and abs(s.ly) < 0.01
    assert round(s.lt * 100) == 50
    assert s.battery == 55 and s.charging
    assert s.touch == (1.0, 0.0)


def test_dualsense_hat_released_and_bt_full():
    s = gp.parse_dualsense(_ds_usb(buttons0=0x08))
    assert not s.buttons
    usb = _ds_usb(buttons0=0x80 | 0x08)
    bt = bytes([0x31, 0x00]) + usb[1:] + bytes(78 - 65)
    assert gp.parse_dualsense(bt).buttons == {"north"}


def test_dualsense_bt_simple_report():
    r = bytes([0x01, 0, 128, 128, 128, 0x10 | 0x08, 0x02, 0x00, 255, 0])
    s = gp.parse_dualsense(r)
    assert s.buttons == {"west", "r1"} and s.lx < -0.99 and s.lt == 1.0


def test_dualsense_output_usb_and_bt_crc():
    out = gp.DualSenseOutput(lightbar=(255, 10, 0), player_leds=2, mute_led=1,
                             right_trigger=gp.trigger_effect("weapon", 8, 3))
    usb = gp.dualsense_report(out, bluetooth=False)
    assert len(usb) == 48 and usb[0] == 0x02
    c = usb[1:]
    assert c[1] & 0x04 and c[1] & 0x10 and c[1] & 0x01 and c[0] & 0x04 and not c[0] & 0x08
    assert (c[44], c[45], c[46]) == (255, 10, 0)
    assert c[43] & 0x1F == 0x0A and c[10] == 0x25
    bt = gp.dualsense_report(out, bluetooth=True, seq=3)
    assert len(bt) == 78 and bt[0] == 0x31 and bt[1] == 0x30 and bt[2] == 0x10
    assert bt[3:50] == c
    assert gp.check_bt_crc(bt)
    assert int.from_bytes(bt[74:], "little") == zlib.crc32(b"\xa2" + bt[:74]) & 0xFFFFFFFF


def test_trigger_effects():
    assert gp.trigger_effect("game") is None
    assert gp.trigger_effect("off")[0] == 0x05
    r = gp.trigger_effect("resist", 8, 0)
    assert r[0] == 0x21 and int.from_bytes(r[1:3], "little") == 0x3FF
    assert int.from_bytes(r[3:7], "little") == int("111" * 10, 2)
    v = gp.trigger_effect("vibrate", 1, 9, 40)
    assert v[0] == 0x26 and int.from_bytes(v[1:3], "little") == 1 << 9 and v[9] == 40
    w = gp.trigger_effect("weapon", 5, 4)
    assert w[0] == 0x25 and int.from_bytes(w[1:3], "little") == (1 << 4) | (1 << 7) and w[3] == 4
    assert all(len(gp.trigger_effect(p)) == 11 for p in ("off", "resist", "weapon", "vibrate"))


def test_xinput_and_ds4_and_names():
    s = gp.parse_xinput(0x1000 | 0x0400 | 0x0001, 255, 0, 32767, -32768, 0, 0)
    assert {"south", "home", "up", "l2b"} <= s.buttons and s.lx == 1.0 and s.ly == 1.0
    ds4 = bytearray(64)
    ds4[0] = 0x01
    ds4[1:5] = bytes([128] * 4)
    ds4[5] = 0x40 | 0x08
    ds4[30] = 0x10 | 0x05
    st = gp.parse_ds4(bytes(ds4))
    assert st.buttons == {"east"} and st.charging
    assert gp.brand_name(0x3537, 0x1001, "Controller (XBOX 360 For Windows)") == "Controle GameSir"
    assert gp.brand_name(0x045E, 0x0B13) == "Controle Xbox Series X|S"
    assert gp.brand_name(0x054C, 0x0CE6) == "DualSense"
    assert gp.brand_name(0x2DC8, 0x3106, "8BitDo Ultimate") == "8BitDo Ultimate"


def test_service_output_from_settings():
    cfg = {"ps5:x": {"light": "color", "color": "#102030", "players": 3, "tl": {"preset": "resist", "strength": 4}}}
    svc = GamepadService(lambda pid: cfg.get(pid, {}))
    out = svc.output_for("ps5:x")
    assert out.lightbar == (0x10, 0x20, 0x30) and out.player_leds == 3
    assert out.left_trigger[0] == 0x21 and out.right_trigger is None and out.mute_led is None
    svc._sync["ps5:y"] = (1, 2, 3)
    assert svc.output_for("ps5:y").lightbar == (1, 2, 3)
    svc._pads["ps5:y"] = Pad("ps5:y", "DualSense", "ps5", "Bluetooth")
    devs = svc.light_devices()
    assert len(devs) == 1 and devs[0].kind == "dualsense" and devs[0].type_name == "Controle de jogo"
    from syntra_studio.color import RGB

    devs[0].set_frame({0: [RGB(9, 8, 7)]})
    assert svc._sync["ps5:y"] == (9, 8, 7)
