"""Ícones de ventoinha e de bomba desenhados em QPainter (giram com o RPM)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

ICON_CHOICES = [("fan", "Ventoinha"), ("pump", "Bomba")]


def default_icon(name: str) -> str:
    return "pump" if "pump" in name.lower() or "bomba" in name.lower() else "fan"


def _blade() -> QPainterPath:
    """Uma pá aerodinâmica numa caixa 64x64 (cubo em 32,32, aponta para cima)."""
    p = QPainterPath(QPointF(32, 32))
    p.cubicTo(28.5, 27, 26, 18, 28.8, 8.2)
    p.cubicTo(30.2, 3.6, 35, 3, 37.6, 5.6)
    p.cubicTo(40.4, 12, 39, 22, 35.5, 29)
    p.closeSubpath()
    return p


def _vane() -> QPainterPath:
    """Palheta curva da bomba."""
    p = QPainterPath(QPointF(32, 32))
    p.cubicTo(33, 25, 31, 17, 25, 9.5)
    p.cubicTo(33, 8, 41, 13, 43, 21)
    p.cubicTo(44, 27, 40, 31, 32, 32)
    p.closeSubpath()
    return p


_BLADE, _VANE = _blade(), _vane()


def draw_fan_icon(g: QPainter, box: QRectF, kind: str, color: QColor, angle: float) -> None:
    """Desenha dentro de ``box`` (quadrado). ``angle`` em graus gira só o rotor; a moldura fica parada."""
    g.save()
    g.setRenderHint(QPainter.Antialiasing)
    g.translate(box.topLeft())
    g.scale(box.width() / 64.0, box.height() / 64.0)
    if kind == "pump":
        g.setPen(QPen(QColor(255, 255, 255, 36), 1.2))
        g.setBrush(QColor(8, 10, 30, 140))
        g.drawEllipse(QRectF(1, 1, 62, 62))
    else:
        frame = QLinearGradient(0, 0, 64, 64)
        frame.setColorAt(0, QColor("#2b2f66"))
        frame.setColorAt(1, QColor("#10122c"))
        g.setPen(QPen(QColor(255, 255, 255, 50), 1))
        g.setBrush(frame)
        g.drawRoundedRect(QRectF(1, 1, 62, 62), 10, 10)
        g.setPen(QPen(QColor(255, 255, 255, 56), 1.2))
        g.setBrush(QColor("#080a1d"))
        g.drawEllipse(QRectF(2.5, 2.5, 59, 59))
        g.setPen(QPen(QColor(255, 255, 255, 64), .7))
        g.setBrush(QColor("#05061a"))
        for cx, cy in ((6, 6), (58, 6), (6, 58), (58, 58)):
            g.drawEllipse(QPointF(cx, cy), 2.6, 2.6)
    g.translate(32, 32)
    g.rotate(angle)
    g.translate(-32, -32)
    if kind == "pump":
        ring = QPen(color, 1.4, Qt.DotLine)
        g.setPen(ring)
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(QRectF(5, 5, 54, 54))
        fill = QLinearGradient(0, 0, 64, 64)
        light = QColor(color)
        light.setAlpha(240)
        dark = QColor("#b46bff")
        dark.setAlpha(150)
        fill.setColorAt(0, light)
        fill.setColorAt(1, dark)
        g.setBrush(fill)
        g.setPen(QPen(QColor(255, 255, 255, 80), .5))
        for k in range(6):
            g.save()
            g.translate(32, 32)
            g.rotate(k * 60)
            g.translate(-32, -32)
            g.drawPath(_VANE)
            g.restore()
        g.setPen(QPen(QColor(255, 255, 255, 64), .8))
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(QPointF(32, 32), 13, 13)
        hub = QRadialGradient(QPointF(28, 28), 12)
        hub.setColorAt(0, QColor("#4a508f"))
        hub.setColorAt(1, QColor("#0a0b1f"))
        g.setBrush(hub)
        g.setPen(QPen(color, 1.6))
        g.drawEllipse(QPointF(32, 32), 8.5, 8.5)
        g.setPen(Qt.NoPen)
        g.setBrush(color)
        g.drawEllipse(QPointF(32, 32), 3, 3)
    else:
        shade = QLinearGradient(26, 0, 40, 0)  # lado de ataque escuro -> borda de fuga clara
        shade.setColorAt(0, QColor("#05061a"))
        shade.setColorAt(.45, color)
        shade.setColorAt(1, QColor(233, 236, 255, 220))
        g.setBrush(shade)
        g.setPen(QPen(QColor(0, 0, 0, 140), .6))
        for k in range(9):
            g.save()
            g.translate(32, 32)
            g.rotate(k * 40)
            g.translate(-32, -32)
            g.drawPath(_BLADE)
            g.setPen(QPen(QColor(255, 255, 255, 140), .7, Qt.SolidLine, Qt.RoundCap))
            g.setBrush(Qt.NoBrush)
            hi = QPainterPath(QPointF(29.6, 9))
            hi.cubicTo(31, 5.8, 34.4, 5.4, 36.2, 7)
            g.drawPath(hi)
            g.setBrush(shade)
            g.setPen(QPen(QColor(0, 0, 0, 140), .6))
            g.restore()
        hub = QRadialGradient(QPointF(28, 28), 12)
        hub.setColorAt(0, QColor("#4a508f"))
        hub.setColorAt(1, QColor("#0a0b1f"))
        g.setBrush(hub)
        g.setPen(QPen(QColor(255, 255, 255, 90), .9))
        g.drawEllipse(QPointF(32, 32), 9.6, 9.6)
        g.setBrush(Qt.NoBrush)
        g.setPen(QPen(color, 1.3))
        g.drawEllipse(QPointF(32, 32), 6.2, 6.2)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor("#e9ecff"))
        g.drawEllipse(QPointF(32, 32), 2.4, 2.4)
    g.restore()
