"""Cartões do pé da barra lateral: estado da detecção e versão do app (com aviso de atualização)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QSizePolicy


class SideCard(QLabel):
    """Cartão com uma bolinha de estado, um título e uma linha de detalhe; opcionalmente clicável."""

    clicked = Signal()

    def __init__(self) -> None:
        super().__init__("")
        self.setTextFormat(Qt.RichText)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._clickable = False

    def show_state(self, p, color: str, shape: str, title: str, detail: str, tip: str = "",
                   clickable: bool = False) -> None:
        self.setText(f"<table><tr><td valign='middle'><span style='color:{color}; font-size:16px'>{shape}</span>"
                     f"&nbsp;&nbsp;</td><td><span style='color:{p.text}; font-size:14px'>{title}</span><br>"
                     f"<span style='color:{p.muted}; font-size:12px'>{detail}</span></td></tr></table>")
        self.setToolTip(tip)
        self._clickable = clickable
        self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
        self.setStyleSheet(f"QLabel {{ background: {p.tint(.12, color)}; border: 1px solid {p.tint(.45, color)};"
                           f" border-radius: 14px; padding: 11px 12px; margin: 0 6px; }}")

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if self._clickable and ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(ev)
