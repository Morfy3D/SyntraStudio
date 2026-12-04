"""Componentes visuais do Syntra Studio ("mesa de luz")."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget, QWidgetItem,
)

from ..color import RGB
from ..devices.base import Zone
from .theme import DARK, Palette

# ===================================================================== ícones
_ICONS: dict[str, Callable[[QPainterPath], None]] = {}


def _icon(name):
    def deco(fn):
        _ICONS[name] = fn
        return fn
    return deco


# --- interface
@_icon("all")
def _(p):
    for x in (6, 12, 18):
        for y in (6, 12, 18):
            p.addEllipse(QPointF(x, y), 1.6, 1.6)


@_icon("profiles")
def _(p):
    p.moveTo(12, 3); p.lineTo(21, 8); p.lineTo(12, 13); p.lineTo(3, 8); p.closeSubpath()
    p.moveTo(3, 12); p.lineTo(12, 17); p.lineTo(21, 12)
    p.moveTo(3, 16); p.lineTo(12, 21); p.lineTo(21, 16)


@_icon("settings")
def _(p):
    for y, x in ((6, 8), (12, 16), (18, 9)):
        p.moveTo(4, y); p.lineTo(x - 2, y); p.moveTo(x + 2, y); p.lineTo(20, y)
        p.addEllipse(QPointF(x, y), 2, 2)


@_icon("sun")
def _(p):
    p.addEllipse(QPointF(12, 12), 4, 4)
    for a in range(0, 360, 45):
        r = math.radians(a)
        p.moveTo(12 + 7 * math.cos(r), 12 + 7 * math.sin(r)); p.lineTo(12 + 9.5 * math.cos(r), 12 + 9.5 * math.sin(r))


@_icon("moon")
def _(p):
    p.moveTo(20, 14)
    p.cubicTo(18.8, 18.5, 14, 21.5, 9, 19.6); p.cubicTo(3.6, 17.5, 1.8, 10.8, 5.3, 6.4)
    p.cubicTo(6.6, 4.8, 8.3, 3.9, 10, 4); p.cubicTo(7.8, 9.5, 12.5, 16, 20, 14)


@_icon("bell")
def _(p):
    p.moveTo(6, 16); p.lineTo(6, 11); p.cubicTo(6, 7, 8.5, 4.5, 12, 4.5); p.cubicTo(15.5, 4.5, 18, 7, 18, 11)
    p.lineTo(18, 16); p.lineTo(19.5, 17.5); p.lineTo(4.5, 17.5); p.closeSubpath()
    p.moveTo(10, 20); p.cubicTo(10.5, 21.3, 13.5, 21.3, 14, 20)


@_icon("refresh")
def _(p):
    p.moveTo(20, 10); p.cubicTo(18.5, 5, 12, 2.5, 7, 5.5); p.lineTo(3, 8)
    p.moveTo(3, 3); p.lineTo(3, 8); p.lineTo(8, 8)
    p.moveTo(4, 14); p.cubicTo(5.5, 19, 12, 21.5, 17, 18.5); p.lineTo(21, 16)
    p.moveTo(21, 21); p.lineTo(21, 16); p.lineTo(16, 16)


@_icon("power")
def _(p):
    p.moveTo(12, 3); p.lineTo(12, 12)
    p.arcMoveTo(QRectF(4, 5, 16, 16), 60); p.arcTo(QRectF(4, 5, 16, 16), 60, -300)  # abertura em cima


@_icon("plus")
def _(p):
    p.moveTo(12, 5); p.lineTo(12, 19); p.moveTo(5, 12); p.lineTo(19, 12)


@_icon("more")
def _(p):
    for x in (6, 12, 18):
        p.addEllipse(QPointF(x, 12), 1.3, 1.3)


@_icon("check")
def _(p):
    p.moveTo(5, 12); p.lineTo(9.5, 16.5); p.lineTo(19, 7)


@_icon("min")
def _(p):
    p.moveTo(7, 12); p.lineTo(17, 12)


@_icon("max")
def _(p):
    p.addRect(QRectF(7, 7, 10, 10))


@_icon("restore")
def _(p):
    p.addRect(QRectF(7, 9, 8, 8)); p.moveTo(9, 7); p.lineTo(17, 7); p.lineTo(17, 15)


@_icon("close")
def _(p):
    p.moveTo(7, 7); p.lineTo(17, 17); p.moveTo(17, 7); p.lineTo(7, 17)


@_icon("edit")
def _(p):
    p.moveTo(4, 20); p.lineTo(4, 16); p.lineTo(15, 5); p.lineTo(19, 9); p.lineTo(8, 20); p.closeSubpath()


# --- dispositivos e saídas
@_icon("keyboard")
def _(p):
    p.addRoundedRect(QRectF(2, 6, 20, 12), 2, 2)
    for x in (5.5, 9, 12.5, 16, 19):
        p.moveTo(x - 0.5, 9.5); p.lineTo(x, 9.5)
        p.moveTo(x - 0.5, 12); p.lineTo(x, 12)
    p.moveTo(8, 15); p.lineTo(16, 15)


@_icon("mouse")
def _(p):
    p.addRoundedRect(QRectF(7, 3, 10, 18), 5, 5); p.moveTo(12, 3.5); p.lineTo(12, 8.5)


@_icon("game")
def _(p):
    p.addRoundedRect(QRectF(2.5, 7, 19, 11), 5.5, 5.5)
    p.moveTo(7, 10); p.lineTo(7, 15); p.moveTo(4.5, 12.5); p.lineTo(9.5, 12.5)
    p.addEllipse(QRectF(15, 10, 2, 2)); p.addEllipse(QRectF(17, 13, 2, 2))


@_icon("motherboard")
def _(p):
    p.addRoundedRect(QRectF(4, 3, 16, 18), 1.5, 1.5)
    p.addRect(QRectF(7, 6, 6, 6))            # soquete do processador
    p.moveTo(16, 6); p.lineTo(16, 13)         # slots de memória
    p.moveTo(18, 6); p.lineTo(18, 13)
    p.moveTo(7, 16); p.lineTo(17, 16)         # slot PCIe
    p.moveTo(7, 18.5); p.lineTo(12, 18.5)


@_icon("gpu")
def _(p):
    p.moveTo(2, 5); p.lineTo(2, 20)           # suporte
    p.addRoundedRect(QRectF(4, 7, 18, 10), 2, 2)
    p.addEllipse(QPointF(10, 12), 3, 3); p.addEllipse(QPointF(17, 12), 3, 3)
    p.moveTo(6, 17); p.lineTo(6, 19.5); p.lineTo(14, 19.5); p.lineTo(14, 17)


@_icon("ram")
def _(p):
    p.addRoundedRect(QRectF(2, 8, 20, 8), 1, 1)
    for x in (5, 9, 13, 17):
        p.addRect(QRectF(x, 10, 2.5, 3))
    p.moveTo(2, 18.5); p.lineTo(11, 18.5); p.moveTo(13, 18.5); p.lineTo(22, 18.5)


@_icon("controller")
def _(p):
    p.addRoundedRect(QRectF(5, 4, 14, 11), 2, 2)
    p.addEllipse(QPointF(12, 9.5), 2, 2)
    for x in (7, 10, 13, 16):
        p.moveTo(x + 0.5, 15); p.lineTo(x + 0.5, 20)


@_icon("fan")
def _(p):
    p.addEllipse(QPointF(12, 12), 9, 9)
    p.addEllipse(QPointF(12, 12), 1.8, 1.8)
    for a in (0, 120, 240):
        r = math.radians(a)
        cx, cy = 12 + 2 * math.cos(r), 12 + 2 * math.sin(r)
        r2 = math.radians(a + 50)
        p.moveTo(cx, cy)
        p.quadTo(12 + 7.5 * math.cos(r), 12 + 7.5 * math.sin(r), 12 + 6.5 * math.cos(r2), 12 + 6.5 * math.sin(r2))


@_icon("pump")
def _(p):
    p.addEllipse(QRectF(6, 4, 12, 4))
    p.moveTo(6, 6); p.lineTo(6, 17); p.moveTo(18, 6); p.lineTo(18, 17)
    p.arcMoveTo(QRectF(6, 15, 12, 4), 180); p.arcTo(QRectF(6, 15, 12, 4), 180, 180)
    p.moveTo(18, 9); p.lineTo(21.5, 9); p.lineTo(21.5, 4)
    p.moveTo(6, 9); p.lineTo(2.5, 9); p.lineTo(2.5, 4)


@_icon("strip")
def _(p):
    p.addRoundedRect(QRectF(2, 9, 20, 6), 3, 3)
    for x in (6, 10, 14, 18):
        p.addEllipse(QPointF(x, 12), 0.9, 0.9)


@_icon("cooler")
def _(p):
    p.addRoundedRect(QRectF(3, 4, 18, 16), 2, 2)
    for x in (7, 10, 13, 16):
        p.moveTo(x + 0.5, 7); p.lineTo(x + 0.5, 17)


@_icon("headset")
def _(p):
    p.moveTo(4, 15); p.lineTo(4, 12); p.cubicTo(4, 7, 7.5, 4, 12, 4); p.cubicTo(16.5, 4, 20, 7, 20, 12); p.lineTo(20, 15)
    p.addRoundedRect(QRectF(3, 13, 4, 7), 1.5, 1.5); p.addRoundedRect(QRectF(17, 13, 4, 7), 1.5, 1.5)


@_icon("case")
def _(p):
    p.addRoundedRect(QRectF(6, 2, 12, 20), 2, 2)
    p.addEllipse(QPointF(12, 9), 3, 3); p.addEllipse(QPointF(12, 16), 2, 2)


@_icon("light")
def _(p):
    p.moveTo(9, 18); p.lineTo(15, 18); p.moveTo(10, 21); p.lineTo(14, 21)
    p.moveTo(9, 15.5); p.cubicTo(6, 13.5, 5, 10.5, 6.5, 7.5); p.cubicTo(8.5, 3.5, 15.5, 3.5, 17.5, 7.5)
    p.cubicTo(19, 10.5, 18, 13.5, 15, 15.5)


@_icon("speaker")
def _(p):
    p.addRoundedRect(QRectF(6, 2, 12, 20), 2, 2)
    p.addEllipse(QPointF(12, 14), 3.5, 3.5); p.addEllipse(QPointF(12, 6.5), 1.2, 1.2)


@_icon("generic")
def _(p):
    p.addRoundedRect(QRectF(4, 4, 16, 16), 4, 4); p.addEllipse(QPointF(12, 12), 2.5, 2.5)


DEVICE_ICONS = [("keyboard", "Teclado"), ("mouse", "Mouse"), ("motherboard", "Placa-mãe"), ("gpu", "Placa de vídeo"),
                ("ram", "Memória"), ("controller", "Controladora ARGB"), ("fan", "Fan"), ("pump", "Bomba / water cooler"),
                ("cooler", "Radiador / cooler"), ("strip", "Fita de LED"), ("case", "Gabinete"), ("headset", "Headset"),
                ("speaker", "Caixa de som"), ("light", "Luminária"), ("generic", "Outro")]
ZONE_KINDS = [("strip", "Fita de LED"), ("fan", "Fan"), ("pump", "Bomba do water cooler"), ("cooler", "Radiador / cooler"),
              ("case", "Gabinete"), ("light", "Luminária"), ("generic", "Outro")]
ICON_NAMES = dict(DEVICE_ICONS)


def default_icon(type_name: str) -> str:
    t = type_name.lower()
    for key, icon in (("controle de jogo", "game"), ("teclado", "keyboard"), ("keypad", "keyboard"), ("mousepad", "generic"), ("mouse", "mouse"),
                      ("placa-mãe", "motherboard"), ("placa de vídeo", "gpu"), ("memória", "ram"), ("cooler", "cooler"),
                      ("fita", "controller"), ("headset", "headset"), ("gabinete", "case"), ("caixa de som", "speaker"),
                      ("luz", "light")):
        if key in t:
            return icon
    return "generic"


def make_icon(name: str, color: str, size: int = 20, width: float = 1.6) -> QIcon:
    return QIcon(icon_pixmap(name, color, size, width))


def icon_pixmap(name: str, color: str, size: int = 20, width: float = 1.6) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    g = QPainter(pm)
    g.setRenderHint(QPainter.Antialiasing)
    g.scale(size / 24, size / 24)
    path = QPainterPath()
    _ICONS.get(name, _ICONS["generic"])(path)
    g.setPen(QPen(QColor(color), width * 24 / size, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    g.drawPath(path)
    g.end()
    return pm


# ================================================================ utilidades
def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if role:
        lbl.setObjectName(role)
    lbl.setWordWrap(wrap)
    if wrap:
        lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return lbl


def button(text: str = "", role: str | None = None, tip: str | None = None, icon: QIcon | None = None,
           size: int = 32) -> QPushButton:
    b = QPushButton(text)
    if role:
        b.setObjectName(role)
    if not text and role in (None, "icon"):
        b.setObjectName("icon")
        b.setFixedSize(size, size)
    if icon is not None:
        b.setIcon(icon)
        b.setIconSize(QSize(18, 18))
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)  # contorno de foco só para quem navega pelo teclado
    if tip:
        b.setToolTip(tip)
    b.setAccessibleName(text or tip or "")
    return b


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("line")
    return f


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def clear_layout(lay: QLayout) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout():
            clear_layout(it.layout())


class ThemedWidget:
    """Mixin: recebe a paleta atual (para o que é desenhado com QPainter)."""

    palette_: Palette = DARK

    def set_theme(self, p: Palette) -> None:
        self.palette_ = p
        self.update()  # type: ignore[attr-defined]


class ElidedLabel(QLabel):
    """Uma linha que encurta com "…" em vez de alargar o layout."""

    def __init__(self, text: str = "", role: str | None = None) -> None:
        super().__init__()
        if role:
            self.setObjectName(role)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._elide()

    def text_full(self) -> str:
        return self._full

    def _elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(10, self.width())))

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._elide()

    def minimumSizeHint(self) -> QSize:
        return QSize(10, super().minimumSizeHint().height())


class FlowLayout(QLayout):
    """Layout que quebra linha quando falta espaço (para as fichas de efeito)."""

    def __init__(self, spacing: int = 6) -> None:
        super().__init__()
        self._items: list = []
        self._spacing = spacing

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientations(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x = rect.x()
                y += line + self._spacing
                line = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line = max(line, hint.height())
        return y + line - rect.y()


# =========================================================== contador de LEDs
class Stepper(QWidget):
    """Número com botões − e + (o QSpinBox do Qt desenha mal as setas com estilo próprio)."""

    valueChanged = Signal(int)

    def __init__(self, lo: int, hi: int, value: int, suffix: str = "", name: str = "") -> None:
        super().__init__()
        self.setObjectName("clear")
        self.lo, self.hi = lo, hi
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.minus = button("−", "quiet", tip="Menos")
        self.plus = button("+", "quiet", tip="Mais")
        for b in (self.minus, self.plus):
            b.setFixedSize(28, 30)
            b.setAutoRepeat(True)
            b.setStyleSheet("padding: 0; font-size: 16px;")
        self.edit = QLineEdit()
        self.edit.setFixedWidth(48)
        self.edit.setAlignment(Qt.AlignCenter)
        self.edit.setAccessibleName(name)
        from PySide6.QtGui import QIntValidator
        self.edit.setValidator(QIntValidator(lo, hi, self.edit))
        lay.addWidget(self.minus)
        lay.addWidget(self.edit)
        lay.addWidget(self.plus)
        if suffix:
            lay.addWidget(label(suffix, "value"))
        self.minus.clicked.connect(lambda: self.setValue(self.value() - 1))
        self.plus.clicked.connect(lambda: self.setValue(self.value() + 1))
        self.edit.editingFinished.connect(lambda: self.setValue(self.value()))
        self._v = None
        self.setValue(value)

    def value(self) -> int:
        t = self.edit.text()
        return int(t) if t.isdigit() else (self._v or 0)

    def setValue(self, v: int) -> None:  # noqa: N802
        v = max(self.lo, min(self.hi, int(v)))
        self.edit.setText(str(v))
        self.minus.setEnabled(v > self.lo)
        self.plus.setEnabled(v < self.hi)
        if v != self._v:
            first = self._v is None
            self._v = v
            if not first:
                self.valueChanged.emit(v)


# ============================================================== faixa de luz
class LightBar(QWidget, ThemedWidget):
    """A luz real que sai do dispositivo/saída, como o medidor de um mixer.

    Mostra as cores na ordem dos LEDs (não a posição física). Apagado vira
    uma linha neutra."""

    def __init__(self, height: int = 6) -> None:
        super().__init__()
        self.colors: list[RGB] = []
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_colors(self, colors: list[RGB]) -> None:
        self.colors = colors
        self.update()

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        cols = self.colors
        lit = [c for c in cols if c.r + c.g + c.b > 12]
        if not lit:
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(p.line))
            g.drawRoundedRect(r, rad, rad)
            g.end()
            return
        n = len(cols)
        step = max(1, n // 48)
        sample = cols[::step]
        grad = QLinearGradient(r.topLeft(), r.topRight())
        off = QColor(p.line)
        for i, c in enumerate(sample):
            q = QColor(c.r, c.g, c.b) if c.r + c.g + c.b > 12 else off
            grad.setColorAt(i / max(1, len(sample) - 1), q)
        g.setPen(Qt.NoPen)
        g.setBrush(grad)
        g.drawRoundedRect(r, rad, rad)
        g.end()


class IconBadge(QWidget, ThemedWidget):
    """Ícone do dispositivo num quadrado suave, com a cor da luz atual numa borda inferior."""

    def __init__(self, icon: str, size: int = 36) -> None:
        super().__init__()
        self.icon = icon
        self.glow: QColor | None = None
        self.setFixedSize(size, size)

    def set_icon(self, icon: str) -> None:
        self.icon = icon
        self.update()

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g.setPen(QPen(QColor(p.line), 1))
        g.setBrush(QColor(p.raised))
        g.drawRoundedRect(r, 9, 9)
        s = int(self.width() * 0.56)
        g.drawPixmap(int((self.width() - s) / 2), int((self.height() - s) / 2), icon_pixmap(self.icon, p.text, s))
        g.end()


# ================================================================ controles
class ToggleSwitch(QAbstractButton, ThemedWidget):
    """Interruptor 34×20 com rótulo opcional à esquerda."""

    def __init__(self, text: str = "", checked: bool = False) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setText(text)
        self.setAccessibleName(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Expanding if text else QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(38 + (fm.horizontalAdvance(self.text()) + 16 if self.text() else 0), 28)

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        track = QRectF(self.width() - 36, (self.height() - 20) / 2, 34, 20)
        if not self.isEnabled():
            g.setOpacity(0.45)
        if self.text():
            g.setPen(QColor(p.text))
            g.drawText(QRectF(0, 0, track.left() - 10, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if on:
            grad = QLinearGradient(track.topLeft(), track.topRight())
            grad.setColorAt(0, QColor(p.accent))
            grad.setColorAt(1, QColor(p.amber))
            g.setPen(Qt.NoPen)
            g.setBrush(grad)
        else:
            g.setPen(QPen(QColor(p.line), 1))
            g.setBrush(QColor(p.raised))
        g.drawRoundedRect(track, 10, 10)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(p.on_accent if on else p.muted))
        g.setBrush(QColor("#FFFFFF" if on else p.muted))
        g.drawEllipse(QRectF(track.left() + (17 if on else 3), track.top() + 3, 14, 14))
        if self.hasFocus():
            g.setPen(QPen(QColor(p.accent), 2))
            g.setBrush(Qt.NoBrush)
            g.drawRoundedRect(track.adjusted(-3, -3, 3, 3), 13, 13)
        g.end()

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)


class ChipGroup(QWidget):
    """Escolha única em fichas que quebram linha."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str | None = None) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.flow = FlowLayout(6)
        self.setLayout(self.flow)
        self.group = QButtonGroup(self)
        self.group.setExclusive(False)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = button(text, "chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            self.flow.addWidget(b)
            self.buttons[key] = b
        self.set_value(value)

    def _pick(self, key: str) -> None:
        self.set_value(key)
        self.changed.emit(key)

    def set_value(self, value: str | None) -> None:
        for k, b in self.buttons.items():
            b.setChecked(k == value)

    def value(self) -> str | None:
        return next((k for k, b in self.buttons.items() if b.isChecked()), None)


class Toast(QLabel):
    """Mensagem curta no rodapé (sucesso, falha parcial, erro)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAccessibleName("Notificação")
        self.hide()
        self._fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._fx)
        self._anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(lambda: self._anim.endValue() == 0.0 and self.hide())
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._fade_out)
        self.animate = True

    def show_message(self, text: str, kind: str = "info", ms: int = 3000) -> None:
        self.setProperty("kind", kind)
        repolish(self)
        self.setText(text)
        self.setMaximumWidth(min(560, self.parentWidget().width() - 48))
        self.adjustSize()
        self.place()
        self.raise_()
        self.show()
        self._anim.stop()
        if self.animate:
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._fx.setOpacity(1)
        self._timer.start(ms if kind != "error" else max(ms, 6000))

    def place(self) -> None:
        pw = self.parentWidget()
        self.move((pw.width() - self.width()) // 2, pw.height() - self.height() - 150)

    def _fade_out(self) -> None:
        if not self.animate:
            self.hide()
            return
        self._anim.stop()
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.start()


# ============================================================ seletor de cor
PRESETS = ["#ffffff", "#ff2d2d", "#ff8a1f", "#ffd21f", "#2bd66b", "#1fd2c8", "#2f6bff", "#8b5cff", "#ff3fae"]


class _SV(QWidget, ThemedWidget):
    moved = Signal()
    released = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.h, self.s, self.v = 0.7, 0.6, 1.0
        self.setFixedSize(232, 150)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Saturação e brilho (setas ajustam)")

    def paintEvent(self, _ev) -> None:
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        g.setClipPath(path)
        g.fillRect(r, QColor.fromHsvF(self.h, 1, 1))
        w = QLinearGradient(r.topLeft(), r.topRight())
        w.setColorAt(0, QColor(255, 255, 255))
        w.setColorAt(1, QColor(255, 255, 255, 0))
        g.fillRect(r, w)
        b = QLinearGradient(r.topLeft(), r.bottomLeft())
        b.setColorAt(0, QColor(0, 0, 0, 0))
        b.setColorAt(1, QColor(0, 0, 0))
        g.fillRect(r, b)
        g.setClipping(False)
        inner = r.adjusted(6, 6, -6, -6)
        pt = QPointF(inner.left() + self.s * inner.width(), inner.top() + (1 - self.v) * inner.height())
        g.setPen(QPen(QColor(0, 0, 0, 120), 3))
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(pt, 6, 6)
        g.setPen(QPen(QColor("#ffffff"), 2))
        g.drawEllipse(pt, 6, 6)
        if self.hasFocus():
            g.setPen(QPen(QColor(self.palette_.accent), 2))
            g.drawPath(path)
        g.end()

    def _at(self, pos) -> None:
        r = QRectF(self.rect()).adjusted(7, 7, -7, -7)
        self.s = min(1.0, max(0.0, (pos.x() - r.left()) / r.width()))
        self.v = min(1.0, max(0.0, 1 - (pos.y() - r.top()) / r.height()))
        self.update()
        self.moved.emit()

    def mousePressEvent(self, ev) -> None:
        self._at(ev.position())

    def mouseMoveEvent(self, ev) -> None:
        if ev.buttons() & Qt.LeftButton:
            self._at(ev.position())

    def mouseReleaseEvent(self, _ev) -> None:
        self.released.emit()

    def keyPressEvent(self, ev) -> None:
        d = {Qt.Key_Left: (-.03, 0), Qt.Key_Right: (.03, 0), Qt.Key_Up: (0, .03), Qt.Key_Down: (0, -.03)}.get(ev.key())
        if d is None:
            return super().keyPressEvent(ev)
        self.s = min(1.0, max(0.0, self.s + d[0]))
        self.v = min(1.0, max(0.0, self.v + d[1]))
        self.update()
        self.moved.emit()

    def keyReleaseEvent(self, ev) -> None:
        if not ev.isAutoRepeat() and ev.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self.released.emit()


class _Hue(QWidget, ThemedWidget):
    moved = Signal()
    released = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.h = 0.7
        self.setFixedSize(232, 16)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Matiz (setas ajustam)")

    def paintEvent(self, _ev) -> None:
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        grad = QLinearGradient(r.topLeft(), r.topRight())
        for i in range(7):
            grad.setColorAt(i / 6, QColor.fromHsvF((i / 6) % 1.0, 1, 1))
        g.setPen(Qt.NoPen)
        g.setBrush(grad)
        g.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        x = r.left() + 6 + self.h * (r.width() - 12)
        g.setPen(QPen(QColor("#ffffff"), 2))
        g.setBrush(QColor.fromHsvF(self.h, 1, 1))
        g.drawEllipse(QPointF(x, self.height() / 2), 6.5, 6.5)
        if self.hasFocus():
            g.setPen(QPen(QColor(self.palette_.accent), 2))
            g.setBrush(Qt.NoBrush)
            g.drawEllipse(QPointF(x, self.height() / 2), 9, 9)
        g.end()

    def _at(self, pos) -> None:
        self.h = min(0.999, max(0.0, (pos.x() - 7) / (self.width() - 14)))
        self.update()
        self.moved.emit()

    def mousePressEvent(self, ev) -> None:
        self._at(ev.position())

    def mouseMoveEvent(self, ev) -> None:
        if ev.buttons() & Qt.LeftButton:
            self._at(ev.position())

    def mouseReleaseEvent(self, _ev) -> None:
        self.released.emit()

    def keyPressEvent(self, ev) -> None:
        step = {Qt.Key_Left: -0.01, Qt.Key_Right: 0.01}.get(ev.key())
        if step is None:
            return super().keyPressEvent(ev)
        self.h = (self.h + step) % 1.0
        self.update()
        self.moved.emit()

    def keyReleaseEvent(self, ev) -> None:
        if not ev.isAutoRepeat() and ev.key() in (Qt.Key_Left, Qt.Key_Right):
            self.released.emit()


class _Swatch(QPushButton):
    def __init__(self, color: str, size: int = 22) -> None:
        super().__init__()
        self.color = color
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(color.upper())
        self.setAccessibleName(f"Cor {color.upper()}")
        r = size // 2
        self.setStyleSheet(f"QPushButton {{ background: {color}; border: 1px solid rgba(128,128,128,90); border-radius: {r}px; padding: 0; }}"
                           f"QPushButton:focus {{ border: 2px solid palette(highlight); }}")


class ColorPopup(QFrame, ThemedWidget):
    """Janelinha de cor: quadro, matiz, HEX, predefinidas e recentes."""

    changing = Signal(str)
    committed = Signal(str)

    def __init__(self, parent: QWidget, color: str, recent: list[str], palette: Palette) -> None:
        super().__init__(parent, Qt.Popup)
        self.setObjectName("popup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.palette_ = palette
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        self.sv = _SV()
        self.hue = _Hue()
        for w in (self.sv, self.hue):
            w.set_theme(palette)
        lay.addWidget(self.sv)
        lay.addWidget(self.hue)
        row = QHBoxLayout()
        self.chip = QLabel()
        self.chip.setFixedSize(30, 30)
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        self.hex.setAccessibleName("Cor em hexadecimal")
        self.hex.setToolTip("Seis dígitos, ex.: #A98BFF; Enter aplica")
        self.hex.returnPressed.connect(self._hex)
        row.addWidget(self.chip)
        row.addWidget(self.hex, 1)
        lay.addLayout(row)
        for title, colors in (("Predefinidas", PRESETS), ("Recentes", recent[:9])):
            if not colors:
                continue
            lay.addWidget(label(title, "small"))
            r = QHBoxLayout()
            r.setSpacing(4)
            for c in colors:
                s = _Swatch(c)
                s.clicked.connect(lambda _=False, c=c: self._set(c, commit=True))
                r.addWidget(s)
            r.addStretch()
            lay.addLayout(r)
        self.sv.moved.connect(self._moved)
        self.hue.moved.connect(self._hue_moved)
        self.sv.released.connect(lambda: self.committed.emit(self.color))
        self.hue.released.connect(lambda: self.committed.emit(self.color))
        self.color = ""
        self._set(color)

    def _set(self, color: str, commit: bool = False) -> None:
        q = QColor(color)
        if not q.isValid():
            return
        self.color = q.name()
        h, s, v, _ = q.getHsvF()
        if h >= 0:
            self.sv.h = self.hue.h = h
        self.sv.s, self.sv.v = s, v
        self.sv.update()
        self.hue.update()
        self._fields()
        if commit:
            self.committed.emit(self.color)

    def _fields(self) -> None:
        if not self.hex.hasFocus():
            self.hex.setText(self.color.upper())
        self.chip.setStyleSheet(f"background: {self.color}; border: 1px solid {self.palette_.line}; border-radius: 8px;")

    def _moved(self) -> None:
        self.color = QColor.fromHsvF(self.hue.h, self.sv.s, self.sv.v).name()
        self._fields()
        self.changing.emit(self.color)

    def _hue_moved(self) -> None:
        self.sv.h = self.hue.h
        self.sv.update()
        self._moved()

    def _hex(self) -> None:
        t = self.hex.text().strip()
        t = t if t.startswith("#") else "#" + t
        if len(t) == 7 and QColor(t).isValid():
            self.hex.setStyleSheet("")
            self.hex.clearFocus()
            self._set(t, commit=True)
        else:
            self.hex.setStyleSheet(f"border: 2px solid {self.palette_.error};")
            self.hex.setToolTip("Use seis dígitos hexadecimais, por exemplo #A98BFF")


class ColorButton(QPushButton):
    """Amostra de cor; abre a janelinha de cor ao clicar."""

    changing = Signal(str)
    committed = Signal(str)

    def __init__(self, color: str, name: str, recent_provider: Callable[[], list[str]], palette_provider) -> None:
        super().__init__()
        self.name = name
        self.recent = recent_provider
        self.pal = palette_provider
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(34)
        self.clicked.connect(self._open)
        self.set_color(color)

    def set_color(self, color: str, mixed: bool = False) -> None:
        self.color = QColor(color).name()
        p = self.pal()
        text = "Várias" if mixed else self.color.upper()
        self.setText(f"   {text}")
        self.setAccessibleName(f"{self.name}: {text}")
        pm = QPixmap(36, 36)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        g = QPainter(pm)
        g.setRenderHint(QPainter.Antialiasing)
        g.setPen(QPen(QColor(p.line), 1))
        g.setBrush(QColor(self.color) if not mixed else QColor(p.faint))
        g.drawRoundedRect(QRectF(0.5, 0.5, 17, 17), 5, 5)
        g.end()
        self.setIcon(QIcon(pm))
        self.setIconSize(QSize(18, 18))

    def _open(self) -> None:
        pop = ColorPopup(self.window(), self.color, self.recent(), self.pal())
        pop.changing.connect(lambda c: (self.set_color(c), self.changing.emit(c)))
        pop.committed.connect(lambda c: (self.set_color(c), self.committed.emit(c)))
        pop.adjustSize()
        pos = self.mapToGlobal(QPoint(0, self.height() + 6))
        screen = self.screen().availableGeometry()
        if pos.y() + pop.height() > screen.bottom():
            pos = self.mapToGlobal(QPoint(0, -pop.height() - 6))
        pos.setX(min(pos.x(), screen.right() - pop.width() - 8))
        pop.move(pos)
        pop.show()
        pop.sv.setFocus()


# ============================================================ teclas (pintar)
def readable_on(c: QColor) -> QColor:
    return QColor("#111118") if 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue() > 150 else QColor("#f5f4fb")


class KeyMap(QWidget, ThemedWidget):
    """Teclas na grade que o OpenRGB informa, sempre quadradas; no modo Personalizado dá para pintar."""

    painted = Signal(int)
    MAX_CELL = 40.0
    MIN_CELL = 14.0

    def __init__(self, zone: Zone) -> None:
        super().__init__()
        self.zone = zone
        self.colors: list[RGB | None] = []
        self.paint_enabled = False
        self.drag_paint = True  # arrastar pinta várias teclas (o seletor de teclas desliga isso)
        self._hover = -1
        self.setMouseTracking(True)
        sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def _dims(self) -> tuple[int, int]:
        return self.zone.matrix if self.zone.matrix else (1, max(1, self.zone.led_count))

    def _cell(self, w: float | None = None) -> float:
        _rows, cols = self._dims()
        w = self.width() if w is None else w
        return max(self.MIN_CELL, min(self.MAX_CELL, (w - 2) / cols))

    # -- desenho físico (teclas com largura real: Enter alto, Espaço largo...) --------------------
    def _units(self) -> tuple[float, float] | None:
        g = [x for x in (self.zone.geometry or []) if x]
        return (max(x + w for x, _y, w, _h in g), max(y + h for _x, y, _w, h in g)) if g else None

    def _unit(self, w: float | None = None) -> float:
        uw, _uh = self._units()
        w = self.width() if w is None else w
        return max(12.0, min(48.0, (w - 4) / uw))

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        if self._units():
            return int(self._units()[1] * self._unit(w)) + 4
        rows, _cols = self._dims()
        return int(rows * self._cell(w)) + 4

    def sizeHint(self) -> QSize:  # noqa: N802
        if self._units():
            uw, uh = self._units()
            return QSize(int(uw * 48) + 4, int(uh * 48) + 4)
        rows, cols = self._dims()
        return QSize(int(cols * self.MAX_CELL) + 2, int(rows * self.MAX_CELL) + 4)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        rows, cols = self._dims()
        return QSize(int(cols * self.MIN_CELL) + 2, int(rows * self.MIN_CELL) + 4)

    def _cells(self):
        if self._units():
            uw, _uh = self._units()
            u = self._unit()
            x0 = (self.width() - uw * u) / 2
            for i, g in enumerate(self.zone.geometry):
                if g:
                    x, y, w, h = g
                    yield i, QRectF(x0 + x * u + 2, 2 + y * u + 2, w * u - 4, h * u - 4)
            return
        rows, cols = self._dims()
        s = self._cell()
        x0 = (self.width() - cols * s) / 2  # centralizado: o teclado não estica
        for i in range(self.zone.led_count):
            r, c = divmod(i, cols)
            yield i, QRectF(x0 + c * s + 2, 2 + r * s + 2, s - 4, s - 4)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        labels = self.zone.labels
        s = self._unit() if self._units() else self._cell()
        f = QFont(self.font())
        f.setPixelSize(max(7, int(s * 0.25)))
        g.setFont(f)
        radius = max(3.0, s * 0.16)
        for i, rect in self._cells():
            if self._empty(i):
                continue
            c = self.colors[i] if i < len(self.colors) else None
            lit = c is not None and c.r + c.g + c.b > 12
            base = QColor(c.r, c.g, c.b) if lit else QColor(p.raised)
            if lit:  # halo suave em volta da tecla acesa
                halo = QColor(base)
                halo.setAlpha(70)
                g.setPen(Qt.NoPen)
                g.setBrush(halo)
                g.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), radius + 2, radius + 2)
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0, base.lighter(118))
            grad.setColorAt(1, base.darker(106))
            edge = QColor(p.accent) if i == self._hover and self.paint_enabled else (
                base.lighter(135) if lit else QColor(p.line))
            if not lit and i != self._hover:
                edge.setAlphaF(0.6)
            g.setPen(QPen(edge, 1))
            g.setBrush(grad)
            g.drawRoundedRect(rect, radius, radius)
            if labels and i < len(labels) and rect.width() > 16:
                g.setPen(readable_on(base) if lit else QColor(p.muted))
                g.drawText(rect, Qt.AlignCenter, labels[i])
        if self._units():  # peças sem LED do desenho (ex.: o knob do Ucal Pro)
            uw, _uh = self._units()
            u = self._unit()
            x0 = (self.width() - uw * u) / 2
            for x, y, w, h in getattr(self.zone, "knobs", []):
                r = QRectF(x0 + x * u + 2 + w * u * 0.08, 4 + y * u + h * u * 0.04, w * u * 0.84 - 4, h * u * 0.84 - 4)
                g.setPen(QPen(QColor(p.line), 1))
                g.setBrush(QColor(p.raised).darker(130))
                g.drawEllipse(r)
                g.setPen(QPen(QColor(p.muted), 2))
                c = r.center()
                g.drawLine(c, QPointF(c.x(), r.top() + r.height() * 0.22))
        g.end()

    def _empty(self, i: int) -> bool:
        """Célula sem tecla. Com desenho físico vale o nome (a barra de espaço não tem legenda)."""
        if self.zone.geometry:
            return i >= len(self.zone.geometry) or self.zone.geometry[i] is None
        labels = self.zone.labels
        return bool(labels) and i < len(labels) and not labels[i]

    def _hit(self, pos) -> int | None:
        return next((i for i, r in self._cells() if r.contains(pos) and not self._empty(i)), None)

    def _tip(self, i: int | None) -> None:
        keys = self.zone.keys
        self.setToolTip(keys[i] if i is not None and i < len(keys) and keys[i] else "")

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        self._paint(ev.position())

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        i = self._hit(ev.position())
        if i != self._hover:
            self._hover = -1 if i is None else i
            self._tip(i)
            self.update()
        if ev.buttons() & Qt.LeftButton and self.drag_paint:
            self._paint(ev.position())

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self._hover = -1
        self.update()
        super().leaveEvent(ev)

    def _paint(self, pos) -> None:
        if self.paint_enabled:
            i = self._hit(pos)
            if i is not None:
                self.painted.emit(i)


# ============================================================ barra de título
class BrandMark(QWidget):
    def __init__(self, size: int = 18) -> None:
        super().__init__()
        self.setFixedSize(size, int(size * 1.12))

    def paintEvent(self, _ev) -> None:
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        poly = QPolygonF([QPointF(x * w, y * h) for x, y in ((0.5, 0.05), (1, 0.5), (0.5, 0.95), (0, 0.5))])
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0, QColor("#5fe1ff"))
        grad.setColorAt(1, QColor("#2b7fff"))
        g.setPen(Qt.NoPen)
        g.setBrush(grad)
        g.drawPolygon(poly)
        g.end()


class BellButton(QPushButton, ThemedWidget):
    """Sino das notificações; ganha um ponto quando há atualização."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("titleBtn")
        self.setFixedSize(46, 54)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.has_news = False
        self.setAccessibleName("Notificações")

    def set_news(self, on: bool) -> None:
        self.has_news = on
        self.setToolTip("Atualização disponível" if on else "Notificações")
        self.setAccessibleName("Notificações: atualização disponível" if on else "Notificações")
        self.update()

    def paintEvent(self, ev) -> None:
        super().paintEvent(ev)
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        s = 18  # centralizado na barra, no mesmo tamanho visual dos outros ícones
        x, y = (self.width() - s) // 2, (self.height() - s) // 2
        g.drawPixmap(x, y, icon_pixmap("bell", "#E3EEF5", s))
        if self.has_news:
            g.setPen(QPen(QColor(p.bg), 2))
            g.setBrush(QColor(p.amber))
            g.drawEllipse(QPointF(x + s - 2, y + 3), 4.5, 4.5)
        g.end()


TITLE_H = 54  # altura da barra de título (logo maior e botões mais confortáveis)


class TitleBar(QWidget, ThemedWidget):
    """Barra de título própria: arrastar move a janela, duplo clique maximiza."""

    def __init__(self, window: QWidget) -> None:
        super().__init__()
        self.setObjectName("titleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.win = window
        self.setFixedHeight(TITLE_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 0, 0, 0)
        lay.setSpacing(0)
        logo = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
        if logo.exists():  # logo oficial (letras claras: a barra de título é sempre escura)
            pm = QPixmap(str(logo))
            pm.setDevicePixelRatio(pm.height() / 38)
            mark = QLabel()
            mark.setPixmap(pm)
            mark.setAccessibleName("Syntra Studio")
            lay.addWidget(mark)
        else:
            lay.addWidget(BrandMark())
            lay.addSpacing(10)
            lay.addWidget(label("SYNTRA", "brand"))
            lay.addSpacing(4)
            lay.addWidget(label("STUDIO", "brandSub"), 0, Qt.AlignVCenter)
        lay.addStretch()
        self.theme_btn = QPushButton()
        self.bell = BellButton()
        self.min_btn = QPushButton()
        self.max_btn = QPushButton()
        self.close_btn = QPushButton()
        for b, tip in ((self.theme_btn, "Tema"), (self.min_btn, "Minimizar"), (self.max_btn, "Maximizar"),
                       (self.close_btn, "Fechar para a bandeja")):
            b.setObjectName("closeBtn" if b is self.close_btn else "titleBtn")
            b.setFixedSize(50 if b in (self.min_btn, self.max_btn, self.close_btn) else 46, TITLE_H)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setIconSize(QSize(16, 16))
        lay.addWidget(self.theme_btn)
        lay.addWidget(self.bell)
        lay.addSpacing(8)
        sep = QFrame()
        sep.setFixedSize(1, 26)
        sep.setStyleSheet("background: #1E2C38;")
        lay.addWidget(sep)
        lay.addSpacing(8)
        lay.addWidget(self.min_btn)
        lay.addWidget(self.max_btn)
        lay.addWidget(self.close_btn)
        self.min_btn.clicked.connect(window.showMinimized)
        self.max_btn.clicked.connect(self.toggle_max)
        self.close_btn.clicked.connect(window.close)

    def set_theme(self, p: Palette) -> None:
        super().set_theme(p)
        bar_text = "#E3EEF5"  # a barra de título é sempre escura
        self.theme_btn.setIcon(make_icon("sun" if p.dark else "moon", bar_text, 18))
        self.min_btn.setIcon(make_icon("min", bar_text, 16, 1.2))
        self.close_btn.setIcon(make_icon("close", bar_text, 16, 1.2))
        self.update_max()
        self.bell.set_theme(p)

    def update_max(self) -> None:
        p = self.palette_
        maxed = self.win.isMaximized()
        self.max_btn.setIcon(make_icon("restore" if maxed else "max", "#E3EEF5", 16, 1.2))
        self.max_btn.setToolTip("Restaurar" if maxed else "Maximizar")

    def toggle_max(self) -> None:
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self.toggle_max()


# ================================================== envio com limitação
class Throttle:
    """No máximo uma chamada a cada ``interval_ms`` por chave; o último valor sempre é enviado."""

    def __init__(self, parent, interval_ms: int = 70) -> None:
        self.parent = parent
        self.interval = interval_ms
        self._timers: dict[str, QTimer] = {}
        self._pending: dict[str, Callable[[], None]] = {}

    def call(self, key: str, fn: Callable[[], None]) -> None:
        t = self._timers.get(key)
        if t is None:
            t = QTimer(self.parent, singleShot=True, interval=self.interval)
            t.timeout.connect(lambda k=key: self._fire(k))
            self._timers[key] = t
        if t.isActive():
            self._pending[key] = fn
            return
        fn()
        t.start()

    def flush(self, key: str, fn: Callable[[], None]) -> None:
        self._pending.pop(key, None)
        fn()
        t = self._timers.get(key)
        if t:
            t.start()

    def _fire(self, key: str) -> None:
        fn = self._pending.pop(key, None)
        if fn:
            fn()
            self._timers[key].start()



# =================================================================== FUTURISM
def chamfer_path(r: QRectF, cut: float) -> QPainterPath:
    """Retângulo com dois cantos cortados (superior esquerdo e inferior direito)."""
    p = QPainterPath()
    p.moveTo(r.left() + cut, r.top())
    p.lineTo(r.right(), r.top())
    p.lineTo(r.right(), r.bottom() - cut)
    p.lineTo(r.right() - cut, r.bottom())
    p.lineTo(r.left(), r.bottom())
    p.lineTo(r.left(), r.top() + cut)
    p.closeSubpath()
    return p


def vivid(colors: list[RGB]) -> QColor | None:
    """A cor acesa mais viva (a média de um arco-íris daria branco), no brilho máximo."""
    best, score = None, -1.0
    for c in colors[:: max(1, len(colors) // 64)]:
        mx, mn = max(c.r, c.g, c.b), min(c.r, c.g, c.b)
        if mx < 12:
            continue
        s = (mx - mn) / mx + mx / 2550
        if s > score:
            best, score = c, s
    if best is None:
        return None
    m = max(best.r, best.g, best.b, 1)
    return QColor(round(best.r / m * 255), round(best.g / m * 255), round(best.b / m * 255))


class HudBackdrop(QWidget, ThemedWidget):
    """Fundo: grade técnica fina e anéis de radar à direita."""

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.fillRect(self.rect(), QColor(p.bg))
        grid = QColor(p.accent)
        grid.setAlphaF(0.05 if p.dark else 0.07)
        g.setPen(QPen(grid, 1))
        step = 44
        for x in range(0, self.width(), step):
            g.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step):
            g.drawLine(0, y, self.width(), y)
        g.setRenderHint(QPainter.Antialiasing)
        ring = QColor(p.line)
        c = QPointF(self.width() + 130, self.height() * 0.42)
        g.setPen(QPen(ring, 1))
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(c, 310, 310)
        dashed = QPen(ring, 1, Qt.DashLine)
        g.setPen(dashed)
        g.drawEllipse(c, 220, 220)
        g.end()


class Section(QFrame, ThemedWidget):
    """Seção chanfrada com o traço ciano no canto (desenhada à mão: o QSS não corta cantos)."""

    CUT = 14

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("chamfer")
        self.setAttribute(Qt.WA_StyledBackground, False)

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        edge = QColor(p.line)
        edge.setAlphaF(0.65)  # borda mais suave
        g.setPen(QPen(edge, 1))
        fill = QLinearGradient(r.topLeft(), r.bottomLeft())  # leve luz de cima
        top = QColor(p.surface)
        fill.setColorAt(0, top.lighter(106) if p.dark else top)
        fill.setColorAt(1, top)
        g.setBrush(fill)
        g.drawRoundedRect(r, 16, 16)
        g.end()


class DeviceTile(QAbstractButton, ThemedWidget):
    """Bloco da barra superior: hexágono com o ícone aceso na cor real do dispositivo e o nome."""

    def __init__(self, key: str, text: str, icon: str) -> None:
        super().__init__()
        self.key = key
        self.icon_name = icon
        self.bar = None
        self.live: QColor | None = None
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(56)
        self.setMinimumWidth(140)
        self.setText(text)
        self.setAccessibleName(text)
        self.err = QLabel(self)
        self.err.setObjectName("error")
        self.err.move(self.width() - 22, 6)
        self.err.resize(16, 16)
        self.err.raise_()

    def set_theme(self, p) -> None:
        super().set_theme(p)

    def set_text(self, text: str) -> None:
        self.setText(text)
        self.setAccessibleName(text)
        self.setToolTip(text)
        self.update()

    def set_live(self, color: QColor | None) -> None:
        if color != self.live:
            self.live = color
            self.update()

    PURPLE = "#B14DFF"

    def _split(self, fm, width: float) -> tuple[str, str]:
        """Primeira linha com as palavras que cabem; o resto vai para a segunda (mais discreta)."""
        words, first = self.text().split(), ""
        while words and fm.horizontalAdvance((first + " " + words[0]).strip()) <= width:
            first = (first + " " + words.pop(0)).strip()
        if not first and words:
            first = words.pop(0)
        return first, " ".join(words)

    def paintEvent(self, _ev) -> None:
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on, hover = self.isChecked(), self.underMouse()
        purple = QColor(self.PURPLE)
        if on:  # selecionado: fundo roxo e borda em degradê ciano -> roxo
            fill = QLinearGradient(r.topLeft(), r.bottomLeft())
            top, bottom = QColor(purple), QColor(purple)
            top.setAlphaF(0.22 if p.dark else 0.14)
            bottom.setAlphaF(0.10 if p.dark else 0.06)
            fill.setColorAt(0, top)
            fill.setColorAt(1, bottom)
            g.setBrush(fill)
            edge = QLinearGradient(r.topLeft(), r.topRight())
            edge.setColorAt(0, QColor(p.accent))
            edge.setColorAt(1, purple)
            g.setPen(QPen(QBrush(edge), 1.5))
        else:
            g.setBrush(QColor(p.surface))
            g.setPen(QPen(QColor(p.accent) if hover else QColor(p.line), 1))
        g.drawRoundedRect(r, 10, 10)
        color = purple if on else (QColor(p.accent) if self.live is not None or self.key == "all" else QColor(p.faint))
        name_font = QFont(self.font())
        name_font.setPixelSize(13)
        name_font.setWeight(QFont.DemiBold)
        sub_font = QFont(self.font())
        sub_font.setPixelSize(11)
        g.drawPixmap(14, int(self.height() / 2 - 12), icon_pixmap(self.icon_name, color.name(), 24, 1.6))
        g.setFont(name_font)
        g.setPen(QColor(p.text))
        text_rect = QRectF(48, 0, self.width() - 58, self.height())
        g.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft,
                   g.fontMetrics().elidedText(self.text(), Qt.ElideRight, int(text_rect.width())))
        if self.hasFocus():
            g.setPen(QPen(QColor(p.accent), 2, Qt.DashLine))
            g.setBrush(Qt.NoBrush)
            g.drawRoundedRect(r.adjusted(3, 3, -3, -3), 8, 8)
        g.end()

    def enterEvent(self, ev) -> None:
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:
        self.update()
        super().leaveEvent(ev)
