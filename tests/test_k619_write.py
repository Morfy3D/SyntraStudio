"""Gravação da luz do K619: formato conferido com a leitura real do teclado do usuário (11/12/2026) e teclado falso com memória."""
from pathlib import Path

import pytest

from syntra_studio import k619_hid as kh
from syntra_studio import k619_proto as kp

DUMP = (Path(__file__).parent / "fixtures" / "k619-leitura-real.txt").read_text(encoding="utf-8")
REAL_C6 = kp.parse_dump(DUMP, "C6")
REAL_D8 = kp.parse_dump(DUMP, "D8")


class FakeKeyboard:
    """Guarda um C6 e responde ao pedido de leitura; registra tudo o que recebe."""

    def __init__(self, c6=REAL_C6, accept_data=True, corrupt_after_write=False, tamper=None):
        self.report = bytearray(c6)
        self.sent_cmd, self.sent_data = [], []
        self.accept_data, self.corrupt, self.tamper = accept_data, corrupt_after_write, tamper
        self.closed = False
        self._asked = None

    def send_command(self, report):
        self.sent_cmd.append(report)
        self._asked = report
        return True

    def read_command(self):
        return bytes([5, 1, 2, 0, 0, 0, 0, 0x0C])

    def read_data(self):
        assert self._asked[1] == 0x83 and self._asked[2] == 0xC6, "só deve ler o C6"
        return bytes(self.report)

    def send_data(self, report):
        self.sent_data.append(bytes(report))
        if not self.accept_data:
            return False
        if (report[1], report[2]) == (0x03, 0xC6):
            self.report[8:8 + kp.DATA_LEN] = report[8:8 + kp.DATA_LEN]
            if self.corrupt:
                self.report[8 + 13] ^= 0x01
        return True

    def last_error(self):
        return 0

    def close(self):
        self.closed = True


NOSLEEP = lambda s: None  # noqa: E731


# ------------------------------------------------------------------------- formato (leitura real)
def test_real_dump_has_the_known_shape():
    assert len(REAL_C6) == 1032 and len(REAL_D8) == 1032
    data = kp.data_of(REAL_C6)
    kp.validate(data)
    assert kp.mode_of(data) == 11          # DefLedIndex=10 no Cfg.ini = Fluxo neon, o padrão de fábrica
    assert kp.read_look(data, 2) == kp.Look(speed=3, bright=9, color=7)
    assert kp.read_look(data, 1) == kp.Look(speed=3, bright=9, color=0)
    assert kp.read_look(data, kp.OFF) == kp.Look(speed=1, bright=0, color=0)   # "00 10": desligado, brilho 0
    assert kp.read_look(data, kp.CUSTOM) is None


def test_rewriting_the_same_mode_reproduces_the_real_bytes_exactly():
    data = kp.data_of(REAL_C6)
    same = kp.with_mode(data, 11, kp.read_look(data, 11))
    assert same == data
    # e o relatório de gravação tem o mesmo cabeçalho do software oficial (03 C6 + 5 zeros) com os mesmos 136 bytes
    rep = kp.c6_report(same)
    assert len(rep) == 0x408 and rep[:8] == bytes.fromhex("06 03 c6 00 00 00 00 00") and rep[8:144] == data
    assert not any(rep[144:])


def test_with_mode_touches_only_the_mode_and_that_modes_pair():
    data = kp.data_of(REAL_C6)
    new = kp.with_mode(data, 5, kp.Look(speed=2, bright=6, color=3))
    changed = [i for i, (a, b) in enumerate(zip(data, new)) if a != b]
    assert changed == [13, 6 + 24 + 2 * 4, 6 + 25 + 2 * 4]
    assert kp.mode_of(new) == 5 and kp.read_look(new, 5) == kp.Look(2, 6, 3)
    assert new[12] == 0                     # igual à função "trocar de modo" do software oficial


def test_mode_without_color_keeps_the_color_byte_and_off_is_index_zero():
    data = kp.data_of(REAL_C6)
    rainbow = kp.with_mode(data, 3, kp.Look(speed=4, bright=5, color=2))      # Arco-íris: sem cor no software oficial
    assert kp.read_look(rainbow, 3) == kp.Look(speed=4, bright=5, color=7)    # a cor continua a de fábrica
    off = kp.with_mode(data, kp.OFF, kp.Look(4, 9, 1))
    assert kp.mode_of(off) == kp.OFF and off[6 + 7] == 0 and kp.read_look(off, kp.OFF) == kp.Look(1, 0, 0)
    fixed = kp.with_mode(data, 1, kp.Look(speed=4, bright=9, color=kp.MULTI))
    assert kp.read_look(fixed, 1) == kp.Look(speed=3, bright=9, color=7)      # Fixo não tem velocidade: fica como estava


def test_refuses_what_it_does_not_know():
    data = kp.data_of(REAL_C6)
    with pytest.raises(kp.ProtocolError):
        kp.with_mode(data, kp.CUSTOM)
    with pytest.raises(kp.ProtocolError):
        kp.with_mode(data, 23)
    with pytest.raises(kp.ProtocolError):
        kp.with_mode(data, 5, kp.Look(speed=9, bright=5, color=1))
    with pytest.raises(kp.ProtocolError):
        kp.with_mode(data, 5, kp.Look(speed=2, bright=12, color=1))
    for bad in (b"\x00" * 136, data[:100], bytes([1]) + data[1:], data[:70] + b"\x00\x00" + data[72:]):
        with pytest.raises(kp.ProtocolError):
            kp.validate(bad)
    with pytest.raises(kp.ProtocolError):
        kp.data_of(REAL_D8)                  # outro bloco não vira C6


def test_palette_report_layout():
    rep = kp.c8_report({5: (1, 2, 3)})
    assert len(rep) == 0x408 and rep[:8] == bytes.fromhex("06 08 c8 00 40 00 00 00")
    assert not any(rep[8:29])                                           # 21 bytes zero antes do modo 1
    assert rep[29:32] == bytes((255, 0, 0)) and rep[32:35] == bytes((0, 0, 255))   # modo 1: paleta padrão
    mode5 = 29 + 21 * 4
    assert rep[mode5:mode5 + 3] == bytes((1, 2, 3)) and rep[mode5 + 3:mode5 + 6] == bytes((0, 0, 255))
    assert not any(rep[29 + 21 * 22:])
    with pytest.raises(kp.ProtocolError):
        kp.c8_report({5: (1, 2, 300)})


# ------------------------------------------------------------------------- gravação com teclado falso
def test_write_light_reads_then_writes_only_c6_and_verifies():
    kb, saved = FakeKeyboard(), []
    r = kh.write_light(kb, 5, kp.Look(2, 6, 3), None, saved.append, NOSLEEP)
    assert r.ok and r.verified and not r.palette_sent, r.message
    assert [(d[1], d[2]) for d in kb.sent_data] == [(0x03, 0xC6)] and len(kb.sent_data[0]) == 0x408
    assert saved == [kp.data_of(REAL_C6)] and r.before == kp.data_of(REAL_C6)
    assert kp.mode_of(r.after) == 5 and kp.read_look(r.after, 5) == kp.Look(2, 6, 3)
    assert {(c[1], c[2]) for c in kb.sent_cmd} <= {(0x05, 0x81), (0x83, 0xC6)}      # só a pergunta de abertura e a leitura do C6


def test_write_light_with_custom_color_sends_palette_before_c6():
    kb = FakeKeyboard()
    r = kh.write_light(kb, 2, kp.Look(3, 9, 0), {2: (10, 20, 30)}, None, NOSLEEP)
    assert r.ok and r.palette_sent
    assert [(d[1], d[2]) for d in kb.sent_data] == [(0x08, 0xC8), (0x03, 0xC6)]
    assert kb.sent_data[0][29 + 21:29 + 21 + 3] == bytes((10, 20, 30))


def test_nothing_is_written_when_the_block_is_unknown_or_backup_fails():
    odd = bytearray(REAL_C6)
    odd[8 + 6] = 0                           # assinatura quebrada
    kb = FakeKeyboard(c6=bytes(odd))
    r = kh.write_light(kb, 5, None, None, None, NOSLEEP)
    assert not r.ok and "Nada foi gravado" in r.message and kb.sent_data == []

    kb = FakeKeyboard()

    def broken_backup(_):
        raise OSError("disco cheio")

    r = kh.write_light(kb, 5, None, None, broken_backup, NOSLEEP)
    assert not r.ok and "backup" in r.message and kb.sent_data == []

    r = kh.write_light(FakeKeyboard(), kp.CUSTOM, None, None, None, NOSLEEP)
    assert not r.ok and kp.CUSTOM and "Personalizado" in r.message


def test_write_failures_are_reported_not_hidden():
    r = kh.write_light(FakeKeyboard(accept_data=False), 5, None, None, None, NOSLEEP)
    assert not r.ok and "não aceitou" in r.message
    r = kh.write_light(FakeKeyboard(corrupt_after_write=True), 5, kp.Look(2, 6, 3), None, None, NOSLEEP)
    assert not r.ok and not r.verified and "diferentes" in r.message


def test_only_the_two_light_blocks_can_ever_be_sent():
    kb = FakeKeyboard()
    d8 = bytearray(0x408)
    d8[0], d8[1], d8[2] = 6, 0x04, 0xD8      # a gravação das teclas do software oficial
    with pytest.raises(ValueError):
        kh._send_data(kb, bytes(d8), NOSLEEP)
    with pytest.raises(ValueError):
        kh._send_data(kb, bytes([6, 0x03, 0xC6]) + bytes(10), NOSLEEP)   # tamanho errado
    assert kb.sent_data == []


def test_restore_puts_back_the_saved_block_and_checks_it():
    kb = FakeKeyboard()
    first = kh.write_light(kb, 5, kp.Look(2, 6, 3), None, None, NOSLEEP)
    back = kh.restore_light(kb, first.before, NOSLEEP)
    assert back.ok and back.verified and kb.report[8:8 + 136] == first.before
    bad = kh.restore_light(FakeKeyboard(), b"\x00" * 136, NOSLEEP)
    assert not bad.ok and "Nada foi gravado" in bad.message


def test_wrapper_never_raises_and_closes_the_keyboard():
    kb = FakeKeyboard()
    r = kh.write_keyboard_light(5, kp.Look(2, 6, 3), open_transport=lambda: (kb, ""), sleep=NOSLEEP)
    assert r.ok and kb.closed
    r = kh.write_keyboard_light(5, None, open_transport=lambda: (None, "sem teclado"), sleep=NOSLEEP)
    assert not r.ok and r.message == "sem teclado"

    class Boom(FakeKeyboard):
        def read_data(self):
            raise RuntimeError("boom")

    boom = Boom()
    r = kh.write_keyboard_light(5, None, open_transport=lambda: (boom, ""), sleep=NOSLEEP)
    assert not r.ok and boom.closed
    data, why = kh.read_keyboard_light(open_transport=lambda: (FakeKeyboard(), ""), sleep=NOSLEEP)
    assert data == kp.data_of(REAL_C6) and why == ""


def test_verification_waits_for_a_slow_commit_but_does_not_hide_a_real_mismatch():
    class Laggy(FakeKeyboard):
        """A gravação só aparece na 2ª releitura (memória lenta)."""

        def __init__(self):
            super().__init__()
            self.pending, self.reads_after_write = None, 0

        def send_data(self, report):
            self.sent_data.append(bytes(report))
            if (report[1], report[2]) == (0x03, 0xC6):
                self.pending = bytes(report[8:8 + kp.DATA_LEN])
            return True

        def read_data(self):
            if self.pending is not None:
                self.reads_after_write += 1
                if self.reads_after_write >= 2:
                    self.report[8:8 + kp.DATA_LEN] = self.pending
            return bytes(self.report)

    kb = Laggy()
    r = kh.write_light(kb, 5, kp.Look(2, 6, 3), None, None, NOSLEEP)
    assert r.ok and r.verified and kb.reads_after_write == 2
    stuck = FakeKeyboard(corrupt_after_write=True)
    assert not kh.write_light(stuck, 5, kp.Look(2, 6, 3), None, None, NOSLEEP).ok
