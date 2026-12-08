"""Tela Fans: fans em cards (clicar abre as opções), sensores por componente com gráfico."""

from __future__ import annotations

import time
from collections import deque
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QApplication, QColorDialog, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QLineEdit, QMenu, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from .. import elevation
from ..fans import (DEFAULT_FAILSAFE, PRESET_NAMES, PRESETS, FanChannel, RpmSensor, component_display_name,
                    fan_settings, rpm_sensor_name, visible_fan_channels)
from .. import sensor_layout
from . import glass
from .pages import page_base, section
from .games_page import Expander
from .widgets import ChipGroup, Stepper, ThemedWidget, ToggleSwitch, button, clear_layout, icon_pixmap, label

if TYPE_CHECKING:
    from .app import MainWindow

T_MIN, T_MAX = 20.0, 100.0
MODES = [("auto", "Do dispositivo"), ("fixed", "Fixo"), ("curve", "Curva")]
CARD_W, CARD_H, GAP = 230, 124, 14
HISTORY = 90  # pontos do gráfico de cada sensor (1 por segundo)


class CurveEditor(QWidget, ThemedWidget):
    """Gráfico temperatura × % com pontos arrastáveis; mostra a temperatura e o % de agora."""

    changed = Signal(list)

    def __init__(self, points: list, floor: float) -> None:
        super().__init__()
        self.points = sorted([float(t), float(p)] for t, p in points)
        self.floor = floor
        self.temp: float | None = None
        self.target: float | None = None
        self._drag: int | None = None
        self.setMinimumHeight(210)
        self.setMouseTracking(True)
        self.setAccessibleName("Curva da fan: arraste os pontos (temperatura no eixo horizontal, velocidade no vertical)")

    def set_points(self, points: list) -> None:
        self.points = sorted([float(t), float(p)] for t, p in points)
        self.update()

    def _area(self) -> QRectF:
        return QRectF(44, 10, self.width() - 56, self.height() - 38)

    def _to_px(self, t: float, p: float) -> QPointF:
        a = self._area()
        return QPointF(a.left() + (t - T_MIN) / (T_MAX - T_MIN) * a.width(), a.bottom() - p / 100 * a.height())

    def _from_px(self, pos) -> tuple[float, float]:
        a = self._area()
        t = T_MIN + (pos.x() - a.left()) / a.width() * (T_MAX - T_MIN)
        p = (a.bottom() - pos.y()) / a.height() * 100
        return max(T_MIN, min(T_MAX, round(t))), max(0.0, min(100.0, round(p)))

    def paintEvent(self, _ev) -> None:
        pal = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        a = self._area()
        f = QFont(self.font())
        f.setPixelSize(10)
        g.setFont(f)
        grid = QColor(pal.line)
        for t in range(int(T_MIN), int(T_MAX) + 1, 10):
            x = self._to_px(t, 0).x()
            g.setPen(QPen(grid, 1))
            g.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
            g.setPen(QColor(pal.muted))
            g.drawText(QRectF(x - 16, a.bottom() + 4, 32, 14), Qt.AlignCenter, f"{t}°")
        for p in range(0, 101, 25):
            y = self._to_px(T_MIN, p).y()
            g.setPen(QPen(grid, 1))
            g.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            g.setPen(QColor(pal.muted))
            g.drawText(QRectF(0, y - 7, 38, 14), Qt.AlignRight | Qt.AlignVCenter, f"{p}%")
        if self.floor > 0:  # faixa abaixo do mínimo de segurança
            fy = self._to_px(T_MIN, self.floor).y()
            shade = QColor(pal.error)
            shade.setAlphaF(0.08)
            g.fillRect(QRectF(a.left(), fy, a.width(), a.bottom() - fy), shade)
        path = QPainterPath()
        pts = [self._to_px(T_MIN, self.points[0][1])] + [self._to_px(t, p) for t, p in self.points] + \
              [self._to_px(T_MAX, self.points[-1][1])]
        path.moveTo(pts[0])
        for q in pts[1:]:
            path.lineTo(q)
        fill = QPainterPath(path)
        fill.lineTo(QPointF(a.right(), a.bottom()))
        fill.lineTo(QPointF(a.left(), a.bottom()))
        tint = QColor(pal.accent)
        tint.setAlphaF(0.10)
        g.fillPath(fill, tint)
        g.setPen(QPen(QColor(pal.accent), 2))
        g.drawPath(path)
        for i, (t, p) in enumerate(self.points):
            c = self._to_px(t, p)
            g.setPen(QPen(QColor(pal.bg), 2))
            g.setBrush(QColor(pal.amber if i == self._drag else pal.accent))
            g.drawEllipse(c, 6, 6)
        if self.temp is not None and T_MIN <= self.temp <= T_MAX:
            x = self._to_px(self.temp, 0).x()
            g.setPen(QPen(QColor(pal.amber), 1, Qt.DashLine))
            g.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
            if self.target is not None:
                g.setPen(Qt.NoPen)
                g.setBrush(QColor(pal.amber))
                g.drawEllipse(self._to_px(self.temp, self.target), 5, 5)
        g.end()

    def _hit(self, pos) -> int | None:
        for i, (t, p) in enumerate(self.points):
            c = self._to_px(t, p)
            if abs(c.x() - pos.x()) < 10 and abs(c.y() - pos.y()) < 10:
                return i
        return None

    def mousePressEvent(self, ev) -> None:
        self._drag = self._hit(ev.position())
        self.update()

    def mouseMoveEvent(self, ev) -> None:
        if self._drag is None:
            self.setCursor(Qt.SizeAllCursor if self._hit(ev.position()) is not None else Qt.ArrowCursor)
            return
        t, p = self._from_px(ev.position())
        i = self._drag
        lo = self.points[i - 1][0] + 1 if i > 0 else T_MIN  # pontos não trocam de ordem
        hi = self.points[i + 1][0] - 1 if i < len(self.points) - 1 else T_MAX
        self.points[i] = [max(lo, min(hi, t)), p]
        self.setToolTip(f"{self.points[i][0]:.0f} °C → {self.points[i][1]:.0f}%")
        self.update()

    def mouseReleaseEvent(self, _ev) -> None:
        if self._drag is not None:
            self._drag = None
            self.update()
            self.changed.emit([list(p) for p in self.points])


class FanRow(QFrame):
    def __init__(self, page: "FansPage", fan: FanChannel, first: bool) -> None:
        super().__init__()
        self.setObjectName("row")
        self.setProperty("first", first)
        self.page = page
        self.win = win = page.win
        self.fan = fan
        s = self._settings()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 12)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.name = QLineEdit(s["name"])
        self.name.setObjectName("inline")
        self.name.setPlaceholderText(fan.name)
        self.name.setAccessibleName(f"Nome da fan {fan.name}")
        self.name.setToolTip(f"{fan.name} ({fan.hardware}). Dê um nome, ex.: Bomba do water cooler")
        self.name.editingFinished.connect(lambda: self._put(name=self.name.text().strip()))
        top.addWidget(self.name, 2)
        self.rpm = label("", "value")
        self.rpm.setMinimumWidth(80)
        top.addWidget(self.rpm)
        self.pct = label("", "value")
        self.pct.setMinimumWidth(56)
        top.addWidget(self.pct)
        ident = button("Identificar", None, tip="Acelera esta fan a 100% por 5 segundos para você achá-la")
        ident.clicked.connect(self._identify)
        top.addWidget(ident)
        self.mode = ChipGroup(MODES, s["mode"])
        self.mode.changed.connect(self._mode)
        top.addWidget(self.mode, 3)
        lay.addLayout(top)
        self.detail = QWidget()
        self.detail.setObjectName("clear")
        dl = QVBoxLayout(self.detail)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        # fixo
        self.fixed_box = QWidget()
        self.fixed_box.setObjectName("clear")
        fl = QHBoxLayout(self.fixed_box)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(label("Velocidade", "field"))
        self.fixed = QSlider(Qt.Horizontal)
        self.fixed.setRange(0, 100)
        self.fixed.setValue(int(s["fixed"]))
        self.fixed.setMaximumWidth(360)
        self.fixed.setAccessibleName("Velocidade fixa")
        self.fixed_val = label(f"{int(s['fixed'])}%", "value")
        self.fixed.valueChanged.connect(lambda v: self.fixed_val.setText(f"{v}%"))
        self.fixed.sliderReleased.connect(lambda: self._put(fixed=float(self.fixed.value())))
        self.fixed.valueChanged.connect(lambda v: not self.fixed.isSliderDown() and self._put(fixed=float(v)))
        fl.addWidget(self.fixed, 1)
        fl.addWidget(self.fixed_val)
        fl.addStretch()
        dl.addWidget(self.fixed_box)
        # curva
        self.curve_box = QWidget()
        self.curve_box.setObjectName("clear")
        cl = QVBoxLayout(self.curve_box)
        cl.setContentsMargins(0, 0, 0, 0)
        src = QHBoxLayout()
        src.addWidget(label("Segue a temperatura", "field"))
        self.source = QComboBox()
        self.source.setAccessibleName("Temperatura que a curva segue")
        self.source.currentIndexChanged.connect(lambda *_: self.source.currentData() and self._put(source=self.source.currentData()))
        src.addWidget(self.source, 1)
        src.addStretch()
        cl.addLayout(src)
        pre = QHBoxLayout()
        pre.addWidget(label("Curva pronta", "field"))
        self.preset = ChipGroup(PRESET_NAMES, s["preset"])
        self.preset.setToolTip("Escolha uma curva pronta ou arraste os pontos para criar a sua")
        self.preset.changed.connect(self._preset)
        pre.addWidget(self.preset, 1)
        cl.addLayout(pre)
        self.curve = CurveEditor(s["curve"], float(s["floor"]))
        win.theme_widget(self.curve)
        self.curve.changed.connect(self._curve_dragged)
        cl.addWidget(self.curve)
        dl.addWidget(self.curve_box)
        floor = float(s["floor"])
        self.floor_note = label(f"Mínimo de segurança: {floor:.0f}%. A área avermelhada fica abaixo dele." if floor
                                else "", "small")
        dl.addWidget(self.floor_note)
        lay.addWidget(self.detail)
        self.fill_sources()
        self._layout()

    def _preset(self, key: str) -> None:
        if key in PRESETS:
            pts = [list(p) for p in PRESETS[key]]
            self.curve.set_points(pts)
            self._put(preset=key, curve=pts)
        else:
            self._put(preset="custom")

    def _curve_dragged(self, pts: list) -> None:
        self.preset.set_value("custom")  # mexeu nos pontos: virou personalizada
        self._put(preset="custom", curve=pts)

    def _identify(self) -> None:
        self.win.fans.identify(self.fan.id)
        self.win.toast(f"{self.title()} a 100% por 5 segundos")

    def _settings(self) -> dict:
        return fan_settings(self.win.manager.config.fans, self.fan)

    def _put(self, **changes) -> None:
        fans = self.win.manager.config.fans
        controls = fans.setdefault("controls", {})
        cur = fan_settings(fans, self.fan)
        cur.update(changes)
        controls[self.fan.id] = cur
        self.win._save_timer.start()
        if "name" in changes:
            for card in self.page.cards.values():
                card.update()
            self.page._rebuild_sensors(self.win.fans.snapshot(), force=True)
            if getattr(self.win, "isengard_page", None) is not None:
                self.win.isengard_page.refresh()

    def _mode(self, mode: str) -> None:
        if mode == "curve" and not self._settings()["source"]:
            self._put(source=self.page.default_source(self.fan))
        self._put(mode=mode)
        self._layout()
        self.win.toast({"auto": f"{self.title()}: com o controle do próprio dispositivo",
                        "fixed": f"{self.title()}: velocidade fixa", "curve": f"{self.title()}: seguindo a curva"}[mode])

    def title(self) -> str:
        return self.name.text().strip() or self.fan.name

    def _layout(self) -> None:
        mode = self._settings()["mode"]
        self.detail.setVisible(mode != "auto")
        self.fixed_box.setVisible(mode == "fixed")
        self.curve_box.setVisible(mode == "curve")
        self.floor_note.setVisible(mode != "auto" and bool(self.floor_note.text()))

    def fill_sources(self) -> None:
        s = self._settings()
        self.source.blockSignals(True)
        self.source.clear()
        for t in self.page.temps:
            self.source.addItem(f"{t.name} ({t.hardware})", t.id)
        i = self.source.findData(s["source"])
        self.source.setCurrentIndex(max(0, i))
        self.source.blockSignals(False)

    def update_live(self, fan: FanChannel, target: float | None, temps: dict) -> None:
        self.fan = fan
        self.rpm.setText("—" if fan.rpm is None else f"{fan.rpm:.0f} RPM")
        self.pct.setText("—" if fan.percent is None else f"{fan.percent:.0f}%")
        s = self._settings()
        for i in range(self.source.count()):
            tid = self.source.itemData(i)
            t = next((x for x in self.page.temps if x.id == tid), None)
            val = temps.get(tid)
            if t is not None:
                self.source.setItemText(i, f"{t.name} ({t.hardware})  —  " + ("sem leitura" if val is None else f"{val:.0f} °C"))
        if s["mode"] == "curve":
            self.curve.temp = temps.get(s["source"])
            self.curve.target = target
            self.curve.update()


class SensorTile(QWidget):
    """Um sensor: nome, valor grande, mínimo/máximo e um gráfico pequeno dos últimos minutos."""

    def __init__(self, page: "FansPage", sid: str, name: str, kind: str, hardware: str) -> None:
        super().__init__()
        self.page, self.sid, self.name, self.kind, self.hardware = page, sid, name, kind, hardware
        self.setMinimumSize(150, 92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.page.win.palette
        hist = self.page.hist.get(self.sid) or []
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        glass.panel(g, r, p, 12, strength=.85)
        color = QColor(self.page._component_color(self.hardware, self.kind))
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        g.setFont(f)
        g.setPen(QColor(p.text))
        g.drawText(QRectF(r.left() + 10, r.top() + 6, r.width() - 34, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   g.fontMetrics().elidedText(self.name, Qt.ElideRight, int(r.width() - 34)))
        g.drawPixmap(int(r.right() - 22), int(r.top() + 7), icon_pixmap("fan" if self.kind == "rpm" else "light",
                                                                        color.name(), 14))
        val = hist[-1] if hist else None
        unit = "°C" if self.kind == "temp" else "RPM"
        f.setPixelSize(19)
        f.setWeight(QFont.Bold)
        g.setFont(f)
        g.setPen(color)
        txt = "—" if val is None else (f"{val:.1f}" if self.kind == "temp" else f"{val:.0f}")
        g.drawText(QRectF(r.left() + 10, r.top() + 24, r.width() - 20, 24), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{txt} {unit}")
        if hist:
            f.setPixelSize(10)
            f.setWeight(QFont.Normal)
            g.setFont(f)
            g.setPen(QColor(p.muted))
            g.drawText(QRectF(r.left() + 10, r.top() + 48, r.width() - 20, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       f"↓ {min(hist):.0f}   ↑ {max(hist):.0f}")
        if len(hist) > 1:  # gráfico: linha + área em degradê
            top, bottom = r.top() + 64, r.bottom() - 4
            lo, hi = min(hist), max(hist)
            span = (hi - lo) or 1.0
            n = HISTORY
            pts = [QPointF(r.left() + 6 + (r.width() - 12) * (n - len(hist) + i) / (n - 1),
                           bottom - (v - lo) / span * (bottom - top)) for i, v in enumerate(hist)]
            area = QPainterPath(QPointF(pts[0].x(), bottom))
            for pt in pts:
                area.lineTo(pt)
            area.lineTo(QPointF(pts[-1].x(), bottom))
            fill = QLinearGradient(0, top, 0, bottom)
            c1 = QColor(color)
            c1.setAlpha(90)
            c2 = QColor(color)
            c2.setAlpha(0)
            fill.setColorAt(0, c1)
            fill.setColorAt(1, c2)
            g.setPen(Qt.NoPen)
            g.setBrush(fill)
            g.drawPath(area)
            line = QPainterPath(pts[0])
            for pt in pts[1:]:
                line.lineTo(pt)
            g.setPen(QPen(color, 1.6))
            g.setBrush(Qt.NoBrush)
            g.drawPath(line)
        g.end()


class FanCard(QAbstractButton):
    """Card de uma fan: nome, RPM grande e o modo; clicar abre as opções abaixo."""

    def __init__(self, page: "FansPage", fan: FanChannel) -> None:
        super().__init__()
        self.page, self.fan = page, fan
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(180, CARD_H + GAP)
        self.setMaximumHeight(CARD_H + GAP)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.page._fan_dashboard_menu(self.page._fan_entry_for(self.fan.id), self.mapToGlobal(pos))
        )

    def title(self) -> str:
        return fan_settings(self.page.win.manager.config.fans, self.fan).get("name") or self.fan.name

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.page.win.palette
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), CARD_H).adjusted(1.5, 1.5, -1.5, -1.5)
        on, hover = self.isChecked(), self.underMouse()
        glass.panel(g, r, p, 14, selected=on or hover or self.hasFocus())
        blue = QColor(self.page._fan_color(self.fan.id))
        g.drawPixmap(int(r.left() + 14), int(r.top() + 14), icon_pixmap("fan", blue.name(), 22))
        f = QFont(self.font())
        f.setPixelSize(14)
        f.setWeight(QFont.DemiBold)
        g.setFont(f)
        g.setPen(QColor(p.text))
        g.drawText(QRectF(r.left() + 44, r.top() + 10, r.width() - 54, 30), Qt.AlignLeft | Qt.AlignVCenter,
                   g.fontMetrics().elidedText(self.title(), Qt.ElideRight, int(r.width() - 54)))
        f.setPixelSize(26)
        f.setWeight(QFont.Bold)
        g.setFont(f)
        g.setPen(blue)
        rpm = "—" if self.fan.rpm is None else f"{self.fan.rpm:.0f}"
        g.drawText(QRectF(r.left() + 14, r.top() + 44, r.width() - 28, 34), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{rpm} RPM")
        f.setPixelSize(11)
        f.setWeight(QFont.Normal)
        g.setFont(f)
        g.setPen(QColor(p.muted))
        mode = dict(MODES).get(fan_settings(self.page.win.manager.config.fans, self.fan)["mode"], "")
        pct = "" if self.fan.percent is None else f"{self.fan.percent:.0f}%  ·  "
        g.drawText(QRectF(r.left() + 14, r.bottom() - 30, r.width() - 28, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{pct}{mode}")
        g.end()

    def enterEvent(self, ev) -> None:  # noqa: N802
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(ev)

    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        if ev.mimeData().hasFormat(FanDashboardCard.MIME):
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def dropEvent(self, ev) -> None:  # noqa: N802
        if not ev.mimeData().hasFormat(FanDashboardCard.MIME):
            ev.ignore()
            return
        source = bytes(ev.mimeData().data(FanDashboardCard.MIME)).decode("utf-8", "replace")
        target = self.page._fan_entry_for(self.fan.id)
        self.page._merge_fan_entries(source, target)
        ev.acceptProposedAction()


class FanDashboardCard(QFrame):
    """Painel de ventoinhas; cartões internos continuam clicáveis para abrir controles."""

    MIME = "application/x-syntra-fan-panel"

    def __init__(self, page: "FansPage", entry_id: str) -> None:
        super().__init__()
        self.page, self.entry_id = page, entry_id
        self._press_pos = None
        self.setObjectName("zoneEditor")
        self.setAcceptDrops(True)

    def enable_child_drag(self) -> None:
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _start_drag(self) -> None:
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(self.MIME, self.entry_id.encode("utf-8"))
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
        elif event.type() == QEvent.MouseMove and self._press_pos is not None:
            if (event.buttons() & Qt.LeftButton and
                    (event.globalPosition().toPoint() - self._press_pos).manhattanLength()
                    >= QApplication.startDragDistance()):
                self._start_drag()
                self._press_pos = None
                return True
        elif event.type() == QEvent.MouseButtonRelease:
            self._press_pos = None
        return super().eventFilter(watched, event)

    def mousePressEvent(self, ev) -> None:
        self._press_pos = ev.position().toPoint() if ev.button() == Qt.LeftButton else None
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        if (self._press_pos is None or not (ev.buttons() & Qt.LeftButton)
                or (ev.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance()):
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(self.MIME, self.entry_id.encode("utf-8"))
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)
        self._press_pos = None

    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasFormat(self.MIME):
            source = bytes(ev.mimeData().data(self.MIME)).decode("utf-8", "replace")
            if source != self.entry_id:
                ev.setDropAction(Qt.MoveAction)
                ev.accept()
                return
        ev.ignore()

    def dropEvent(self, ev) -> None:
        if not ev.mimeData().hasFormat(self.MIME):
            ev.ignore()
            return
        source = bytes(ev.mimeData().data(self.MIME)).decode("utf-8", "replace")
        self.page._merge_fan_entries(source, self.entry_id)
        ev.setDropAction(Qt.MoveAction)
        ev.accept()

    def contextMenuEvent(self, ev) -> None:
        self.page._fan_dashboard_menu(self.entry_id, ev.globalPos())
        ev.accept()


class SensorDashboardCard(QFrame):
    """Cartão do painel: pode ser reorganizado por arraste e solto sobre outro para agrupar."""

    MIME = "application/x-syntra-sensor-card"

    def __init__(self, page: "FansPage", entry_id: str) -> None:
        super().__init__()
        self.page, self.entry_id = page, entry_id
        self._press_pos = None
        self.setObjectName("zoneEditor")
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.DefaultContextMenu)

    def enable_child_drag(self) -> None:
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _start_drag(self) -> None:
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(self.MIME, self.entry_id.encode("utf-8"))
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
        elif event.type() == QEvent.MouseMove and self._press_pos is not None:
            if (event.buttons() & Qt.LeftButton and
                    (event.globalPosition().toPoint() - self._press_pos).manhattanLength()
                    >= QApplication.startDragDistance()):
                self._start_drag()
                self._press_pos = None
                return True
        elif event.type() == QEvent.MouseButtonRelease:
            self._press_pos = None
        return super().eventFilter(watched, event)

    def mousePressEvent(self, ev) -> None:
        self._press_pos = ev.position().toPoint() if ev.button() == Qt.LeftButton else None
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        if (self._press_pos is None or not (ev.buttons() & Qt.LeftButton) or
                (ev.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance()):
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(self.MIME, self.entry_id.encode("utf-8"))
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)
        self._press_pos = None

    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasFormat(self.MIME):
            source = bytes(ev.mimeData().data(self.MIME)).decode("utf-8", "replace")
            if source != self.entry_id:
                ev.setDropAction(Qt.MoveAction)
                ev.accept()
                return
        ev.ignore()

    def dropEvent(self, ev) -> None:
        if not ev.mimeData().hasFormat(self.MIME):
            ev.ignore()
            return
        source = bytes(ev.mimeData().data(self.MIME)).decode("utf-8", "replace")
        self.page._merge_sensor_entries(source, self.entry_id)
        ev.setDropAction(Qt.MoveAction)
        ev.accept()

    def contextMenuEvent(self, ev) -> None:
        self.page._sensor_card_menu(self.entry_id, ev.globalPos())
        ev.accept()


class FansPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.temps = []
        self.rows: dict[str, FanRow] = {}  # só a fan aberta
        self.cards: dict[str, FanCard] = {}
        self.fan_panels: dict[str, FanDashboardCard] = {}
        self.tiles: list[SensorTile] = []
        self.sensor_cards: dict[str, SensorDashboardCard] = {}
        self.hist: dict[str, deque] = {}
        self.selected: str | None = None
        self._ids: tuple = ()
        self._sensor_ids: tuple = ()
        self._cols = 0
        self._last = 0.0
        page, lay = page_base(label("Fans", "h1"), "Velocidade e temperatura ao vivo. Clique numa fan para deixá-la com o "
                                                     "próprio dispositivo, numa velocidade fixa ou seguindo uma curva.",
                              icon="fan")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        self.admin, al = section("Fans da placa-mãe", "Para ver e controlar as fans ligadas na placa-mãe, o Syntra Studio "
                                                      "precisa rodar como administrador.", icon="motherboard",
                              tone="accent")
        ab = button("Reabrir como administrador", "primary")
        ab.clicked.connect(win.relaunch_as_admin)
        ab.setEnabled(elevation.supported())
        if not elevation.supported():
            ab.setToolTip("Disponível no app instalado (.exe)")
        al.addWidget(ab, 0, Qt.AlignLeft)
        lay.addWidget(self.admin)

        self.error, el = section("Leitura indisponível", icon="alert", tone="warn")
        self.error_text = label("", "muted", wrap=True)
        el.addWidget(self.error_text)
        lay.addWidget(self.error)

        self.fans_box, fl = section(
            "Fans",
            "Clique numa ventoinha para abrir os controles. Arraste cartões para agrupar painéis; no menu do botão "
            "direito você pode separar, minimizar, reorganizar, redimensionar e escolher cores individuais. "
            "Ao fechar o Syntra, as ventoinhas voltam ao controle automático do hardware.",
            icon="fan", tone="accent",
        )
        # QGridLayout já redimensiona os cartões. Não reconstruir os widgets dentro de
        # resizeEvent: isso mudava a altura do host, disparava outro resize e fazia a
        # página inteira oscilar (inclusive o cabeçalho e as descrições).
        self.host = QWidget()
        self.host.setObjectName("clear")
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setHorizontalSpacing(GAP)
        self.grid.setVerticalSpacing(0)
        self.expander = Expander()
        fl.addWidget(self.host)
        self.empty_toggle = ToggleSwitch("Mostrar saídas sem rotação (0 RPM)", False)
        self.empty_toggle.toggled.connect(lambda *_: self._rebuild(force=True))
        win.theme_widget(self.empty_toggle)
        fl.addWidget(self.empty_toggle)
        lay.addWidget(self.fans_box)

        self.temps_box, tl = section(
            "Sensores",
            "Arraste um cartão sobre outro para agrupar componentes. Clique com o botão direito para separar, "
            "minimizar, mudar a largura, reorganizar ou escolher uma cor para cada componente.",
            icon="thermo", tone="accent",
        )
        self.sensor_grid = QGridLayout()
        self.sensor_grid.setHorizontalSpacing(14)
        self.sensor_grid.setVerticalSpacing(14)
        tl.addLayout(self.sensor_grid)
        lay.addWidget(self.temps_box)

        self.safety, sl = section("Segurança", "Se uma temperatura seguida por alguma curva passar deste limite, ou um "
                                               "sensor parar de responder, todas as fans controladas vão a 100%.",
                              icon="alert", tone="warn")
        row = QHBoxLayout()
        row.addWidget(label("Limite", "field"))
        self.limit = Stepper(60, 100, int(win.manager.config.fans.get("failsafe_temp", DEFAULT_FAILSAFE)), "°C",
                             "Temperatura limite")
        self.limit.valueChanged.connect(self._limit)
        row.addWidget(self.limit)
        row.addStretch()
        sl.addLayout(row)
        self.failsafe = label("", "error")
        sl.addWidget(self.failsafe)
        lay.addWidget(self.safety)
        lay.addStretch()
        self.refresh()

    def _limit(self, v: int) -> None:
        self.win.manager.config.fans["failsafe_temp"] = float(v)
        self.win._save_timer.start()

    def default_source(self, fan: FanChannel) -> str:
        """GPU segue a GPU; o resto segue a CPU."""
        gpu = "gpu" in fan.id.lower()
        for t in self.temps:
            name = (t.name + t.hardware).lower()
            if gpu and "gpu core" in name:
                return t.id
            if not gpu and ("tctl" in name or t.name.lower() == "cpu"):
                return t.id
        return self.temps[0].id if self.temps else ""

    def _visible_fans(self, fans):
        return visible_fan_channels(
            fans,
            self.win.manager.config.fans,
            show_stopped=self.empty_toggle.isChecked(),
        )

    # -- fans em cards ----------------------------------------------------------
    # -- painel personalizável de ventoinhas ----------------------------------
    def _fan_dashboard_layout(self) -> dict:
        cfg = self.win.manager.config.fans
        raw = cfg.get("fan_dashboard")
        available = list(self.cards)
        normalized = sensor_layout.normalize_layout(raw, available)
        if raw != normalized:
            cfg["fan_dashboard"] = normalized
            self.win.manager.save()
        return normalized

    def _fan_color(self, fan_id: str) -> str:
        cfg = self.win.manager.config.fans
        layout = cfg.get("fan_dashboard") or {}
        custom = ((layout.get("components") or {}).get(fan_id) or {}).get("color")
        color = QColor(custom) if isinstance(custom, str) else QColor("#4DA8FF")
        return color.name() if color.isValid() else "#4DA8FF"

    def _fan_entry_for(self, fan_id: str) -> str:
        layout = self._fan_dashboard_layout()
        for entry in layout.get("order", []):
            if fan_id in sensor_layout.components_for(layout, entry):
                return entry
        return fan_id

    def _save_fan_dashboard(self) -> None:
        self.win.manager.save()
        self._rebuild_fan_dashboard()

    def _choose_fan_color(self, fan_id: str, reset: bool = False) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("fan_dashboard", self._fan_dashboard_layout())
        if reset:
            sensor_layout.set_component_color(layout, fan_id, None)
        else:
            current = QColor(self._fan_color(fan_id))
            color = QColorDialog.getColor(current, self, f"Cor de {fan_settings(cfg, self.cards[fan_id].fan).get('name') or self.cards[fan_id].fan.name}")
            if not color.isValid():
                return
            sensor_layout.set_component_color(layout, fan_id, color.name())
        self._save_fan_dashboard()

    def _set_fan_panel_collapsed(self, entry_id: str, collapsed: bool) -> None:
        layout = self.win.manager.config.fans.setdefault("fan_dashboard", self._fan_dashboard_layout())
        sensor_layout.set_card_collapsed(layout, entry_id, collapsed)
        self._save_fan_dashboard()

    def _set_fan_panel_span(self, entry_id: str, span: int) -> None:
        layout = self.win.manager.config.fans.setdefault("fan_dashboard", self._fan_dashboard_layout())
        sensor_layout.set_card_span(layout, entry_id, span)
        self._save_fan_dashboard()

    def _move_fan_panel(self, entry_id: str, delta: int) -> None:
        layout = self.win.manager.config.fans.setdefault("fan_dashboard", self._fan_dashboard_layout())
        sensor_layout.move_entry(layout, entry_id, delta)
        self._save_fan_dashboard()

    def _merge_fan_entries(self, source_id: str, target_id: str) -> str:
        layout = self.win.manager.config.fans.setdefault("fan_dashboard", self._fan_dashboard_layout())
        group_id = sensor_layout.merge_entries(layout, source_id, target_id)
        if group_id != target_id:
            sensor_layout.set_group_name(layout, group_id, "Grupo de ventoinhas")
            self.win.toast("Painéis de ventoinhas agrupados.")
            self._save_fan_dashboard()
        return group_id

    def _split_fan_panel(self, entry_id: str) -> None:
        layout = self.win.manager.config.fans.setdefault("fan_dashboard", self._fan_dashboard_layout())
        members = sensor_layout.split_group(layout, entry_id)
        if members:
            self.win.toast("Ventoinhas separadas em painéis individuais.")
            self._save_fan_dashboard()

    def _rename_fan_group(self, group_id: str, editor: QLineEdit) -> None:
        layout = self.win.manager.config.fans.get("fan_dashboard") or self._fan_dashboard_layout()
        sensor_layout.set_group_name(layout, group_id, editor.text())
        self.win.manager.save()

    def _fan_dashboard_menu(self, entry_id: str | None, global_pos) -> None:
        if not entry_id:
            return
        layout = self._fan_dashboard_layout()
        components = sensor_layout.components_for(layout, entry_id)
        if not components:
            return
        menu = QMenu(self)
        collapsed = bool(sensor_layout.entry_settings(layout, entry_id).get("collapsed", False))
        menu.addAction("Expandir" if collapsed else "Minimizar", lambda: self._set_fan_panel_collapsed(entry_id, not collapsed))
        colors = menu.addMenu("Cor personalizada")
        for fan_id in components:
            name = self.cards[fan_id].title() if fan_id in self.cards else fan_id
            colors.addAction(name, lambda fid=fan_id: self._choose_fan_color(fid))
            colors.addAction(f"Restaurar cor de {name}", lambda fid=fan_id: self._choose_fan_color(fid, reset=True))
        width = menu.addMenu("Largura do painel")
        span = int(sensor_layout.entry_settings(layout, entry_id).get("span", 1))
        for n, title in ((1, "1 coluna"), (2, "2 colunas"), (3, "3 colunas / largura total")):
            action = width.addAction(title)
            action.setCheckable(True)
            action.setChecked(span == n)
            action.triggered.connect(lambda _=False, n=n: self._set_fan_panel_span(entry_id, n))
        menu.addSeparator()
        move = menu.addMenu("Mover")
        move.addAction("Para a esquerda / antes", lambda: self._move_fan_panel(entry_id, -1))
        move.addAction("Para a direita / depois", lambda: self._move_fan_panel(entry_id, 1))
        if entry_id in (layout.get("groups") or {}):
            menu.addSeparator()
            menu.addAction("Separar ventoinhas", lambda: self._split_fan_panel(entry_id))
            others = menu.addMenu("Adicionar outro painel")
            title_map = {fid: self.cards[fid].title() for fid in self.cards}
            for other in layout.get("order", []):
                if other == entry_id:
                    continue
                names = " + ".join(title_map.get(fid, fid) for fid in sensor_layout.components_for(layout, other))
                others.addAction(names or other, lambda _=False, oid=other: self._merge_fan_entries(oid, entry_id))
        else:
            others = menu.addMenu("Agrupar com...")
            for other in layout.get("order", []):
                if other == entry_id:
                    continue
                names = " + ".join(self.cards[fid].title() for fid in sensor_layout.components_for(layout, other)
                                   if fid in self.cards)
                others.addAction(names or other, lambda _=False, oid=other: self._merge_fan_entries(entry_id, oid))
        menu.exec(global_pos)

    def _rebuild_fan_dashboard(self) -> None:
        old_panels = list(self.fan_panels.values())
        while self.grid.count():
            self.grid.takeAt(0)
        self.fan_panels = {}
        if not self.cards:
            self.grid.addWidget(self.expander, 0, 0, 1, 3)
            self.expander.setVisible(False)
            for old_panel in old_panels:
                old_panel.hide()
                old_panel.setParent(None)
                old_panel.deleteLater()
            return

        cfg = self.win.manager.config.fans
        layout = sensor_layout.normalize_layout(cfg.get("fan_dashboard"), list(self.cards))
        if cfg.get("fan_dashboard") != layout:
            cfg["fan_dashboard"] = layout
            self.win.manager.save()

        row = col = 0
        for entry_id in layout.get("order", []):
            fan_ids = [fid for fid in sensor_layout.components_for(layout, entry_id) if fid in self.cards]
            if not fan_ids:
                continue
            prefs = sensor_layout.entry_settings(layout, entry_id)
            span = max(1, min(3, int(prefs.get("span", 1))))
            if col + span > 3:
                row, col = row + 1, 0

            panel = FanDashboardCard(self, entry_id)
            panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            panel_layout = QVBoxLayout(panel)
            panel_layout.setContentsMargins(12, 10, 12, 12)
            panel_layout.setSpacing(8)
            is_group = entry_id in (layout.get("groups") or {})
            collapsed = bool(prefs.get("collapsed", False))

            head = QHBoxLayout()
            if is_group:
                head.addWidget(label("Grupo de ventoinhas", "field"))
                name_edit = QLineEdit(str(prefs.get("name") or "Grupo de ventoinhas"))
                name_edit.setObjectName("inline")
                name_edit.setAccessibleName("Nome do grupo de ventoinhas")
                name_edit.editingFinished.connect(
                    lambda eid=entry_id, editor=name_edit: self._rename_fan_group(eid, editor)
                )
                head.addWidget(name_edit, 1)
            else:
                title = self.cards[fan_ids[0]].title()
                head.addWidget(label(title, "field"), 1)
                color_button = button("●", "icon", tip=f"Escolher cor de {title}")
                color_button.setStyleSheet(f"color: {self._fan_color(fan_ids[0])};")
                color_button.clicked.connect(lambda _=False, fid=fan_ids[0]: self._choose_fan_color(fid))
                head.addWidget(color_button)
            head.addStretch()
            panel_layout.addLayout(head)

            body = QWidget()
            body.setObjectName("clear")
            body_layout = QGridLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setHorizontalSpacing(10)
            body_layout.setVerticalSpacing(10)
            inner_cols = 2 if is_group else 1
            for index, fan_id in enumerate(fan_ids):
                fan_card = self.cards[fan_id]
                fan_card.setMinimumWidth(150)
                fan_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                body_layout.addWidget(fan_card, index // inner_cols, index % inner_cols)
            for c in range(inner_cols):
                body_layout.setColumnStretch(c, 1)
            panel_layout.addWidget(body)
            panel.enable_child_drag()
            if collapsed:
                body.setVisible(False)
            self.fan_panels[entry_id] = panel
            self.grid.addWidget(panel, row, col, 1, span, Qt.AlignTop)
            col += span
            if col >= 3:
                row, col = row + 1, 0

        for c in range(3):
            self.grid.setColumnStretch(c, 1)
        # A área de controles sempre aparece depois do painel de ventoinhas.
        self.grid.addWidget(self.expander, row + (1 if col else 0), 0, 1, 3)
        self.expander.setVisible(self.expander.content is not None)
        # Cards já foram reparentados para os painéis novos; agora é seguro descartar os containers antigos.
        for old_panel in old_panels:
            old_panel.hide()
            old_panel.setParent(None)
            old_panel.deleteLater()

    def _relayout(self, force: bool = False) -> None:
        # Chamado apenas quando a estrutura lógica muda (cards, grupos ou expansão).
        # Mudanças de tamanho são resolvidas automaticamente pelo QGridLayout.
        self._rebuild_fan_dashboard()

    def select(self, fid: str) -> None:
        if fid == self.selected and self.expander.content is not None:
            self._close()
            return
        self._open(fid, keep=self.expander.content is not None)

    def _open(self, fid: str, keep: bool = False) -> None:
        card = self.cards.get(fid)
        if card is None:
            return
        self.expander.h.setDuration(300)
        self.selected = fid
        for k, c in self.cards.items():
            c.setChecked(k == fid)
        row = FanRow(self, card.fan, first=True)
        self.win.theme_widget(row)
        self.rows = {fid: row}
        self.expander.setMaximumHeight(self.expander.height() if keep else 0)
        self.expander.set_content(row)
        self._relayout(force=True)
        self.expander.open()

    def _close(self) -> None:
        for c in self.cards.values():
            c.setChecked(False)
        self.expander.close(after=self._closed)

    def _closed(self) -> None:
        self.expander.set_content(None)
        self.selected = None
        self.rows = {}
        self._relayout(force=True)

    # -- sensores por componente -------------------------------------------------
    def _sensors(self, snap) -> dict[str, tuple[str, list[tuple[str, str, str]]]]:
        cfg = self.win.manager.config.fans
        groups: dict[str, list[tuple[str, str, str]]] = {}

        def add(hardware: str, item: tuple[str, str, str]) -> None:
            groups.setdefault(hardware or "Outros", []).append(item)

        for sensor in self.temps:
            add(sensor.hardware, (sensor.id, sensor.name, "temp"))

        rpm_sensors = list(snap.rpm_sensors)
        if not rpm_sensors:  # compatibilidade com snapshots/backends antigos
            rpm_sensors = [
                RpmSensor(
                    fan.id.replace("/control/", "/fan/"),
                    fan.name, fan.hardware, fan.rpm,
                )
                for fan in snap.fans if fan.rpm is not None
            ]
        for sensor in rpm_sensors:
            if (sensor.rpm or 0) > 0:
                name = rpm_sensor_name(cfg, sensor.id, sensor.name)
                add(sensor.hardware, (sensor.id + "#rpm", name, "rpm"))

        return {
            hardware: (component_display_name(cfg, hardware), items)
            for hardware, items in groups.items()
        }

    def _save_component_name(self, hardware: str, editor: QLineEdit) -> None:
        aliases = self.win.manager.config.fans.setdefault("components", {})
        custom = editor.text().strip()
        if custom and custom.casefold() != hardware.casefold():
            aliases[hardware] = custom
        else:
            aliases.pop(hardware, None)
        self.win.manager.save()
        self._rebuild_sensors(self.win.fans.snapshot(), force=True)
        if getattr(self.win, "isengard_page", None) is not None:
            self.win.isengard_page.refresh()

    def _dashboard_layout(self) -> dict:
        cfg = self.win.manager.config.fans
        raw = cfg.get("sensor_dashboard")
        available = list(self._sensors(self.win.fans.snapshot()))
        normalized = sensor_layout.normalize_layout(raw, available)
        if raw != normalized:
            cfg["sensor_dashboard"] = normalized
            self.win.manager.save()
        return normalized

    def _component_color(self, hardware: str, kind: str = "temp") -> str:
        cfg = self.win.manager.config.fans
        layout = cfg.get("sensor_dashboard") or {}
        custom = ((layout.get("components") or {}).get(hardware) or {}).get("color")
        if isinstance(custom, str):
            chosen = QColor(custom)
            if chosen.isValid():
                return chosen.name()
        return "#FF9A3C" if kind == "temp" else "#4DA8FF"

    def _save_dashboard(self, rebuild: bool = True) -> None:
        self.win.manager.save()
        if rebuild:
            self._rebuild_sensors(self.win.fans.snapshot(), force=True)

    def _choose_component_color(self, hardware: str, reset: bool = False) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("sensor_dashboard", sensor_layout.normalize_layout({}, list(self._sensors(
            self.win.fans.snapshot()
        ))))
        if reset:
            sensor_layout.set_component_color(layout, hardware, None)
        else:
            current = self._component_color(hardware)
            color = QColorDialog.getColor(QColor(current), self, f"Cor de {component_display_name(cfg, hardware)}")
            if not color.isValid():
                return
            sensor_layout.set_component_color(layout, hardware, color.name())
        self._save_dashboard()

    def _set_card_collapsed(self, entry_id: str, collapsed: bool) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("sensor_dashboard", self._dashboard_layout())
        sensor_layout.set_card_collapsed(layout, entry_id, collapsed)
        self._save_dashboard()

    def _set_card_span(self, entry_id: str, span: int) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("sensor_dashboard", self._dashboard_layout())
        sensor_layout.set_card_span(layout, entry_id, span)
        self._save_dashboard()

    def _merge_sensor_entries(self, source_id: str, target_id: str) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("sensor_dashboard", self._dashboard_layout())
        group_id = sensor_layout.merge_entries(layout, source_id, target_id)
        if group_id != target_id:
            self.win.toast("Componentes agrupados. Use o menu do cartão para separar.")
            self._save_dashboard()

    def _split_sensor_group(self, group_id: str) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("sensor_dashboard", self._dashboard_layout())
        members = sensor_layout.split_group(layout, group_id)
        if members:
            self.win.toast("Componentes separados.")
            self._save_dashboard()

    def _sensor_card_menu(self, entry_id: str, global_pos) -> None:
        layout = self._dashboard_layout()
        components = sensor_layout.components_for(layout, entry_id)
        if not components:
            return
        menu = QMenu(self)
        collapsed = bool(sensor_layout.entry_settings(layout, entry_id).get("collapsed", False))
        menu.addAction("Expandir" if collapsed else "Minimizar", lambda: self._set_card_collapsed(entry_id, not collapsed))
        colors = menu.addMenu("Cor personalizada")
        for hardware in components:
            title = component_display_name(self.win.manager.config.fans, hardware)
            colors.addAction(title, lambda h=hardware: self._choose_component_color(h))
            colors.addAction(f"Restaurar cor de {title}", lambda h=hardware: self._choose_component_color(h, reset=True))
        width = menu.addMenu("Largura do cartão")
        span = int(sensor_layout.entry_settings(layout, entry_id).get("span", 1))
        for n, title in ((1, "1 coluna"), (2, "2 colunas"), (3, "3 colunas / largura total")):
            action = width.addAction(title)
            action.setCheckable(True)
            action.setChecked(span == n)
            action.triggered.connect(lambda _=False, n=n: self._set_card_span(entry_id, n))
        menu.addSeparator()
        move = menu.addMenu("Mover")
        move.addAction("Para a esquerda / antes", lambda: self._move_sensor_entry(entry_id, -1))
        move.addAction("Para a direita / depois", lambda: self._move_sensor_entry(entry_id, 1))
        groups = layout.get("groups") or {}
        if entry_id in groups:
            menu.addSeparator()
            menu.addAction("Separar componentes", lambda: self._split_sensor_group(entry_id))
            targets = menu.addMenu("Adicionar outro cartão ao grupo")
            for other in layout.get("order", []):
                if other == entry_id:
                    continue
                names = " + ".join(component_display_name(self.win.manager.config.fans, h)
                                   for h in sensor_layout.components_for(layout, other))
                targets.addAction(names or other, lambda _=False, o=other: self._merge_sensor_entries(o, entry_id))
        else:
            others = menu.addMenu("Agrupar com...")
            for other in layout.get("order", []):
                if other == entry_id:
                    continue
                names = " + ".join(component_display_name(self.win.manager.config.fans, h)
                                   for h in sensor_layout.components_for(layout, other))
                others.addAction(names or other, lambda _=False, o=other: self._merge_sensor_entries(entry_id, o))
        menu.exec(global_pos)

    def _move_sensor_entry(self, entry_id: str, delta: int) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.setdefault("sensor_dashboard", self._dashboard_layout())
        sensor_layout.move_entry(layout, entry_id, delta)
        self._save_dashboard()

    def _component_widget(self, hardware: str, display: str, items: list[tuple[str, str, str]],
                          show_heading: bool = True) -> QWidget:
        body = QWidget()
        body.setObjectName("clear")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        if show_heading:
            head = QHBoxLayout()
            head.addWidget(label("Componente", "field"))
            component_editor = QLineEdit(display)
            component_editor.setObjectName("inline")
            component_editor.setAccessibleName(f"Nome do componente {hardware}")
            component_editor.setToolTip(f"Nome compartilhado do componente {hardware} em todas as abas")
            component_editor.editingFinished.connect(
                lambda h=hardware, editor=component_editor: self._save_component_name(h, editor)
            )
            head.addWidget(component_editor, 1)
            color_button = button("●", "icon", tip=f"Escolher cor de {display}")
            color_button.setStyleSheet(f"color: {self._component_color(hardware)};")
            color_button.clicked.connect(lambda _=False, h=hardware: self._choose_component_color(h))
            head.addWidget(color_button)
            bl.addLayout(head)
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, (sid, name, kind) in enumerate(items):
            tile = SensorTile(self, sid, name, kind, hardware)
            self.tiles.append(tile)
            grid.addWidget(tile, i // 2, i % 2)
        bl.addLayout(grid)
        return body

    def _rebuild_sensors(self, snap, force: bool = False) -> None:
        groups = self._sensors(snap)
        signature = tuple(
            (hardware, display, tuple(items))
            for hardware, (display, items) in groups.items()
        )
        if signature == self._sensor_ids and not force:
            return
        self._sensor_ids = signature
        clear_layout(self.sensor_grid)
        self.tiles = []
        self.sensor_cards = {}
        cfg = self.win.manager.config.fans
        layout = sensor_layout.normalize_layout(cfg.get("sensor_dashboard"), list(groups))
        if cfg.get("sensor_dashboard") != layout:
            cfg["sensor_dashboard"] = layout
            self.win.manager.save()

        row = col = 0
        for entry_id in layout.get("order", []):
            hardware_ids = [h for h in sensor_layout.components_for(layout, entry_id) if h in groups]
            if not hardware_ids:
                continue
            prefs = sensor_layout.entry_settings(layout, entry_id)
            span = max(1, min(3, int(prefs.get("span", 1))))
            if col + span > 3:
                row, col = row + 1, 0

            card = SensorDashboardCard(self, entry_id)
            self.sensor_cards[entry_id] = card
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 14, 16, 16)
            card_layout.setSpacing(10)
            is_group = entry_id in (layout.get("groups") or {})
            collapsed = bool(prefs.get("collapsed", False))

            if is_group:
                head = QHBoxLayout()
                head.addWidget(label("Grupo", "field"))
                group_name = QLineEdit(str(prefs.get("name") or "Grupo de sensores"))
                group_name.setObjectName("inline")
                group_name.setAccessibleName("Nome do grupo de sensores")
                group_name.editingFinished.connect(
                    lambda e=entry_id, editor=group_name: self._rename_sensor_group(e, editor)
                )
                head.addWidget(group_name, 1)
                card_layout.addLayout(head)
                content = QWidget()
                content.setObjectName("clear")
                inner = QVBoxLayout(content)
                inner.setContentsMargins(0, 0, 0, 0)
                inner.setSpacing(14)
                for index, hardware in enumerate(hardware_ids):
                    display, items = groups[hardware]
                    if index:
                        separator = QFrame()
                        separator.setFrameShape(QFrame.HLine)
                        separator.setObjectName("line")
                        inner.addWidget(separator)
                    inner.addWidget(self._component_widget(hardware, display, items, show_heading=True))
                card_layout.addWidget(content)
            else:
                hardware = hardware_ids[0]
                display, items = groups[hardware]
                head = QHBoxLayout()
                head.addWidget(label("Componente", "field"))
                component_editor = QLineEdit(display)
                component_editor.setObjectName("inline")
                component_editor.setAccessibleName(f"Nome do componente {hardware}")
                component_editor.setToolTip(f"Nome compartilhado do componente {hardware} em todas as abas")
                component_editor.editingFinished.connect(
                    lambda h=hardware, editor=component_editor: self._save_component_name(h, editor)
                )
                head.addWidget(component_editor, 1)
                color_button = button("●", "icon", tip=f"Escolher cor de {display}")
                color_button.setStyleSheet(f"color: {self._component_color(hardware)};")
                color_button.clicked.connect(lambda _=False, h=hardware: self._choose_component_color(h))
                head.addWidget(color_button)
                card_layout.addLayout(head)
                content = self._component_widget(hardware, display, items, show_heading=False)
                card_layout.addWidget(content)

            if collapsed:
                if is_group:
                    content.setVisible(False)
                else:
                    content.setVisible(False)
            card_layout.addStretch()
            card.enable_child_drag()
            self.sensor_grid.addWidget(card, row, col, 1, span, Qt.AlignTop)
            col += span
            if col >= 3:
                row, col = row + 1, 0
        for c in range(3):
            self.sensor_grid.setColumnStretch(c, 1)

    def _rename_sensor_group(self, group_id: str, editor: QLineEdit) -> None:
        cfg = self.win.manager.config.fans
        layout = cfg.get("sensor_dashboard") or self._dashboard_layout()
        sensor_layout.set_group_name(layout, group_id, editor.text())
        self.win.manager.save()

    # -- atualização ----------------------------------------------------------
    def _rebuild(self, force: bool = False) -> None:
        snap = self.win.fans.snapshot()
        fans = self._visible_fans(snap.fans)
        ids = tuple(f.id for f in fans)
        if ids != self._ids or force:
            self._ids = ids
            if self.expander.content is not None and self.selected not in ids:
                self.expander.set_content(None)
                self.selected = None
                self.rows = {}
            for c in self.cards.values():
                c.setParent(None)
                c.deleteLater()
            self.cards = {}
            for f in fans:
                card = FanCard(self, f)
                card.clicked.connect(lambda _=False, fid=f.id: self.select(fid))
                card.setChecked(f.id == self.selected)
                self.cards[f.id] = card
            self._relayout(force=True)
        self._rebuild_sensors(snap)

    def refresh(self, source=None) -> None:
        snap = self.win.fans.snapshot()
        self.admin.setVisible(not snap.admin)
        self.error.setVisible(not snap.available and bool(snap.error))
        self.error_text.setText(f"Não foi possível ler os sensores: {snap.error}." if snap.error else "")
        self.temps = [t for t in snap.temps if t.value is not None and t.value > 0]
        self.temps_box.setVisible(bool(self.temps) or any((f.rpm or 0) > 0 for f in snap.fans))
        self.fans_box.setVisible(bool(snap.fans))
        self.safety.setVisible(bool(snap.fans))
        self._rebuild()

    def tick(self) -> None:
        if time.monotonic() - self._last < 1.0:
            return
        self._last = time.monotonic()
        snap = self.win.fans.snapshot()
        temps = {t.id: t.value for t in snap.temps}
        for t in snap.temps:
            if t.value is not None and t.value > 0:
                self.hist.setdefault(t.id, deque(maxlen=HISTORY)).append(float(t.value))
        rpm_sensors = list(snap.rpm_sensors)
        if rpm_sensors:
            for sensor in rpm_sensors:
                if sensor.rpm is not None:
                    self.hist.setdefault(sensor.id + "#rpm", deque(maxlen=HISTORY)).append(float(sensor.rpm))
        else:  # compatibilidade com snapshots antigos
            for fan in snap.fans:
                if fan.rpm is not None:
                    self.hist.setdefault(fan.id + "#rpm", deque(maxlen=HISTORY)).append(float(fan.rpm))
        if len([t for t in snap.temps if t.value]) != len(self.temps) or not self.cards:
            self.refresh()
        for tile in self.tiles:
            tile.update()
        for f in snap.fans:
            card = self.cards.get(f.id)
            if card is not None:
                card.fan = f
                card.update()
            r = self.rows.get(f.id)
            if r:
                r.update_live(f, snap.targets.get(f.id), temps)
        self.failsafe.setText("Modo de segurança ativo: fans controladas em 100%." if snap.failsafe else "")
        self.failsafe.setVisible(snap.failsafe)
