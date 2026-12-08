"""Pintura do visual "vidro": painéis translúcidos, bordas em degradê, brilhos e o fundo.

Tudo é desenhado com QPainter. QGraphicsEffect (sombra/opacidade) redesenha o widget fora da tela a cada quadro e
travava as animações, por isso não é usado.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient

from .theme import SYNTRA, Palette

current = SYNTRA  # tema em uso, para os desenhos que não recebem a paleta


def alpha(color, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def edge_gradient(r: QRectF, p: Palette, selected: bool = False) -> QLinearGradient:
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    if p.flat and not selected:
        for stop in (0, 1):
            g.setColorAt(stop, QColor(p.line))
    elif selected:
        g.setColorAt(0, QColor(p.accent))
        g.setColorAt(1, QColor(p.amber))
    else:
        k = 1.0 if p.dark else 1.15
        g.setColorAt(0, alpha("#8C9BFF", .40 * k))
        g.setColorAt(.5, alpha("#6A6FE0", .16 * k))
        g.setColorAt(1, alpha("#B070FF", .34 * k))
    return g


def panel_fill(r: QRectF, p: Palette, strength: float = 1.0) -> QLinearGradient:
    """Fundo translúcido de um painel (o degradê do fundo da janela continua aparecendo por trás)."""
    g = QLinearGradient(r.topLeft(), r.bottomLeft())
    if p.flat:
        for stop in (0, 1):
            g.setColorAt(stop, QColor(p.surface))
    elif p.dark:
        g.setColorAt(0, QColor(40, 44, 108, min(255, int(118 * strength))))
        g.setColorAt(1, QColor(14, 16, 50, min(255, int(128 * strength))))
    else:
        g.setColorAt(0, QColor(255, 255, 255, min(255, int(215 * strength))))
        g.setColorAt(1, QColor(248, 249, 255, min(255, int(165 * strength))))
    return g


def panel(g: QPainter, r: QRectF, p: Palette, radius: float = 18, selected: bool = False, strength: float = 1.0) -> None:
    g.save()
    g.setPen(Qt.NoPen)
    g.setBrush(panel_fill(r, p, strength))
    g.drawRoundedRect(r, radius, radius)
    if selected:
        t = QLinearGradient(r.topLeft(), r.bottomRight())
        t.setColorAt(0, alpha(p.accent, .13 if p.flat else .12))
        t.setColorAt(1, alpha(p.amber, .10 if p.flat else .28))
        g.setBrush(t)
        g.drawRoundedRect(r, radius, radius)
    g.setBrush(Qt.NoBrush)
    g.setPen(QPen(QBrush(edge_gradient(r, p, selected)), 1.6 if selected else 1.0))
    g.drawRoundedRect(r, radius, radius)
    g.restore()


def violet_fill(r: QRectF) -> QLinearGradient:
    """O preenchimento das seleções (lateral e abas): roxo no Syntra, ciano indo ao roxo no Dark e no Light."""
    g = QLinearGradient(r.topLeft(), r.topRight())
    g.setColorAt(0, QColor(current.fill))
    if current.flat:
        g.setColorAt(.5, QColor(current.fill))
    g.setColorAt(1, QColor(current.fill2))
    return g


def backdrop(width: int, height: int, p: Palette, dpr: float = 1.0) -> QPixmap:
    """O fundo da janela: nos temas chapados, uma cor só; no Syntra, azul-noite com um degradê discreto.

    É desenhado uma vez por tamanho/tema; as faixas de luz repintam 25 vezes por segundo e só copiam um pedaço.
    """
    pm = QPixmap(max(1, round(width * dpr)), max(1, round(height * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QColor(p.bg))
    if p.flat:
        return pm
    g = QPainter(pm)
    g.setRenderHint(QPainter.Antialiasing)
    full = QRectF(0, 0, width, height)
    base = QLinearGradient(0, 0, width, height)
    if p.dark:
        base.setColorAt(0, QColor("#0D0F2B"))
        base.setColorAt(.55, QColor("#0C0B27"))
        base.setColorAt(1, QColor("#0A0A20"))
    else:
        base.setColorAt(0, QColor("#EDF1FB"))
        base.setColorAt(1, QColor("#E6E4F7"))
    g.fillRect(full, base)
    k = .6
    for fx, fy, fr, color, a in ((.50, -.10, .46, "#2A55FF", .55), (.74, .02, .36, "#7B2FF0", .46),
                                 (-.02, .92, .44, "#9B22D8", .46), (1.04, .66, .40, "#3550F0", .30),
                                 (.46, 1.16, .46, "#1B9CE0", .18), (.40, .45, .55, "#2A2A8A", .22)):
        glow_ = QRadialGradient(QPointF(width * fx, height * fy), max(1.0, width * fr))
        glow_.setColorAt(0, alpha(color, a * k))
        glow_.setColorAt(.45, alpha(color, a * k * .45))
        glow_.setColorAt(1, alpha(color, 0))
        g.fillRect(full, glow_)
    g.end()
    return pm
