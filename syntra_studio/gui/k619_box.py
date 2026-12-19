"""Caixa "Leitura do teclado" do Redragon Horus K619 RGB: lista as interfaces e **lê** os blocos de configuração.

Só leitura (diagnóstico): os mesmos pedidos que o software oficial faz ao abrir. Nada é gravado por aqui; a luz é gravada pela aba
Luz. O resultado vai para a tela e para um arquivo em ``%APPDATA%\\syntra-studio`` (útil para mandar ao desenvolvimento).
"""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPlainTextEdit

from . import dialogs
from .. import config, k619_hid
from .pages import section
from .widgets import button, label


class _Bridge(QObject):
    done = Signal(str)


def build(win):
    box, lay = section("Leitura do teclado",
                       "Diagnóstico: mostra o que o teclado guarda e salva num arquivo. A luz se grava na aba Luz; teclas e macros do "
                       "teclado o Syntra não altera.")
    reader = K619Reader(win, box, lay)
    return box, reader


class K619Reader(QObject):
    def __init__(self, win, box, lay) -> None:
        super().__init__(box)
        self.win = win
        self.box = box
        self.busy = False
        self._bridge = _Bridge()
        self._bridge.done.connect(self._done)
        lay.addWidget(label("O botão abaixo <b>só lê</b> (os mesmos pedidos de leitura do software oficial) e salva o resultado num "
                            "arquivo, útil para mandar ao desenvolvimento se algo não funcionar. Feche o software do fabricante "
                            "antes. Nada é gravado no teclado.", "small", wrap=True))
        row = QHBoxLayout()
        self.read_btn = button("Ler do teclado", "accent")
        self.read_btn.clicked.connect(self.start)
        row.addWidget(self.read_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMinimumHeight(180)
        self.out.setVisible(False)
        lay.addWidget(self.out)

    def start(self) -> None:
        if self.busy:
            return
        ask = dialogs.question(
            self.box, "Ler do teclado",
            "O Syntra vai listar as interfaces USB do Redragon Horus K619 e ler dois blocos de configuração dele (só leitura, "
            "como o software oficial faz ao abrir). Nada será gravado no teclado.\n\nContinuar?")
        if ask != QMessageBox.Yes:
            return
        self.busy = True
        self.read_btn.setEnabled(False)
        self.out.setVisible(True)
        self.out.setPlainText("Lendo…")

        def run() -> None:
            try:
                text = self._save(k619_hid.read_keyboard().text())
            except Exception as e:  # noqa: BLE001 - qualquer falha vira texto na tela, nunca derruba o app
                text = f"Falhou: {e}"
            try:
                self._bridge.done.emit(text)
            except RuntimeError:   # a janela foi destruída no meio
                pass

        threading.Thread(target=run, name="k619-read", daemon=True).start()

    @staticmethod
    def _save(text: str) -> str:
        name = config.config_dir() / f"k619-leitura-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        try:
            name.parent.mkdir(parents=True, exist_ok=True)
            name.write_text(text, encoding="utf-8")
        except OSError as e:
            return text + f"\n(não consegui salvar o arquivo: {e})"
        return text + f"\nArquivo salvo em: {name}"

    def _done(self, text: str) -> None:
        self.busy = False
        self.read_btn.setEnabled(True)
        self.out.setPlainText(text)
