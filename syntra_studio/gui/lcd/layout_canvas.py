"""Editor visual do layout do LCD ROUND5: widgets de sensor/texto arrastáveis sobre a mídia.

``LayoutCanvas`` é dono da cena, dos itens e da renderização; não sabe de onde vêm as leituras nem onde o
layout é salvo. A página passa três funções: tamanho do painel, leituras atuais e "layout mudou".
Cada item guarda o dicionário salvo em ``item.spec`` (formato de ``round5_model.normalize_widget``).

A cena vive sempre na orientação lógica do quadro (a que é gravada no layout e enviada ao LCD). O giro só da
prévia (``set_view_rotation``) gira a *vista*: o Qt converte o mouse de volta para a cena, então arrastar um
widget com a prévia girada grava a posição certa.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QTransform,
)
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsPixmapItem, QGraphicsScene, QGraphicsTextItem, QGraphicsView, QStyle,
)

from ...round5_model import DEFAULT_FONT, FONT_SIZE_RANGE, format_widget, new_element, new_widget, normalize_widget

BACKGROUND = "#101318"
OUTSIDE = "#05080D"      # em volta do quadro do LCD no editor (o quadro fica destacado)
SELECTION_COLOR = "#00D4FF"
MIN_VISIBLE_PX = 12
TEXT_HANDLE_R = 4.5   # quanto de cada widget precisa ficar dentro do painel ao arrastar


class DraggableLayoutTextItem(QGraphicsTextItem):
    """Texto do layout ROUND5 que pode ser arrastado livremente no canvas."""

    # Ligado só enquanto o canvas gera o quadro do LCD: o contorno de seleção é auxílio do editor e não
    # pode aparecer na imagem enviada.
    exporting = False

    def __init__(self, spec: dict, on_moved=None):
        super().__init__()
        self.spec = spec
        self.on_moved = on_moved
        self._handle = -1
        self._start = None
        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.setZValue(10)
        self.apply_style()

    def apply_style(self) -> None:
        size = max(FONT_SIZE_RANGE[0], min(FONT_SIZE_RANGE[1], int(self.spec.get("font_size", 22))))
        color = QColor(str(self.spec.get("color") or "#FFFFFF"))
        self.setDefaultTextColor(color if color.isValid() else QColor("#FFFFFF"))
        font = QFont(str(self.spec.get("font") or DEFAULT_FONT))
        font.setPixelSize(size)
        font.setBold(bool(self.spec.get("bold", True)))
        self.setFont(font)
        self.setVisible(bool(self.spec.get("visible", True)))
        rect = self.boundingRect()
        self.setTransformOriginPoint(rect.center())
        self.setRotation(float(self.spec.get("rotation", 0)))

    def paint(self, painter, option, widget=None) -> None:
        # O QGraphicsTextItem desenharia o próprio tracejado de seleção (e iria para o LCD no render).
        option.state &= ~(QStyle.State_Selected | QStyle.State_HasFocus)
        super().paint(painter, option, widget)
        if self.isSelected() and not DraggableLayoutTextItem.exporting:
            pen = QPen(QColor(SELECTION_COLOR), 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.boundingRect())
            painter.setPen(QPen(QColor(SELECTION_COLOR), 1.5))
            painter.setBrush(QColor("#FFFFFF"))
            for p in self._corners():
                painter.drawEllipse(p, TEXT_HANDLE_R, TEXT_HANDLE_R)

    # -- tamanho pelo mouse: arrastar um canto aumenta/diminui a fonte -------------------
    def _corners(self) -> list[QPointF]:
        r = self.boundingRect()
        return [r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()]

    def _corner_at(self, pos: QPointF) -> int:
        if not self.isSelected():
            return -1
        return next((i for i, p in enumerate(self._corners())
                     if (p - pos).manhattanLength() <= TEXT_HANDLE_R * 2.4), -1)

    def hoverMoveEvent(self, ev) -> None:  # noqa: N802
        i = self._corner_at(ev.pos())
        self.setCursor((Qt.SizeFDiagCursor, Qt.SizeBDiagCursor, Qt.SizeBDiagCursor, Qt.SizeFDiagCursor)[i]
                       if i >= 0 else Qt.SizeAllCursor)
        super().hoverMoveEvent(ev)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        self._handle = self._corner_at(ev.pos())
        if self._handle >= 0 and ev.button() == Qt.LeftButton:
            self._start = (int(self.spec.get("font_size", 22)), self.boundingRect().width(), ev.scenePos(),
                           QPointF(self.pos()))
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._handle < 0 or self._start is None:
            return super().mouseMoveEvent(ev)
        size0, width0, press, pos0 = self._start
        d = QTransform().rotate(-self.rotation()).map(ev.scenePos() - press)
        dx = d.x() if self._handle in (1, 3) else -d.x()
        scale = max(0.1, (width0 + dx) / max(1.0, width0))
        size = max(FONT_SIZE_RANGE[0], min(FONT_SIZE_RANGE[1], round(size0 * scale)))
        if size != self.spec.get("font_size"):
            old = self.boundingRect()
            self.spec["font_size"] = size
            self.apply_style()
            new = self.boundingRect()
            # o canto oposto fica no lugar
            ox = old.width() - new.width() if self._handle in (0, 2) else 0.0
            oy = old.height() - new.height() if self._handle in (0, 1) else 0.0
            self.setPos(self.pos() + QPointF(ox, oy))
            if self.on_moved:
                self.on_moved(self)
        ev.accept()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if self._handle >= 0:
            self._handle = -1
            self._start = None
            if self.on_moved:
                self.on_moved(self)
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene() is not None:
            value = self._clamped(value)
        result = super().itemChange(change, value)
        if change == QGraphicsItem.ItemPositionHasChanged:
            if self.on_moved:
                self.on_moved(self)
        return result

    def _clamped(self, pos: QPointF) -> QPointF:
        """Mantém um pedaço do widget dentro do painel: arrastado para fora ele sumiria sem volta."""
        rect = self.scene().sceneRect()
        if rect.isEmpty():
            return pos
        bounds = self.boundingRect()
        x = max(rect.left() - bounds.width() + MIN_VISIBLE_PX, min(rect.right() - MIN_VISIBLE_PX, pos.x()))
        y = max(rect.top() - bounds.height() + MIN_VISIBLE_PX, min(rect.bottom() - MIN_VISIBLE_PX, pos.y()))
        return QPointF(x, y)


HANDLE_R = 5.0


def _color(text: str, fallback: str = "#FFFFFF") -> QColor:
    c = QColor(str(text or fallback))
    return c if c.isValid() else QColor(fallback)


class ShapeItem(QGraphicsItem):
    """Elemento gráfico do layout (barra, arco, bloco de cor, mídia, gráfico de linha), redimensionável."""

    _images: dict[str, QImage] = {}

    def __init__(self, spec: dict, on_moved=None):
        super().__init__()
        self.spec = spec
        self.on_moved = on_moved
        self.value: float | None = None
        self.history: deque = deque(maxlen=60)
        self._handle = -1
        self._start: tuple | None = None
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(5)
        self.apply_style()

    # -- geometria ---------------------------------------------------------
    def size(self) -> tuple[float, float]:
        return float(self.spec.get("w", 100)), float(self.spec.get("h", 100))

    def boundingRect(self) -> QRectF:  # noqa: N802
        w, h = self.size()
        return QRectF(-HANDLE_R - 1, -HANDLE_R - 1, w + 2 * HANDLE_R + 2, h + 2 * HANDLE_R + 2)

    def _handles(self) -> list[QPointF]:
        w, h = self.size()
        return [QPointF(x, y) for y in (0, h / 2, h) for x in (0, w / 2, w) if not (x == w / 2 and y == h / 2)]

    def apply_style(self) -> None:
        self.prepareGeometryChange()
        w, h = self.size()
        self.setTransformOriginPoint(w / 2, h / 2)
        self.setRotation(float(self.spec.get("rotation", 0)))
        self.setOpacity(float(self.spec.get("opacity", 1.0)))
        self.setVisible(bool(self.spec.get("visible", True)))
        self.update()

    def set_value(self, value) -> None:
        self.value = None if value is None else float(value)
        if self.spec.get("shape") == "chart" and self.value is not None:
            self.history.append(self.value)
        self.update()

    def _frac(self) -> float:
        lo, hi = float(self.spec.get("min", 0)), float(self.spec.get("max", 100))
        if self.value is None or hi <= lo:
            return 0.0
        return max(0.0, min(1.0, (self.value - lo) / (hi - lo)))

    def _value_text(self) -> str:
        return format_widget({**self.spec, "show_label": False}, {self.spec.get("type"): self.value})

    # -- desenho -----------------------------------------------------------
    def paint(self, painter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.size()
        shape = self.spec.get("shape")
        if shape == "progress":
            self._paint_progress(painter, w, h)
        elif shape == "arc":
            self._paint_arc(painter, w, h)
        elif shape == "block":
            r = float(self.spec.get("radius", 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(_color(self.spec.get("color"), "#000000"))
            painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        elif shape == "image":
            self._paint_image(painter, w, h)
        elif shape == "chart":
            self._paint_chart(painter, w, h)
        if self.isSelected() and not DraggableLayoutTextItem.exporting:
            pen = QPen(QColor(SELECTION_COLOR), 1.5)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(0, 0, w, h))
            painter.setBrush(QColor("#FFFFFF"))
            for p in self._handles():
                painter.drawEllipse(p, HANDLE_R, HANDLE_R)

    def _fill_brush(self, rect: QRectF):
        mode = self.spec.get("fill_mode", "gradient")
        if mode == "gradient":
            g = QLinearGradient(rect.topLeft(), rect.topRight())
            g.setColorAt(0, _color(self.spec.get("fill")))
            g.setColorAt(1, _color(self.spec.get("fill2")))
            return g
        return _color(self.spec.get("fill"))

    def _paint_progress(self, p: QPainter, w: float, h: float) -> None:
        r = min(float(self.spec.get("radius", 0)), h / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(_color(self.spec.get("track"), "#3A3F4B"))
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        frac = self._frac()
        if self.spec.get("fill_mode") == "segmented":
            n, gap = 10, max(2.0, w * 0.01)
            seg = (w - gap * (n - 1)) / n
            lit = round(frac * n)
            for i in range(n):
                if i < lit:
                    t = i / max(1, n - 1)
                    c1, c2 = _color(self.spec.get("fill")), _color(self.spec.get("fill2"))
                    c = QColor.fromRgbF(c1.redF() + (c2.redF() - c1.redF()) * t,
                                        c1.greenF() + (c2.greenF() - c1.greenF()) * t,
                                        c1.blueF() + (c2.blueF() - c1.blueF()) * t)
                    p.setBrush(c)
                    p.drawRoundedRect(QRectF(i * (seg + gap), 0, seg, h), min(r, seg / 2), min(r, seg / 2))
            return
        if frac > 0:
            p.setBrush(self._fill_brush(QRectF(0, 0, w, h)))
            p.setClipRect(QRectF(0, 0, w * frac, h))
            p.drawRoundedRect(QRectF(0, 0, w, h), r, r)
            p.setClipping(False)

    def _paint_arc(self, p: QPainter, w: float, h: float) -> None:
        stroke = float(self.spec.get("stroke", 14))
        side = min(w, h)
        rect = QRectF((w - side) / 2 + stroke / 2, (h - side) / 2 + stroke / 2, side - stroke, side - stroke)
        gap = float(self.spec.get("gap", 90))
        span = 360.0 - gap
        start = 270.0 - gap / 2            # abertura centrada embaixo; o preenchimento vai no sentido horário
        pen = QPen(_color(self.spec.get("track"), "#3A3F4B"), stroke, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(rect, int(start * 16), int(-span * 16))
        frac = self._frac()
        mode = self.spec.get("fill_mode", "gradient")
        if mode == "segmented":
            n = 12
            step = span / n
            for i in range(round(frac * n)):
                t = i / max(1, n - 1)
                c1, c2 = _color(self.spec.get("fill")), _color(self.spec.get("fill2"))
                c = QColor.fromRgbF(c1.redF() + (c2.redF() - c1.redF()) * t,
                                    c1.greenF() + (c2.greenF() - c1.greenF()) * t,
                                    c1.blueF() + (c2.blueF() - c1.blueF()) * t)
                p.setPen(QPen(c, stroke, Qt.SolidLine, Qt.FlatCap))
                p.drawArc(rect, int((start - i * step - 1) * 16), int(-(step - 3) * 16))
        elif frac > 0:
            if mode == "gradient":
                g = QConicalGradient(rect.center(), start)
                g.setColorAt(gap / 360.0, _color(self.spec.get("fill2")))
                g.setColorAt(0.999, _color(self.spec.get("fill")))
                brush = QBrush(g)
            else:
                brush = QBrush(_color(self.spec.get("fill")))
            p.setPen(QPen(brush, stroke, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rect, int(start * 16), int(-span * frac * 16))
        # valor no meio e rótulo embaixo
        font = QFont(str(self.spec.get("font") or DEFAULT_FONT))
        font.setPixelSize(max(8, int(side * 0.16)))
        font.setBold(bool(self.spec.get("bold", True)))
        p.setFont(font)
        p.setPen(_color(self.spec.get("color")))
        center = QRectF(0, h / 2 - side * 0.14, w, side * 0.2)
        p.drawText(center, Qt.AlignCenter, self._value_text())
        if self.spec.get("show_label", True) and self.spec.get("label"):
            font.setPixelSize(max(7, int(side * 0.09)))
            p.setFont(font)
            p.drawText(QRectF(0, h / 2 + side * 0.07, w, side * 0.14), Qt.AlignCenter, str(self.spec.get("label")))

    def _paint_image(self, p: QPainter, w: float, h: float) -> None:
        path = str(self.spec.get("path") or "")
        img = ShapeItem._images.get(path)
        if img is None and path:
            img = QImage(path)
            ShapeItem._images[path] = img
        if img is None or img.isNull():
            p.setPen(QPen(QColor("#888888"), 1, Qt.DashLine))
            p.setBrush(QColor(255, 255, 255, 20))
            p.drawRect(QRectF(0, 0, w, h))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, "Mídia")
            return
        target = QRectF(0, 0, w, h)
        if self.spec.get("keep_ratio", True):
            s = img.size().scaled(int(w), int(h), Qt.KeepAspectRatio)
            target = QRectF((w - s.width()) / 2, (h - s.height()) / 2, s.width(), s.height())
        p.drawImage(target, img)

    def _paint_chart(self, p: QPainter, w: float, h: float) -> None:
        track = _color(self.spec.get("track"), "#3A3F4B")
        track.setAlpha(110)
        r = float(self.spec.get("radius", 0))
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        values = list(self.history)
        lo, hi = float(self.spec.get("min", 0)), float(self.spec.get("max", 100))
        if len(values) >= 2 and hi > lo:
            n = self.history.maxlen or 60
            step = w / (n - 1)
            x0 = w - step * (len(values) - 1)
            pts = [QPointF(x0 + i * step, h - max(0.0, min(1.0, (v - lo) / (hi - lo))) * (h - 4) - 2)
                   for i, v in enumerate(values)]
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            area = QPainterPath(path)
            area.lineTo(pts[-1].x(), h)
            area.lineTo(pts[0].x(), h)
            area.closeSubpath()
            g = QLinearGradient(0, 0, 0, h)
            c = _color(self.spec.get("fill"))
            c.setAlpha(120)
            g.setColorAt(0, c)
            c.setAlpha(0)
            g.setColorAt(1, c)
            p.setBrush(g)
            p.drawPath(area)
            pen = QPen(self._fill_brush(QRectF(0, 0, w, h)), float(self.spec.get("stroke", 3)))
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        font = QFont(str(self.spec.get("font") or DEFAULT_FONT))
        font.setPixelSize(max(8, int(min(h * 0.2, 18))))
        font.setBold(True)
        p.setFont(font)
        p.setPen(_color(self.spec.get("color")))
        head = (str(self.spec.get("label")) + "  " if self.spec.get("show_label", True) and self.spec.get("label")
                else "")
        p.drawText(QRectF(6, 2, w - 12, h * 0.3), Qt.AlignLeft | Qt.AlignTop, head + self._value_text())

    # -- mover e redimensionar ---------------------------------------------
    def _handle_at(self, pos: QPointF) -> int:
        if not self.isSelected():
            return -1
        for i, p in enumerate(self._handles()):
            if (p - pos).manhattanLength() <= HANDLE_R * 2.2:
                return i
        return -1

    def hoverMoveEvent(self, ev) -> None:  # noqa: N802
        i = self._handle_at(ev.pos())
        cursors = [Qt.SizeFDiagCursor, Qt.SizeVerCursor, Qt.SizeBDiagCursor, Qt.SizeHorCursor,
                   Qt.SizeHorCursor, Qt.SizeBDiagCursor, Qt.SizeVerCursor, Qt.SizeFDiagCursor]
        self.setCursor(cursors[i] if i >= 0 else Qt.SizeAllCursor)
        super().hoverMoveEvent(ev)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        self._handle = self._handle_at(ev.pos())
        if self._handle >= 0 and ev.button() == Qt.LeftButton:
            w, h = self.size()
            self._start = (QPointF(self.pos()), w, h, ev.scenePos())
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._handle < 0 or self._start is None:
            return super().mouseMoveEvent(ev)
        pos0, w0, h0, press = self._start
        d = QTransform().rotate(-self.rotation()).map(ev.scenePos() - press)   # deslocamento no eixo do item
        hx = (0, 1, 2, 0, 2, 0, 1, 2)[self._handle]   # 0 esquerda, 1 meio, 2 direita
        hy = (0, 0, 0, 1, 1, 2, 2, 2)[self._handle]
        dw = -d.x() if hx == 0 else d.x() if hx == 2 else 0.0
        dh = -d.y() if hy == 0 else d.y() if hy == 2 else 0.0
        w, h = max(8.0, w0 + dw), max(8.0, h0 + dh)
        if self.spec.get("keep_ratio") and w0 > 0 and h0 > 0:
            if hx == 1:
                w = h * w0 / h0
            else:
                h = w * h0 / w0
        shift = QTransform().rotate(self.rotation()).map(QPointF(w0 - w if hx == 0 else 0.0, h0 - h if hy == 0 else 0.0))
        self.prepareGeometryChange()
        self.spec["w"], self.spec["h"] = round(w, 1), round(h, 1)
        self.setTransformOriginPoint(w / 2, h / 2)
        self.setPos(pos0 + shift)
        if self.on_moved:
            self.on_moved(self)
        ev.accept()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if self._handle >= 0:
            self._handle = -1
            self._start = None
            if self.on_moved:
                self.on_moved(self)
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def itemChange(self, change, value):  # noqa: N802
        if change == QGraphicsItem.ItemPositionChange and self.scene() is not None and self._handle < 0:
            rect = self.scene().sceneRect()
            w, h = self.size()
            if not rect.isEmpty():
                value = QPointF(max(rect.left() - w + MIN_VISIBLE_PX, min(rect.right() - MIN_VISIBLE_PX, value.x())),
                                max(rect.top() - h + MIN_VISIBLE_PX, min(rect.bottom() - MIN_VISIBLE_PX, value.y())))
        result = super().itemChange(change, value)
        if change == QGraphicsItem.ItemPositionHasChanged and self.on_moved and self._handle < 0:
            self.on_moved(self)
        return result


class _FitView(QGraphicsView):
    """Vista que reajusta o quadro ao próprio tamanho (o editor ocupa a área toda)."""

    def __init__(self, scene, on_resize) -> None:
        super().__init__(scene)
        self._on_resize = on_resize

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self._on_resize()


class LayoutCanvas(QObject):
    """Cena + itens + renderização do layout; persistência fica com quem cria (``on_changed``)."""

    VALUES_INTERVAL = 0.5   # s entre atualizações das leituras desenhadas
    SAVE_DELAY_MS = 350     # arrastar grava uma vez ao soltar, não a cada pixel

    structureChanged = Signal()   # itens adicionados/removidos/recarregados (a lista do editor se refaz)
    itemMoved = Signal(object)    # item arrastado (para atualizar os campos X/Y)

    def __init__(
        self,
        parent: QObject,
        panel_size: Callable[[], tuple[int, int]],
        values: Callable[[], dict],
        on_changed: Callable[[list[dict]], None],
    ) -> None:
        super().__init__(parent)
        self._panel_size = panel_size
        self._values = values
        self._on_changed = on_changed
        self._last_values_at = 0.0
        self._view_rotation = 0
        self.bg_color = BACKGROUND   # cor da tela sem mídia (escolhida no perfil)
        self.items: list = []

        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor(OUTSIDE))
        self.bg_item = QGraphicsPixmapItem()
        self.bg_item.setZValue(-100)
        self.bg_item.setFlag(QGraphicsItem.ItemIsSelectable, False)
        self.scene.addItem(self.bg_item)

        self.view = _FitView(self.scene, self.fit)
        self.view.setMinimumHeight(310)
        self.view.setRenderHints(
            QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
        )
        self.view.setDragMode(QGraphicsView.RubberBandDrag)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.view.setBackgroundBrush(QColor(OUTSIDE))

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(self.SAVE_DELAY_MS)
        self.save_timer.timeout.connect(self.persist)

    # -- itens ------------------------------------------------------------
    def load(self, specs: list[dict]) -> None:
        width, height = self._panel_size()
        if self.scene.sceneRect() != QRectF(0, 0, width, height):
            self.scene.setSceneRect(0, 0, width, height)   # o arrastar prende os widgets ao painel
        self.scene.blockSignals(True)
        for item in list(self.items):
            self.scene.removeItem(item)
        self.items.clear()
        for source in specs:
            spec = normalize_widget(source)
            if spec is not None:
                self._add_item(spec)
        self.scene.blockSignals(False)
        self._restack()
        self.update_values(force=True)
        self.fit()
        self.structureChanged.emit()

    def _add_item(self, spec: dict):
        if spec.get("shape", "text") == "text":
            item = DraggableLayoutTextItem(spec, self._item_moved)
        else:
            item = ShapeItem(spec, self._item_moved)
        item.setPos(float(spec.get("x", 18)), float(spec.get("y", 18)))
        self.scene.addItem(item)
        self.items.append(item)
        item.setZValue(len(self.items))
        return item

    def _restack(self) -> None:
        for z, item in enumerate(self.items, start=1):
            item.setZValue(z)

    def move_layer(self, item, where: str) -> None:
        """``where``: "up" (uma camada para frente), "down", "front" (por cima de todos) ou "back"."""
        if item not in self.items:
            return
        i = self.items.index(item)
        self.items.pop(i)
        target = {"up": i + 1, "down": i - 1, "front": len(self.items), "back": 0}[where]
        self.items.insert(max(0, min(len(self.items), target)), item)
        self._restack()
        self.persist()
        self.structureChanged.emit()

    def add(self, widget_type: str) -> DraggableLayoutTextItem:
        item = self._add_item(new_widget(widget_type, len(self.items)))
        self.scene.clearSelection()
        item.setSelected(True)
        self.update_values(force=True)
        self.persist()
        self.structureChanged.emit()
        return item

    def add_element(self, element: str, source: str = "cpu_temp", path: str = ""):
        """Elemento da barra do editor (texto, dados, barras, mídia, bloco de cor ou gráfico)."""
        item = self._add_item(new_element(element, len(self.items), source, path))
        self.scene.clearSelection()
        item.setSelected(True)
        self.update_values(force=True)
        self.persist()
        self.structureChanged.emit()
        return item

    def duplicate(self, item: DraggableLayoutTextItem) -> DraggableLayoutTextItem | None:
        """Cópia do widget um pouco deslocada (id novo), já selecionada."""
        if item not in self.items:
            return None
        spec = dict(item.spec)
        spec.pop("id", None)
        spec["x"], spec["y"] = item.pos().x() + 14, item.pos().y() + 14
        clone = self._add_item(normalize_widget(spec))
        self.scene.clearSelection()
        clone.setSelected(True)
        self.update_values(force=True)
        self.persist()
        self.structureChanged.emit()
        return clone

    def remove(self, items: list[DraggableLayoutTextItem]) -> int:
        """Remove itens (também os ocultos, que o Qt não deixa selecionar na cena) e grava."""
        removed = [item for item in items if item in self.items]
        for item in removed:
            self.scene.removeItem(item)
            self.items.remove(item)
        self.persist()
        if removed:
            self.structureChanged.emit()
        return len(removed)

    def remove_selected(self) -> int:
        return self.remove([item for item in self.items if item.isSelected()])

    def selected(self) -> DraggableLayoutTextItem | None:
        return next((item for item in self.items if item.isSelected()), None)

    def select(self, item: DraggableLayoutTextItem | None) -> None:
        self.scene.clearSelection()
        if item is not None and item.isVisible():
            item.setSelected(True)

    def restyle(self, item: DraggableLayoutTextItem, defer: bool = False) -> None:
        """Depois de mudar ``item.spec`` (cor, fonte, rótulo...): redesenha e grava (``defer``: com atraso)."""
        item.apply_style()
        self.update_values(force=True)
        if defer:
            self.save_timer.start()
        else:
            self.persist()

    def move_item(self, item: DraggableLayoutTextItem, x: float, y: float) -> None:
        """Posiciona pelo valor digitado (mesmas coordenadas lógicas do arrastar)."""
        item.setPos(float(x), float(y))

    def specs(self) -> list[dict]:
        result = []
        for item in self.items:
            spec = dict(item.spec)
            spec["x"] = round(item.pos().x(), 1)
            spec["y"] = round(item.pos().y(), 1)
            result.append(spec)
        return result

    def persist(self) -> None:
        self.save_timer.stop()
        self._on_changed(self.specs())

    def _item_moved(self, item: DraggableLayoutTextItem) -> None:
        item.spec["x"] = round(item.pos().x(), 1)
        item.spec["y"] = round(item.pos().y(), 1)
        self.save_timer.start()
        self.itemMoved.emit(item)

    # -- leituras e desenho ----------------------------------------------
    def update_values(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_values_at < self.VALUES_INTERVAL:
            return
        self._last_values_at = now
        values = self._values()
        for item in self.items:
            if isinstance(item, ShapeItem):
                item.set_value(values.get(item.spec.get("type")))
            else:
                item.setPlainText(format_widget(item.spec, values))
                item.setTransformOriginPoint(item.boundingRect().center())

    def set_background(self, image: QImage) -> None:
        width, height = self._panel_size()
        desired_rect = QRectF(0, 0, width, height)
        if self.scene.sceneRect() != desired_rect:
            self.scene.setSceneRect(desired_rect)
            self.fit()
        if image.isNull():
            background = QImage(width, height, QImage.Format.Format_RGB32)
            background.fill(QColor(self.bg_color))
        elif image.size().width() != width or image.size().height() != height:
            background = image.scaled(width, height, Qt.IgnoreAspectRatio, Qt.FastTransformation)
        else:
            background = image
        self.bg_item.setPixmap(QPixmap.fromImage(background))

    # -- giro só da prévia -------------------------------------------------
    @property
    def view_rotation(self) -> int:
        return self._view_rotation

    def set_view_rotation(self, angle: int) -> None:
        """Gira a vista (não a cena): o editor fica igual à prévia girada e o arrastar continua certo."""
        self._view_rotation = int(angle) % 360
        self.fit()

    def fit(self) -> None:
        self.view.setTransform(QTransform().rotate(self._view_rotation))
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def render(self, background: QImage) -> QImage:
        """Quadro final (mídia + widgets) no tamanho do painel, na orientação lógica de edição."""
        width, height = self._panel_size()
        self.set_background(background)
        self.update_values()
        output = QImage(width, height, QImage.Format.Format_ARGB32)
        output.fill(QColor(self.bg_color))
        painter = QPainter(output)
        DraggableLayoutTextItem.exporting = True
        try:
            self.scene.render(painter, QRectF(0, 0, width, height), self.scene.sceneRect(), Qt.IgnoreAspectRatio)
        finally:
            DraggableLayoutTextItem.exporting = False
            painter.end()
        return output
