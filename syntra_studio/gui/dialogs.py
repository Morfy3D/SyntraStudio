"""Diálogos de pergunta/aviso no visual do app (no lugar do QMessageBox cinza do Windows)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QEventLoop, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from . import glass
from .widgets import button, label


class _Box(QDialog):
    def __init__(self, parent: QWidget | None, title: str, text: str, ok: str, cancel: str | None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Syntra Studio")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(400)
        self.setMaximumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(8)
        lay.addWidget(label(title, "h2"))
        body = label(text, "muted", wrap=True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(body)
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        if cancel:
            c = button(cancel, "quiet")
            c.clicked.connect(self.reject)
            row.addWidget(c)
        o = button(ok, "primary")
        o.setDefault(True)
        o.clicked.connect(self.accept)
        row.addWidget(o)
        lay.addLayout(row)
        # em pergunta o foco inicial fica em "Cancelar" (ações que apagam ou gravam não disparam com Enter)
        (c if cancel else o).setFocus()


class _Card(QWidget):
    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        glass.panel(g, QRectF(self.rect()).adjusted(1, 1, -1, -1), glass.current, radius=18)
        g.end()


class _Overlay(QWidget):
    """Pergunta dentro da própria janela do app: fundo escurecido e um cartão no centro (sem janela do Windows)."""

    def __init__(self, host: QWidget, title: str, text: str, ok: str, cancel: str | None) -> None:
        super().__init__(host)
        self.host = host
        self.result_ok = False
        self._loop = QEventLoop(self)
        self.setAttribute(Qt.WA_NoMousePropagation)
        self.setFocusPolicy(Qt.StrongFocus)
        card = _Card()
        card.setFixedWidth(440)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(28, 26, 28, 22)
        lay.setSpacing(8)
        lay.addWidget(label(title, "h2"))
        lay.addWidget(label(text, "muted", wrap=True))
        lay.addSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        c = None
        if cancel:
            c = button(cancel, "quiet")
            c.clicked.connect(lambda: self._done(False))
            row.addWidget(c)
        o = button(ok, "primary")
        o.setDefault(True)
        o.clicked.connect(lambda: self._done(True))
        row.addWidget(o)
        lay.addLayout(row)
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        outer.addWidget(card, 0, Qt.AlignHCenter)
        outer.addStretch(2)
        self._focus = c or o
        host.installEventFilter(self)
        self.setGeometry(host.rect())

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.host and ev.type() == QEvent.Resize:
            self.setGeometry(self.host.rect())
        return False

    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.fillRect(self.rect(), QColor(4, 6, 14, 165))
        g.end()

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        ev.accept()

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if ev.key() == Qt.Key_Escape:
            self._done(False)
        else:
            super().keyPressEvent(ev)

    def _done(self, ok: bool) -> None:
        self.result_ok = ok
        self._loop.quit()

    def run(self) -> bool:
        self.raise_()
        self.show()
        self._focus.setFocus()
        self._loop.exec()
        self.host.removeEventFilter(self)
        self.hide()
        self.deleteLater()
        return self.result_ok


def _show(parent, title: str, text: str, ok: str, cancel: str | None) -> bool:
    host = parent.window() if parent is not None else None
    if host is not None and host.isVisible():
        return _Overlay(host, title, text, ok, cancel).run()
    return _Box(parent, title, text, ok, cancel).exec() == QDialog.Accepted


def ask(parent: QWidget | None, title: str, text: str, ok: str = "Continuar", cancel: str = "Cancelar") -> bool:
    """Pergunta de confirmação. Devolve True se a pessoa escolheu ``ok``."""
    return _show(parent, title, text, ok, cancel)


def notify(parent: QWidget | None, title: str, text: str, ok: str = "Entendi") -> None:
    """Aviso com um botão só."""
    _show(parent, title, text, ok, None)


# -- atalhos com a mesma forma do QMessageBox (trocar a chamada sem mexer no resto do código) -----------------
def question(parent, title: str, text: str, *_unused):
    """Como ``QMessageBox.question``: devolve ``QMessageBox.Yes`` ou ``QMessageBox.No``."""
    from PySide6.QtWidgets import QMessageBox
    return QMessageBox.Yes if ask(parent, title, text, "Sim", "Não") else QMessageBox.No


def warning(parent, title: str, text: str, *buttons):
    """Aviso (um botão); com botões Sim/Não vira pergunta."""
    if buttons:
        return question(parent, title, text)
    notify(parent, title, text)
    return None


information = warning
critical = warning
