"""Overwatch pela tela (só com o jogo aberto): ultimate pronta e barra de vida, e os atalhos de calibração.

Ctrl+Shift+U com a ultimate PRONTA (o botão fica branco), Ctrl+Shift+Y com ela CARREGANDO e Ctrl+Shift+H com a vida
CHEIA. O Syntra acha sozinho o botão e a barra na tela e depois só mede esses pedaços (como o OBS faz: não toca no
jogo).
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage

from .. import ow
from ..fps import foreground_monitor
from ..games import GameState

if TYPE_CHECKING:
    from .app import MainWindow

log = logging.getLogger(__name__)
GAME = "overwatch"
KEYS = {"ult_ready": ord("U"), "ult_charging": ord("Y"), "health": ord("H")}


def game_screen():
    """Monitor onde está a janela da frente (o jogo)."""
    screens = QGuiApplication.screens()
    at = foreground_monitor()
    if at is None or len(screens) < 2:
        return QGuiApplication.primaryScreen()

    def dist(sc) -> float:
        g, k = sc.geometry(), sc.devicePixelRatio()
        return min(abs(g.x() * k - at[0]) + abs(g.y() * k - at[1]), abs(g.x() - at[0]) + abs(g.y() - at[1]))
    return min(screens, key=dist)


def rows_of(img: QImage, w: int, h: int) -> list[list[tuple[int, int, int]]]:
    """Imagem reduzida (vizinho mais próximo: mantém o branco puro do HUD) como linhas de (r, g, b)."""
    small = img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.FastTransformation).convertToFormat(QImage.Format_RGB32)
    data = bytes(small.constBits())
    bpl = small.bytesPerLine()
    return [[(data[y * bpl + x * 4 + 2], data[y * bpl + x * 4 + 1], data[y * bpl + x * 4]) for x in range(w)]
            for y in range(h)]


class UltWatcher:
    def __init__(self, win: "MainWindow") -> None:
        self.win = win
        self.ult = ow.UltDetector()
        self.hp = ow.HealthTracker()
        self.last_ratio: float | None = None
        self.last_health: float | None = None
        self.timer = QTimer(interval=150)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._down: dict[str, bool] = {}

    @property
    def cfg(self) -> dict:
        return self.win.games.ult_config(GAME)

    def read(self, region: tuple, w: int, h: int) -> list | None:
        scr = game_screen()
        if scr is None:
            return None
        g = scr.geometry()
        x0, y0, x1, y1 = region
        img = scr.grabWindow(0, int(g.width() * x0), int(g.height() * y0),
                             max(4, int(g.width() * (x1 - x0))), max(2, int(g.height() * (y1 - y0)))).toImage()
        return None if img.isNull() else rows_of(img, w, h)

    def calibrate(self, which: str) -> tuple[bool, str]:
        cfg = self.cfg
        if which == "ult_ready":
            rows = self.read(ow.WIDE_ULT, 192, 120)
            box = ow.locate_white(rows, ow.WIDE_ULT) if rows else None
            if box is None:
                return False, "Não achei o botão branco da ultimate. Ela está pronta? (Use janela sem bordas.)"
            cfg["ult_box"] = list(box)
            cfg["ult_ready_ratio"] = ow.white_ratio(self.read(box, 48, 48) or [])
            cfg.pop("ult_charge_ratio", None)  # o recorte mudou: a amostra "carregando" precisa ser refeita
            msg = "Ultimate PRONTA calibrada"
        elif which == "ult_charging":
            box = cfg.get("ult_box")
            if not box:
                return False, "Calibre primeiro com a ultimate PRONTA (Ctrl+Shift+U)"
            cfg["ult_charge_ratio"] = ow.white_ratio(self.read(tuple(box), 48, 48) or [])
            msg = "Ultimate CARREGANDO calibrada"
        else:
            rows = self.read(ow.WIDE_HP, 220, 90)
            band = ow.locate_bar(rows, ow.WIDE_HP) if rows else None
            if band is None:
                return False, "Não achei a barra de vida. Ela está cheia e visível? (Use janela sem bordas.)"
            cfg["hp_band"] = list(band)
            msg = "Vida CHEIA calibrada"
        self.win._save_timer.start()
        log.info("overwatch: %s %s", msg, {k: cfg.get(k) for k in ("ult_box", "ult_ready_ratio", "hp_band")})
        return True, msg

    def _hotkeys(self) -> None:
        if sys.platform != "win32" or not self.cfg.get("screen_on", False):
            return
        get = ctypes.windll.user32.GetAsyncKeyState
        mods = bool(get(0x11) & 0x8000) and bool(get(0x10) & 0x8000)
        for which, vk in KEYS.items():
            down = mods and bool(get(vk) & 0x8000)
            if down and not self._down.get(which):
                ok, msg = self.calibrate(which)
                self.win.toast(msg, "info" if ok else "error")
                page = getattr(self.win, "games_page", None)
                if page is not None:
                    page.refresh()
            self._down[which] = down

    def _tick(self) -> None:
        self._hotkeys()
        games = self.win.games
        cfg = (games.config.get("ult") or {}).get(GAME) or {}
        # leitura da tela é experimental e fica desligada até a pessoa ligar (falsos alarmes em teste)
        active = (cfg.get("screen_on", False) and games.rgb_on_game and games.enabled(GAME)
                  and GAME in games.snapshot().running)
        if not active:
            if games.ult_ready:
                games.ult_ready = False
            self.ult = ow.UltDetector()
            self.last_ratio = self.last_health = None
            return
        box = cfg.get("ult_box")
        if cfg.get("on", True) and box:
            rows = self.read(tuple(box), 48, 48)
            if rows:
                self.last_ratio = ow.white_ratio(rows)
                self.ult.threshold = ow.ult_threshold(cfg.get("ult_ready_ratio"), cfg.get("ult_charge_ratio"))
                was = games.ult_ready
                games.ult_ready = self.ult.feed(self.last_ratio)
                if games.ult_ready != was:
                    log.info("overwatch: ultimate %s (%.0f%% branco)", "pronta" if games.ult_ready else "usada",
                             self.last_ratio * 100)
        elif games.ult_ready:
            games.ult_ready = False
        band = cfg.get("hp_band")
        if cfg.get("hp_on", True) and band:
            rows = self.read(tuple(band), 120, 6)
            if rows is not None:
                health, alive, in_match = self.hp.feed(ow.bar_fraction(rows), time.monotonic())
                self.last_health = health
                if in_match and health is not None:
                    games.push(GameState(game=GAME, at=time.monotonic(), health=health, alive=alive))

    def stop(self) -> None:
        self.timer.stop()
