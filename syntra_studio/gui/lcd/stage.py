"""Palco da pré-visualização do LCD: reserva o maior retângulo com a proporção do painel.

O filho (o ``QLabel`` da prévia) é posicionado à mão, não por layout: assim o tamanho dele só depende do espaço
disponível e nunca do pixmap que ele mostra (a prévia não "cresce" a cada quadro).
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QSizePolicy, QWidget


class AspectStage(QWidget):
    def __init__(self, child: QWidget, aspect: Callable[[], tuple[int, int]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("clear")
        self._child = child
        self._aspect = aspect
        child.setParent(self)
        self.setMinimumSize(240, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def sizeHint(self) -> QSize:
        return QSize(460, 460)

    def relayout(self) -> None:
        width, height = self.width(), self.height()
        if width <= 0 or height <= 0:
            return
        try:
            aw, ah = self._aspect()
        except Exception:
            aw = ah = 1
        if aw <= 0 or ah <= 0:
            aw = ah = 1
        scale = min(width / aw, height / ah)
        w, h = max(1, int(aw * scale)), max(1, int(ah * scale))
        self._child.setGeometry((width - w) // 2, (height - h) // 2, w, h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.relayout()


class FlowLayout(QLayout):
    """Distribui os itens em linhas e quebra para a seguinte quando falta largura (chips do cabeçalho)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list = []
        self._gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self._items.append(item)
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientations:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _arrange(self, rect: QRect, apply: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, row_height = area.x(), area.y(), 0
        for item in self._items:
            if item.isEmpty():   # widget oculto
                continue
            hint = item.sizeHint()
            if x > area.x() and x + hint.width() > area.right() + 1:
                x = area.x()
                y += row_height + self._gap
                row_height = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._gap
            row_height = max(row_height, hint.height())
        return y + row_height - rect.y() + margins.bottom()
