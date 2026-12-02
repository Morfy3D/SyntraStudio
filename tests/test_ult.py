"""Ultimate pronta (Overwatch) lida da tela: calibração, decisão e o pisca laranja."""

import time

from syntra_studio import games, ult
from syntra_studio.color import RGB
from syntra_studio.devices.base import Zone

N = ult.GRID_W * ult.GRID_H
BG = [(40, 60, 80)] * N


def ring(color):
    g = list(BG)
    for i in range(N // 3, N // 2):  # o anel do medidor
        g[i] = color
    return g


READY, CHARGING = ring((255, 230, 120)), ring((200, 200, 200))


def test_classify_with_both_samples():
    assert ult.classify(READY, READY, CHARGING)[0]
    assert not ult.classify(CHARGING, READY, CHARGING)[0]
    noisy = [(min(255, r + 12), g, max(0, b - 10)) for r, g, b in READY]  # cena do jogo mudando atrás
    assert ult.classify(noisy, READY, CHARGING)[0]
    assert not ult.classify(BG, READY, CHARGING)[0]


def test_classify_with_only_ready_sample():
    assert ult.classify(READY, READY, None)[0]
    assert not ult.classify(ring((90, 40, 20)), READY, None)[0]


def test_state_needs_two_readings_and_blink_is_vivid_orange():
    st = ult.UltState()
    assert not st.feed(True) and st.feed(True)  # uma leitura só não liga (explosão na tela)
    assert st.feed(False) and not st.feed(False)
    hi, lo = ult.blink(0.0), ult.blink(1 / 6)  # 3 Hz: cheio e quase apagado
    assert hi == (255, 95, 0) and max(lo) < 40


def test_scene_blinks_every_led_over_everything():
    sc = games.Scene(state=None, t=0.0, keys={"w"}, key_color=RGB(9, 9, 9), ult=True)

    class D:
        zones = [Zone("Fita", 5), Zone("Teclado", 4, (1, 4), ["W", "A", "S", "D"], ["W", "A", "S", "D"])]

    out = sc.apply(D(), {0: [RGB(1, 1, 1)] * 5, 1: [RGB(1, 1, 1)] * 4})
    assert out[0] == [RGB(255, 95, 0)] * 5 and out[1] == [RGB(255, 95, 0)] * 4  # até as teclas destacadas


def test_service_uses_ult_only_for_overwatch_when_calibrated():
    svc = games.GameService({"enabled": {"overwatch": True}, "rgb_on_game": True})
    svc._snap.running = {"overwatch"}
    svc.ult_ready = True
    assert not svc.scene().ult  # sem calibração não pisca
    svc.ult_config("overwatch")["ult_box"] = [0.46, 0.8, 0.54, 0.94]
    assert not svc.scene().ult  # leitura da tela desligada por padrão (experimental)
    svc.ult_config("overwatch")["screen_on"] = True
    assert svc.scene().ult
    svc.ult_config("overwatch")["on"] = False
    assert not svc.scene().ult
    svc._snap.running = set()
    svc.set_rgb_on_game(False)
    assert svc.scene() is None
    svc.ult_test_until = time.monotonic() + 3  # botão "Testar": pisca mesmo sem jogo
    assert svc.scene().ult


def test_dead_beats_ult_and_overwatch_state_uses_live_effects():
    svc = games.GameService({"enabled": {"overwatch": True}, "rgb_on_game": True})
    svc._snap.running = {"overwatch"}
    svc.ult_config("overwatch").update(ult_box=[0.46, 0.8, 0.54, 0.94], screen_on=True)
    svc.ult_ready = True
    svc.push(games.GameState(game="overwatch", at=time.monotonic(), health=1.0, alive=True))
    svc.push(games.GameState(game="overwatch", at=time.monotonic(), health=0.5, alive=True))
    sc = svc.scene()
    assert sc.state.health == 0.5 and {e[0] for e in sc.events} == {"damage"}  # levou dano: clarão vermelho
    kb = Zone("Teclado", 4, (1, 4), ["1", "2", "3", "4"], ["1", "2", "3", "4"])

    class D:
        zones = [kb]

    assert sc.apply(D(), {0: [RGB(0, 0, 0)] * 4})[0] == [RGB(*ult.blink(sc.t))] * 4  # ultimate pisca
    svc.push(games.GameState(game="overwatch", at=time.monotonic(), health=0.0, alive=False))
    dead = svc.scene()
    assert dead.ult and dead.apply(D(), {0: [RGB(0, 0, 0)] * 4})[0] != [RGB(*ult.blink(dead.t))] * 4  # morte manda
