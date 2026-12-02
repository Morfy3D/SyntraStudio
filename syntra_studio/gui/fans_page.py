"""Tela Fans: fans em cards (clicar abre as opções), sensores por componente com gráfico."""

from __future__ import annotations

import time
from collections import deque
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
                               QSizePolicy, QSlider, QVBoxLayout, QWidget)

from .. import elevation
from ..fans import (DEFAULT_FAILSAFE, PRESET_NAMES, PRESETS, FanChannel, RpmSensor, component_display_name,
                    fan_settings, rpm_sensor_name)
from .pages import page_base, section
from .games_page import Expander, GridHost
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

    def __init__(self, page: "FansPage", sid: str, name: str, kind: str) -> None:
        super().__init__()
        self.page, self.sid, self.name, self.kind = page, sid, name, kind  # kind: "temp" | "rpm"
        self.setMinimumSize(150, 92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.page.win.palette
        hist = self.page.hist.get(self.sid) or []
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g.setPen(QPen(QColor(p.line), 1))
        g.setBrush(QColor(p.raised))
        g.drawRoundedRect(r, 10, 10)
        color = QColor("#FF9A3C") if self.kind == "temp" else QColor("#4DA8FF")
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
        self.setFixedSize(CARD_W, CARD_H + GAP)  # o espaço até a fileira de baixo fica dentro do card: nada salta

    def title(self) -> str:
        return fan_settings(self.page.win.manager.config.fans, self.fan).get("name") or self.fan.name

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.page.win.palette
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), CARD_H).adjusted(1.5, 1.5, -1.5, -1.5)
        on, hover = self.isChecked(), self.underMouse()
        g.setBrush(QColor(p.raised) if (on or hover) else QColor(p.surface))
        g.setPen(QPen(QColor(p.accent), 2) if on else QPen(QColor(p.accent if hover else p.line), 1))
        g.drawRoundedRect(r, 14, 14)
        blue = QColor("#4DA8FF")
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


class FansPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.temps = []
        self.rows: dict[str, FanRow] = {}  # só a fan aberta
        self.cards: dict[str, FanCard] = {}
        self.tiles: list[SensorTile] = []
        self.hist: dict[str, deque] = {}
        self.selected: str | None = None
        self._ids: tuple = ()
        self._sensor_ids: tuple = ()
        self._cols = 0
        self._last = 0.0
        page, lay = page_base(label("Fans", "h1"), "Velocidade e temperatura ao vivo. Clique numa fan para deixá-la com o "
                                                     "próprio dispositivo, numa velocidade fixa ou seguindo uma curva.")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        self.admin, al = section("Fans da placa-mãe", "Para ver e controlar as fans ligadas na placa-mãe, o Syntra Studio "
                                                      "precisa rodar como administrador.")
        ab = button("Reabrir como administrador", "primary")
        ab.clicked.connect(win.relaunch_as_admin)
        ab.setEnabled(elevation.supported())
        if not elevation.supported():
            ab.setToolTip("Disponível no app instalado (.exe)")
        al.addWidget(ab, 0, Qt.AlignLeft)
        lay.addWidget(self.admin)

        self.error, el = section("Leitura indisponível")
        self.error_text = label("", "muted", wrap=True)
        el.addWidget(self.error_text)
        lay.addWidget(self.error)

        self.fans_box, fl = section("Fans", "Do dispositivo: a placa-mãe ou a placa de vídeo controlam sozinhas, como sem o "
                                            "Syntra Studio. Ao fechar o app, todas voltam para esse modo.")
        self.host = GridHost()
        self.host.setObjectName("clear")
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setHorizontalSpacing(GAP)
        self.grid.setVerticalSpacing(0)
        self.host.resized.connect(self._relayout)
        self.expander = Expander()
        fl.addWidget(self.host)
        self.empty_toggle = ToggleSwitch("Mostrar saídas sem fan ligada (0 RPM)", False)
        self.empty_toggle.toggled.connect(lambda *_: self._rebuild(force=True))
        win.theme_widget(self.empty_toggle)
        fl.addWidget(self.empty_toggle)
        lay.addWidget(self.fans_box)

        self.temps_box, tl = section("Sensores")
        self.sensor_grid = QGridLayout()
        self.sensor_grid.setHorizontalSpacing(14)
        self.sensor_grid.setVerticalSpacing(14)
        tl.addLayout(self.sensor_grid)
        lay.addWidget(self.temps_box)

        self.safety, sl = section("Segurança", "Se uma temperatura seguida por alguma curva passar deste limite, ou um "
                                               "sensor parar de responder, todas as fans controladas vão a 100%.")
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
        show_empty = self.empty_toggle.isChecked()
        return [f for f in fans if show_empty or "gpu" in f.id.lower() or (f.rpm or 0) > 0
                or fan_settings(self.win.manager.config.fans, f)["mode"] != "auto"]

    # -- fans em cards ----------------------------------------------------------
    def _row_of(self, fid: str | None) -> int | None:
        ids = list(self.cards)
        if fid not in ids or not self._cols:
            return None
        return ids.index(fid) // self._cols

    def _relayout(self, force: bool = False) -> None:
        cols = max(1, (self.host.width() + GAP) // (CARD_W + GAP)) if self.host.width() > 0 else 4
        if cols == self._cols and not force:
            return
        self._cols = cols
        sel = self._row_of(self.selected if self.expander.content is not None else None)
        while self.grid.count():
            self.grid.takeAt(0)
        cards = list(self.cards.values())
        for i, card in enumerate(cards):
            r = i // cols
            self.grid.addWidget(card, r + (1 if sel is not None and r > sel else 0), i % cols, Qt.AlignLeft | Qt.AlignTop)
        for c in range(cols + 1):
            self.grid.setColumnStretch(c, 1 if c == cols else 0)
        last = (len(cards) - 1) // cols if cards else 0
        self.grid.addWidget(self.expander, sel + 1 if sel is not None else last + 1, 0, 1, cols + 1)
        self.expander.setVisible(sel is not None)

    def select(self, fid: str) -> None:
        if fid == self.selected and self.expander.content is not None:
            self._close()
            return
        if self.expander.content is not None and self._row_of(fid) != self._row_of(self.selected):
            self.expander.h.setDuration(170)
            self.expander.close(after=lambda: self._open(fid))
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
        cfg = self.win.manager.config.fans
        for gi, (hardware, (display, items)) in enumerate(groups.items()):
            box = QFrame()
            box.setObjectName("zoneEditor")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 14, 16, 16)
            bl.setSpacing(10)
            head = QHBoxLayout()
            title = label("Componente", "field")
            head.addWidget(title)
            component_editor = QLineEdit(display)
            component_editor.setObjectName("inline")
            component_editor.setAccessibleName(f"Nome do componente {hardware}")
            component_editor.setToolTip(f"Nome compartilhado do componente {hardware} em todas as abas")
            component_editor.editingFinished.connect(
                lambda h=hardware, editor=component_editor: self._save_component_name(h, editor)
            )
            head.addWidget(component_editor, 1)
            bl.addLayout(head)
            grid = QGridLayout()
            grid.setSpacing(10)
            for i, (sid, name, kind) in enumerate(items):
                tile = SensorTile(self, sid, name, kind)
                self.tiles.append(tile)
                grid.addWidget(tile, i // 2, i % 2)
            bl.addLayout(grid)
            bl.addStretch()
            self.sensor_grid.addWidget(box, gi // 3, gi % 3, Qt.AlignTop)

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
