"""Syntra Studio — interface gráfica (PySide6), estilo futurista.

Camadas: ``Manager`` (OpenRGB embutido + efeitos) ← ``HardwareWorker`` (fila
fora da thread da interface) ← esta janela e as telas de ``pages.py``.
Preferências, personalização e perfis ficam em ``store.py``.
"""

from __future__ import annotations

import argparse
import faulthandler
import logging
import logging.handlers
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QScrollArea, QSizePolicy, QHBoxLayout, QMainWindow, QMenu, QMessageBox, QPushButton, QStackedWidget,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

from .. import __version__, autostart
from ..config import config_dir
from ..devices.base import Device
from ..effects import EffectState
from ..manager import Manager
from . import theme as themes
from .editor import mode_info, norm_mode, preview_frame
from ..fans import FanService
from ..games import GameService
from ..isengard import IsengardService
from ..round5 import Round5Service
from .canvas_page import CanvasFeed, CanvasPage
from .fans_page import FansPage
from .isengard_page import IsengardPage
from .round5_page import Round5Page
from .games_page import GamesPage
from .pages import AllPage, DevicePage, NameDialog, ProfilesPage, SettingsPage
from .store import ProfileStore, UiPrefs
from .update_ui import UpdateController
from .widgets import (
    DeviceTile, HudBackdrop, vivid,
    ElidedLabel, LightBar, ThemedWidget, Throttle, TitleBar, Toast, button, default_icon, icon_pixmap, label,
    make_icon,
)
from .worker import HardwareWorker

log = logging.getLogger("syntra_studio")

ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
INSTANCE_KEY = "syntra-studio-single-instance"
EDGE = 5  # borda para redimensionar a janela sem moldura


def app_icon() -> QIcon:
    if ICON_PATH.exists():
        return QIcon(str(ICON_PATH))
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    for i, hue in enumerate((0.0, 0.33, 0.66)):
        p.setBrush(QColor.fromHsvF(hue, 0.8, 1.0, 0.85))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(8 + i * 12, 14 + (i % 2) * 8, 28, 28))
    p.end()
    return QIcon(pm)


class NavItem(QPushButton):
    """Item da lateral: ícone, nome e (para dispositivos) a faixa de luz ao vivo."""

    def __init__(self, key: str, text: str, icon: str, with_bar: bool) -> None:
        super().__init__()
        self.key = key
        self.icon_name = icon
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(text)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)
        self.icon_lbl = label()
        self.icon_lbl.setFixedSize(20, 20)
        self.icon_lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.icon_lbl, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(5)
        self.text = ElidedLabel(text)
        self.text.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.text.setMinimumWidth(self.text.fontMetrics().horizontalAdvance(text) + 6)
        if not with_bar:  # Perfis/Ajustes: texto inteiro, sem encurtar
            self.text.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
            self.text.setFixedWidth(round(self.text.fontMetrics().horizontalAdvance(text) * 1.25) + 12)  # folga: a fonte do tema chega depois
            self.setMinimumWidth(self.text.width() + 20 + 11 + 24)
        col.addWidget(self.text)
        self.bar = None
        if with_bar:
            self.bar = LightBar(4)
            self.bar.setAttribute(Qt.WA_TransparentForMouseEvents)
            col.addWidget(self.bar)
        lay.addLayout(col, 1)
        self.err = label("", "error")
        self.err.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.err)
        self.setMinimumHeight(52 if with_bar else 46)
        if key == "games":  # o RGB ON GAME se destaca dos outros
            self.setObjectName("navHero")
            self.text.setStyleSheet("font-weight: 700; letter-spacing: 0.5px;")
            self.text.setMinimumWidth(0)
            self.text.setMaximumWidth(16777215)
            self.text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            self.setMinimumWidth(0)  # cabe na largura da barra, sem passar da borda
            self.setMinimumHeight(54)

    def set_theme(self, p) -> None:
        hero = self.key == "games"
        self.icon_lbl.setPixmap(icon_pixmap(self.icon_name, p.accent if (self.isChecked() or hero) else p.text, 20))
        if self.bar is not None:
            self.bar.set_theme(p)

    def set_text(self, text: str) -> None:
        self.text.setText(text)
        self.setAccessibleName(text)


class ConflictBar(QFrame):
    """Faixa no topo quando iCUE, Synapse e afins estão abertos (eles brigam pelo controle do RGB)."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.setObjectName("conflict")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(24, 10, 24, 10)
        self.lay.setSpacing(10)
        self.text = label("", None, wrap=True)
        self.lay.addWidget(self.text, 1)
        self.buttons: list[QPushButton] = []
        self.found: list = []
        self.hide()

    def need_restart(self, text: str) -> None:
        """Aviso com botão para reabrir o app (ex.: o OpenRGB precisa soltar os aparelhos Corsair)."""
        if self.found == "restart":
            return
        self.found = "restart"
        self.text.setText(f"⚠ {text}")
        b = button("Reiniciar o Syntra", "primary")
        b.clicked.connect(self.win.restart_app)
        self.lay.addWidget(b)
        self.buttons.append(b)
        self.show()

    def show_action(self, text: str, label: str, callback) -> None:
        """Aviso geral com um botão (ex.: instalar o driver PawnIO)."""
        for b in self.buttons:
            b.deleteLater()
        self.buttons = []
        self.found = "action"
        self.text.setText(f"⚠ {text}")
        b = button(label, "primary")
        b.clicked.connect(callback)
        self.lay.addWidget(b)
        self.buttons.append(b)
        later = button("Agora não", "quiet")
        later.clicked.connect(self.hide)
        self.lay.addWidget(later)
        self.buttons.append(later)
        self.show()

    def update_found(self, found: list) -> None:
        if [n for n, _ in found] == [n for n, _ in self.found]:
            return
        self.found = found
        for b in self.buttons:
            b.deleteLater()
        self.buttons = []
        if not found:
            self.hide()
            return
        names = ", ".join(n for n, _ in found)
        self.text.setText(f"⚠ {names} está aberto e pode estar controlando a luz dos seus dispositivos "
                          "no lugar do Syntra Studio.")
        for name, exes in found:
            b = button(f"Fechar {name}", "primary")
            b.clicked.connect(lambda _=False, n=name, e=exes: self._close(n, e))
            self.lay.addWidget(b)
            self.buttons.append(b)
        self.show()

    def _close(self, name: str, exes: list[str]) -> None:
        from .. import conflicts

        ok, msg = conflicts.close(exes)
        self.win.toast(f"{name} fechado. Procurando os dispositivos de novo…" if ok else msg, "info" if ok else "error")
        if ok:
            self.win.scan(rescan=True)
        self.win._watch_conflicts(force=True)


class NotificationsPanel(QFrame):
    """Painel do sino: atualização disponível ou "tudo em dia"."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win, Qt.Popup)
        self.setObjectName("popup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(label("Notificações", "h2"))
        rel = win.updates.release
        if rel is None:
            lay.addWidget(label(f"Nenhuma novidade. Você está na versão {__version__}.", "muted", wrap=True))
            if win.last_update_check:
                lay.addWidget(label("Última verificação às " + time.strftime("%H:%M", time.localtime(win.last_update_check)), "small"))
            b = button("Procurar atualizações")
            b.clicked.connect(lambda: (self.close(), win.updates.check(silent=False)))
            lay.addWidget(b, 0, Qt.AlignLeft)
            return
        lay.addWidget(label(f"Versão {rel.version} disponível", None))
        lay.addWidget(label(f"Você tem a {__version__}.", "small"))
        notes = (rel.notes or "").strip()
        if notes:
            n = label(notes[:500] + ("…" if len(notes) > 500 else ""), "muted", wrap=True)
            n.setTextFormat(Qt.PlainText)
            lay.addWidget(n)
        row = QHBoxLayout()
        inst = button("Instalar e reabrir" if win.updates.can_install(rel) else "Abrir página de download", "primary")
        inst.clicked.connect(lambda: (self.close(), win.updates.install(rel)))
        skip = button("Pular esta versão", "quiet")
        skip.clicked.connect(lambda: (self.close(), win.updates.skip(rel)))
        row.addWidget(inst)
        row.addWidget(skip)
        row.addStretch()
        lay.addLayout(row)


class MainWindow(QMainWindow):
    def __init__(self, manager: Manager) -> None:
        super().__init__()
        self.manager = manager
        self.prefs = UiPrefs.load()
        self.profiles = ProfileStore()
        self.palette = themes.resolve(self.prefs.theme)
        self.devices: list[Device] = []
        self.frames: dict[str, dict] = {}
        self._states: dict[str, EffectState] = {}
        self.device_errors: dict[str, str] = {}
        self.last_mode: dict[str, str] = {}
        self.lights_on = True
        self.current_profile: str | None = None
        self.current = "all"
        self.scanning = False
        self.last_update_check = 0.0
        self._rescan_again: bool | None = None
        self._quitting = False
        self._t0 = time.monotonic()
        self.worker = HardwareWorker(self)
        self.throttle = Throttle(self, 70)

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setWindowTitle("Syntra Studio")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(900, 600)
        self.resize(1240, 820)

        self.root = HudBackdrop()
        self.root.setObjectName("root")
        self.root.setMouseTracking(True)
        self.root.installEventFilter(self)
        self.setCentralWidget(self.root)
        rl = QVBoxLayout(self.root)
        rl.setSpacing(0)
        self._apply_edges()
        self.titlebar = TitleBar(self)
        self.titlebar.theme_btn.clicked.connect(self._theme_menu)
        self.titlebar.bell.clicked.connect(self._open_notifications)
        rl.addWidget(self.titlebar)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.setContentsMargins(0, 0, 0, 0)
        glow = QFrame()
        glow.setFixedWidth(1)
        glow.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #5FE1FF, stop:1 #B14DFF);")
        body.addWidget(self._build_sidebar())
        body.addWidget(glow)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.conflict_bar = ConflictBar(self)
        right.addWidget(self.conflict_bar)
        self.restart_bar = ConflictBar(self)
        right.addWidget(self.restart_bar)
        self.driver_bar = ConflictBar(self)  # aviso geral: driver PawnIO faltando
        right.addWidget(self.driver_bar)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        body.addLayout(right, 1)
        rl.addLayout(body, 1)
        self.toast_box = Toast(self.root)

        self.fans = FanService(manager.config)
        self.isengard = IsengardService(self.fans, manager.config)
        self.round5 = Round5Service(manager.config)
        from ..gamepads import GamepadService

        self.gamepads = GamepadService(lambda pid: self.prefs.devices.get(pid, {}).get("pad", {}))
        manager.gamepads = self.gamepads
        self._pad_version = -1
        self._pad_lights: frozenset[str] = frozenset()
        self.pad_page = None
        self.games = GameService(manager.config.games)
        manager.engine.game = self.games
        self.games.start()
        self.gamepads.running_games = lambda: self.games.snapshot().running  # perfis do controle por jogo
        from .ult_watch import UltWatcher

        self.ult_watch = UltWatcher(self)  # ultimate do Overwatch pronta, lida da tela
        self._games_seen: set[str] = set()
        self.canvas_feed = CanvasFeed(self)
        self.all_page = AllPage(self)
        self.canvas_page = CanvasPage(self)
        self.games_page = GamesPage(self)
        self.fans_page = FansPage(self)
        self.isengard_page = IsengardPage(self)
        self.round5_page = Round5Page(self)
        from .overlay_page import OverlayPage
        from .overlay_window import OverlayController

        self.overlay = OverlayController(self)
        self.overlay_page = OverlayPage(self)
        self.profiles_page = ProfilesPage(self)
        self.settings_page = SettingsPage(self)
        self.device_page: DevicePage | None = None
        for p in (self.all_page, self.canvas_page, self.games_page, self.fans_page, self.isengard_page,
                  self.round5_page, self.overlay_page,
                  self.profiles_page, self.settings_page):
            self.stack.addWidget(p)

        self.updates = UpdateController(self, manager.config, manager.save, self.quit)
        self.updates.available.connect(self._update_found)
        self.apply_theme()

        self._preview = QTimer(self, interval=40)
        self._preview.timeout.connect(self._tick)
        self._preview.start()
        self._watch = QTimer(self, interval=1000)
        self._watch.timeout.connect(self._watch_state)
        self._watch.timeout.connect(self._watch_pads)
        self._watch.start()
        self._save_timer = QTimer(self, singleShot=True, interval=800)
        self._save_timer.timeout.connect(self._save_config)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.scan(rescan=True))
        try:
            QApplication.instance().styleHints().colorSchemeChanged.connect(
                lambda *_: self.prefs.theme == "system" and self.apply_theme())
        except AttributeError:
            pass
        self._setup_tray()
        self.go("all")
        self._check_pawnio()
        from .. import autostart

        if autostart.always_admin():  # chave Run do instalador/versões antigas -> tarefa elevada
            self.worker.submit(autostart.migrate, lambda *_: None)

    # ============================================================ estrutura
    def _build_sidebar(self) -> QFrame:
        """Barra lateral esquerda: Todos, dispositivos (rola verticalmente), Canvas, Fans, Perfis e Ajustes."""
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(250)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(8)
        self.nav_group = QButtonGroup(self)
        self.nav_items: dict = {}
        lay.addWidget(self._group("JOGOS"))
        lay.addWidget(self._nav("games", "RGB ON GAME", "game", False))
        lay.addWidget(self._group("ILUMINAÇÃO"))
        self.all_item = self._nav("all", "Todos os dispositivos", "all", True)
        lay.addWidget(self.all_item)
        lay.addWidget(self._nav("canvas", "Canvas", "light", False))
        head = QHBoxLayout()
        head.setContentsMargins(4, 6, 0, 0)
        head.addWidget(label("Dispositivos", "small"))
        head.addStretch()
        self.scan_btn = button("", "square", tip="Procurar dispositivos de novo (F5)")
        self.scan_btn.setFixedSize(30, 30)
        self.scan_btn.clicked.connect(lambda: self.scan(rescan=True))
        head.addWidget(self.scan_btn)
        lay.addLayout(head)
        self.track = QScrollArea()
        self.track.setFrameShape(QFrame.NoFrame)
        self.track.setWidgetResizable(True)
        self.track.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.track.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("clear")
        self.dev_list = QVBoxLayout(inner)
        self.dev_list.setContentsMargins(0, 0, 0, 0)
        self.dev_list.setSpacing(6)
        self.dev_empty = label("", "small")
        self.dev_list.addWidget(self.dev_empty)
        self.isengard_item = self._nav("isengard", "SuperFrame Isengard", "fan", True)
        self.isengard_item.setVisible(False)
        self.dev_list.addWidget(self.isengard_item)
        self.round5_item = self._nav("round5", "ROUND5 Zephyro", "fan", True)
        self.round5_item.setVisible(False)
        self.dev_list.addWidget(self.round5_item)
        self.dev_list.addStretch()
        self.track.setWidget(inner)
        lay.addWidget(self.track, 1)
        lay.addWidget(self._group("SISTEMA"))
        lay.addWidget(self._nav("fans", "Fans", "fan", False))
        lay.addWidget(self._nav("overlay", "Overlay", "gpu", False))
        lay.addSpacing(4)
        lay.addWidget(self._hline())
        lay.addSpacing(4)
        lay.addWidget(self._nav("profiles", "Perfis", "profiles", False))
        lay.addWidget(self._nav("settings", "Ajustes", "settings", False))
        self.status = label("", "small")
        lay.addWidget(self.status)
        return side

    def _group(self, title: str) -> QLabel:
        """Título de grupo da barra lateral (JOGOS, ILUMINAÇÃO, SISTEMA)."""
        g = label(title, "navGroup")
        g.setContentsMargins(6, 10, 0, 2)
        return g

    def _hline(self) -> QFrame:
        f = QFrame()
        f.setFixedHeight(1)
        f.setObjectName("line")
        return f

    def _nav(self, key: str, text: str, icon: str, bar: bool):
        it = DeviceTile(key, text, icon) if bar else NavItem(key, text, icon, False)
        it.clicked.connect(lambda: self.go(key))
        self.nav_group.addButton(it)
        self.nav_items[key] = it
        return it

    def _rebuild_device_nav(self) -> None:
        for key in [k for k in self.nav_items if k.startswith("dev:")]:
            it = self.nav_items.pop(key)
            self.nav_group.removeButton(it)
            it.hide()
            it.deleteLater()
        for d in self.devices:
            if getattr(d, "kind", "") == "dualsense":
                continue  # aparece como controle (pad:), com a página própria
            it = self._nav(f"dev:{d.id}", self.device_name(d), self.device_icon(d), True)
            it.set_theme(self.palette)
            self.dev_list.insertWidget(self.dev_list.indexOf(self.isengard_item), it)
        detected = bool(getattr(self, "isengard", None) and self.isengard.status().detected)
        self.isengard_item.setVisible(detected)
        self.dev_empty.setText("Procurando…" if self.scanning else "Nenhum dispositivo encontrado.")
        self.dev_empty.setVisible(not self.devices and not detected and not self.gamepads.pads())
        self._rebuild_pad_nav()
        self._mark_nav()

    def _rebuild_pad_nav(self) -> None:
        for key in [k for k in self.nav_items if k.startswith("pad:")]:
            it = self.nav_items.pop(key)
            self.nav_group.removeButton(it)
            it.hide()
            it.deleteLater()
        for pad in self.gamepads.pads():
            it = self._nav(f"pad:{pad.id}", self.prefs.device_name(pad.id, pad.name), "game", True)
            it.set_theme(self.palette)
            it.setToolTip(f"{pad.name} · {pad.connection}")
            self.dev_list.insertWidget(self.dev_list.indexOf(self.isengard_item), it)

    def _watch_pads(self) -> None:
        """Controles entram e saem da lateral; DualSense novo/removido refaz a lista (barra de luz)."""
        v = self.gamepads.version
        if v == self._pad_version:
            return
        self._pad_version = v
        lights = self.gamepads.light_ids()
        if lights != self._pad_lights:
            self._pad_lights = lights
            if not self.scanning:
                self.scan()
        self._rebuild_pad_nav()
        self.dev_empty.setVisible(not self.devices and not self.gamepads.pads()
                                  and not (self.isengard.status().detected))
        if self.current.startswith("pad:") and self.gamepads.pad(self.current[4:]) is None:
            self.go("all")
        else:
            self._mark_nav()

    # ======================================================== personalização
    def device_name(self, d: Device) -> str:
        return self.prefs.device_name(d.id, d.name)

    def device_icon(self, d: Device) -> str:
        return self.prefs.device_icon(d.id, default_icon(d.type_name))

    def device_meta_changed(self) -> None:
        for d in self.devices:
            it = self.nav_items.get(f"dev:{d.id}")
            if it:
                it.set_text(self.device_name(d))
                it.icon_name = self.device_icon(d)
                it.set_theme(self.palette)
        self.all_page.rebuild()
        self.canvas_page.refresh()

    def remember_color(self, color: str) -> None:
        self.prefs.add_recent(color)
        self.save_prefs()

    # ============================================================ navegação
    def go(self, key: str) -> None:
        if key.startswith("dev:"):
            dev = next((d for d in self.devices if f"dev:{d.id}" == key), None)
            if dev is None:
                key = "all"
            else:
                if self.device_page is not None:
                    if getattr(self.device_page, "ucal", None) is not None:
                        self.device_page.ucal.finish()
                    self.stack.removeWidget(self.device_page)
                    self.device_page.hide()
                    self.device_page.deleteLater()
                self.device_page = DevicePage(self, dev)
                self.theme_widget(self.device_page)
                self.stack.addWidget(self.device_page)
                self.stack.setCurrentWidget(self.device_page)
        if key.startswith("pad:"):
            if self.gamepads.pad(key[4:]) is None:
                key = "all"
            else:
                if self.pad_page is not None:
                    self.stack.removeWidget(self.pad_page)
                    self.pad_page.hide()
                    self.pad_page.deleteLater()
                from .gamepad_page import GamepadPage

                self.pad_page = GamepadPage(self, key[4:])
                self.theme_widget(self.pad_page)
                self.stack.addWidget(self.pad_page)
                self.stack.setCurrentWidget(self.pad_page)
        if key == "isengard" and not self.isengard.status().detected:
            key = "all"
        if key == "round5" and not self.round5.status().detected:
            key = "all"
        if not key.startswith(("dev:", "pad:")):
            self.stack.setCurrentWidget({"all": self.all_page, "canvas": self.canvas_page, "games": self.games_page,
                                         "fans": self.fans_page, "isengard": self.isengard_page,
                                         "round5": self.round5_page, "overlay": self.overlay_page,
                                         "profiles": self.profiles_page, "settings": self.settings_page}[key])
        self.current = key
        self._mark_nav()
        self.stack.currentWidget().refresh()

    def _mark_nav(self) -> None:
        for k, it in self.nav_items.items():
            it.setChecked(k == self.current)
            it.set_theme(self.palette)

    def pages_changed(self, source=None) -> None:
        w = self.stack.currentWidget()
        if w is not None:
            w.refresh(source)
        self._update_status()
        self._save_timer.start()

    # ========================================================= janela sem moldura
    def _apply_edges(self) -> None:
        m = 0 if self.isMaximized() else EDGE
        self.root.layout().setContentsMargins(m, m, m, m) if self.root.layout() else None

    def changeEvent(self, ev) -> None:
        super().changeEvent(ev)
        if ev.type() == QEvent.WindowStateChange:
            self._apply_edges()
            if hasattr(self, "titlebar"):
                self.titlebar.update_max()

    def _edges_at(self, pos: QPoint):
        if self.isMaximized():
            return Qt.Edges()
        r = self.root.rect()
        e = Qt.Edges()
        if pos.x() <= EDGE:
            e |= Qt.LeftEdge
        if pos.x() >= r.width() - EDGE:
            e |= Qt.RightEdge
        if pos.y() <= EDGE:
            e |= Qt.TopEdge
        if pos.y() >= r.height() - EDGE:
            e |= Qt.BottomEdge
        return e

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.root:
            if ev.type() == QEvent.MouseMove and not ev.buttons():
                e = self._edges_at(ev.position().toPoint())
                cursors = {Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor, Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
                           Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor, Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
                           Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor,
                           Qt.TopEdge: Qt.SizeVerCursor, Qt.BottomEdge: Qt.SizeVerCursor}
                self.root.setCursor(cursors.get(e, Qt.ArrowCursor))
            elif ev.type() == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                e = self._edges_at(ev.position().toPoint())
                if e and self.windowHandle():
                    self.windowHandle().startSystemResize(e)
                    return True
        return super().eventFilter(obj, ev)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if self.toast_box.isVisible():
            self.toast_box.place()

    # ================================================================ tema
    def theme_widget(self, root: QWidget) -> None:
        for w in [root] + root.findChildren(QWidget):
            if isinstance(w, ThemedWidget):
                w.set_theme(self.palette)

    def apply_theme(self) -> None:
        old = self.palette
        self.palette = p = themes.resolve(self.prefs.theme)
        app = QApplication.instance()
        app.setPalette(themes.qpalette(p))
        app.setStyleSheet(themes.stylesheet(p))
        if getattr(self, "_smooth_buttons", None) is None:
            from .smooth_buttons import SmoothButtons
            self._smooth_buttons = SmoothButtons(p, app)
            app.installEventFilter(self._smooth_buttons)
        self._smooth_buttons.set_palette(p)
        self.scan_btn.setIcon(make_icon("refresh", p.muted, 16))
        self.theme_widget(self.root)
        for it in self.nav_items.values():
            it.set_theme(p)
        self.toast_box.animate = not self.reduce_motion
        if old.name != p.name:  # menus e páginas usam ícones pintados com as cores do tema
            self.profiles_page.rebuild()
            self.all_page.rebuild()
            if self.current.startswith("dev:"):
                self.go(self.current)
        self._update_status()

    def _theme_menu(self) -> None:
        """Um clique alterna entre claro e escuro (o "igual ao Windows" continua nos Ajustes)."""
        self.set_theme_choice("light" if self.palette.dark else "dark")

    def set_theme_choice(self, choice: str) -> None:
        self.prefs.theme = choice
        self.save_prefs()
        self.apply_theme()
        self.settings_page.theme.set_value(choice)

    @property
    def reduce_motion(self) -> bool:
        rm = self.prefs.reduce_motion
        return themes.system_reduce_motion() if rm is None else rm

    def set_reduce_motion(self, on: bool) -> None:
        self.prefs.reduce_motion = on
        self.save_prefs()
        self.toast_box.animate = not on

    def save_prefs(self) -> None:
        try:
            self.prefs.save()
        except OSError as exc:
            self.toast(f"Não foi possível salvar as preferências: {exc}", "error")

    def _save_config(self) -> None:
        try:
            self.manager.save()
        except OSError as exc:
            self.toast(f"Não foi possível salvar a configuração: {exc}", "error")

    # ======================================================= notificações
    def toast(self, text: str, kind: str = "info") -> None:
        self.toast_box.show_message(text, kind)

    def _update_found(self, release, asked: bool) -> None:
        self.last_update_check = time.time()
        self.titlebar.bell.set_news(release is not None)
        if asked:
            if release is None:
                self.toast(f"Você já está na versão mais recente ({__version__})")
            else:
                self._open_notifications()

    def _open_notifications(self) -> None:
        panel = NotificationsPanel(self)
        panel.adjustSize()
        b = self.titlebar.bell
        panel.move(b.mapToGlobal(QPoint(b.width() - panel.width(), b.height() + 4)))
        panel.show()

    def openrgb_state(self) -> tuple[str, str]:
        status = self.manager.openrgb_status
        if status.startswith("procurando"):
            return "busy", status[0].upper() + status[1:]
        if status in ("indisponível", "desativado"):
            err = self.manager.openrgb_error
            return "error", "Detecção indisponível" + (f": {err}" if err else "")
        n = len(self.devices)
        return "ok", f"Conectado, {n} dispositivo{'s' if n != 1 else ''}"

    def _update_status(self) -> None:
        kind, text = self.openrgb_state()
        p = self.palette
        color = {"ok": p.ok, "busy": p.warn, "error": p.error}[kind]
        shape = {"ok": "●", "busy": "◐", "error": "▲"}[kind]
        title, _, detail = text.partition(", ")
        self.status.setText(f"<table><tr><td valign='middle'><span style='color:{color}; font-size:16px'>{shape}</span>&nbsp;&nbsp;</td>"
                            f"<td><span style='color:{p.text}; font-size:14px'>{title}</span><br>"
                            f"<span style='color:{p.muted}; font-size:12px'>{detail}</span></td></tr></table>")
        self.status.setToolTip(text)
        self.status.setStyleSheet(f"QLabel {{ background: {p.tint(.14, color)}; border: 1px solid {p.tint(.6, color)};"
                                  f" border-radius: 12px; padding: 8px 10px; }}")
        for d in self.devices:
            it = self.nav_items.get(f"dev:{d.id}")
            if it:
                err = self.device_errors.get(d.id)
                it.err.setText("▲" if err else "")
                it.err.setToolTip(err or "")

    # ========================================================= dispositivos
    def scan(self, rescan: bool = False) -> None:
        if self.scanning:
            self._rescan_again = bool(self._rescan_again) or rescan
            return
        self.scanning = True
        self.scan_btn.setEnabled(False)
        self._update_status()
        manager = self.manager

        def job():
            devices = manager.scan(rescan=rescan)
            manager.apply_all()
            return list(devices)

        self.worker.submit(job, self._scan_done)

    def _scan_done(self, devices, exc) -> None:
        self.scanning = False
        self.scan_btn.setEnabled(True)
        if exc is not None:
            self.toast(f"Falha ao procurar dispositivos: {exc}", "error")
            devices = list(self.manager.devices)
        self.devices = devices or []
        log.info("dispositivos: %s", [d.name for d in self.devices] or "nenhum")
        ids = {d.id for d in self.devices}
        self.device_errors = {k: v for k, v in self.device_errors.items() if k in ids}
        self.frames = {k: v for k, v in self.frames.items() if k in ids}
        self._rebuild_device_nav()
        self.all_page.rebuild()
        self.canvas_page.rebuild()
        self.profiles_page.rebuild()
        if self.current.startswith("dev:"):
            self.go(self.current)  # recria com o objeto novo (ou volta para Todos se sumiu)
        self._update_status()
        if getattr(self.manager, "corsair_conflict", False):
            self.restart_bar.need_restart("Os aparelhos Corsair ainda estão abertos pelo núcleo do OpenRGB e ele briga "
                                          "com o iCUE (as fans não acendem). Reinicie o Syntra para o iCUE assumir.")
        if self._rescan_again is not None:
            again, self._rescan_again = self._rescan_again, None
            self.scan(rescan=again)

    def included_devices(self) -> list[Device]:
        """Os que seguem "Todos": marcados e não liberados para o software do fabricante."""
        return [d for d in self.devices if d.id not in self.prefs.all_excluded
                and not self.manager.settings(d).released]

    def set_included(self, dev_id: str, on: bool) -> None:
        ex = set(self.prefs.all_excluded)
        ex.discard(dev_id) if on else ex.add(dev_id)
        self.prefs.all_excluded = sorted(ex)
        self.save_prefs()

    def apply_to_all(self, final: bool) -> None:
        """Copia o efeito de "Todos" para cada dispositivo incluído (as saídas próprias ficam)."""
        g = self.manager.config.global_settings
        targets = self.included_devices()
        for d in targets:
            s = self.manager.settings(d)
            s.mode, s.colors, s.speed, s.brightness = g.mode, list(g.colors), g.speed, g.brightness
        if norm_mode(g.mode) != "sw:off":
            self.lights_on = True
        self.request_apply(targets, "all", final, quiet=True)

    def request_apply(self, devices: list[Device], key: str, final: bool, what: str = "", quiet: bool = False) -> None:
        """Aplica com frequência limitada durante arrastes; o valor final sempre é enviado."""
        ids = [d.id for d in devices]
        fn = lambda: self._submit_apply(ids, "" if quiet or not final else what)
        if final:
            self.throttle.flush(key, fn)
        else:
            self.throttle.call(key, fn)
        self.current_profile = None
        self._save_timer.start()

    def _submit_apply(self, ids: list[str], what: str) -> None:
        manager = self.manager

        def job():
            by_id = {d.id: d for d in manager.devices}
            ok, failed = [], []
            for dev_id in ids:
                d = by_id.get(dev_id)
                if d is None:
                    continue
                try:
                    manager.apply(d)
                    ok.append(d)
                except Exception as e:  # falha parcial: segue com os outros
                    failed.append((d, str(e) or e.__class__.__name__))
            return ok, failed

        def done(result, exc) -> None:
            if exc is not None:
                self.toast(f"Falha ao aplicar: {exc}", "error")
                return
            ok, failed = result
            changed = any(d.id in self.device_errors for d in ok) or bool(failed)
            for d in ok:
                self.device_errors.pop(d.id, None)
            for d, err in failed:
                self.device_errors[d.id] = err
            if failed:
                names = "; ".join(f"{self.device_name(d)}: {e}" for d, e in failed)
                self.toast((f"Aplicado em {len(ok)} de {len(ok) + len(failed)}. " if ok else "Não foi possível aplicar. ") + names,
                           "error")
            elif what:
                self.toast(what)
            if changed:
                self.pages_changed()

        self.worker.submit(job, done)

    def resize_zones(self, device: Device, sizes: dict[int, int]) -> None:
        manager, dev_id = self.manager, device.id

        def job():
            d = next((x for x in manager.devices if x.id == dev_id), None)
            if d is None:
                raise RuntimeError("o dispositivo foi desconectado")
            manager.resize_zones(d, sizes)
            manager.save()
            return d

        def done(d, exc) -> None:
            if exc is not None:
                self.toast(f"Não foi possível mudar a quantidade de LEDs: {exc}", "error")
                return
            self.toast(f"LEDs atualizados em {self.device_name(d)}")

        self.worker.submit(job, done)

    def toggle_device_power(self, device: Device) -> None:
        """Apaga só este dispositivo (sai do "Todos" para não religar sozinho); de novo, volta como estava."""
        s = self.manager.settings(device)
        if norm_mode(s.mode) == "sw:off":
            s.mode = self.last_mode.pop(device.id, "sw:static")
            self.set_included(device.id, True)
            self.toast(f"{self.device_name(device)} ligado")
        else:
            self.last_mode[device.id] = s.mode
            s.mode = "sw:off"
            self.set_included(device.id, False)
            self.toast(f"{self.device_name(device)} desligado")
        self.request_apply([device], f"power:{device.id}", final=True, quiet=True)
        self._save_timer.start()
        self.all_page.rebuild()

    def move_zone(self, device: Device, i: int, j: int) -> None:
        """Troca a ordem de duas saídas; pisca a que mudou de lugar para conferir na hora."""
        self.manager.move_zone(device, i, j)
        self._save_timer.start()
        self.canvas_page.rebuild()
        self.go(f"dev:{device.id}")
        self.identify(device, j)

    def identify(self, device: Device, zone: int | None = None) -> None:
        """Pisca o dispositivo (ou uma saída) para identificar; depois volta ao efeito de antes."""
        self.manager.identify(device, zone)
        if zone is None:
            self.toast(f"Piscando: {self.device_name(device)}")
        else:
            name = self.prefs.zone_meta(device.id, zone).get("name") or device.zones[zone].name
            self.toast(f"Piscando a saída {zone + 1}: {name}")

    def toggle_lights(self) -> None:
        """Apaga ou acende tudo, lembrando o efeito de cada dispositivo."""
        turning_off = self.lights_on
        for d in self.devices:
            s = self.manager.settings(d)
            if turning_off:
                if norm_mode(s.mode) != "sw:off":
                    self.last_mode[d.id] = s.mode
                s.mode = "sw:off"
            else:
                s.mode = self.last_mode.pop(d.id, s.mode if norm_mode(s.mode) != "sw:off" else "sw:static")
        self.lights_on = not turning_off
        self.request_apply(list(self.devices), "lights", True, "Luzes apagadas" if turning_off else "Luzes acesas")
        self.pages_changed()

    # ================================================================ perfis
    def create_profile(self) -> None:
        if not self.devices:
            self.toast("Conecte um dispositivo antes de salvar um perfil.", "error")
            return
        name = NameDialog.ask(self, "Salvar perfil", "Nome do perfil", self.profiles.unique_name("Meu perfil"), "Salvar perfil")
        if name:
            p = self.profiles.create(name, self.manager)
            self.current_profile = p.id
            self.profiles_changed(f"Perfil {p.name} salvo")

    def apply_profile(self, profile) -> None:
        manager = self.manager

        def job():
            report = ProfileStore.apply(profile, manager)
            manager.save()
            return report

        def done(report, exc) -> None:
            if exc is not None:
                self.toast(f"Falha ao aplicar o perfil: {exc}", "error")
                return
            n = len(report.applied)
            parts = [f"Perfil {profile.name} aplicado em {n} dispositivo{'s' if n != 1 else ''}"]
            if report.missing:
                parts.append("ausentes: " + ", ".join(report.missing))
            for name, err in report.failed:
                d = next((x for x in self.devices if x.name == name), None)
                if d:
                    self.device_errors[d.id] = err
            if report.failed:
                parts.append("falhou em " + "; ".join(f"{n}: {e}" for n, e in report.failed))
            self.current_profile = profile.id
            self.lights_on = True
            self.toast(". ".join(parts), "error" if report.failed or not report.applied else "info")
            self.profiles_page.rebuild()
            self.all_page.refresh()
            if self.current.startswith("dev:"):
                self.go(self.current)

        self.worker.submit(job, done)

    def profiles_changed(self, message: str) -> None:
        self.profiles_page.rebuild()
        self.toast(message)

    # =================================================================== app
    def relaunch_as_admin(self) -> None:
        from .. import elevation

        server = getattr(self, "instance_server", None)
        if server:
            server.close()
        if elevation.relaunch_as_admin(["--minimized"] if not self.isVisible() else []):
            self.quit()
        else:
            if server:
                server.listen(INSTANCE_KEY)
            self.toast("A permissão de administrador não foi concedida.", "error")

    def open_log_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_dir())))

    def set_autostart_mode(self, mode: str) -> None:
        """Muda o jeito de abrir com o Windows (pode pedir o UAC; roda fora da interface)."""

        def done(_r, exc) -> None:
            if exc is not None:
                self.toast(f"Não foi possível mudar a inicialização: {exc}", "error")
            else:
                self.toast({"off": "O Syntra Studio não vai mais abrir com o Windows",
                            "normal": "O Syntra Studio vai abrir com o Windows, na bandeja",
                            "admin": "O Syntra Studio vai abrir com o Windows como administrador"}[mode])
            box = getattr(self.settings_page, "autostart", None)
            if box is not None:
                box.set_value(autostart.mode())

        self.worker.submit(lambda: autostart.set_mode(mode), done)

    def set_autostart(self, on: bool) -> None:
        try:
            autostart.set_enabled(on)
            self.toast("O Syntra Studio vai abrir com o Windows" if on else "O Syntra Studio não vai mais abrir com o Windows")
        except OSError as exc:
            self.toast(f"Não foi possível mudar a inicialização: {exc}", "error")

    def set_check_updates(self, on: bool) -> None:
        self.manager.config.check_updates = on
        self._save_config()

    # ================================================================ timers
    def _tick(self) -> None:
        if not self.isVisible() or self.isMinimized():
            return
        if self.reduce_motion:
            self._slow = (getattr(self, "_slow", 0) + 1) % 12
            if self._slow:
                return
            t = 0.0
        else:
            t = time.monotonic() - self._t0
        for d in self.devices:
            st = self._states.setdefault(d.id, EffectState())
            # aparelho que grava a luz na memória mostra a mesma "foto" parada que recebe
            tt = 0.0 if getattr(d, "static_only", False) else t
            self.frames[d.id] = preview_frame(self.manager.settings(d), d, tt, st, self.manager.canvas)
        all_cols = []
        for d in self.included_devices():
            fr = self.frames.get(d.id, {})
            all_cols += [c for zi in sorted(fr) for c in fr[zi]][:40]
        for d in self.devices:
            it = self.nav_items.get(f"dev:{d.id}")
            fr = self.frames.get(d.id)
            if it and self.manager.settings(d).released:
                it.set_live(None)  # liberado para o software do fabricante: ícone apagado
                it.setToolTip(f"{self.device_name(d)}: com o software do fabricante")
            elif it and fr:
                it.set_live(vivid([c for zi in sorted(fr) for c in fr[zi]]))
        inc = self.included_devices()
        if inc:  # "Todos" passa pela cor de cada dispositivo incluído
            d = inc[int(time.monotonic() / 1.5) % len(inc)]
            fr = self.frames.get(d.id, {})
            self.all_item.set_live(vivid([c for zi in sorted(fr) for c in fr[zi]]))
        w = self.stack.currentWidget()
        if w is not None:
            w.tick()

    def _update_isengard_nav(self) -> None:
        status = self.isengard.status()
        self.isengard_item.setVisible(status.detected)
        self.isengard_item.setToolTip(
            f"{status.port} · CH340 (VID 1A86, PID 7523)" if status.detected else ""
        )
        round5 = self.round5.status()
        self.round5_item.setVisible(round5.detected)
        self.round5_item.setToolTip(
            f"{round5.port} · {round5.model} · {round5.width} × {round5.height}"
            if round5.detected else ""
        )
        self.dev_empty.setVisible(not self.devices and not status.detected and not round5.detected)
        if self.current == "isengard" and not status.detected:
            self.go("all")
        if self.current == "round5" and not round5.detected:
            self.go("all")

    def _watch_state(self) -> None:
        self._update_isengard_nav()
        if self.manager.errors:
            msg = self.manager.errors.pop(0)
            name, _, err = msg.partition(": ")
            d = next((x for x in self.devices if x.name == name), None)
            if d:
                self.device_errors[d.id] = err
                msg = f"{self.device_name(d)}: {err}"
            self.toast(msg, "error")
            self.pages_changed()
        if not self.scanning and self.manager.openrgb_list_changed():
            log.info("OpenRGB terminou a detecção; atualizando a lista")
            self.scan()
        self._update_status()
        self._watch_games()
        self._watch_conflicts()
        self._watch_icue()
        if self.stack.currentWidget() is self.settings_page:
            self.settings_page.refresh()
        elif self.stack.currentWidget() is self.games_page:
            self.games_page.refresh()

    def _watch_icue(self) -> None:
        """A cada 5 s: se o iCUE abriu (ou reabriu) e os aparelhos dele não estão na lista, procura de novo."""
        if not getattr(self.manager.config, "icue_enabled", False) or self.scanning:
            return
        self._icue_tick = (getattr(self, "_icue_tick", 0) + 1) % 5
        if self._icue_tick:
            return
        from ..games import running_processes

        up = "icue.exe" in running_processes()
        was, self._icue_up = getattr(self, "_icue_up", up), up
        if up and not was and not any(getattr(d, "kind", "") == "icue" for d in self.devices):
            log.info("iCUE abriu: procurando os aparelhos Corsair")
            QTimer.singleShot(4000, self.scan)  # dá tempo do iCUE ligar o SDK

    def _watch_conflicts(self, force: bool = False) -> None:
        """A cada 3 s, vê se iCUE, Synapse e afins estão abertos."""
        self._conflict_tick = getattr(self, "_conflict_tick", 0) + 1
        if not force and self._conflict_tick % 3:
            return
        from .. import conflicts
        from ..games import running_processes

        try:
            found = conflicts.running(running_processes())
            if self.manager.config.icue_enabled:  # com o iCUE SDK ligado, o iCUE precisa ficar aberto
                found = [f for f in found if f[0] != "iCUE"]
            self.conflict_bar.update_found(found)
        except Exception as exc:
            log.debug("verificação de programas em conflito falhou: %s", exc)

    def _watch_games(self) -> None:
        """Jogo que acabou de abrir e tem um perfil vinculado: aplica o perfil."""
        running = self.games.snapshot().running
        for gid in running - self._games_seen:
            pid = self.games.profile_for(gid)
            prof = self.profiles.get(pid) if pid else None
            if prof is not None:
                self.apply_profile(prof)
                self.toast(f"Perfil \"{prof.name}\" aplicado para o jogo")
        self._games_seen = running

    # =============================================================== bandeja
    def _setup_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("Syntra Studio")
        menu = QMenu()
        menu.addAction("Abrir", self._show)
        menu.addAction("Apagar ou acender tudo", self.toggle_lights)
        menu.addSeparator()
        menu.addAction("Sair", self.quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self._show() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def _show(self) -> None:
        self.showMaximized()
        self.activateWindow()
        self.raise_()

    def _check_pawnio(self) -> None:
        from .. import drivers

        if drivers.pawnio_installed():
            self.driver_bar.hide()
            return
        self.driver_bar.show_action(
            "O driver PawnIO não está instalado: sem ele, a memória RAM e partes da placa-mãe não acendem e alguns "
            "sensores e fans não aparecem.", "Instalar o PawnIO", self._install_pawnio)

    def _install_pawnio(self) -> None:
        from .. import drivers

        self.driver_bar.text.setText("⚠ Instalando o PawnIO (pacote oficial pelo winget)…")
        for b in self.driver_bar.buttons:
            b.setEnabled(False)

        def done(res, exc):
            ok, msg = res if exc is None else (False, str(exc))
            if ok:
                self.driver_bar.hide()
                self.restart_bar.need_restart(msg)
            else:
                self.toast(f"Não deu para instalar o PawnIO: {msg}", "error")
                self._check_pawnio()
        self.worker.submit(drivers.install_pawnio, done)

    def restart_app(self) -> None:
        """Fecha e abre de novo (com a mesma elevação), esperando esta instância sair."""
        import subprocess
        import sys

        exe = sys.executable.replace("'", "''")
        extra = "" if getattr(sys, "frozen", False) else " -ArgumentList '-m','syntra_studio'"
        cmd = f"Start-Sleep -Seconds 3; Start-Process -FilePath '{exe}'{extra}"
        try:
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", cmd],
                             creationflags=0x08000000)
        except OSError as exc:
            self.toast(f"Não foi possível reiniciar: {exc}", "error")
            return
        self.quit()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, ev) -> None:
        if self.tray and not self._quitting:
            ev.ignore()
            self.hide()
            self.tray.showMessage("Syntra Studio", "Continua na bandeja para manter os efeitos. Para sair, use o ícone da bandeja.",
                                  QSystemTrayIcon.Information, 3000)
            return
        self._save_config()
        self.canvas_feed.stop()
        self.games.stop()
        self.isengard.stop()
        self.gamepads.stop()
        self.round5_page.shutdown()   # para o vídeo (FFmpeg) antes de o Qt destruir a janela
        self.round5.stop()
        self.overlay.shutdown()
        self.ult_watch.stop()
        self.fans.stop()  # devolve as fans para a placa-mãe/GPU antes de sair
        self.worker.shutdown()
        self.manager.shutdown()
        ev.accept()
        QApplication.quit()


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            config_dir() / "syntra-studio.log", maxBytes=512_000, backupCount=1, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    _enable_crash_log()


_crash_log = None  # mantém o arquivo aberto: o faulthandler escreve nele no crash


def _enable_crash_log() -> None:
    """Grava a pilha Python de crashes nativos (access violation em Qt/FFmpeg/driver).

    O app empacotado não tem console, então sem isso um crash fechava o Syntra
    sem deixar nada no log.
    """
    global _crash_log
    try:
        path = config_dir() / "syntra-studio-crash.log"
        mode = "w" if path.exists() and path.stat().st_size > 1_000_000 else "a"
        _crash_log = open(path, mode, encoding="utf-8")
        _crash_log.write(f"\n--- Syntra Studio {__version__} iniciado em {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        _crash_log.flush()
        faulthandler.enable(_crash_log, all_threads=True)
    except (OSError, RuntimeError, ValueError):
        log.debug("Não foi possível ativar o registro de crashes.", exc_info=True)


def configure_video_decoding() -> None:
    """Decodifica vídeo (ROUND5/Canvas) na CPU.

    Os quadros sempre viram QImage na CPU (``QVideoFrame.toImage``) para o LCD
    de 480x480 ou para amostrar cores. Com decodificação por hardware (D3D11),
    cada quadro exige cópia GPU→CPU síncrona na thread da interface, um caminho
    que depende do driver de vídeo e pode travar a janela. Respeita um valor
    já definido pelo usuário. Precisa rodar antes do primeiro QMediaPlayer.
    """
    # "," = lista vazia de backends de hardware (documentação do Qt Multimedia).
    os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", ",")


def _notify_running_instance() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def _listen_for_instances(win: "MainWindow") -> QLocalServer | None:
    server = QLocalServer(win)
    QLocalServer.removeServer(INSTANCE_KEY)
    if not server.listen(INSTANCE_KEY):
        return None

    def on_connection() -> None:
        conn = server.nextPendingConnection()
        if conn:
            conn.readyRead.connect(lambda: (conn.readAll(), win._show()))
            conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(on_connection)
    return server


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="syntra-studio")
    p.add_argument("--minimized", action="store_true", help="inicia escondido na bandeja")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--after-restart", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if args.after_restart:
        time.sleep(2)
    _setup_logging(args.verbose)

    log.info("Syntra Studio %s iniciando", __version__)
    configure_video_decoding()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Syntra Studio")
    app.setApplicationDisplayName("Syntra Studio")
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())

    if _notify_running_instance():
        return 0

    manager = Manager()
    win = MainWindow(manager)
    manager.start()
    win.fans.start()
    win.isengard.start()
    win.gamepads.start()
    win.round5.start()
    win.canvas_feed.apply()
    if not (args.minimized and win.tray):
        win.showMaximized()  # abre expandido, como o botão de maximizar
    win.scan()
    server = _listen_for_instances(win)
    win.instance_server = server
    if manager.config.check_updates:
        QTimer.singleShot(4000, lambda: win.updates.check(silent=True))
    try:
        rc = app.exec()
        if server:
            server.close()
        return rc
    except Exception as exc:  # pragma: no cover
        QMessageBox.critical(None, "Syntra Studio", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
