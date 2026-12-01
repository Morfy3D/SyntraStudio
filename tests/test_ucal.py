"""Redragon Ucal Pro: templates, construção dos relatórios, fila e mapeamento (sem hardware)."""

import hashlib
import threading

import pytest

from syntra_studio.color import RGB
from syntra_studio.config import Config
from syntra_studio.devices import ucal


@pytest.fixture(scope="module")
def t():
    return ucal.templates()


def test_templates_decode_length_prefix_and_hash(t):
    assert set(t) == {"global:0x84", "global:0x04", "global:0x0a", "individual:0x84", "individual:0x04",
                      "individual:0x06"}
    for key, body in t.items():
        assert len(body) == 520 and body[0] == 0x06 and body[1] == int(key.split("0x")[1], 16)
    assert hashlib.sha256(t["global:0x04"]).hexdigest().startswith("8f638a03")
    assert hashlib.sha256(t["individual:0x04"]).hexdigest().startswith("cb21e1d0")
    assert t["global:0x84"] == t["individual:0x84"] and t["global:0x04"] != t["individual:0x04"]


def test_global_changes_only_rgb_offsets(t):
    reports = ucal.build_global(t, RGB(0x7B, 0x2D, 0xD4))
    assert [r[1] for r in reports] == [0x84, 0x04, 0x0A]  # ordem capturada
    assert reports[0] == t["global:0x84"] and reports[1] == t["global:0x04"]  # 0x04 do fluxo global
    diff = [i for i, (a, b) in enumerate(zip(t["global:0x0a"], reports[2])) if a != b]
    assert set(diff) <= {29, 30, 31} and reports[2][29:32] == bytes([0x7B, 0x2D, 0xD4])


def test_individual_changes_only_the_slot_and_keeps_tail(t):
    base = ucal.blank_individual(t)
    original = t["individual:0x06"]
    assert base[:8] == original[:8] and base[386:] == original[386:]  # cabeçalho e cauda intactos
    assert base[8] == 0 and original[8] == 0xFF  # o snapshot capturado tinha o slot 0 aceso
    reports = ucal.build_individual(t, base, {5: RGB(0x7B, 0x2D, 0xD4)})
    assert [r[1] for r in reports] == [0x84, 0x04, 0x06]
    assert reports[1] == t["individual:0x04"]  # nunca o 0x04 do fluxo global
    body = reports[2]
    assert body[8 + 5] == 0x7B and body[260 + 5] == 0x2D and body[134 + 5] == 0xD4  # A=R, C=G, B=B
    diff = {i for i, (a, b) in enumerate(zip(base, body)) if a != b}
    assert diff == {13, 265, 139} and body[386:] == original[386:]
    with pytest.raises(ValueError):
        ucal.build_individual(t, base, {126: RGB(1, 1, 1)})


class FakeIO:
    def __init__(self):
        self.sent, self.lock = [], threading.Lock()

    def send(self, reports):
        with self.lock:  # o transporte real também escreve uma transação inteira por vez
            for r in reports:
                self.sent.append(r[1])

    def close(self):
        pass


def test_device_sends_only_calibrated_keys_and_serializes(t):
    io = FakeIO()
    d = ucal.UcalProDevice(io, {"W": 7, "A": 9})
    z = d.zones[0]
    colors = [RGB(0, 0, 0)] * z.led_count
    colors[z.keys.index("W")] = RGB(255, 0, 0)
    s = d.slots_for(colors)
    assert s[7] == RGB(255, 0, 0) and len(s) == 80  # calibradas valem, o resto pelo mapa provisório
    threads = [threading.Thread(target=d.send_slots, args=({1: RGB(1, 2, 3)},)) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert io.sent == [0x84, 0x04, 0x06] * 8  # sem intercalar relatórios de transações diferentes
    d.apply_hardware_effect("global", [RGB(0, 255, 0)])
    assert io.sent[-3:] == [0x84, 0x04, 0x0A]


def test_layout_has_82_keys_and_no_knob_led():
    z = ucal.layout_zone()
    assert sum(1 for k in z.keys if k) == 82 and "Knob" not in z.keys
    assert len(z.keys) == z.matrix[0] * z.matrix[1] == z.led_count


def test_transport_reconnects_once_and_reports_errors(monkeypatch, t):
    class FakeHid:
        def __init__(self):
            self.opens, self.fail = 0, 1

        def open_path(self, _p):
            self.opens += 1
            return object()

        def set_feature(self, _h, _r):
            if self.fail:
                self.fail -= 1
                return False
            return True

        def close(self, _h):
            pass

    tr = ucal.UcalTransport("x")
    tr.hid = FakeHid()
    tr.send(ucal.build_global(t, RGB(1, 2, 3)))  # 1ª falha: reabre e consegue
    assert tr.hid.opens == 2
    tr.hid.fail = 5
    with pytest.raises(OSError):
        tr.send(ucal.build_global(t, RGB(1, 2, 3)))
    with pytest.raises(ValueError):
        tr.send([b"\x06" * 10])


def test_mapping_and_option_persist(tmp_path):
    c = Config(ucal_enabled=True, ucal_map={"Escape": 0, "W": 7})
    c.save(tmp_path / "c.json")
    back = Config.load(tmp_path / "c.json")
    assert back.ucal_enabled and back.ucal_map == {"Escape": 0, "W": 7}
