"""Tela Fans: RPM e temperaturas ao vivo, modos e curvas de cada fan."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QSlider, QVBoxLayout, QWidget

from .. import elevation
from ..fans import DEFAULT_FAILSAFE, PRESET_NAMES, PRESETS, FanChannel, fan_settings
from .pages import page_base, section
from .widgets import ChipGroup, Stepper, ThemedWidget, ToggleSwitch, button, clear_layout, label

if TYPE_CHECKING:
    from .app import MainWindow

T_MIN, T_MAX = 20.0, 100.0
MODES = [("auto", "Do dispositivo"), ("fixed", "Fixo"), ("curve", "Curva")]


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


class FansPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.temps = []
        self.rows: dict[str, FanRow] = {}
        self._ids: tuple = ()
        self._last = 0.0
        page, lay = page_base(label("Fans", "h1"), "Velocidade e temperatura ao vivo. Cada fan pode ficar com o próprio "
                                                     "dispositivo, numa velocidade fixa ou seguir uma curva.")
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

        self.temps_box, tl = section("Temperaturas")
        self.temp_grid = QGridLayout()
        self.temp_grid.setHorizontalSpacing(12)
        self.temp_grid.setVerticalSpacing(12)
        tl.addLayout(self.temp_grid)
        lay.addWidget(self.temps_box)

        self.fans_box, fl = section("Fans", "Do dispositivo: a placa-mãe ou a placa de vídeo controlam sozinhas, como sem o "
                                            "Syntra Studio. Ao fechar o app, todas voltam para esse modo.")
        self.rows_lay = QVBoxLayout()
        self.rows_lay.setSpacing(0)
        fl.addLayout(self.rows_lay)
        self.empty_toggle = ToggleSwitch("Mostrar saídas sem fan ligada (0 RPM)", False)
        self.empty_toggle.toggled.connect(lambda *_: self._rebuild(force=True))
        win.theme_widget(self.empty_toggle)
        fl.addWidget(self.empty_toggle)
        lay.addWidget(self.fans_box)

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

    def _rebuild(self, force: bool = False) -> None:
        snap = self.win.fans.snapshot()
        fans = self._visible_fans(snap.fans)
        ids = tuple(f.id for f in fans)
        if ids == self._ids and not force:
            return
        self._ids = ids
        clear_layout(self.rows_lay)
        self.rows = {}
        for i, f in enumerate(fans):
            r = FanRow(self, f, first=i == 0)
            self.win.theme_widget(r)
            self.rows[f.id] = r
            self.rows_lay.addWidget(r)
        clear_layout(self.temp_grid)
        self.temp_values = {}
        cols = 4
        for i, tmp in enumerate(self.temps):
            card = QFrame()
            card.setObjectName("zoneEditor")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 12)
            cl.setSpacing(2)
            name = label(tmp.name, "field")
            name.setToolTip(f"{tmp.name} ({tmp.hardware})")
            cl.addWidget(name)
            cl.addWidget(label(tmp.hardware, "small"))
            v = label("—", "tempValue")
            cl.addWidget(v)
            self.temp_values[tmp.id] = v
            self.temp_grid.addWidget(card, i // cols, i % cols)

    def refresh(self, source=None) -> None:
        snap = self.win.fans.snapshot()
        self.admin.setVisible(not snap.admin)
        self.error.setVisible(not snap.available and bool(snap.error))
        self.error_text.setText(f"Não foi possível ler os sensores: {snap.error}." if snap.error else "")
        self.temps = [t for t in snap.temps if t.value is not None and t.value > 0]
        self.temps_box.setVisible(bool(self.temps))
        self.fans_box.setVisible(bool(snap.fans))
        self.safety.setVisible(bool(snap.fans))
        self._rebuild()

    def tick(self) -> None:
        if time.monotonic() - self._last < 1.0:
            return
        self._last = time.monotonic()
        snap = self.win.fans.snapshot()
        temps = {t.id: t.value for t in snap.temps}
        if len([t for t in snap.temps if t.value]) != len(self.temps) or not self.rows:
            self.refresh()
        for tid, v in getattr(self, "temp_values", {}).items():
            val = temps.get(tid)
            v.setText("—" if val is None else f"{val:.0f} °C")
        for f in snap.fans:
            r = self.rows.get(f.id)
            if r:
                r.update_live(f, snap.targets.get(f.id), temps)
        self.failsafe.setText("Modo de segurança ativo: fans controladas em 100%." if snap.failsafe else "")
        self.failsafe.setVisible(snap.failsafe)
