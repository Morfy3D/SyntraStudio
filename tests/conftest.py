"""Ajustes comuns aos testes."""
import sys

import pytest


@pytest.fixture(autouse=True)
def _no_powershell_inventory(monkeypatch):
    """A janela lê mouse/fone pelo PowerShell em segundo plano: nos testes não chama o Windows de verdade."""
    from syntra_studio import inventory

    monkeypatch.setattr(inventory, "query", lambda: inventory.Inventory())


@pytest.fixture(autouse=True)
def _no_real_keyboard_io(monkeypatch):
    """Teste nenhum registra atalho global, aperta tecla, clica ou muda a Tecla de Aderência de verdade (no CI do
    Windows isso aconteceria na área de trabalho): os testes que precisam usam objetos falsos."""
    from syntra_studio import hotkeys, keyboard_service, keyboard_win

    def boom(*_a, **_k):
        raise AssertionError("o teste tentou enviar teclas/cliques reais")

    monkeypatch.setattr(keyboard_service, "default_backend", lambda: hotkeys.NullHotkeys())
    for name in ("key", "unicode", "click", "set_sticky_flags"):
        monkeypatch.setattr(keyboard_win.Sender, name, boom)


@pytest.fixture(autouse=True)
def _discard_windows():
    """Destrói as janelas principais ao fim de cada teste.

    Fechar não basta: cada janela nova reaplica o estilo em todas as que ainda existem, e a suíte
    inteira passava de 4 horas.
    """
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        if type(widget).__name__ == "MainWindow":
            widget.deleteLater()
    for child in app.children():
        if type(child).__name__ == "SmoothButtons":  # filtro de eventos que cada janela instala
            app.removeEventFilter(child)
            child.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
