"""Fundo dos botões pintado com antialiasing.

O stylesheet do Qt não suaviza o recorte de fundos arredondados, o que deixa as
pílulas em gradiente serrilhadas. O tema deixa o fundo/borda desses botões
transparentes e este filtro pinta a pílula antes do Qt desenhar o texto.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QPushButton, QToolButton

# botões com visual próprio no stylesheet: não mexe
SKIP = {"closeBtn", "icon", "nav", "navHero", "r5BgThumb", "square", "titleBtn"}


def _tint(color: str, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


class SmoothButtons(QObject):
    def __init__(self, palette, parent=None):
        super().__init__(parent)
        self.palette = palette

    def set_palette(self, palette) -> None:
        self.palette = palette

    @staticmethod
    def handles(w) -> bool:
        if isinstance(w, QToolButton):
            return w.objectName() == "r5Tool"
        if not isinstance(w, QPushButton) or w.isFlat():
            return False
        if w.objectName() in SKIP:
            return False
        return "background" not in w.styleSheet()

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Paint and isinstance(obj, QAbstractButton) and self.handles(obj):
            self.paint(obj)
        return False

    def paint(self, b: QAbstractButton) -> None:
        p = self.palette
        name = b.objectName()
        enabled = b.isEnabled()
        hover = enabled and b.underMouse()
        down = enabled and b.isDown()
        focus = b.hasFocus() and b.focusPolicy() != Qt.NoFocus and name != "r5Tool"
        radius_cap = 14 if name == "chip" else 17
        fill = border = None
        bw = 1.0
        solid = name == "primary" or (name == "chip" and b.isChecked())
        if not enabled:
            fill = (QColor(p.raised), QColor(p.raised)) if name == "primary" else None
            border = QColor(p.line)
        elif solid:
            a = .7 if down else .85 if hover else 1.0
            fill = (_tint(p.accent, a), _tint(p.amber, a))
        else:
            if name == "quiet":
                a = .34 if down else .22 if hover else 0
            elif name == "chip":
                a = .3 if down else .2 if hover else .12
            else:
                a = .42 if down else .30 if hover else .16
            if a:
                fill = (_tint(p.accent, a), _tint(p.amber, a))
            border = QColor(p.accent) if hover else _tint(p.accent, .35 if name == "quiet" else .45)
        if focus:
            border, bw = QColor(p.text if name == "primary" else p.accent), 2.0

        r = QRectF(b.rect()).adjusted(bw / 2, bw / 2, -bw / 2, -bw / 2)
        radius = min(radius_cap, r.height() / 2)
        qp = QPainter(b)
        qp.setRenderHint(QPainter.Antialiasing)
        if fill:
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, fill[0])
            g.setColorAt(1, fill[1])
            qp.setBrush(g)
        else:
            qp.setBrush(Qt.NoBrush)
        qp.setPen(QPen(border, bw) if border is not None else Qt.NoPen)
        qp.drawRoundedRect(r, radius, radius)
        qp.end()
