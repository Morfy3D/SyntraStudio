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


def test_ucal_native_read_request_has_correct_520_byte_wire_header():
    device = ucal.UcalProDevice(FakeIO(), {})
    request = device._read_request(0x84, 0, 0x80)
    assert len(request) == 520
    assert request[:8] == bytes([0x06, 0x84, 0, 0, 1, 0, 0x80, 0])
    device.close()


def test_ucal_custom_frame_uses_safe_per_key_read_modify_write(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)

    class NativeIO(FakeIO):
        def __init__(self):
            super().__init__()
            self.config = bytearray(0x80)
            self.config[0x7E:0x80] = bytes([0x5A, 0xA5])
            self.per_key = bytearray([0x22] * 0x17A)

        def read_feature(self, request):
            command = request[1]
            length = int.from_bytes(request[6:8], "little")
            source = self.config if command == 0x84 else self.per_key if command == 0x86 else None
            if source is None:
                raise OSError(f"unhandled read command {command:02X}")
            frame = bytearray(520)
            frame[:8] = request[:8]
            frame[8:8 + length] = source[:length]
            return bytes(frame)

        def send(self, reports):
            super().send(reports)
            for report in reports:
                command = report[1]
                length = int.from_bytes(report[6:8], "little")
                payload = report[8:8 + length]
                if command == 0x04:
                    self.config[:length] = payload
                elif command == 0x06:
                    self.per_key[:0x17A] = payload[:0x17A]

    io = NativeIO()
    device = ucal.UcalProDevice(io, {})
    device.signature = ucal.UCAL_PRO_SIGNATURE
    device.macro_supported = True
    frame = {0: [RGB(80, 40, 20)] * device.zones[0].led_count}
    assert device.store_custom_frame(frame) == 82
    assert io.config[0x0A] == 21 and io.config[0x09] == 1
    assert io.per_key[:126] != bytes([0x22] * 126)
    assert (tmp_path / "ucal-rgb-backups").is_dir()

    saved_per_key = bytes(io.per_key)
    device.send_slots({1: RGB(255, 255, 255)})
    device.restore_last_stored()
    assert bytes(io.per_key) == saved_per_key
    assert io.config[0x0A] == 21 and io.config[0x09] == 1
    device.close()


def test_ucal_native_mode_read_modify_write_and_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)

    class NativeIO(FakeIO):
        def __init__(self):
            super().__init__()
            self.config = bytearray(0x80)
            self.config[0x7E:0x80] = bytes([0x5A, 0xA5])
            self.colors = bytearray(0x200)
            self.colors[21:42] = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 0, 255, 0, 255, 0, 255, 255, 255, 255, 255])
            self.colors[506:508] = bytes([0x5A, 0xA5])
            self.per_key = bytearray(0x17A)

        def read_feature(self, request):
            command = request[1]
            length = int.from_bytes(request[6:8], "little")
            source = self.config if command == 0x84 else self.colors if command == 0x8A else self.per_key if command == 0x86 else None
            if source is None:
                raise OSError(f"unhandled read command {command:02X}")
            frame = bytearray(520)
            frame[0:8] = request[:8]
            frame[8:8 + length] = source[:length]
            return bytes(frame)

        def send(self, reports):
            super().send(reports)
            for report in reports:
                command = report[1]
                length = int.from_bytes(report[6:8], "little")
                payload = report[8:8 + length]
                if command == 0x04:
                    self.config[:length] = payload
                elif command == 0x0A:
                    self.colors[:length] = payload
                elif command == 0x06:
                    self.per_key[:0x17A] = payload[:0x17A]

    io = NativeIO()
    device = ucal.UcalProDevice(io, {})
    device.signature = ucal.UCAL_PRO_SIGNATURE
    device.macro_supported = True
    backup = device.store_native_effect(1, RGB(10, 20, 30), brightness=1.0, speed=2.0)
    assert backup.exists()
    assert io.config[0x0A] == 1
    assert io.config[0x09] == 0
    assert io.config[0x3A] == 4  # KB.ini: Light=0..4
    assert io.config[0x3B] == 0x20
    assert io.colors[21:24] == bytes([10, 20, 30])
    assert io.sent == [0x0A, 0x04]
    device.close()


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
    before = len(io.sent)
    d.apply_hardware_effect("global", [RGB(0, 255, 0)])
    assert len(io.sent) == before  # selecionar o modo global não grava automaticamente
    d.store_global(RGB(0, 255, 0))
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


def test_frames_are_staged_until_explicit_memory_write():
    io = FakeIO()
    d = ucal.UcalProDevice(io, {})
    frame = {0: [RGB(192, 0, 0)] * d.zones[0].led_count}
    d.set_frame(frame)
    d.set_frame({0: [RGB(193, 1, 0)] * d.zones[0].led_count})
    assert io.sent == []  # prévias e refreshes do app nunca escrevem no controlador
    assert d.store_frame(frame) == 82
    assert io.sent == [0x84, 0x04, 0x06]
    d.set_frame(frame)
    assert len(io.sent) == 3
    d.close()


def test_explicit_memory_write_propagates_disconnect():
    class Flaky(FakeIO):
        def send(self, reports):
            raise OSError("desconectado")

    io = Flaky()
    d = ucal.UcalProDevice(io, {})
    with pytest.raises(OSError, match="desconectado"):
        d.store_frame({0: [RGB(0, 0, 255)] * d.zones[0].led_count})
    d.close()


def test_manager_apply_does_not_write_ucal_memory(tmp_path):
    from syntra_studio.manager import Manager

    io = FakeIO()
    device = ucal.UcalProDevice(io, {})
    manager = Manager(Config(), config_path=tmp_path / "config.json")
    manager.apply(device)
    manager.apply_all()
    assert io.sent == []
    manager.shutdown()
    device.close()


def test_restore_last_stored_pattern_after_calibration():
    io = FakeIO()
    d = ucal.UcalProDevice(io, {})
    frame = {0: [RGB(20, 40, 60)] * d.zones[0].led_count}
    d.store_frame(frame)
    d.send_slots({1: RGB(255, 255, 255)})
    d.restore_last_stored()
    assert io.sent == [0x84, 0x04, 0x06] * 3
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


def test_ucal_effect_engine_only_previews_until_user_saves():
    """Nem efeitos estáticos nem animados gravam no controlador sem confirmação."""
    from syntra_studio.effects import DeviceJob, EffectEngine

    io = FakeIO()
    d = ucal.UcalProDevice(io, {})
    assert d.static_only
    e = EffectEngine()
    e.set_job(d, DeviceJob("rainbow", [RGB(255, 0, 0)]))
    for _ in range(10):
        e.tick()
    assert io.sent == []
    e.set_job(d, DeviceJob("static", [RGB(0, 0, 255)]))
    e.tick()
    e.tick()
    assert io.sent == []
    d.store_frame({0: [RGB(0, 0, 255)] * d.zones[0].led_count})
    assert io.sent == [0x84, 0x04, 0x06]
    d.close()


def test_identity_signature_matches_vendor_kb_ini_psd():
    # Dev/kb/KB.ini do instalador oficial: Psd=3,0,0,0,1,89 (resposta 0x82 página 1, bytes 8..13).
    assert ucal.UCAL_PRO_SIGNATURE == bytes([0x03, 0x00, 0x00, 0x00, 0x01, 0x89])


def test_native_effect_table_matches_vendor_ledopt():
    # LedOpt1..18 do KB.ini: coluna "color" = 0 só em 3, 15, 16 e 17; ids 1-18 todos com brilho em 0x38+2*id.
    assert set(ucal.NATIVE_EFFECTS) == set(range(0, 19))
    assert {i for i, (_n, off, c) in ucal.NATIVE_EFFECTS.items() if off is not None and not c} == {3, 15, 16, 17}
    for i in range(1, 19):
        assert ucal.NATIVE_EFFECTS[i][1] == 0x38 + 2 * i
    assert ucal.CUSTOM_EFFECT_ID == 21  # captura do próprio teclado: config[0x0A] == 21 no modo por tecla


def test_probe_accepts_k673_identity_and_rejects_others():
    class IO(FakeIO):
        def __init__(self, sig):
            super().__init__()
            self.sig = sig

        def read_feature(self, request):
            out = bytearray(520)
            out[0:2] = bytes([0x06, 0x82])
            out[8:14] = self.sig
            return bytes(out)

    ok = ucal.UcalProDevice(IO(ucal.UCAL_PRO_SIGNATURE), {})
    assert ok.probe_macro_support() is True
    other = ucal.UcalProDevice(IO(bytes.fromhex("0300000000ba")), {})
    assert other.probe_macro_support() is False


VENDOR_PALETTE = [RGB(255, 0, 0), RGB(0, 255, 0), RGB(0, 0, 255), RGB(255, 255, 0),
                  RGB(255, 0, 255), RGB(0, 255, 255), RGB(255, 255, 255)]


def _vendor_color_table(marker: bool = True) -> bytearray:
    """Tabela como o K673 sai de fábrica: efeitos 1-13 com as 7 cores padrão (captura do fabricante)."""
    table = bytearray(0x200)
    for effect in range(1, 14):
        table[effect * 21:effect * 21 + 21] = b"".join(bytes([c.r, c.g, c.b]) for c in VENDOR_PALETTE)
    if marker:
        table[506:508] = bytes([0x5A, 0xA5])
    return table


def _native_io(marker: bool = True):
    class NativeIO(FakeIO):
        def __init__(self):
            super().__init__()
            self.config = bytearray(0x80)
            self.config[0x7E:0x80] = bytes([0x5A, 0xA5])
            self.colors = _vendor_color_table(marker)
            self.per_key = bytearray(0x17A)

        def read_feature(self, request):
            command = request[1]
            length = int.from_bytes(request[6:8], "little")
            source = {0x84: self.config, 0x8A: self.colors, 0x86: self.per_key}[command]
            frame = bytearray(520)
            frame[0:8] = request[:8]
            frame[8:8 + length] = source[:length]
            return bytes(frame)

        def send(self, reports):
            super().send(reports)
            for report in reports:
                length = int.from_bytes(report[6:8], "little")
                payload = report[8:8 + length]
                if report[1] == 0x04:
                    self.config[:length] = payload
                elif report[1] == 0x0A:
                    self.colors[:length] = payload
                elif report[1] == 0x06:
                    self.per_key[:0x17A] = payload[:0x17A]
    return NativeIO()


def test_store_native_effect_writes_all_seven_palette_colors_and_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io()
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    palette = [RGB(i + 1, i + 11, i + 21) for i in range(7)]
    device.store_native_effect(5, None, brightness=0.5, speed=2.0, palette=palette, color_slot=3)
    base = 5 * 21
    assert bytes(io.colors[base:base + 21]) == b"".join(bytes([c.r, c.g, c.b]) for c in palette)
    assert io.config[0x0A] == 5 and io.config[0x38 + 2 * 5] == 2           # brilho 0.5 -> nível 2 (0-4)
    assert io.config[0x38 + 2 * 5 + 1] == (2 << 4) | 3                      # velocidade 2, cor nº 4
    assert bytes(io.colors[506:508]) == bytes([0x5A, 0xA5])


def test_store_native_effect_multicolor_slot_7(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io()
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    device.store_native_effect(2, None, palette=[RGB(1, 2, 3)] * 7, color_slot=7)
    assert io.config[0x38 + 2 * 2 + 1] & 0x0F == 7


def test_read_effect_palette_returns_stored_colors_and_slot(tmp_path):
    io = _native_io()
    io.colors[8 * 21:8 * 21 + 21] = bytes(range(10, 31))
    io.config[0x38 + 2 * 8 + 1] = 0x42  # velocidade 4, cor nº 3
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    colors, slot = device.read_effect_palette(8)
    assert colors[0] == RGB(10, 11, 12) and colors[6] == RGB(28, 29, 30)
    assert slot == 2
    with pytest.raises(ValueError):
        device.read_effect_palette(0)


def test_palette_must_have_seven_colors(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    device = ucal.UcalProDevice(_native_io(), {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    with pytest.raises(ValueError, match="7 cores"):
        device.store_native_effect(2, None, palette=[RGB(1, 2, 3)] * 3)


def test_color_table_read_without_marker_still_works_and_write_adds_marker(tmp_path, monkeypatch):
    """K673 real: a leitura 0x8A não traz 5A A5 em 506 (erro "Assinatura do bloco HID 0x8A não confere")."""
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io(marker=False)
    assert bytes(io.colors[506:508]) == b"\x00\x00"
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True

    colors, slot = device.read_effect_palette(5)  # só leitura: sem assinatura não é erro
    assert colors == VENDOR_PALETTE and slot == 0
    assert io.sent == []

    palette = [RGB(9, 8, 7)] + VENDOR_PALETTE[1:]
    device.store_native_effect(5, None, brightness=1.0, speed=1.0, palette=palette, color_slot=0)
    assert bytes(io.colors[5 * 21:5 * 21 + 3]) == bytes([9, 8, 7])
    assert bytes(io.colors[2 * 21:2 * 21 + 21]) == b"".join(bytes([c.r, c.g, c.b]) for c in VENDOR_PALETTE)  # outros efeitos intactos
    assert bytes(io.colors[504:512]) == bytes([0, 0, 0x5A, 0xA5, 0, 0, 0, 0])      # a gravação leva a assinatura do fabricante
    assert io.sent == [0x0A, 0x04]


def test_color_table_unchanged_palette_is_not_rewritten(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io(marker=False)
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    device.store_native_effect(5, None, brightness=1.0, speed=1.0, palette=list(VENDOR_PALETTE), color_slot=2)
    assert io.sent == [0x04]  # mesma paleta: só a configuração é gravada


def test_all_zero_color_table_is_refused(tmp_path):
    io = _native_io()
    io.colors[:] = bytes(0x200)
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    with pytest.raises(OSError, match="zerado"):
        device.read_effect_palette(5)
    with pytest.raises(OSError, match="zerado"):
        device.store_native_effect(5, None, palette=list(VENDOR_PALETTE), color_slot=0)
    assert io.sent == []


def test_restore_after_calibration_with_table_without_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io(marker=False)
    io.config[0x0A] = 5
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    device.capture_state_for_restore()
    saved = bytes(io.colors[:504])
    io.colors[5 * 21:5 * 21 + 3] = bytes([1, 2, 3])  # a calibração mexeu na tabela
    device.restore_last_stored()
    assert bytes(io.colors[:504]) == saved
    assert io.config[0x0A] == 5


@pytest.mark.parametrize("effect_id", [i for i, (_n, off, _c) in ucal.NATIVE_EFFECTS.items() if off is not None])
def test_every_native_effect_is_stored_with_a_color_table_that_has_no_marker(tmp_path, monkeypatch, effect_id):
    """O erro do usuário aparecia "em alguns tipos de animações": os efeitos com cor leem a tabela 0x8A, que no K673
    real não devolve 5A A5. Todos os efeitos com configuração própria precisam gravar nesse cenário."""
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io(marker=False)
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    _name, offset, has_color = ucal.NATIVE_EFFECTS[effect_id]
    palette = [RGB(10 + i, 20 + i, 30 + i) for i in range(7)] if has_color else None  # a interface só manda paleta se o efeito tem cor
    device.store_native_effect(effect_id, None, brightness=1.0, speed=2.0, palette=palette,
                               color_slot=2 if has_color else None)
    assert io.config[0x0A] == effect_id
    assert io.config[offset] == 4
    assert io.config[offset + 1] == (2 << 4) | (2 if has_color else 7)
    if has_color:
        base = effect_id * 21
        assert bytes(io.colors[base:base + 21]) == b"".join(bytes([c.r, c.g, c.b]) for c in palette)
        assert bytes(io.colors[504:512]) == bytes([0, 0, 0x5A, 0xA5, 0, 0, 0, 0])
        assert io.sent == [0x0A, 0x04]
    else:
        assert io.sent == [0x04]  # sem cor: a tabela nem é lida nem gravada


# ------------------------------------------------------------ leitura do estado real (read_state)
def _device(io):
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    return device


def _set_effect(io, effect_id, brightness, speed, color):
    offset = ucal.NATIVE_EFFECTS[effect_id][1]
    io.config[0x0A] = effect_id
    io.config[offset], io.config[offset + 1] = brightness, (speed << 4) | color


def test_read_state_reports_active_effect_every_effect_setting_and_palettes_without_writing(tmp_path):
    io = _native_io(marker=False)
    _set_effect(io, 6, 3, 2, 7)
    _set_effect(io, 2, 1, 4, 5)
    io.config[0x0A] = 6
    io.config[0x20] = 0xAB  # byte desconhecido: aparece só no config bruto, não vira nada
    device = _device(io)
    state = device.read_state()
    assert io.sent == []  # só leitura
    assert state.effect == 6 and state.is_native and not state.is_custom
    assert state.effects[6] == ucal.EffectSetting(3, 2, 7) and state.effects[2] == ucal.EffectSetting(1, 4, 5)
    assert 0 not in state.effects and 9 in state.effects  # efeito 0 não tem parâmetros; os demais têm
    assert list(state.palettes[6]) == VENDOR_PALETTE and state.palette_recorded(6)
    assert not state.palette_recorded(14)  # blocos 14-23 vêm zerados no K673 de fábrica: "sem cores gravadas"
    assert state.config[0x20] == 0xAB and state.color_table_tail == bytes(8)


def test_read_state_accepts_an_empty_color_table_but_never_a_gate_for_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io()
    io.colors[:] = bytes(0x200)
    device = _device(io)
    state = device.read_state()
    assert all(not state.palette_recorded(e) for e in ucal.USER_COLOR_EFFECTS)
    with pytest.raises(OSError, match="zerado"):  # gravar por cima de uma tabela vazia continua bloqueado
        device.store_native_effect(5, None, palette=list(VENDOR_PALETTE), color_slot=0)


def test_read_state_needs_identity_marker_and_stable_reads():
    io = _native_io()
    device = ucal.UcalProDevice(io, {})
    with pytest.raises(PermissionError):
        device.read_state()
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    io.config[0x0A] = 3
    io.config[0x7E:0x80] = bytes(2)  # conteúdo presente, mas sem a assinatura do bloco de configuração
    with pytest.raises(OSError, match="Assinatura"):
        device.read_state()
    io.config[:] = bytes(0x80)  # bloco inteiro zerado: também não vira "estado do teclado"
    with pytest.raises(OSError, match="zerado"):
        device.read_state()


@pytest.mark.parametrize("effect_id", [i for i, (_n, off, _c) in ucal.NATIVE_EFFECTS.items() if off is not None])
@pytest.mark.parametrize("speed,brightness", [(0.1, 0.0), (1.0, 0.25), (2.5, 0.5), (4.0, 1.0)])
def test_store_then_read_state_round_trips_every_native_effect(tmp_path, monkeypatch, effect_id, speed, brightness):
    """Gravar e ler usam a mesma codificação: o que se grava é exatamente o que a leitura devolve."""
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io(marker=False)
    device = _device(io)
    _n, offset, has_color = ucal.NATIVE_EFFECTS[effect_id]
    palette = [RGB(11 + i, 22 + i, 33 + i) for i in range(7)] if effect_id in ucal.USER_COLOR_EFFECTS else None
    slot = 3 if has_color else None
    device.store_native_effect(effect_id, None, brightness=brightness, speed=speed, palette=palette, color_slot=slot)
    state = device.read_state()
    assert state.effect == effect_id
    level, speed_level, nibble = ucal.effect_levels(effect_id, brightness, speed, slot)
    assert state.effects[effect_id] == ucal.EffectSetting(level, speed_level, nibble)
    if palette is not None:
        assert list(state.palettes[effect_id]) == palette
    assert state.config[0x09] == 0


def test_store_frame_then_read_state_round_trips_the_per_key_image(tmp_path, monkeypatch):
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)
    io = _native_io()
    io.config[0x0A] = 3
    device = _device(io)
    n = device.zones[0].led_count
    frame = [RGB((i * 5) % 256, (i * 11) % 256, (i * 17) % 256) for i in range(n)]
    device.store_frame({0: frame})
    state = device.read_state()
    assert state.is_custom and state.config[0x09] == 1
    shown = device.colors_from_slots(state.per_key)
    keys = device.zones[0].keys
    for i, key in enumerate(keys):
        if key:
            assert shown[i] == ucal._quant(frame[i]), key  # a imagem volta com o arredondamento da gravação
        else:
            assert shown[i] == RGB(0, 0, 0)
    assert device.image_matches(frame, state.per_key)
    other = list(frame)
    other[keys.index("A")] = RGB(1, 2, 3)
    assert not device.image_matches(other, state.per_key)


def test_per_key_planes_are_planar_rgb_and_the_codecs_are_inverse():
    slots = {0: RGB(1, 2, 3), 5: RGB(250, 251, 252), 125: RGB(7, 8, 9)}
    raw = ucal.encode_per_key(slots)
    assert len(raw) == 0x17A and raw[0] == 1 and raw[0x7E] == 2 and raw[0xFC] == 3  # planar R, G, B
    decoded = ucal.decode_per_key(raw)
    assert all(decoded[n] == c for n, c in slots.items()) and decoded[1] == RGB(0, 0, 0)
    with pytest.raises(ValueError):
        ucal.encode_per_key({126: RGB(1, 1, 1)})
