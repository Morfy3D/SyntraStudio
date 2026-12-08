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
SKIP = {"closeBtn", "icon", "nav", "navHero", "profileBtn", "r5BgThumb", "square", "titleBtn", "tile"}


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
        radius_cap = 10 if name == "chip" else 12
        fill = border = None
        bw = 1.0
        glass = QColor(46, 50, 120, 120) if p.dark else QColor(255, 255, 255, 190)
        edge = QColor(128, 138, 236, 95) if p.dark else QColor(112, 112, 192, 105)
        if not enabled:
            fill = (glass, glass) if name == "primary" else None
            border = edge
        elif name == "primary":
            a = .72 if down else .9 if hover else 1.0
            fill = (_tint("#3D63FF", a), _tint("#A236F0", a))
            border = QColor(190, 160, 255, 170)
        elif name == "chip" and b.isChecked():
            fill = (QColor("#4A26B4"), QColor("#8A2EDC"))
            border = QColor("#B672FF")
        else:
            if name == "quiet":
                fill = (_tint("#7A5CFF", .3 if down else .2),) * 2 if hover or down else None
                border = _tint("#9C7BFF", .7) if hover else None
            else:
                fill = (_tint("#7A5CFF", .42 if down else .3),) * 2 if hover or down else (glass, glass)
                border = _tint("#A878FF", .85) if hover else edge
        if p.flat:  # Dark e Light: cor chapada
            glass, edge = QColor(p.surface), QColor(p.line)
            if not enabled:
                fill = (glass, glass) if name == "primary" else None
                border = edge
            elif name == "primary" or (name == "chip" and b.isChecked()):
                shade = 118 if down else 108 if hover else 100
                fill = (QColor(p.fill).darker(shade), QColor(p.fill2).darker(shade))
                border = None
            else:
                over = QColor(p.raised)
                rest = None if name == "quiet" else (glass, glass)
                fill = (over, over) if hover or down else rest
                border = _tint(p.accent, .7) if hover else None if name == "quiet" else edge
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
