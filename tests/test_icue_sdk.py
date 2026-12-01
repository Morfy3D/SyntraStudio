"""Ponte com o iCUE SDK v4 contra um iCUE simulado (sem Corsair nem DLL)."""

import ctypes
import json

from syntra_studio.color import RGB
from syntra_studio.devices import icue, openrgb


class FakeFn:
    """Imita uma função da DLL: aceita argtypes/restype e chama o Python."""

    def __init__(self, fn):
        self.fn, self.argtypes, self.restype = fn, None, None

    def __call__(self, *a):
        return self.fn(*a)


def _obj(x):
    return getattr(x, "_obj", x)  # byref() -> objeto original


class FakeICue:
    """Commander Core XT: canal 1 com 6 fans QL (34 LEDs) e 284 reservados; canal 2 com 16."""

    def __init__(self):
        self.sent, self.control, self.cb = [], [], None
        self.reject = set()
        self.err = 0
        ch1 = [(11 << 16) | i for i in range(284)]
        ch2 = [(12 << 16) | i for i in range(16)]
        self.ids = ch1 + ch2
        self._keep = []
        for name in ("CorsairConnect", "CorsairGetDevices", "CorsairGetLedPositions", "CorsairSetLedColors",
                     "CorsairRequestControl", "CorsairReadDeviceProperty", "CorsairFreeProperty",
                     "CorsairDisconnect"):
            setattr(self, name, FakeFn(getattr(self, "_" + name)))

    def state(self, st):
        self.cb(None, ctypes.pointer(icue._StateChanged(st)))

    def _CorsairConnect(self, cb, _ctx):
        self.cb = cb
        self.state(icue.CSS_CONNECTED)
        return 0

    def _CorsairDisconnect(self):
        return 0

    def _CorsairGetDevices(self, _flt, _max, arr, n):
        arr[0] = icue._DeviceInfo(0x20, b"{xt}", b"SERIAL", b"Commander CORE XT", len(self.ids), 2)
        _obj(n).value = 1
        return 0

    def _CorsairGetLedPositions(self, _id, _max, pos, n):
        for i, x in enumerate(self.ids):
            pos[i] = icue._LedPosition(x, float(i), 0.0)
        _obj(n).value = len(self.ids)
        return 0

    def _CorsairReadDeviceProperty(self, _id, prop, index, p):
        p = _obj(p)
        data = {(12, 0): [34] * 6, (13, 0): [5] * 6}.get((prop, index))
        if data is None:
            return 4
        arr = (ctypes.c_int32 * len(data))(*data)
        self._keep.append(arr)
        p.type = icue.CT_INT32_ARRAY
        p.value.array.items = ctypes.cast(arr, ctypes.c_void_p)
        p.value.array.count = len(data)
        return 0

    def _CorsairFreeProperty(self, _p):
        return 0

    def _CorsairRequestControl(self, dev, level):
        self.control.append((dev, level))
        return 0

    def _CorsairSetLedColors(self, _dev, n, arr):
        ids = [arr[i].id for i in range(n)]
        if self.err:
            return self.err
        if self.reject & set(ids):
            return icue.CE_INVALID_ARGS
        self.sent.append(ids)
        return 0


def _device(fake):
    s = icue.ICueSession(fake)
    [d] = s.devices()
    return s, d


def test_zones_follow_icue_channels():
    _s, d = _device(FakeICue())
    assert [z.name for z in d.zones] == [f"Canal 1 · Fan QL {i}" for i in range(1, 7)] + ["Canal 2"]
    assert [z.led_count for z in d.zones] == [34] * 6 + [16]
    assert d.zone_ids[1][0] == (11 << 16) | 34  # fan 2 começa no LED 34 do canal 1


def test_frame_requests_control_and_sends_every_fan_led():
    fake = FakeICue()
    s, d = _device(fake)
    d.on_software_mode()
    d.set_frame({zi: [RGB(255, 0, 0)] * z.led_count for zi, z in enumerate(d.zones)})
    assert fake.control == [(b"{xt}", 1)]
    assert len(fake.sent[-1]) == 34 * 6 + 16
    d.set_frame({0: [RGB(1, 2, 3)] * 34})
    assert len(fake.control) == 1  # o controle só é pedido de novo depois de reconectar
    fake.state(5)  # iCUE fechou
    fake.state(icue.CSS_CONNECTED)  # e voltou
    d.set_frame({0: [RGB(1, 2, 3)] * 34})
    assert len(fake.control) == 2


def test_errors_never_raise_and_bad_leds_are_dropped():
    fake = FakeICue()
    _s, d = _device(fake)
    fake.reject = {(11 << 16) | 5}
    frame = {zi: [RGB(0, 255, 0)] * z.led_count for zi, z in enumerate(d.zones)}
    d.set_frame(frame)  # não levanta: acha o LED recusado
    assert d._bad == {(11 << 16) | 5}
    d.set_frame(frame)
    assert (11 << 16) | 5 not in fake.sent[-1] and len(fake.sent[-1]) == 34 * 6 + 16 - 1
    fake.err = icue.CE_NO_CONTROL
    d.set_frame(frame)  # sem controle: não levanta e pede de novo no próximo quadro
    assert d._gen == -1


def test_disconnected_skips_frame_without_error():
    fake = FakeICue()
    s, d = _device(fake)
    fake.state(5)
    s._last_try = 1e18  # sem tentar reconectar no teste
    n = len(fake.sent)
    d.set_frame({0: [RGB(1, 1, 1)] * 34})
    assert len(fake.sent) == n


def test_openrgb_leaves_commander_core_to_icue_on_first_run(tmp_path):
    openrgb.write_openrgb_settings(tmp_path, [], corsair_off=True)
    det = json.loads((tmp_path / "OpenRGB.json").read_text(encoding="utf-8"))["Detectors"]["detectors"]
    assert det["Corsair Commander Core XT"] is False and det["Corsair Commander Core"] is False
    openrgb.write_openrgb_settings(tmp_path, [], corsair_off=False)
    det = json.loads((tmp_path / "OpenRGB.json").read_text(encoding="utf-8"))["Detectors"]["detectors"]
    assert det["Corsair Commander Core XT"] is True
