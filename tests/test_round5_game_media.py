"""Mídia por jogo no LCD ROUND5 (RGB ON GAME): modelo, execução (controlador) e editor da playlist."""
import os
import random

import pytest

from syntra_studio import round5_model as model
from syntra_studio.config import Config
from syntra_studio.devices.openrgb_fake import FakeBackend
from syntra_studio.manager import Manager


# ------------------------------------------------------------------ modelo (sem Qt)
def test_game_shuffle_reads_the_flag_saved_with_the_playlist():
    cfg = {}
    assert model.game_shuffle(cfg, "cs2") is False
    model.set_game_playlist(cfg, "cs2", [model.PlaylistItem("a.gif", 5), model.PlaylistItem("b.png", 5)], shuffle=True)
    assert model.game_shuffle(cfg, "cs2") is True
    assert model.game_shuffle(cfg, "dota2") is False
    assert model.game_shuffle(cfg, "") is False


def test_shuffle_cursor_never_repeats_the_item_it_just_showed():
    items = [model.PlaylistItem(f"{n}.png", 1) for n in range(4)]
    cursor = model.PlaylistCursor(shuffle=True, rng=random.Random(7))
    shown = [cursor.update("cs2", items, now=0).path]
    for step in range(1, 40):
        item = cursor.update("cs2", items, now=float(step))
        assert item is not None and item.path != shown[-1]
        shown.append(item.path)


# ------------------------------------------------------------------ interface (Qt)
@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def _wait(qapp, cond, ms=3000):
    import time

    from PySide6.QtCore import QEventLoop

    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < ms / 1000:
        qapp.processEvents(QEventLoop.AllEvents, 20)
    return cond()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from syntra_studio.gui import app as gui
    from syntra_studio.round5 import Round5Status

    m = Manager(Config(), config_path=tmp_path / "config.json", openrgb_backend=FakeBackend())
    win = gui.MainWindow(m)
    win.tray = None
    win.show()
    win.scan()
    assert _wait(qapp, lambda: not win.scanning)
    win.round5._set_status(Round5Status(
        detected=True, port="COM9", model="TXW818-ST7701S-4.0inch", firmware="3.1", width=64, height=64,
        max_frame_kb=60, live_rate=30,
    ))
    win.round5_page.game_media.timer.stop()   # os testes dão os passos de tempo à mão
    yield win
    win._quitting = True
    win.close()


class Env:
    """Mídias reais (PNGs na biblioteca), um jogo falso e o controlador parado para dirigir à mão."""

    def __init__(self, win, tmp_path):
        from PySide6.QtGui import QImage

        self.win = win
        self.page = win.round5_page
        self.cfg = self.page._round5_config()
        self.ctl = self.page.game_media
        self.game = ""
        win.games.current_game = lambda: self.game
        self.paths = {}
        for name, color in (("padrao", 0xFF202020), ("a", 0xFFFF0000), ("b", 0xFF00FF00), ("c", 0xFF0000FF)):
            image = QImage(64, 64, QImage.Format.Format_RGB32)
            image.fill(color)
            path = self.page._media_root() / f"{name}.png"
            assert image.save(str(path))
            self.paths[name] = str(path)
        self.cfg["media"] = list(self.paths.values())
        self.page._library_refresh()

    def playlist(self, game, names, durations=(2, 3, 4), shuffle=False):
        items = [model.PlaylistItem(self.paths[n], d) for n, d in zip(names, durations)]
        model.set_game_playlist(self.cfg, game, items, shuffle)

    def default_playing(self):
        """O usuário escolhe a mídia padrão e manda para o LCD, como pela página."""
        self.page._media_selected(self.ctl._row_for(self.paths["padrao"]))
        self.page._send_selected()

    def shown(self):
        return str(self.page._selected_path or "")

    def tick(self, now):
        self.ctl.tick(now)


@pytest.fixture
def env(qapp, window, tmp_path):
    return Env(window, tmp_path)


def test_game_opening_plays_its_playlist_in_order_and_closing_returns_to_the_default_media(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a", "b"], durations=(2, 3))
    env.default_playing()
    assert env.shown() == env.paths["padrao"] and env.page._sending
    env.tick(100.0)
    assert env.shown() == env.paths["padrao"]   # sem jogo aberto não muda nada

    env.game = "cs2"
    env.tick(100.0)
    assert env.shown() == env.paths["a"] and env.page._sending
    assert env.win.round5._latest_frame is not None
    assert env.ctl.state().active and env.ctl.state().game_id == "cs2" and env.ctl.state().path == env.paths["a"]
    env.tick(101.5)
    assert env.shown() == env.paths["a"]          # ainda dentro dos 2 s
    env.tick(102.1)
    assert env.shown() == env.paths["b"]
    env.tick(104.9)
    assert env.shown() == env.paths["b"]          # b dura 3 s
    env.tick(105.2)
    assert env.shown() == env.paths["a"]          # volta ao primeiro
    assert env.cfg["last_media_before_game"] == env.paths["padrao"]

    env.game = ""
    env.tick(106.0)
    assert env.shown() == env.paths["padrao"] and env.page._sending
    assert env.cfg["last_media"] == env.paths["padrao"]
    assert "last_media_before_game" not in env.cfg
    assert not env.ctl.state().active


def test_nothing_changes_while_the_feature_is_off_or_the_game_has_no_playlist(env):
    env.default_playing()
    env.playlist("cs2", ["a"])
    env.game = "cs2"
    env.tick(10.0)
    assert env.shown() == env.paths["padrao"]       # game_media_enabled desligado
    env.cfg["game_media_enabled"] = True
    env.game = "dota2"
    env.tick(11.0)
    assert env.shown() == env.paths["padrao"]       # jogo sem playlist
    assert not env.ctl.state().active


def test_game_media_waits_for_the_lcd_to_be_connected(env):
    from syntra_studio.round5 import Round5Status

    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a"])
    env.win.round5._set_status(Round5Status(detected=False))
    env.game = "cs2"
    env.tick(10.0)
    assert not env.ctl.state().active
    assert env.shown() != env.paths["a"]


def test_lcd_that_was_idle_before_the_game_goes_back_to_idle(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a"])
    env.page._media_selected(env.ctl._row_for(env.paths["padrao"]))
    assert not env.page._sending
    env.game = "cs2"
    env.tick(10.0)
    assert env.shown() == env.paths["a"] and env.page._sending
    env.game = ""
    env.tick(11.0)
    assert env.shown() == env.paths["padrao"] and not env.page._sending


def test_switching_between_games_restarts_the_playlist_but_keeps_the_original_default(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a"])
    env.playlist("valorant", ["c"])
    env.default_playing()
    env.game = "cs2"
    env.tick(10.0)
    assert env.shown() == env.paths["a"]
    env.game = "valorant"
    env.tick(11.0)
    assert env.shown() == env.paths["c"]
    env.game = ""
    env.tick(12.0)
    assert env.shown() == env.paths["padrao"]
    assert env.cfg["last_media"] == env.paths["padrao"]


def test_user_taking_over_during_the_game_stops_the_playlist_and_is_not_overridden_on_close(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a", "b"], durations=(2, 2))
    env.default_playing()
    env.game = "cs2"
    env.tick(0.0)
    assert env.shown() == env.paths["a"]
    env.page._media_selected(env.ctl._row_for(env.paths["c"]))   # clique na Biblioteca
    env.tick(1.0)
    assert env.ctl.state().override
    env.tick(5.0)
    assert env.shown() == env.paths["c"]            # a playlist não briga com o usuário
    env.game = ""
    env.tick(6.0)
    assert env.shown() == env.paths["c"]
    assert env.cfg["last_media"] == env.paths["padrao"] and "last_media_before_game" not in env.cfg
    assert not env.ctl.state().active


def test_stopping_the_stream_during_the_game_counts_as_taking_over(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a", "b"], durations=(2, 2))
    env.game = "cs2"
    env.tick(0.0)
    env.page._stop()                                 # botão Parar
    env.tick(3.0)
    assert env.ctl.state().override and not env.page._sending


def test_missing_files_are_skipped_and_an_all_missing_playlist_keeps_the_default(env):
    import os as _os

    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a", "b"], durations=(2, 2))
    env.default_playing()
    _os.remove(env.paths["a"])
    env.game = "cs2"
    env.tick(0.0)
    assert env.shown() == env.paths["b"]
    _os.remove(env.paths["b"])
    env.tick(1.0)
    assert env.shown() == env.paths["padrao"] and not env.ctl.state().active


def test_turning_the_feature_off_during_the_game_restores_the_default_media(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a"])
    env.default_playing()
    env.game = "cs2"
    env.tick(0.0)
    assert env.shown() == env.paths["a"]
    env.cfg["game_media_enabled"] = False
    env.tick(1.0)
    assert env.shown() == env.paths["padrao"]


def test_a_crash_with_game_media_on_the_lcd_is_recovered_at_startup(env):
    from syntra_studio.gui.lcd.game_media import GameMediaController

    env.cfg["last_media"] = env.paths["a"]
    env.cfg["last_media_before_game"] = env.paths["padrao"]
    GameMediaController(env.page, start=False)
    assert env.cfg["last_media"] == env.paths["padrao"] and "last_media_before_game" not in env.cfg


def test_shuffle_playlist_plays_through_the_controller(env):
    env.cfg["game_media_enabled"] = True
    env.playlist("cs2", ["a", "b", "c"], durations=(1, 1, 1), shuffle=True)
    env.game = "cs2"
    env.tick(0.0)
    assert env.ctl.cursor.shuffle
    seen = [env.shown()]
    for step in range(1, 8):
        env.tick(step * 1.5)
        assert env.shown() != seen[-1]
        seen.append(env.shown())


# ------------------------------------------------------------------ editor na tela RGB ON GAME
def _open_detail(qapp, win, game="cs2"):
    win.go("games")
    page = win.games_page
    page.select(game)
    assert _wait(qapp, lambda: page.expander.content is not None, 1500)
    return page, page.expander.content


def test_wc_profile_linked_to_a_game_shows_while_it_runs_and_the_previous_one_returns(env):
    env.cfg["game_media_enabled"] = True
    before = [dict(i) for i in env.cfg["layout"]["items"]]
    theme = model.save_theme(env.cfg, "CS", [model.new_element("arc")], env.paths["a"], "cs2")
    env.default_playing()
    env.tick(0.0)
    assert env.shown() == env.paths["padrao"] and env.page.active_theme_id() == ""

    env.game = "cs2"
    env.tick(1.0)
    assert env.page.active_theme_id() == theme["id"] and env.shown() == env.paths["a"]
    assert [i["shape"] for i in env.cfg["layout"]["items"]] == ["arc"]
    assert env.page.show_overlay.isChecked()
    env.tick(2.0)   # continua no mesmo perfil, sem reenviar
    assert env.ctl.current_path == "theme:" + theme["id"] and not env.ctl.override

    env.game = ""
    env.tick(3.0)
    assert env.page.active_theme_id() == "" and env.shown() == env.paths["padrao"]
    assert [i["id"] for i in env.cfg["layout"]["items"]] == [i["id"] for i in before]


def test_game_detail_shows_the_wc_profile_linked_to_the_game(qapp, env):
    page, detail = _open_detail(qapp, env.win)
    assert detail.media_card.isVisibleTo(detail)
    assert "Nenhum perfil" in detail.lcd_status.text()
    model.save_theme(env.cfg, "Perfil CS", [], "", "cs2")
    detail.refresh()
    assert "Perfil CS" in detail.lcd_status.text() and "Funcionar com RGB ON GAME" in detail.lcd_status.text()


def test_rgb_on_game_switch_lives_on_the_wc_page_and_the_card_hides_without_the_lcd(qapp, env):
    from syntra_studio.round5 import Round5Status

    toggle = env.page.game_media_toggle
    toggle.setChecked(True)
    assert env.cfg["game_media_enabled"] is True
    toggle.setChecked(False)
    assert env.cfg["game_media_enabled"] is False
    assert not hasattr(env.win.games_page, "media_master")

    page, detail = _open_detail(qapp, env.win)
    env.win.round5._set_status(Round5Status(detected=False))
    page.refresh()
    assert detail.media_card.isHidden()                  # sem LCD e sem perfil ligado: não aparece
    model.save_theme(env.cfg, "CS", [], "", "cs2")
    page.refresh()
    assert not detail.media_card.isHidden()


def test_gif_item_goes_through_the_page_movie_player(env):
    import base64

    gif = env.page._media_root() / "pisca.gif"
    gif.write_bytes(base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"))
    env.cfg["media"].append(str(gif))
    env.page._library_refresh()
    env.cfg["game_media_enabled"] = True
    model.set_game_playlist(env.cfg, "cs2", [model.PlaylistItem(str(gif), 2), model.PlaylistItem(env.paths["a"], 2)])
    env.game = "cs2"
    env.tick(0.0)
    assert env.shown() == str(gif) and env.page._sending and env.page._movie is not None
    env.tick(2.5)
    assert env.shown() == env.paths["a"] and env.page._movie is None
    env.game = ""
    env.tick(3.0)
    assert not env.page._sending and env.page._movie is None


def test_profile_backgrounds_rotate_on_the_wc_and_a_library_click_takes_over(env):
    backgrounds = [{"path": env.paths["a"], "duration": 2}, {"path": env.paths["b"], "duration": 3}]
    theme = model.save_theme(env.cfg, "Rotação", [model.new_element("text")], backgrounds, bg_color="#FF0000")
    env.page.apply_theme(theme["id"], send=True)
    assert env.shown() == env.paths["a"] and env.page._rot_timer.isActive()
    assert env.page.canvas.bg_color == "#FF0000" and env.page.bg_list.count() == 2
    t0 = env.page._rot_cursor.started_at
    env.page._rotation_tick(t0 + 2.1)
    assert env.shown() == env.paths["b"]
    env.page._rotation_tick(t0 + 5.2)
    assert env.shown() == env.paths["a"]
    env.page._user_media_selected(env.ctl._row_for(env.paths["c"]))   # clique na Biblioteca
    assert not env.page._rot_timer.isActive() and env.shown() == env.paths["c"]


def test_game_detail_picks_the_wc_profile_in_a_dialog(qapp, env, monkeypatch):
    from syntra_studio.gui.lcd import game_media

    theme = model.save_theme(env.cfg, "OV1", [], "")
    page, detail = _open_detail(qapp, env.win, "overwatch")

    def pick(self):
        self.list.setCurrentRow(1)   # 0 = "Nenhum"
        return 1
    monkeypatch.setattr(game_media.ProfilePickDialog, "exec", pick)
    detail._pick_wc_profile()
    assert model.theme_for_game(env.cfg, "overwatch")["id"] == theme["id"]
    assert "OV1" in detail.lcd_status.text()
    assert env.win.stack.currentWidget() is env.win.games_page   # não troca de página

    monkeypatch.setattr(game_media.ProfilePickDialog, "exec", lambda self: (self.list.setCurrentRow(0), 1)[1])
    detail._pick_wc_profile()
    assert model.theme_for_game(env.cfg, "overwatch") is None
