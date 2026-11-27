from prisma_rgb.color import RGB
from prisma_rgb.devices import razer
from prisma_rgb.transport import FakeTransport, HidInfo


def kb():
    t = FakeTransport()
    return razer.RazerKeyboard(t, razer.MODELS[0x024E], wait_s=0), t


def report(raw: bytes) -> bytes:
    assert raw[0] == 0x00, "hidapi exige report ID 0 na frente"
    r = raw[1:]
    assert len(r) == 90
    assert r[88] == razer.crc(r)
    return r


def test_crc_is_xor_of_bytes_2_to_87():
    r = razer.build_report(0x3F, 0x0F, 0x02, bytes([1, 5, 1, 0, 0, 1, 255, 0, 0]))
    expected = 0
    for b in r[2:88]:
        expected ^= b
    assert r[88] == expected


def test_static_effect_bytes():
    k, t = kb()
    k.apply_hardware_effect("static", [RGB(255, 0, 0)])
    r = report(t.features[-1])
    assert r[1] == 0x3F  # transaction id do BlackWidow V3
    assert (r[5], r[6], r[7]) == (0x09, 0x0F, 0x02)
    assert list(r[8:17]) == [0x01, 0x05, 0x01, 0, 0, 0x01, 255, 0, 0]


def test_wave_and_spectrum():
    k, t = kb()
    k.apply_hardware_effect("wave", direction=2)
    r = report(t.features[-1])
    assert list(r[5:13]) == [0x06, 0x0F, 0x02, 0x01, 0x05, 0x04, 0x02, 0x28]
    k.apply_hardware_effect("spectrum")
    r = report(t.features[-1])
    assert list(r[5:11]) == [0x06, 0x0F, 0x02, 0x01, 0x05, 0x03]


def test_breathing_dual():
    k, t = kb()
    k.apply_hardware_effect("breathing", [RGB(1, 2, 3), RGB(4, 5, 6)])
    r = report(t.features[-1])
    assert r[5] == 0x0C
    assert list(r[8:20]) == [0x01, 0x05, 0x02, 0x02, 0, 0x02, 1, 2, 3, 4, 5, 6]


def test_brightness():
    k, t = kb()
    k.set_brightness(0.5)
    r = report(t.features[-1])
    assert list(r[5:11]) == [0x03, 0x0F, 0x04, 0x01, 0x05, 128]


def test_custom_frame_sends_each_row_then_activates():
    k, t = kb()
    colors = [RGB(i % 256, 0, 0) for i in range(6 * 22)]
    k.set_frame({0: colors})
    assert len(t.features) == 7
    for row in range(6):
        r = report(t.features[row])
        assert (r[5], r[6], r[7]) == (0x47, 0x0F, 0x03)
        assert list(r[8:13]) == [0, 0, row, 0, 21]
        rgb = r[13 : 13 + 66]
        assert rgb[0] == row * 22 and rgb[3] == row * 22 + 1
    r = report(t.features[6])
    assert list(r[5:11]) == [0x0C, 0x0F, 0x02, 0x00, 0x00, 0x08]


def test_match_picks_control_interface():
    good = HidInfo(b"p", 0x1532, 0x024E, 3, 0x0C, 0x01)
    wrong_if = HidInfo(b"p", 0x1532, 0x024E, 0, 0x01, 0x06)
    wrong_coll = HidInfo(b"p", 0x1532, 0x024E, 3, 0x01, 0x80)
    linux = HidInfo(b"p", 0x1532, 0x024E, 3, 0, 0)
    assert razer.match(good)
    assert razer.match(linux)
    assert not razer.match(wrong_if)
    assert not razer.match(wrong_coll)
