"""Calibração do Redragon Ucal Pro: acende um slot HID por vez e a pessoa clica na tecla que acendeu.

O protocolo não diz qual slot é qual tecla, então nada é mapeado por palpite: só o que a pessoa confirmar.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout

from ..color import RGB
from ..devices.ucal import SLOTS
from .pages import section
from .widgets import KeyMap, button, label

if TYPE_CHECKING:
    from .app import MainWindow

MAPPED = RGB(40, 160, 90)
PROBE = RGB(255, 255, 255)


class UcalCalibration:
    """Seção da página do Ucal Pro com o modo de calibração."""

    def __init__(self, win: "MainWindow", device) -> None:
        self.win, self.d = win, device
        self.box, lay = section("Calibrar teclas",
                                "O teclado não informa qual LED é qual tecla. Clique em Começar: um LED acende em "
                                "branco; clique no desenho a tecla que acendeu. Se nenhuma acendeu, pule.")
        self.status = label("", "muted", wrap=True)
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.start = button("Começar", "primary")
        self.start.clicked.connect(self._light)
        self.skip = button("Nenhuma acendeu (pular)")
        self.skip.clicked.connect(lambda: self._advance(self.slot + 1))
        self.undo = button("Desfazer última", "quiet")
        self.undo.clicked.connect(self._undo)
        self.clear = button("Apagar calibração", "quiet")
        self.clear.clicked.connect(self._clear)
        for b in (self.start, self.skip, self.undo, self.clear):
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.keys = KeyMap(device.zones[0])
        self.keys.paint_enabled = True
        self.keys.drag_paint = False
        self.keys.painted.connect(self._clicked)
        win.theme_widget(self.keys)
        lay.addWidget(self.keys)
        self.history: list[str] = []
        self.slot = self._next_free(0)
        self.active = False
        self._refresh()

    def _next_free(self, n: int) -> int:
        used = set(self.d.mapping.values())
        while n < SLOTS and n in used:
            n += 1
        return n

    def _refresh(self) -> None:
        z = self.d.zones[0]
        done = sum(1 for k in z.keys if k in self.d.mapping)
        total = sum(1 for k in z.keys if k)
        self.keys.colors = [MAPPED if k in self.d.mapping else None for k in z.keys]
        self.keys.update()
        if self.slot >= SLOTS:
            msg = "Todos os slots foram testados."
        elif self.active:
            msg = f"Slot {self.slot} aceso em branco: clique a tecla que acendeu no teclado."
        else:
            msg = "Teclas verdes já estão calibradas; as cinzas ainda não recebem cor."
        self.status.setText(f"{done} de {total} teclas calibradas. {msg}")
        self.start.setText("Acender de novo" if self.active else "Começar")
        self.skip.setEnabled(self.active and self.slot < SLOTS)
        self.undo.setEnabled(bool(self.history))

    def _send(self, slots: dict) -> None:
        def done(_res, exc):
            if exc is not None:
                self.win.toast(f"Ucal Pro: {exc}", "error")
        self.win.worker.submit(lambda: self.d.send_slots(slots), done)

    def _light(self) -> None:
        if self.slot >= SLOTS:
            return
        self.win.manager.engine.set_job(self.d, None)  # o efeito normal fica parado durante a calibração
        self.active = True
        self._send({self.slot: PROBE})  # só este slot aceso, o resto apagado
        self._refresh()

    def _advance(self, n: int) -> None:
        self.slot = self._next_free(n)
        if self.slot < SLOTS:
            self._light()
        else:
            self.active = False
            self._send({})
            self._refresh()

    def _clicked(self, i: int) -> None:
        z = self.d.zones[0]
        key = z.keys[i] if i < len(z.keys) else ""
        if not key or not self.active:
            return
        old = next((k for k, v in self.d.mapping.items() if v == self.slot), None)
        if old:
            self.d.mapping.pop(old, None)
        self.d.mapping[key] = self.slot
        self.history.append(key)
        self.win._save_timer.start()
        self.win.toast(f"{key} = slot {self.slot}")
        self._advance(self.slot + 1)

    def _undo(self) -> None:
        if self.history:
            key = self.history.pop()
            n = self.d.mapping.pop(key, None)
            self.win._save_timer.start()
            if n is not None:
                self.slot = n
                self._light()
            self._refresh()

    def _clear(self) -> None:
        self.d.mapping.clear()
        self.history.clear()
        self.win._save_timer.start()
        self.slot, self.active = 0, False
        self._send({})
        self._refresh()

    def finish(self) -> None:
        """Ao sair da página, o efeito normal do teclado volta."""
        if self.active:
            self.active = False
            self.win.manager.apply(self.d)
