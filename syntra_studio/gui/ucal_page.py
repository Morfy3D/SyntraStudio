"""Personalização e calibração do Redragon Ucal Pro com gravação explícita na memória."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout

from ..color import RGB
from ..devices.ucal import SLOTS
from .pages import section
from .widgets import KeyMap, button, label

if TYPE_CHECKING:
    from .app import MainWindow

MAPPED = RGB(40, 160, 90)
PROBE = RGB(255, 255, 255)


class UcalCalibration:
    """Painel de edição em rascunho, gravação explícita e calibração tecla -> slot."""

    def __init__(self, win: "MainWindow", device, editable_sections=None, on_store=None) -> None:
        self.win, self.d = win, device
        self.editable_sections = list(editable_sections or [])
        self.on_store = on_store
        self._dirty = False
        self._saving = False

        self.memory_box, ml = section(
            "Memória do teclado",
            "Edite as cores e as teclas acima sem enviar nada ao USB. Quando terminar, grave uma única vez no "
            "controlador. O padrão gravado continua no teclado mesmo depois de fechar o Syntra.",
        )
        controls = QHBoxLayout()
        self.customize = QCheckBox("Personalizar iluminação")
        self.customize.setAccessibleName("Ativar personalização do Ucal Pro")
        self.customize.toggled.connect(self._set_customization)
        controls.addWidget(self.customize)
        self.save_button = button("Gravar na memória do teclado", "primary")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self._store)
        controls.addWidget(self.save_button)
        controls.addStretch()
        ml.addLayout(controls)
        self.memory_status = label(
            "Modo de edição desligado. Ative Personalizar iluminação para editar o rascunho.",
            "muted", wrap=True,
        )
        ml.addWidget(self.memory_status)
        self.calibration_box, lay = section(
            "Calibrar teclas",
            "O teclado não informa qual LED é qual tecla. Clique em Começar: um LED acende em branco; clique no "
            "desenho a tecla que acendeu. Se nenhuma acendeu, pule. A calibração faz gravações de teste pontuais.",
        )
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
        self._restore_snapshot_ready = False
        for widget in self.editable_sections:
            widget.setEnabled(False)
        self._refresh()

    def _set_customization(self, enabled: bool) -> None:
        for widget in self.editable_sections:
            widget.setEnabled(enabled)
        if enabled:
            self.mark_pending()
        else:
            self.memory_status.setText(
                "Edição pausada. As alterações feitas anteriormente continuam salvas no rascunho local."
                if self._dirty else "Modo de edição desligado."
            )
            self.save_button.setEnabled(False)

    def mark_pending(self) -> None:
        self._dirty = True
        if self.customize.isChecked():
            self.memory_status.setText(
                "Alterações pendentes. Nada foi enviado ao teclado ainda. Clique em Gravar na memória quando terminar."
            )
            self.save_button.setEnabled(not self._saving)

    def set_saving(self) -> None:
        self._saving = True
        self.save_button.setEnabled(False)
        self.memory_status.setText("Gravando a personalização na memória do controlador…")

    def set_save_error(self, error: str) -> None:
        self._saving = False
        self._dirty = True
        self.memory_status.setText(f"Falha ao gravar: {error}")
        self.save_button.setEnabled(self.customize.isChecked())

    def mark_saved(self) -> None:
        self._saving = False
        self._dirty = False
        self.memory_status.setText(
            "Personalização gravada na memória do teclado. O Syntra não precisa ficar aberto para manter essas cores."
        )
        self.save_button.setEnabled(False)

    def _store(self) -> None:
        if not self.customize.isChecked() or self._saving or self.on_store is None:
            return
        self.on_store()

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

    def _restore_stored(self) -> None:
        def done(_res, exc):
            self._restore_snapshot_ready = False
            if exc is not None:
                self.win.toast(f"Não foi possível restaurar a iluminação original: {exc}", "error")
        self.win.worker.submit(self.d.restore_last_stored, done)

    def _begin_probe(self) -> None:
        if self.slot >= SLOTS:
            return
        self.win.manager.engine.set_job(self.d, None)
        self.active = True
        self._send({self.slot: PROBE})
        self._refresh()

    def _light(self) -> None:
        if self.slot >= SLOTS:
            return
        if getattr(self.d, "macro_supported", False) and not self._restore_snapshot_ready:
            self.start.setEnabled(False)

            def captured(_result, exc):
                self.start.setEnabled(True)
                if exc is not None:
                    self.win.toast(f"Calibração bloqueada: não foi possível preservar o estado atual: {exc}", "error")
                    return
                self._restore_snapshot_ready = True
                self._begin_probe()

            self.win.worker.submit(self.d.capture_state_for_restore, captured)
            return
        self._begin_probe()

    def _advance(self, n: int) -> None:
        self.slot = self._next_free(n)
        if self.slot < SLOTS:
            self._light()
        else:
            self.active = False
            self._restore_stored()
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
        self._restore_stored()
        self._refresh()

    def finish(self) -> None:
        """Encerra calibração e restaura a última imagem confirmada no controlador."""
        if self.active:
            self.active = False
            self._restore_stored()
