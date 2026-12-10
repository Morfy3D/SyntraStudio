"""Leitura do Redragon Horus K619 RGB: só leitura, com transporte falso (nada de USB de verdade)."""
import pytest

from syntra_studio import k619_hid as kh

CMD = kh.Collection("cmd", 0xFF00, 1, 0, 0, 6)
DATA = kh.Collection("data", 0xFF00, 1, 0, 0, 0x408)


class FakeKb:
    """Responde ao pedido de leitura como o software oficial espera: ID 6, o mesmo op e o id do bloco."""

    def __init__(self, accept=True, answer=True):
        self.sent, self.accept, self.answer, self.last, self.closed = [], accept, answer, None, False

    def send_command(self, report):
        self.sent.append(report)
        self.last = report
        return self.accept

    def read_data(self):
        if not self.answer:
            return None
        body = bytearray(kh.DATA_FEATURE_LEN)
        body[0], body[1], body[2] = kh.REPORT_DATA, self.last[1], self.last[2]
        return bytes(body)

    def read_command(self):
        return bytes([5, 1, 0, 0, 0, 0, 0, 0]) if self.answer else None

    def last_error(self):
        return 0

    def close(self):
        self.closed = True


def test_request_is_exactly_the_official_read_command():
    assert kh.request(0x83, 0xC6) == bytes.fromhex("05 83 c6 00 00 00 00")
    assert kh.request(0x84, 0xD8) == bytes.fromhex("05 84 d8 00 00 00 00")


def test_only_read_ops_can_be_built():
    for op in (0x03, 0x04, 0x05, 0x08, 0x09, 0x7F):
        with pytest.raises(ValueError):
            kh.request(op, 0xC6)


def test_read_blocks_sends_only_the_two_read_requests_and_checks_the_reply():
    kb = FakeKb()
    blocks = kh.read_blocks(kb, sleep=lambda s: None)
    assert [b.name for b in blocks] == ["C6", "D8"] and all(b.ok for b in blocks)
    assert kb.sent == [kh.request(0x83, 0xC6), kh.request(0x84, 0xD8)]
    assert all(len(b.data) == kh.DATA_FEATURE_LEN for b in blocks)


def test_silent_or_refusing_keyboard_is_reported_not_retried_forever():
    sent = FakeKb(accept=False)
    blocks = kh.read_blocks(sent, sleep=lambda s: None)
    assert all(b.error == "o teclado não aceitou o pedido" and b.data is None for b in blocks)
    assert len(sent.sent) == 2 * kh.SEND_TRIES
    mute = kh.read_blocks(FakeKb(answer=False), sleep=lambda s: None)
    assert all(b.error == "sem resposta do teclado" for b in mute)


def test_reply_for_another_command_is_flagged():
    class Wrong(FakeKb):
        def read_data(self):
            return bytes([6, 0x99]) + bytes(10)

    b = kh.read_blocks(Wrong(), sleep=lambda s: None)[0]
    assert not b.ok and "inesperada" in b.error and b.data is not None


def test_pick_needs_the_exact_pair_and_never_improvises():
    assert kh.pick([CMD, DATA]) == (CMD, DATA)
    assert kh.pick([DATA]) == (None, None)
    assert kh.pick([CMD, kh.Collection("x", 0xFF00, 1, 0, 0, 65)]) == (None, None)
    assert kh.pick([kh.Collection("a", 0x0001, 6, 0, 0, 6), kh.Collection("b", 0x0001, 6, 0, 0, 0x408)]) == (None, None)


def test_read_keyboard_without_the_pair_sends_nothing():
    opened = []
    d = kh.read_keyboard(open_transport=lambda c, dd: opened.append(1) or FakeKb(), collections=lambda: [CMD],
                         sleep=lambda s: None)
    assert opened == [] and "Nada foi enviado" in d.note and d.blocks == []
    none = kh.read_keyboard(open_transport=lambda c, dd: FakeKb(), collections=lambda: [], sleep=lambda s: None)
    assert "Nenhuma interface" in none.note


def test_full_read_closes_the_transport_and_prints_a_hex_dump():
    kb = FakeKb()
    d = kh.read_keyboard(open_transport=lambda c, dd: kb, collections=lambda: [CMD, DATA], sleep=lambda s: None)
    assert kb.closed and [b.name for b in d.blocks] == ["C6", "D8"]
    text = d.text()
    assert "pedido 05 83 c6 00 00 00 00" in text and "0000: 06 83 c6" in text and "feature 1032 bytes" in text


def test_nothing_is_attempted_outside_windows(monkeypatch):
    monkeypatch.setattr(kh.sys, "platform", "linux")
    assert kh.list_collections() == []


def test_password_request_matches_the_official_bytes():
    assert kh.password_request() == bytes.fromhex("05 05 81 00 00 00 00 00 00")


def test_read_keyboard_asks_the_opening_question_first_and_reports_errors():
    order = []

    class Spy(FakeKb):
        def send_command(self, report):
            order.append(report)
            return super().send_command(report)

        def last_error(self):
            return 31

    kb = Spy(answer=False)
    d = kh.read_keyboard(open_transport=lambda c, dd: kb, collections=lambda: [CMD, DATA], sleep=lambda s: None)
    assert order[0] == kh.password_request() and order[1] == kh.request(0x83, 0xC6)
    assert "sem resposta" in d.handshake and "erro do Windows 31" in d.handshake
    assert all("erro do Windows 31" in b.error for b in d.blocks)           # o motivo vai para o arquivo
    ok = kh.read_keyboard(open_transport=lambda c, dd: FakeKb(), collections=lambda: [CMD, DATA], sleep=lambda s: None)
    assert "(ok)" in ok.handshake and "Pergunta de abertura" in ok.text()
