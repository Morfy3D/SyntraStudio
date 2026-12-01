"""Efeitos do RGB ON GAME (todos os jogos menos o CS2)."""

import time

from syntra_studio import game_fx, games
from syntra_studio.color import RGB
from syntra_studio.devices.base import Zone
from syntra_studio.devices import ucal


class Dev:
    def __init__(self, zones):
        self.zones = zones


def test_every_game_but_cs2_has_its_own_light():
    ids = {g.id for g in games.GAMES}
    assert len(ids) >= 30
    assert ids - {"cs2"} <= set(game_fx.THEMES) and "cs2" not in game_fx.THEMES


def test_theme_animates_and_stays_vivid():
    strip = Zone("Fita", 60)
    for th in game_fx.THEMES.values():
        a, b = game_fx.render_theme(strip, th, 1.0), game_fx.render_theme(strip, th, 2.7)
        assert a != b  # anima
        assert max(max(c.r, c.g, c.b) for c in a + b) >= 180  # nada de cor apagada o tempo todo


def test_open_game_without_data_shows_theme_and_cs2_keeps_normal():
    svc = games.GameService({"enabled": {"valorant": True, "cs2": True}, "rgb_on_game": True})
    svc._snap.running = {"valorant"}
    sc = svc.scene()
    assert sc.theme is game_fx.THEMES["valorant"]
    out = sc.apply(Dev([Zone("Fita", 20)]), {0: [RGB(1, 2, 3)] * 20})[0]
    assert out != [RGB(1, 2, 3)] * 20
    svc._snap.running = {"cs2"}
    assert svc.scene().theme is None


def test_dota_bars_status_and_events():
    kb = ucal.layout_zone()
    st = games.GameState(game="dota2", at=time.monotonic(), health=0.5, mana=1.0, team="radiant")
    out = game_fx.render_live(kb, st, 0.0, [], None)
    one, zero = kb.keys.index("1"), kb.keys.index("0")
    assert out[one].g > 150 and max(out[zero].r, out[zero].g, out[zero].b) < 40  # vida pela metade na fileira dos números
    hit = game_fx.render_live(kb, st, 0.0, [("damage", 0.0, 1.0)], None)
    assert hit[kb.keys.index("Q")].r > 200  # clarão vermelho no dano
    prev = games.GameState(game="dota2", health=0.9, kills=1, level=3)
    now = games.GameState(game="dota2", health=0.5, kills=2, level=4)
    assert {e[0] for e in game_fx.events_between(prev, now, 1.0)} == {"damage", "kill", "level"}
    dead = games.GameState(game="dota2", health=0.0, alive=False)
    assert game_fx.events_between(now, dead, 2.0)[0][0] == "death"


def test_lol_reads_team_kills_and_level():
    data = {"activePlayer": {"riotId": "Eu#BR1", "level": 7,
                             "championStats": {"currentHealth": 500, "maxHealth": 1000}},
            "allPlayers": [{"riotId": "Outro#BR1", "team": "ORDER"},
                           {"riotId": "Eu#BR1", "team": "CHAOS", "scores": {"kills": 4}, "isDead": False}]}
    st = games.parse_riot(data)
    assert (st.team, st.kills, st.level, st.alive) == ("CHAOS", 4, 7, True)


def test_service_turns_state_changes_into_events():
    svc = games.GameService({"enabled": {"lol": True}, "rgb_on_game": True})
    svc._snap.running = {"lol"}
    svc.push(games.GameState(game="lol", at=time.monotonic(), health=1.0, kills=0))
    svc.push(games.GameState(game="lol", at=time.monotonic(), health=0.6, kills=1))
    assert {e[0] for e in svc.scene().events} == {"damage", "kill"}


def test_chroma_is_smoothed_and_vivid():
    sm = game_fx.ChromaSmoother()
    sm.step([[RGB(0, 0, 0)]], 0.0)
    mid = sm.step([[RGB(255, 0, 0)]], 0.035)[0][0]
    assert 0 < mid.r < 255  # chega aos poucos
    assert game_fx.vivid(RGB(200, 120, 120)).g < 120  # mais saturado


def test_effects_are_fast_enough():
    zones = [ucal.layout_zone()] + [Zone("Fan", 34) for _ in range(6)] + [Zone("Fita", 120)]
    st = games.GameState(game="dota2", at=time.monotonic(), health=0.2, mana=0.5, team="dire", status=("silenced",))
    ev = [("kill", 0.2, 1.0), ("damage", 0.1, 0.5)]
    t0 = time.perf_counter()
    for i in range(30):
        for z in zones:
            game_fx.render_live(z, st, i / 30, ev, None)
            game_fx.render_theme(z, game_fx.THEMES["cyberpunk"], i / 30)
    assert time.perf_counter() - t0 < 1.0  # 30 quadros de ~450 LEDs com folga
