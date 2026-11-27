from prisma_rgb.color import RGB
from prisma_rgb.devices import nollie
from prisma_rgb.transport import FakeTransport, HidInfo


def model(name):
    return next(m for m in nollie.MODELS if m.name == name)


def test_nollie8_fs_packets_grb_and_latch():
    t = FakeTransport()
    n = nollie.NollieController(t, model("Nollie 8CH"), led_counts=[30, 0, 5])
    t.writes.clear()
    n.set_frame({0: [RGB(10, 20, 30)] * 30, 2: [RGB(1, 2, 3)] * 5})
    # canal 0: 30 LEDs -> 2 pacotes (21 + 9); canal 2: 1 pacote; + latch
    assert len(t.writes) == 4
    assert all(len(w) == 65 for w in t.writes)
    assert t.writes[0][1] == 0 and t.writes[1][1] == 1
    assert t.writes[2][1] == 2 * 6  # packet_id = idx + canal * 6
    assert list(t.writes[0][2:5]) == [20, 10, 30]  # GRB
    assert list(t.writes[1][2 + 8 * 3 : 5 + 8 * 3]) == [20, 10, 30]  # último LED (9º)
    assert t.writes[1][5 + 8 * 3] == 0
    assert t.writes[3][1] == 0xFF


def test_nollie16_hs_sorted_channels_and_flags():
    t = FakeTransport()
    m = model("Nollie 16CH")
    counts = [0] * 16
    counts[0] = 3  # porta 1 -> canal físico 19
    counts[16 - 1] = 2  # porta 16 -> canal físico 28
    n = nollie.NollieController(t, m, led_counts=counts)
    n.set_frame({0: [RGB(255, 0, 0)] * 3, 15: [RGB(0, 0, 255)] * 2})
    chans = [w[1] for w in t.writes]
    assert chans == sorted(chans)
    by_ch = {w[1]: w for w in t.writes}
    w = by_ch[19]
    assert len(w) == 1025
    assert (w[3], w[4]) == (0, 3)
    assert list(w[5:8]) == [0, 255, 0]  # GRB
    assert list(by_ch[28][5:8]) == [0, 0, 255]
    # no 16CH o canal físico 31 (porta 13) é o latch e vai sempre, mesmo vazio
    assert set(by_ch) == {19, 28, 31}
    assert by_ch[31][2] == 2


def test_nollie32_always_sends_latch_channels():
    t = FakeTransport()
    n = nollie.NollieController(t, model("Nollie 32CH"), led_counts=[10])
    t.writes.clear()
    n.set_frame({0: [RGB(1, 1, 1)] * 10})
    by_ch = {w[1]: w for w in t.writes}
    assert set(by_ch) == {5, 15, 31}  # porta 1 = físico 5, + latches
    assert by_ch[15][2] == 1 and by_ch[31][2] == 2
    assert (by_ch[15][3], by_ch[15][4]) == (0, 0)


def test_nollie32_mos_command_on_configure():
    t = FakeTransport()
    nollie.NollieController(t, model("Nollie 32CH"))
    assert t.writes[0][1:3] == bytes([0x80, 1])


def test_nollie1_led_init():
    t = FakeTransport()
    nollie.NollieController(t, model("Nollie 1CH"), led_counts=[300])
    assert list(t.writes[-1][1:5]) == [0xFE, 0x03, 300 & 0xFF, 300 >> 8]


def test_match_os2_interface():
    assert nollie.match(HidInfo(b"p", 0x16D5, 0x2A08, 2, 0, 0)).name == "Nollie 8CH (OS2.1)"
    assert nollie.match(HidInfo(b"p", 0x16D5, 0x2A08, 0, 0, 0)) is None
    assert nollie.match(HidInfo(b"p", 0x16D2, 0x1F01, 0, 0, 0)).name == "Nollie 8CH"


def test_led_count_clamped():
    n = nollie.NollieController(FakeTransport(), model("Nollie 8CH"), led_counts=[9999])
    assert n.led_counts[0] == 126
