import json
import time
import urllib.request

from syntra_studio import games
from syntra_studio.color import BLACK, RGB
from syntra_studio.devices.base import Zone


def test_parse_cs2_state():
    st = games.parse_gsi({
        "provider": {"name": "Counter-Strike: Global Offensive"},
        "player": {"team": "CT", "state": {"health": 40, "armor": 100, "flashed": 0, "burning": 255, "smoked": 0}},
        "round": {"bomb": "planted", "phase": "live"},
    })
    assert st.game == "cs2" and st.team == "CT" and st.round_phase == "live"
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


# ---------------------------------------------------------------- teclado
def keyboard(numpad: bool = True) -> Zone:
    """Teclado de mentira 4x14: F-row, números, QWERTY, ASDF (e um numpad com 1 2 3 embaixo)."""
    rows = [["Esc", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12", ""],
            ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Bksp"],
            ["Tab", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "", "", ""],
            ["Caps", "A", "S", "D", "F", "G", "H", "J", "K", "L", "", "1" if numpad else "", "2" if numpad else "",
             "3" if numpad else ""]]
    labels = [k for r in rows for k in r]
    return Zone("Teclado", len(labels), (4, 14), labels)


class FakeDevice:
    def __init__(self, zones):
        self.zones = zones


def test_scene_paints_team_and_custom_keys_without_health_bar():
    z = keyboard()
    fan = Zone("Fan", 8)
    st = games.GameState(game="cs2", at=time.monotonic(), health=0.5, team="CT")
    sc = games.Scene(state=st, keys=games.key_set(["W", "A", "S", "D"]), key_color=RGB(255, 0, 255))
    out = sc.apply(FakeDevice([z, fan]), {0: [BLACK] * z.led_count, 1: [BLACK] * 8})
    kb = out[0]
    assert out[1] == [games.TEAM_COLORS["CT"]] * 8
    for name in "WASD":
        assert kb[z.labels.index(name)] == RGB(255, 0, 255)
    assert kb[z.labels.index("F1")] == kb[z.labels.index("1")] == games.TEAM_COLORS["CT"]  # sem barra de vida


def test_scene_without_state_keeps_normal_effect_but_highlights_keys():
    z = keyboard()
    normal = [RGB(1, 2, 3)] * z.led_count
    sc = games.Scene(state=None, keys={"w"}, key_color=RGB(9, 9, 9))
    kb = sc.apply(FakeDevice([z]), {0: normal})[0]
    assert kb[z.labels.index("W")] == RGB(9, 9, 9) and kb[z.labels.index("Q")] == RGB(1, 2, 3)


def test_left_and_right_keys_are_separate():
    z = Zone("Teclado", 4, (1, 4), ["Ctrl", "Ctrl", "1", "1"], ["Left Control", "Right Control", "1", "Number Pad 1"])
    sc = games.Scene(state=None, keys={"left control", "number pad 1"}, key_color=RGB(9, 9, 9))
    kb = sc.apply(FakeDevice([z]), {0: [BLACK] * 4})[0]
    assert kb == [RGB(9, 9, 9), BLACK, BLACK, RGB(9, 9, 9)]
    old = games.Scene(state=None, keys={"ctrl"}, key_color=RGB(9, 9, 9))  # configuração antiga: os dois lados
    assert old.apply(FakeDevice([z]), {0: [BLACK] * 4})[0][:2] == [RGB(9, 9, 9)] * 2
    assert games.key_id(z, 1) == "Right Control"


def test_key_set_accepts_list_and_old_text():
    assert games.key_set(["W", "Shift", ""]) == {"w", "shift"}
    assert games.key_set("W, a; espaço cima") == {"w", "a", "space", "↑"}
    assert games.key_set(None) == set()


# ------------------------------------------------------------------ bomba
def test_bomb_red_then_pink_then_yellow():
    beeps = games.BOMB_BEEPS
    assert beeps[0] == 0 and beeps[1] - beeps[0] > 0.9 and beeps[-1] - beeps[-2] < 0.2
    assert games.bomb_color(0.0) == games.BOMB_RED
    early = {games.bomb_color(b) for b in beeps if games.BOMB_TIME - b > 10}
    assert early == {games.BOMB_RED}  # antes dos 10 s: só vermelho
    mid = [i for i, b in enumerate(beeps) if 5 < games.BOMB_TIME - b <= 10]
    assert {games.bomb_color(beeps[i]) for i in mid[:4]} == {games.BOMB_RED, games.BOMB_PINK}
    end = [i for i, b in enumerate(beeps) if games.BOMB_TIME - b <= 5]
    assert {games.bomb_color(beeps[i]) for i in end[:4]} == {games.BOMB_RED, games.BOMB_YELLOW}


def test_bomb_keeps_blinking_inside_smoke():
    st = games.GameState(game="cs2", health=1, team="T", bomb="planted", smoked=1.0)
    beep = games.Scene(state=st, bomb=0.0).background()
    between = games.Scene(state=st, bomb=0.6).background()
    assert beep.r > between.r + 60  # o bipe continua visível
    assert beep.g > 0 and beep.r > 200  # mas a fumaça tinge o vermelho


def test_chroma_game_is_identified_by_process():
    svc = games.GameService({"enabled": {"overwatch": True}, "rgb_on_game": True})
    svc._snap.running = {"overwatch"}
    svc.push_chroma("keyboard", [[RGB(0, 0, 255)] * 22] * 6)
    assert svc.snapshot().active == "overwatch" and svc.current_game() == "overwatch"
    svc._snap.running = set()
    assert svc.chroma_target() == ""  # nem o jogo aberto nem o genérico ativado


def test_round_result_is_smooth_and_never_dark():
    pair = (games.WIN_GREEN, games.WIN_LIGHT)
    samples = [games.result_color(pair, s / 100) for s in range(0, 800)]
    assert all(c.g >= 250 for c in samples)  # sempre verde aceso, sem apagar, por quanto tempo durar
    half = int(games.RESULT_PERIOD * 50)
    assert samples[0] == games.WIN_GREEN and samples[half].r > 120  # vai até o verde claro e volta


def test_service_round_and_plant_events():
    svc = games.GameService({"enabled": {"cs2": True}})
    t = time.monotonic()
    svc.push(games.GameState(game="cs2", at=t, health=1, team="T", bomb="planted"))
    assert svc._planted_at is not None
    svc.push(games.GameState(game="cs2", at=t, health=1, team="T", win_team="CT", round_phase="over"))
    assert svc._planted_at is None and svc._result[0][0] == games.LOSE_RED
    first = svc._result
    svc.push(games.GameState(game="cs2", at=t, health=1, team="T", win_team="CT", round_phase="over"))
    assert svc._result is first  # mesmo fim de round: não repete
    svc.push(games.GameState(game="cs2", at=t, health=1, team="T", round_phase="freezetime"))
    assert svc._result is None  # o próximo round começou: para de piscar
    svc.push(games.GameState(game="cs2", at=t, health=1, team="T", win_team="T", round_phase="over"))
    assert svc._result[0][0] == games.WIN_GREEN


def test_scene_only_with_rgb_on_game_and_game_open():
    svc = games.GameService({"enabled": {"cs2": True}, "keys": {"cs2": {"keys": ["W"], "color": "#ff0000"}}})
    svc._snap.running = {"cs2"}
    assert svc.scene() is None  # modo desligado
    svc.set_rgb_on_game(True)
    sc = svc.scene()
    assert sc is not None and sc.keys == {"w"} and sc.key_color == RGB(255, 0, 0) and sc.state is None
    svc._snap.running = set()
    assert svc.scene() is None  # jogo fechado: volta ao normal
    svc.push(games.GameState(game="cs2", at=time.monotonic(), health=1, team="CT"))
    assert svc.scene().state is not None  # dados chegando contam como jogo aberto
    svc.set_enabled("cs2", False)
    assert svc.scene() is None


def test_engine_puts_scene_over_static_effect_and_restores():
    from syntra_studio.config import Config
    from syntra_studio.devices.openrgb_fake import FakeBackend
    from syntra_studio.manager import Manager

    b = FakeBackend()
    m = Manager(Config(), None, openrgb_backend=b)
    mouse = next(d for d in m.scan() if "G502" in d.name)
    m.settings(mouse).mode, m.settings(mouse).colors = "sw:static", ["#112233", "#000000"]
    m.apply(mouse)
    m.engine.tick()

    class Game:
        sc = games.Scene(state=games.GameState(game="cs2", at=time.monotonic(), health=1, team="T"))

        def scene(self):
            return self.sc

    m.engine.game = Game()
    m.engine.tick()
    assert b.calls("leds")[-1].args[0][0] == games.TEAM_COLORS["T"]
    Game.sc = None
    m.engine.tick()
    assert b.calls("leds")[-1].args[0][0] == RGB(0x11, 0x22, 0x33)  # jogo fechou: efeito de antes


# --------------------------------------------------------------- servidores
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


def test_gsi_server_receives_state():
    svc = games.GameService({"enabled": {"cs2": True}})
    svc.start()
    try:
        if not svc.snapshot().gsi_ok:
            return  # o Syntra Studio de verdade está aberto e já usa a porta
        body = json.dumps({"provider": {"name": "Counter-Strike: Global Offensive"},
                           "player": {"team": "T", "state": {"health": 100, "flashed": 0}}}).encode()
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{games.GSI_PORT}", data=body), timeout=3).read()
        t0 = time.monotonic()
        while svc.snapshot().active != "cs2" and time.monotonic() - t0 < 3:
            time.sleep(0.02)
        assert svc.snapshot().active == "cs2"
    finally:
        svc.stop()


def test_chroma_server_handshake_and_frame():
    svc = games.GameService({"enabled": {"chroma": True}, "rgb_on_game": True})
    svc.start()
    try:
        if not svc.snapshot().chroma_ok:
            return  # porta ocupada pelo Synapse ou pelo app aberto
        req = urllib.request.Request(f"http://127.0.0.1:{games.CHROMA_PORT}/razer/chromasdk",
                                     data=json.dumps({"title": "Jogo de Teste"}).encode())
        sess = json.loads(urllib.request.urlopen(req, timeout=3).read())
        assert sess["result"] == 0 and "/razer/chromasdk/" in sess["uri"]
        put = urllib.request.Request(sess["uri"] + "/keyboard", method="PUT",
                                     data=json.dumps({"effect": "CHROMA_STATIC", "param": {"color": 0x00FF00}}).encode())
        urllib.request.urlopen(put, timeout=3).read()
        sc = svc.scene()
        out = sc.apply(FakeDevice([Zone("Fan", 4)]), {0: [BLACK] * 4})
        assert out[0][0] == RGB(0, 255, 0) and svc.snapshot().chroma_app == "Jogo de Teste"
    finally:
        svc.stop()


def test_usb_scan_groups_and_marks_supported():
    from syntra_studio import usbscan

    entries = [{"FriendlyName": "Dispositivo de entrada USB", "InstanceId": r"USB\VID_258A&PID_0049\5&1"},
               {"FriendlyName": "Redragon Ucal Pro", "InstanceId": r"HID\VID_258A&PID_0049&MI_00\7&2"},
               {"FriendlyName": "Hub USB raiz (USB 3.0)", "InstanceId": r"USB\ROOT_HUB30\VID_8086&PID_A36D"},
               {"FriendlyName": "Razer BlackWidow V3", "InstanceId": r"USB\VID_1532&PID_024E\6&3"}]
    out = usbscan.group(entries, [r"HID: \\?\hid#vid_1532&pid_024e&mi_00#8&abc"])
    assert [(d["name"], d["supported"]) for d in out] == [("Redragon Ucal Pro", False), ("Razer BlackWidow V3", True)]
    assert "258A:0049" in usbscan.as_text(out)


def test_conflicting_apps_detected():
    from syntra_studio import conflicts

    found = conflicts.running({"icue.exe", "explorer.exe", "corsair.service.exe"})
    assert found == [("iCUE", ["icue.exe", "corsair.service.exe"])]
    assert conflicts.running({"explorer.exe"}) == []
