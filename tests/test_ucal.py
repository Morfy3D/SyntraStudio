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
    assert s[7] == RGB(255, 0, 0) and len(s) == 81  # calibradas valem, o resto pelo mapa provisório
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


def test_frames_go_through_one_paced_queue_with_only_the_latest(monkeypatch):
    monkeypatch.setattr(ucal, "MIN_INTERVAL", 0.05)
    io = FakeIO()
    d = ucal.UcalProDevice(io, {})
    n = d.zones[0].led_count
    for v in range(0, 200, 8):  # 25 quadros de uma vez: o teclado recebe poucos, sempre o mais novo
        d.set_frame({0: [RGB(v, 0, 0)] * n})
    d.flush()
    first = len(io.sent)
    assert 3 <= first < 25 * 3
    d.set_frame({0: [RGB(192, 0, 0)] * n})  # igual ao último enviado: não sai de novo
    d.set_frame({0: [RGB(193, 1, 0)] * n})  # diferença invisível (arredonda igual): também não
    d.flush()
    assert len(io.sent) == first
    d.close()


def test_queue_survives_disconnect(monkeypatch):
    monkeypatch.setattr(ucal, "MIN_INTERVAL", 0.01)

    class Flaky(FakeIO):
        fails = 1

        def send(self, reports):
            if self.fails:
                self.fails -= 1
                raise OSError("desconectado")
            super().send(reports)

    io = Flaky()
    d = ucal.UcalProDevice(io, {})
    d.set_frame({0: [RGB(0, 0, 255)] * d.zones[0].led_count})  # não levanta no motor
    d.flush(timeout=3)
    assert io.sent[-3:] == [0x84, 0x04, 0x06]
    d.close()


def test_layout_matches_k673_abnt2_and_firmware_grid():
    m = ucal.default_mapping()
    assert len(set(m.values())) == 82 and set(m.values()) == set(ucal.ACTIVE_SLOTS)
    # grade do firmware por coluna (slot = 6 * coluna + linha): Esc 0, F1 na coluna 2, Enter ISO na linha do Caps
    assert (m["Escape"], m["F1"], m["Enter"], m["Insert"], m["Space"], m["Right Arrow"]) == (0, 12, 81, 91, 35, 95)
    z = ucal.layout_zone()
    geo = dict(zip(z.keys, z.geometry))
    assert geo["Insert"][0] == geo["Delete"][0] == geo["Page Up"][0] == geo["Page Down"][0] == 15.5
    assert geo["F1"][0] == 2 and geo["Enter"][3] == 2 and geo["Space"][2] == 6.25
    assert "End" not in z.keys and "Home" not in z.keys


def test_ucal_is_written_like_the_redragon_save_not_streamed(monkeypatch):
    """O comando grava na memória do teclado: efeito animado vira uma imagem, gravada só quando muda."""
    from syntra_studio.effects import DeviceJob, EffectEngine

    monkeypatch.setattr(ucal, "MIN_INTERVAL", 0.01)
    monkeypatch.setattr(ucal, "SETTLE", 0.05)
    io = FakeIO()
    d = ucal.UcalProDevice(io, {})
    assert d.static_only
    e = EffectEngine()
    e.set_job(d, DeviceJob("rainbow", [RGB(255, 0, 0)]))
    for _ in range(10):  # 10 quadros de um efeito animado
        e.tick()
    d.flush()
    assert io.sent == [0x84, 0x04, 0x06]  # uma gravação só
    e.set_job(d, DeviceJob("static", [RGB(0, 0, 255)]))  # mudou o efeito: grava de novo
    e.tick()
    e.tick()
    d.flush()
    assert io.sent == [0x84, 0x04, 0x06] * 2
    d.close()
