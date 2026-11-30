import json
import time
import urllib.request

from prisma_rgb import games
from prisma_rgb.canvas import Canvas
from prisma_rgb.color import RGB


def test_parse_cs2_state():
    st = games.parse_gsi({
        "provider": {"name": "Counter-Strike: Global Offensive"},
        "player": {"team": "CT", "state": {"health": 40, "armor": 100, "flashed": 0, "burning": 255, "smoked": 0}},
        "round": {"bomb": "planted"},
    })
    assert st.game == "cs2" and st.team == "CT"
    assert st.health == 0.4 and st.armor == 1.0 and st.burning == 1.0
    assert st.bomb == "planted" and st.alive
    assert games.parse_gsi({"provider": {"name": "x"}}) is None


def test_parse_dota_and_riot():
    d = games.parse_gsi({"provider": {"name": "Dota 2"}, "hero": {"health_percent": 50, "mana_percent": 20, "alive": False}})
    assert d.game == "dota2" and d.health == .5 and d.mana == .2 and not d.alive
    r = games.parse_riot({"activePlayer": {"championStats": {"currentHealth": 300, "maxHealth": 1200,
                                                             "resourceValue": 50, "resourceMax": 100}}})
    assert r.game == "lol" and r.health == .25 and r.mana == .5
    assert games.parse_riot({"activePlayer": {}}) is None


def test_grid_reacts_to_health_and_flash():
    low = games.state_to_grid(games.GameState(game="cs2", health=0.1, team="CT"), 0.0)
    assert len(low) == games.GRID_H and len(low[0]) == games.GRID_W
    full = games.state_to_grid(games.GameState(game="cs2", health=1.0, team="CT"), 0.0)
    assert full[0][-1].g > low[0][-1].g  # vida cheia acende o fim da barra
    flash = games.state_to_grid(games.GameState(game="cs2", health=1.0, flashed=1.0), 0.0)
    assert flash[0][0] == RGB(255, 255, 255)
    dead = games.state_to_grid(games.GameState(game="cs2", health=0.0, alive=False), 0.0)
    assert dead[0][0] == RGB(40, 40, 45)


def test_chroma_custom_and_static_frames():
    grid = games.chroma_frame("keyboard", {"effect": "CHROMA_CUSTOM", "param": [[0x0000FF] * 22] * 6})
    assert len(grid) == 6 and len(grid[0]) == 22 and grid[0][0] == RGB(255, 0, 0)  # 0xBBGGRR
    azul = games.chroma_frame("mousepad", {"effect": "CHROMA_STATIC", "param": {"color": 0xFF0000}})
    assert len(azul) == 1 and len(azul[0]) == 15 and azul[0][0] == RGB(0, 0, 255)
    assert games.chroma_frame("keyboard", {"effect": "CHROMA_NONE"})[0][0] == RGB(0, 0, 0)
    assert games.chroma_frame("keyboard", {"effect": "CHROMA_WAVE"}) is None


def test_gsi_cfg_text_points_at_our_port():
    txt = games.gsi_cfg_text()
    assert f"http://127.0.0.1:{games.GSI_PORT}" in txt and "Syntra Studio" in txt


def test_service_ignores_disabled_games_and_expires_state():
    svc = games.GameService({})
    svc.push(games.GameState(game="cs2", at=time.monotonic(), health=.5))
    assert svc.frame() is None  # cs2 não está ativado
    svc.set_enabled("cs2", True)
    svc.push(games.GameState(game="cs2", at=time.monotonic(), health=.5))
    assert svc.frame() is not None and svc.snapshot().active == "cs2"
    svc.push(games.GameState(game="cs2", at=time.monotonic() - games.STALE_AFTER - 1, health=.5))
    assert svc.frame() is None  # sem notícia do jogo: volta ao normal
    svc.stop()


def test_gsi_server_receives_state_and_feeds_canvas():
    cv = Canvas({"source": "game"})
    svc = games.GameService({"enabled": {"cs2": True}}, cv, interval=0.01)
    svc.start()
    try:
        assert svc.snapshot().gsi_ok
        body = json.dumps({"provider": {"name": "Counter-Strike: Global Offensive"},
                           "player": {"team": "T", "state": {"health": 100, "flashed": 0}}}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{games.GSI_PORT}", data=body)
        urllib.request.urlopen(req, timeout=3).read()
        t0 = time.monotonic()
        while svc.frame() is None and time.monotonic() - t0 < 3:
            time.sleep(0.02)
        assert svc.frame() is not None and svc.snapshot().active == "cs2"
    finally:
        svc.stop()


def test_chroma_server_handshake_and_frame():
    svc = games.GameService({"enabled": {"chroma": True}}, interval=0.01)
    svc.start()
    try:
        if not svc.snapshot().chroma_ok:
            return  # porta ocupada pelo Synapse nesta máquina
        req = urllib.request.Request(f"http://127.0.0.1:{games.CHROMA_PORT}/razer/chromasdk",
                                     data=json.dumps({"title": "Jogo de Teste"}).encode())
        sess = json.loads(urllib.request.urlopen(req, timeout=3).read())
        assert sess["result"] == 0 and "/razer/chromasdk/" in sess["uri"]
        put = urllib.request.Request(sess["uri"] + "/keyboard", method="PUT",
                                     data=json.dumps({"effect": "CHROMA_STATIC", "param": {"color": 0x00FF00}}).encode())
        urllib.request.urlopen(put, timeout=3).read()
        frame = svc.frame()
        assert frame is not None and frame[0][0] == RGB(0, 255, 0)
        assert svc.snapshot().chroma_app == "Jogo de Teste"
    finally:
        svc.stop()
