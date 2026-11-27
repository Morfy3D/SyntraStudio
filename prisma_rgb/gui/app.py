"""Interface gráfica do Prisma RGB (PySide6)."""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
import time
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, autostart
from ..color import RGB
from ..config import config_dir
from ..devices.base import Device, Zone
from ..devices.nollie import NollieController
from ..devices.openrgb import OpenRGBDevice
from ..effects import EFFECTS_BY_ID, EffectState, render
from ..manager import Manager, mode_options
from .update_ui import UpdateController

log = logging.getLogger("prisma_rgb")

ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
INSTANCE_KEY = "prisma-rgb-single-instance"

STYLE = """
* { font-family: 'Segoe UI', 'Inter', 'Noto Sans', sans-serif; font-size: 13px; color: #e6e6ef; }
QMainWindow, QWidget#root, QWidget#panel { background: #14141c; }
QListWidget { background: #1c1c27; border: none; border-radius: 10px; padding: 6px; }
QListWidget::item { padding: 10px; border-radius: 8px; }
QListWidget::item:selected { background: #2d2d44; color: #ffffff; }
QFrame#card { background: #1c1c27; border-radius: 12px; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#subtitle { color: #8c8ca3; }
QLabel#section { font-size: 11px; font-weight: 700; color: #8c8ca3; letter-spacing: 1px; }
QComboBox, QSpinBox { background: #252534; border: 1px solid #33334a; border-radius: 6px; padding: 6px 8px; }
QComboBox QAbstractItemView { background: #252534; selection-background-color: #3b3b5c; }
QPushButton { background: #2d2d44; border: none; border-radius: 6px; padding: 8px 14px; }
QPushButton:hover { background: #3b3b5c; }
QPushButton#primary { background: #6c5ce7; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #7d6ff0; }
QSlider::groove:horizontal { height: 4px; background: #33334a; border-radius: 2px; }
QSlider::handle:horizontal { background: #a29bfe; width: 14px; margin: -6px 0; border-radius: 7px; }
QSlider::sub-page:horizontal { background: #6c5ce7; border-radius: 2px; }
QScrollArea { border: none; background: transparent; }
QStatusBar { color: #8c8ca3; }
"""


def qcolor(c: RGB) -> QColor:
    return QColor(c.r, c.g, c.b)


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


def approximate_effect(name: str, has_colors: bool) -> str:
    """Efeito em software parecido com um modo de hardware, só para a prévia."""
    n = name.lower()
    for keys, eff in (
        (("off", "deslig"), "off"),
        (("breath", "respira", "pulse"), "breathing"),
        (("star", "twinkle", "sparkle"), "starlight"),
        (("spectrum", "cycle", "ciclo", "espectro"), "spectrum"),
        (("wave", "onda", "rainbow", "arco", "marquee", "chase"), "rainbow"),
        (("static", "estático", "direct", "reativo", "reactive"), "static"),
    ):
        if any(k in n for k in keys):
            return eff
    return "static" if has_colors else "rainbow"


class ColorButton(QPushButton):
    changed = Signal(str)

    def __init__(self, color: str = "#ffffff") -> None:
        super().__init__()
        self.setFixedSize(QSize(44, 32))
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._pick)
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self.color = color
        self.setStyleSheet(f"background: {color}; border: 2px solid #33334a; border-radius: 6px;")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.color), self, "Escolher cor")
        if c.isValid():
            self.set_color(c.name())
            self.changed.emit(c.name())


class LedView(QWidget):
    """Desenha os LEDs de uma zona; em matriz (teclado) permite pintar com o mouse."""

    painted = Signal(int)  # índice do LED

    def __init__(self, zone: Zone) -> None:
        super().__init__()
        self.zone = zone
        self.colors: list[RGB] = []
        self.paint_enabled = False
        self.setMouseTracking(False)
        if zone.matrix:
            self.setMinimumHeight(zone.matrix[0] * 34 + 8)
        else:
            self.setFixedHeight(22)

    def _cells(self):
        n = self.zone.led_count
        if self.zone.matrix:
            rows, cols = self.zone.matrix
            w = (self.width() - 8) / cols
            h = (self.height() - 8) / rows
            for i in range(n):
                r, c = divmod(i, cols)
                yield i, QRectF(4 + c * w + 2, 4 + r * h + 2, w - 4, h - 4)
        else:
            w = (self.width() - 4) / max(1, n)
            for i in range(n):
                yield i, QRectF(2 + i * w, 3, max(1.0, w - 1), 16)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        labels = self.zone.labels
        for i, rect in self._cells():
            if self.zone.matrix and labels and i < len(labels) and not labels[i]:
                continue  # posição sem tecla
            c = self.colors[i] if i < len(self.colors) else RGB(0, 0, 0)
            p.setPen(QColor("#33334a"))
            p.setBrush(qcolor(c))
            p.drawRoundedRect(rect, 4, 4)
            if self.zone.matrix and labels and i < len(labels):
                lum = 0.299 * c.r + 0.587 * c.g + 0.114 * c.b
                p.setPen(QColor("#000000" if lum > 140 else "#d0d0e0"))
                f = p.font()
                f.setPointSizeF(7)
                p.setFont(f)
                p.drawText(rect, Qt.AlignCenter, labels[i])
        p.end()

    def _hit(self, pos) -> int | None:
        for i, rect in self._cells():
            if rect.contains(pos):
                return i
        return None

    def mousePressEvent(self, ev) -> None:
        self._paint_at(ev.position())

    def mouseMoveEvent(self, ev) -> None:
        if ev.buttons() & Qt.LeftButton:
            self._paint_at(ev.position())

    def _paint_at(self, pos) -> None:
        if not self.paint_enabled:
            return
        i = self._hit(pos)
        if i is not None:
            self.painted.emit(i)


class DevicePanel(QWidget):
    """Painel de controles de um dispositivo."""

    def __init__(self, window: "MainWindow", device: Device) -> None:
        super().__init__()
        self.window = window
        self.manager = window.manager
        self.device = device
        self.state = EffectState()
        self._building = True

        s = self.manager.settings(device)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        title = QLabel(device.name)
        title.setObjectName("title")
        via = " · via OpenRGB" if isinstance(device, OpenRGBDevice) else ""
        sub = QLabel(f"{device.type_name}{via}")
        sub.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(sub)

        # --- Efeito ---
        card = self._card(root, "EFEITO")
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        card.addLayout(form)

        self.mode = QComboBox()
        for mid, name in mode_options(device):
            self.mode.addItem(name, mid)
        idx = self.mode.findData(s.mode)
        self.mode.setCurrentIndex(max(0, idx))
        self.mode.currentIndexChanged.connect(self._changed)
        form.addRow("Modo", self.mode)

        colors_row = QHBoxLayout()
        cs = (s.colors + ["#ffffff", "#000000"])[:2]
        self.color_btns = [ColorButton(cs[0]), ColorButton(cs[1])]
        for b in self.color_btns:
            b.changed.connect(lambda *_: self._changed())
            colors_row.addWidget(b)
        colors_row.addStretch()
        self.colors_label = QLabel("Cores")
        form.addRow(self.colors_label, colors_row)

        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(1, 40)
        self.speed.setValue(round(s.speed * 10))
        self.speed.valueChanged.connect(self._changed)
        self.speed_label = QLabel("Velocidade")
        form.addRow(self.speed_label, self.speed)

        self.brightness = QSlider(Qt.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.setValue(round(s.brightness * 100))
        self.brightness.valueChanged.connect(self._changed)
        self.brightness_label = QLabel("Brilho")
        form.addRow(self.brightness_label, self.brightness)

        self.direction = QComboBox()
        self.direction.addItem("Esquerda → direita", 1)
        self.direction.addItem("Direita → esquerda", 2)
        self.direction.setCurrentIndex(0 if s.direction != 2 else 1)
        self.direction.currentIndexChanged.connect(self._changed)
        self.direction_label = QLabel("Direção")
        form.addRow(self.direction_label, self.direction)

        # --- Prévia ---
        prev = self._card(root, "PRÉVIA")
        self.hint = QLabel("Clique e arraste nas teclas para pintar com a cor 1.")
        self.hint.setObjectName("subtitle")
        prev.addWidget(self.hint)
        self.views: list[LedView] = []
        for zi, zone in enumerate(device.zones):
            if zone.led_count == 0:
                continue
            if not zone.matrix:
                lbl = QLabel(f"{zone.name} · {zone.led_count} LEDs")
                lbl.setObjectName("subtitle")
                prev.addWidget(lbl)
            v = LedView(zone)
            v.painted.connect(lambda i, zi=zi: self._paint(zi, i))
            v.setProperty("zone_idx", zi)
            self.views.append(v)
            prev.addWidget(v)
        if not self.views:
            empty = QLabel("Nenhum LED configurado. Defina quantos LEDs há em cada porta abaixo.")
            empty.setObjectName("subtitle")
            empty.setWordWrap(True)
            prev.addWidget(empty)
        if device.zones and device.zones[0].matrix:
            row = QHBoxLayout()
            fill = QPushButton("Preencher tudo com a cor 1")
            fill.clicked.connect(self._fill)
            clear = QPushButton("Limpar")
            clear.clicked.connect(self._clear)
            row.addWidget(fill)
            row.addWidget(clear)
            row.addStretch()
            prev.addLayout(row)

        # --- Zonas configuráveis (portas da Nollie, headers ARGB via OpenRGB) ---
        resizable = device.resizable_zones()
        if resizable:
            ports = self._card(root, "PORTAS ARGB" if isinstance(device, NollieController) else "ZONAS CONFIGURÁVEIS")
            text = (
                "A Nollie não detecta quantos LEDs estão ligados. Informe a quantidade em cada porta."
                if isinstance(device, NollieController)
                else "Informe quantos LEDs estão ligados em cada conector ARGB (ex.: fitas e fans)."
            )
            info = QLabel(text)
            info.setObjectName("subtitle")
            info.setWordWrap(True)
            ports.addWidget(info)
            grid = QGridLayout()
            self.port_spins: list[tuple[int, QSpinBox]] = []
            for n, (zi, lo, hi) in enumerate(resizable):
                sp = QSpinBox()
                sp.setRange(lo, hi)
                sp.setValue(device.zones[zi].led_count)
                sp.setToolTip(f"{lo} a {hi} LEDs")
                self.port_spins.append((zi, sp))
                r, c = divmod(n, 4 if len(resizable) > 2 else 2)
                grid.addWidget(QLabel(device.zones[zi].name), r, c * 2)
                grid.addWidget(sp, r, c * 2 + 1)
            ports.addLayout(grid)
            apply_btn = QPushButton("Aplicar")
            apply_btn.setObjectName("primary")
            apply_btn.clicked.connect(self._apply_ports)
            ports.addWidget(apply_btn, alignment=Qt.AlignLeft)

        root.addStretch()
        self._building = False
        self._update_visibility()

    def _card(self, parent: QVBoxLayout, title: str) -> QVBoxLayout:
        frame = QFrame()
        frame.setObjectName("card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(18, 14, 18, 18)
        lay.setSpacing(10)
        t = QLabel(title)
        t.setObjectName("section")
        lay.addWidget(t)
        parent.addWidget(frame)
        return lay

    # -- estado ------------------------------------------------------------
    def _hw_effect(self):
        mid = self.mode.currentData() or "sw:static"
        kind, _, eff = mid.partition(":")
        return {e.id: e for e in self.device.hardware_effects()}.get(eff) if kind == "hw" else None

    def _mode_info(self) -> tuple[str, str, int, bool, bool]:
        """(tipo, efeito, nº de cores, tem velocidade, tem direção)"""
        mid = self.mode.currentData() or "sw:static"
        kind, _, eff = mid.partition(":")
        hw = self._hw_effect()
        if hw:
            return kind, eff, hw.colors, hw.has_speed, hw.has_direction
        info = EFFECTS_BY_ID.get(eff)
        return kind, eff, (info.colors if info else 1), bool(info and info.animated), False

    def _update_visibility(self) -> None:
        kind, eff, ncolors, has_speed, has_dir = self._mode_info()
        hw = self._hw_effect()
        show_brightness = hw is None or hw.has_brightness
        self.brightness.setVisible(show_brightness)
        self.brightness_label.setVisible(show_brightness)
        for i, b in enumerate(self.color_btns):
            b.setVisible(i < ncolors)
        self.colors_label.setVisible(ncolors > 0)
        self.speed.setVisible(has_speed)
        self.speed_label.setVisible(has_speed)
        self.direction.setVisible(has_dir)
        self.direction_label.setVisible(has_dir)
        painting = kind == "sw" and eff == "custom"
        self.hint.setVisible(painting)
        for v in self.views:
            v.paint_enabled = painting and bool(v.zone.matrix)

    def _changed(self, *_args) -> None:
        if self._building:
            return
        s = self.manager.settings(self.device)
        s.mode = self.mode.currentData()
        s.colors = [b.color for b in self.color_btns]
        s.speed = self.speed.value() / 10
        s.brightness = self.brightness.value() / 100
        s.direction = self.direction.currentData()
        self._update_visibility()
        self.window.apply_device(self.device)

    def _custom(self) -> list[str]:
        s = self.manager.settings(self.device)
        n = sum(z.led_count for z in self.device.zones[:1])
        if len(s.custom) < n:
            s.custom = s.custom + ["#000000"] * (n - len(s.custom))
        return s.custom

    def _paint(self, zone_idx: int, led: int) -> None:
        if zone_idx != 0:
            return
        custom = self._custom()
        color = self.color_btns[0].color
        if custom[led] != color:
            custom[led] = color
            self.window.apply_device(self.device, delay_ms=30)

    def _fill(self) -> None:
        s = self.manager.settings(self.device)
        s.custom = [self.color_btns[0].color] * len(self._custom())
        if self.mode.currentData() != "sw:custom":
            self.mode.setCurrentIndex(self.mode.findData("sw:custom"))
        self.window.apply_device(self.device)

    def _clear(self) -> None:
        s = self.manager.settings(self.device)
        s.custom = ["#000000"] * len(self._custom())
        self.window.apply_device(self.device)

    def _apply_ports(self) -> None:
        sizes = {zi: sp.value() for zi, sp in self.port_spins}
        try:
            self.manager.resize_zones(self.device, sizes)
        except Exception as exc:
            QMessageBox.warning(self, "Prisma RGB", f"Não foi possível alterar as zonas: {exc}")
            return
        self.manager.save()
        self.window.rebuild_panel()

    # -- prévia ------------------------------------------------------------
    def refresh_preview(self, t: float) -> None:
        s = self.manager.settings(self.device)
        kind, eff, *_ = self._mode_info()
        colors = [RGB.from_hex(c) for c in s.colors]
        for v in self.views:
            zi = v.property("zone_idx")
            if kind == "hw":
                # não dá para ler o efeito do firmware; mostra uma aproximação pelo nome
                hw = self._hw_effect()
                eff_sw = approximate_effect(hw.name if hw else eff, bool(hw and hw.colors))
            else:
                eff_sw = eff
            custom = [RGB.from_hex(c) for c in s.custom] if eff_sw == "custom" else None
            v.colors = render(eff_sw, zi, v.zone, t, colors, s.speed, max(0.15, s.brightness), custom, self.state)
            v.update()


class MainWindow(QMainWindow):
    def __init__(self, manager: Manager, demo: bool = False) -> None:
        super().__init__()
        self.manager = manager
        self.demo = demo
        self.setWindowTitle("Prisma RGB")
        self.setWindowIcon(app_icon())
        self.resize(1180, 760)
        self.panel: DevicePanel | None = None
        self._t0 = time.monotonic()
        self._quitting = False

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(16)

        side = QVBoxLayout()
        brand_row = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(32, 32))
        brand = QLabel("Prisma RGB")
        brand.setObjectName("title")
        brand_row.addWidget(logo)
        brand_row.addWidget(brand)
        brand_row.addStretch()
        side.addLayout(brand_row)
        self.list = QListWidget()
        self.list.setFixedWidth(260)
        self.list.currentRowChanged.connect(lambda _: self.rebuild_panel())
        side.addWidget(self.list, 1)
        self.sync = QCheckBox("Sincronizar todos os dispositivos")
        self.sync.setChecked(manager.config.sync_all)
        self.sync.toggled.connect(self._toggle_sync)
        side.addWidget(self.sync)
        scan = QPushButton("Procurar dispositivos")
        scan.clicked.connect(lambda: self.scan(rescan=True))
        side.addWidget(scan)
        orgb_row = QHBoxLayout()
        self.openrgb_label = QLabel()
        self.openrgb_label.setObjectName("subtitle")
        self.openrgb_label.setWordWrap(False)
        orgb_btn = QPushButton("OpenRGB…")
        orgb_btn.clicked.connect(self._openrgb_settings)
        orgb_row.addWidget(self.openrgb_label, 1)
        orgb_row.addWidget(orgb_btn)
        side.addLayout(orgb_row)
        bottom = QHBoxLayout()
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setObjectName("subtitle")
        upd = QPushButton("Verificar atualizações")
        upd.clicked.connect(lambda: self.updates.check(silent=False))
        bottom.addWidget(self.version_label)
        bottom.addStretch()
        bottom.addWidget(upd)
        side.addLayout(bottom)
        lay.addLayout(side)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().setObjectName("panel")
        lay.addWidget(self.scroll, 1)

        self._apply_timer = QTimer(self, singleShot=True)
        self._apply_timer.timeout.connect(self._flush_apply)
        self._pending: set[str] = set()
        self._save_timer = QTimer(self, singleShot=True, interval=800)
        self._save_timer.timeout.connect(self.manager.save)

        self._preview = QTimer(self, interval=50)
        self._preview.timeout.connect(self._tick_preview)
        self._preview.start()
        self._errors = QTimer(self, interval=1000)
        self._errors.timeout.connect(self._show_errors)
        self._errors.start()
        # OpenRGB embutido: acompanha a detecção e atualiza a lista quando ela termina
        self._openrgb_timer = QTimer(self, interval=1000)
        self._openrgb_timer.timeout.connect(self._watch_openrgb)
        self._openrgb_timer.start()

        self.updates = UpdateController(self, manager.config, manager.save, self.quit)
        self._setup_tray()

    # -- dispositivos ------------------------------------------------------
    def scan(self, rescan: bool = False) -> None:
        current = self.current_device()
        current_id = current.id if current else None
        if self.demo:
            from .demo import demo_devices

            self.manager.scan(native=demo_devices(self.manager.config), rescan=rescan)
        else:
            self.manager.scan(rescan=rescan)
        self.list.clear()
        for d in self.manager.devices:
            via = " · OpenRGB" if isinstance(d, OpenRGBDevice) else ""
            item = QListWidgetItem(f"{d.name}\n{d.type_name}{via}")
            self.list.addItem(item)
        self._update_openrgb_label()
        log.info("dispositivos: %s", [d.name for d in self.manager.devices] or "nenhum")
        self.manager.apply_all()
        if self.manager.devices:
            ids = [d.id for d in self.manager.devices]
            self.list.setCurrentRow(ids.index(current_id) if current_id in ids else 0)
            self.statusBar().showMessage(f"{len(self.manager.devices)} dispositivo(s) encontrado(s)", 5000)
        else:
            self.rebuild_panel()
            self.statusBar().showMessage("Nenhum dispositivo encontrado", 5000)

    # -- OpenRGB -------------------------------------------------------------
    def _update_openrgb_label(self) -> None:
        status = self.manager.openrgb_status
        color = "#3ddc84" if status[0].isdigit() else "#ffb020" if status.startswith("procurando") else "#8c8ca3"
        if self.manager.openrgb_error and status == "indisponível":
            self.openrgb_label.setToolTip(self.manager.openrgb_error)
        self.openrgb_label.setText(f"<span style='color:{color}'>●</span> OpenRGB {status}")

    def _watch_openrgb(self) -> None:
        if self.manager.openrgb_list_changed():
            log.info("OpenRGB terminou a detecção; atualizando a lista")
            self.scan()
        else:
            self._update_openrgb_label()

    def _openrgb_settings(self) -> None:
        from .openrgb_dialog import OpenRGBDialog

        cfg = self.manager.config
        before = (cfg.openrgb_enabled, cfg.prefer_openrgb)
        dlg = OpenRGBDialog(self, cfg, self.manager.openrgb)
        if dlg.exec():
            self.manager.save()
            if dlg.relaunch_requested:
                self._relaunch_as_admin()
                return
            if cfg.prefer_openrgb != before[1] and self.manager.openrgb and self.manager.openrgb.connected:
                QMessageBox.information(self, "Prisma RGB", "Reinicie o Prisma RGB para aplicar a troca de driver.")
            self.scan()

    def _relaunch_as_admin(self) -> None:
        from .. import elevation

        server = getattr(self, "instance_server", None)
        if server:
            server.close()  # deixa a nova instância abrir sem ser barrada
        if elevation.relaunch_as_admin(["--minimized"] if not self.isVisible() else []):
            self.quit()
        else:
            if server:
                server.listen(INSTANCE_KEY)
            QMessageBox.information(self, "Prisma RGB", "A permissão de administrador não foi concedida.")

    def current_device(self) -> Device | None:
        row = self.list.currentRow()
        return self.manager.devices[row] if 0 <= row < len(self.manager.devices) else None

    def rebuild_panel(self) -> None:
        dev = self.current_device()
        if dev is None:
            w = QWidget()
            w.setObjectName("panel")
            l = QVBoxLayout(w)
            msg = QLabel(
                "<h2>Nenhum dispositivo</h2>"
                "<p>Conecte o Razer BlackWidow V3 ou a controladora Nollie e clique em "
                "<b>Procurar dispositivos</b>.</p>"
                "<p>Dicas: feche o Razer Synapse e o software da Nollie (eles disputam o acesso ao USB). "
                "No Linux instale as regras udev (veja o README).</p>"
            )
            msg.setWordWrap(True)
            l.addWidget(msg)
            l.addStretch()
            self.panel = None
            self.scroll.setWidget(w)
            return
        self.panel = DevicePanel(self, dev)
        self.panel.setObjectName("panel")
        self.scroll.setWidget(self.panel)

    def apply_device(self, device: Device, delay_ms: int = 120) -> None:
        targets = self.manager.devices if self.manager.config.sync_all else [device]
        self._pending.update(d.id for d in targets)
        self._apply_timer.start(delay_ms)
        self._save_timer.start()

    def _flush_apply(self) -> None:
        pending, self._pending = self._pending, set()
        for d in self.manager.devices:
            if d.id in pending:
                try:
                    self.manager.apply(d)
                except Exception as exc:
                    self.statusBar().showMessage(f"Erro em {d.name}: {exc}", 8000)

    def _toggle_sync(self, on: bool) -> None:
        self.manager.config.sync_all = on
        self.manager.apply_all()
        self.manager.save()
        self.rebuild_panel()

    def _tick_preview(self) -> None:
        if self.panel and self.isVisible():
            self.panel.refresh_preview(time.monotonic() - self._t0)

    def _show_errors(self) -> None:
        if self.manager.errors:
            self.statusBar().showMessage(self.manager.errors.pop(0), 8000)

    # -- bandeja -----------------------------------------------------------
    def _setup_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("Prisma RGB")
        menu = QMenu()
        show = QAction("Abrir", self)
        show.triggered.connect(self._show)
        quit_ = QAction("Sair", self)
        quit_.triggered.connect(self.quit)
        menu.addAction(show)
        menu.addSeparator()
        if autostart.supported():
            auto = QAction("Iniciar com o Windows", self, checkable=True)
            auto.setChecked(autostart.is_enabled())
            auto.toggled.connect(self._toggle_autostart)
            menu.addAction(auto)
        check = QAction("Verificar atualizações", self)
        check.triggered.connect(lambda: self.updates.check(silent=False))
        menu.addAction(check)
        about = QAction(f"Prisma RGB v{__version__}", self)
        about.setEnabled(False)
        menu.addAction(about)
        menu.addSeparator()
        menu.addAction(quit_)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self._show() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def _toggle_autostart(self, on: bool) -> None:
        try:
            autostart.set_enabled(on)
        except OSError as exc:
            QMessageBox.warning(self, "Prisma RGB", f"Não foi possível alterar a inicialização: {exc}")

    def _show(self) -> None:
        self.showNormal()
        self.activateWindow()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, ev) -> None:
        if self.tray and not self._quitting:
            # Fecha para a bandeja: os efeitos animados continuam rodando
            ev.ignore()
            self.hide()
            self.tray.showMessage("Prisma RGB", "Continua rodando na bandeja para manter os efeitos.", QSystemTrayIcon.Information, 3000)
            return
        self.manager.save()
        self.manager.shutdown()
        ev.accept()
        QApplication.quit()


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # no .exe sem console stderr é None
        handlers.append(logging.StreamHandler())
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            config_dir() / "prisma-rgb.log", maxBytes=512_000, backupCount=1, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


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
    QLocalServer.removeServer(INSTANCE_KEY)  # limpa sobra de um encerramento anormal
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
    p = argparse.ArgumentParser(prog="prisma-rgb")
    p.add_argument("--demo", action="store_true", help="usa dispositivos simulados (sem hardware)")
    p.add_argument("--minimized", action="store_true", help="inicia escondido na bandeja")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--after-restart", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if args.after_restart:
        time.sleep(2)  # deixa a instância anterior liberar os dispositivos
    _setup_logging(args.verbose)

    log.info("Prisma RGB %s iniciando", __version__)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Prisma RGB")
    app.setStyleSheet(STYLE)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())

    # Instância única: se já estiver aberto, só traz a janela para frente
    if not args.demo and _notify_running_instance():
        return 0

    if args.demo:
        from .demo import demo_openrgb_backend

        manager = Manager(config_path=config_dir() / "demo.json", openrgb_backend=demo_openrgb_backend())
        manager.config.openrgb_enabled = True
    else:
        manager = Manager()
    win = MainWindow(manager, demo=args.demo)
    manager.start()
    win.scan()
    if not (args.minimized and win.tray):
        win.show()
    server = None if args.demo else _listen_for_instances(win)
    win.instance_server = server
    if manager.config.check_updates and not args.demo:
        QTimer.singleShot(4000, lambda: win.updates.check(silent=True))
    try:
        rc = app.exec()
        if server:
            server.close()
        return rc
    except Exception as exc:  # pragma: no cover
        QMessageBox.critical(None, "Prisma RGB", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
