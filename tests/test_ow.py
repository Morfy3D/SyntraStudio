"""Overwatch pela tela: botão da ultimate branco, barra de vida e o estado que vira efeito."""

from syntra_studio import ow

DARK, WHITE, ARMOR, SHIELD, GREY = (30, 35, 45), (245, 245, 245), (240, 170, 60), (90, 200, 250), (90, 90, 95)


def img(w, h, fill=DARK):
    return [[fill] * w for _ in range(h)]


def test_white_ult_button_is_found_and_measured():
    im = img(60, 40)
    for y in range(18, 30):
        for x in range(26, 36):
            im[y][x] = WHITE
    box = ow.locate_white(im, (0.4, 0.7, 0.6, 1.0))
    assert box is not None and 0.4 < box[0] < 0.5 < box[2] < 0.6 and 0.7 < box[1] < box[3] <= 1.0
    full = [row[26:36] for row in im[18:30]]
    assert ow.white_ratio(full) == 1.0 and ow.white_ratio(img(10, 10)) == 0.0


def test_ult_detector_needs_two_and_holds_until_used():
    d = ow.UltDetector(ow.ult_threshold(0.6, 0.1))  # limite 0.35
    assert not d.feed(0.5) and d.feed(0.5)
    assert d.feed(0.1) and d.feed(0.1)  # explosão na tela: ainda pronta
    assert not d.feed(0.1)  # 3 leituras sem branco: usou a ultimate
    assert ow.ult_threshold(0.6, None) == 0.36 and ow.ult_threshold(None, None) == 0.3


def test_health_bar_located_then_read():
    im = img(100, 20)
    for y in range(12, 15):
        for x in range(10, 90):
            im[y][x] = WHITE if x < 60 else ARMOR if x < 75 else SHIELD
    band = ow.locate_bar(im, (0.0, 0.8, 0.3, 1.0))
    assert band is not None and abs(band[0] - 0.03) < 0.01 and abs(band[2] - 0.27) < 0.01
    bar = [row[10:90] for row in im[12:15]]
    assert ow.bar_fraction(bar) == 1.0
    for row in bar:
        for x in range(40, 80):
            row[x] = GREY  # levou dano
    assert abs(ow.bar_fraction(bar) - 0.5) < 0.01


def test_health_tracker_death_and_menu():
    t = ow.HealthTracker()
    assert t.feed(1.0, 0.0) == (1.0, True, True)
    t.feed(0.4, 0.15)
    assert t.feed(0.4, 0.3)[0] == 0.4  # mediana: uma leitura só não muda
    assert t.feed(0.0, 0.5)[1] is True  # sumiu agora: ainda não é morte
    assert t.feed(0.0, 1.2) == (0.0, False, True)  # morreu
    assert t.feed(0.0, 20.0) == (None, True, False)  # muito tempo sem barra: menu
    assert t.feed(0.9, 21.0) == (0.9, True, True)
