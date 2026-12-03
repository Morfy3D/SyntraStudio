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
from typing import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsPixmapItem, QGraphicsScene, QGraphicsTextItem, QGraphicsView, QStyle,
)

from ...round5_model import DEFAULT_FONT, FONT_SIZE_RANGE, format_widget, new_widget, normalize_widget

BACKGROUND = "#101318"
SELECTION_COLOR = "#00D4FF"
MIN_VISIBLE_PX = 12   # quanto de cada widget precisa ficar dentro do painel ao arrastar


class DraggableLayoutTextItem(QGraphicsTextItem):
    """Texto do layout ROUND5 que pode ser arrastado livremente no canvas."""

    # Ligado só enquanto o canvas gera o quadro do LCD: o contorno de seleção é auxílio do editor e não
    # pode aparecer na imagem enviada.
    exporting = False

    def __init__(self, spec: dict, on_moved=None):
        super().__init__()
        self.spec = spec
        self.on_moved = on_moved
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
        self.items: list[DraggableLayoutTextItem] = []

        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor(BACKGROUND))
        self.bg_item = QGraphicsPixmapItem()
        self.bg_item.setZValue(-100)
        self.bg_item.setFlag(QGraphicsItem.ItemIsSelectable, False)
        self.scene.addItem(self.bg_item)

        self.view = QGraphicsView(self.scene)
        self.view.setMinimumHeight(310)
        self.view.setRenderHints(
            QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
        )
        self.view.setDragMode(QGraphicsView.RubberBandDrag)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.view.setBackgroundBrush(QColor(BACKGROUND))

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
        self.update_values(force=True)
        self.fit()
        self.structureChanged.emit()

    def _add_item(self, spec: dict) -> DraggableLayoutTextItem:
        item = DraggableLayoutTextItem(spec, self._item_moved)
        item.setPos(float(spec.get("x", 18)), float(spec.get("y", 18)))
        self.scene.addItem(item)
        self.items.append(item)
        return item

    def add(self, widget_type: str) -> DraggableLayoutTextItem:
        item = self._add_item(new_widget(widget_type, len(self.items)))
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
            item.setPlainText(format_widget(item.spec, values))

    def set_background(self, image: QImage) -> None:
        width, height = self._panel_size()
        desired_rect = QRectF(0, 0, width, height)
        if self.scene.sceneRect() != desired_rect:
            self.scene.setSceneRect(desired_rect)
            self.fit()
        if image.isNull():
            background = QImage(width, height, QImage.Format.Format_RGB32)
            background.fill(QColor(BACKGROUND))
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
        output.fill(QColor(BACKGROUND))
        painter = QPainter(output)
        DraggableLayoutTextItem.exporting = True
        try:
            self.scene.render(painter, QRectF(0, 0, width, height), self.scene.sceneRect(), Qt.IgnoreAspectRatio)
        finally:
            DraggableLayoutTextItem.exporting = False
            painter.end()
        return output
