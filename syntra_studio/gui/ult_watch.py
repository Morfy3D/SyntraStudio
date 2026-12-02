"""Lê o medidor da ultimate na tela (só com o Overwatch aberto) e atende os atalhos de calibração.

Ctrl+Shift+U com a ultimate PRONTA e Ctrl+Shift+Y com ela CARREGANDO: o Syntra guarda como cada uma aparece e
depois compara. Só lê um pedaço pequeno da tela (como o OBS faz); não toca no jogo.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage

from .. import ult
from ..fps import foreground_monitor

if TYPE_CHECKING:
    from .app import MainWindow

log = logging.getLogger(__name__)
GAME = "overwatch"
KEYS = {"ready": ord("U"), "charging": ord("Y")}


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


def grid_of(img: QImage) -> list[tuple[int, int, int]]:
    small = img.scaled(ult.GRID_W, ult.GRID_H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small = small.convertToFormat(QImage.Format_RGB32)
    out = []
    for y in range(ult.GRID_H):
        for x in range(ult.GRID_W):
            c = small.pixel(x, y)
            out.append(((c >> 16) & 255, (c >> 8) & 255, c & 255))
    return out


class UltWatcher:
    def __init__(self, win: "MainWindow") -> None:
        self.win = win
        self.state = ult.UltState()
        self.confidence = 0.0
        self.timer = QTimer(interval=150)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._down: dict[str, bool] = {}

    @property
    def cfg(self) -> dict:
        return self.win.games.ult_config(GAME)

    def sample(self) -> list | None:
        scr = game_screen()
        if scr is None:
            return None
        g = scr.geometry()
        x0, y0, x1, y1 = self.cfg.get("region") or ult.DEFAULT_REGION
        img = scr.grabWindow(0, int(g.width() * x0), int(g.height() * y0),
                             max(8, int(g.width() * (x1 - x0))), max(8, int(g.height() * (y1 - y0)))).toImage()
        return None if img.isNull() else grid_of(img)

    def calibrate(self, which: str) -> bool:
        grid = self.sample()
        if grid is None:
            return False
        self.cfg[which] = grid
        self.win._save_timer.start()
        log.info("ultimate: amostra '%s' calibrada", which)
        return True

    def _hotkeys(self) -> None:
        if sys.platform != "win32":
            return
        get = ctypes.windll.user32.GetAsyncKeyState
        mods = bool(get(0x11) & 0x8000) and bool(get(0x10) & 0x8000)
        for which, vk in KEYS.items():
            down = mods and bool(get(vk) & 0x8000)
            if down and not self._down.get(which):
                ok = self.calibrate(which)
                text = "PRONTA" if which == "ready" else "CARREGANDO"
                self.win.toast(f"Ultimate {text} calibrada" if ok else "Não consegui ler a tela", "info" if ok else "error")
                page = getattr(self.win, "games_page", None)
                if page is not None:
                    page.refresh()
            self._down[which] = down

    def _tick(self) -> None:
        self._hotkeys()
        games = self.win.games
        cfg = (games.config.get("ult") or {}).get(GAME) or {}
        active = (games.rgb_on_game and games.enabled(GAME) and cfg.get("on", True) and cfg.get("ready")
                  and GAME in games.snapshot().running)
        if not active:
            if games.ult_ready:
                games.ult_ready = False
                self.state = ult.UltState()
            return
        grid = self.sample()
        if grid is None:
            return
        ready, self.confidence = ult.classify(grid, cfg["ready"], cfg.get("charging"))
        was = games.ult_ready
        games.ult_ready = self.state.feed(ready)
        if games.ult_ready != was:
            log.info("ultimate %s (confiança %.0f%%)", "pronta" if games.ult_ready else "usada", self.confidence * 100)

    def stop(self) -> None:
        self.timer.stop()
