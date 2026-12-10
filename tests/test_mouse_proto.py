import pytest

from syntra_studio import mouse_proto as mp


def test_checksum_includes_report_id_and_wraps():
    body = bytes([0x08, 0x08, 0, 0x00, 0xA0, 8]) + bytes(10)
    assert mp.checksum(body) == (0x55 - (0x08 + 0x08 + 0xA0 + 8)) & 0xFF
    assert mp.checksum(bytes(16)) == 0x55
    assert mp.checksum(bytes([0xFF] * 16)) == (0x55 - 0xFF * 16) & 0xFF


def test_build_read_layout():
    r = mp.build_read(0x00A0, 8)
    assert len(r) == 17 and r[:6] == bytes([0x08, 0x08, 0x00, 0x00, 0xA0, 0x08]) and r[6:16] == bytes(10)
    assert r[16] == mp.checksum(r[:16])
    assert mp.build_read(0x1234, 10)[2:5] == bytes([0x00, 0x12, 0x34])


@pytest.mark.parametrize("addr,length", [(-1, 4), (0x10000, 4), (0, 0), (0, 11)])
def test_build_read_rejects_out_of_range(addr, length):
    with pytest.raises(ValueError):
        mp.build_read(addr, length)


def test_no_write_builder_exists():
    assert not hasattr(mp, "build_write") and mp.CMD_READ == 0x08


def test_parse_reply_and_read_data():
    payload = bytes([0x08, 0x00, 0x00, 0xA0, 0x08]) + bytes(range(1, 9)) + bytes(3)
    rep = mp.parse_reply(bytes([0x09]) + payload)
    assert rep and rep.cmd == 8 and rep.ok and not rep.is_event
    assert mp.parse_read_reply(rep, 8) == bytes(range(1, 9))
    assert mp.parse_read_reply(rep, 12) is None                   # pediu mais do que cabe na resposta
    # o software oficial só confere comando e status: o eco de endereço/tamanho não conta
    odd = mp.parse_reply(bytes([0x09, 0x08, 0x00, 0x7F, 0x7F, 0x7F]) + bytes(range(1, 9)) + bytes(3))
    assert mp.parse_read_reply(odd, 8) == bytes(range(1, 9))
    bad = mp.parse_reply(bytes([0x09, 0x08, 0x01]) + bytes(14))
    assert bad and not bad.ok and mp.parse_read_reply(bad, 1) is None
    other = mp.parse_reply(bytes([0x09, 0x07, 0x00]) + bytes(14))
    assert other and mp.parse_read_reply(other, 1) is None


def test_parse_reply_ignores_wrong_id_and_size():
    assert mp.parse_reply(bytes([0x08]) + bytes(16)) is None
    assert mp.parse_reply(bytes([0x09]) + bytes(15)) is None
    assert mp.parse_reply(bytes([0x09, 0x0A]) + bytes(15)).is_event


def test_sensor_from_version():
    assert mp.sensor_from_version(0x0123) == 0x3325 and mp.sensor_from_version(0x1000) == 0x3335
    assert mp.sensor_from_version(0x2FFF) == 0x3330 and mp.sensor_from_version(0x3000) is None
