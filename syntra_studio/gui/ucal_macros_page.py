"""Editor de macros persistentes e associação a teclas do Redragon Ucal Pro."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QListWidget, QMessageBox, QSpinBox, QLineEdit
)

from ..devices.ucal import default_mapping
from ..ucal_macros import (
    MacroDefinition, MacroStep, UcalMacroStore, build_macro_blob,
    keymap_macro_bindings, set_keymap_macro, validate_ucal_keymap_layout,
)
from .pages import section
from .widgets import button, label

if TYPE_CHECKING:
    from .app import MainWindow

KEY_CHOICES = [
    ("A", 0x04), ("B", 0x05), ("C", 0x06), ("D", 0x07), ("E", 0x08), ("F", 0x09),
    ("G", 0x0A), ("H", 0x0B), ("I", 0x0C), ("J", 0x0D), ("K", 0x0E), ("L", 0x0F),
    ("M", 0x10), ("N", 0x11), ("O", 0x12), ("P", 0x13), ("Q", 0x14), ("R", 0x15),
    ("S", 0x16), ("T", 0x17), ("U", 0x18), ("V", 0x19), ("W", 0x1A), ("X", 0x1B),
    ("Y", 0x1C), ("Z", 0x1D), ("1", 0x1E), ("2", 0x1F), ("3", 0x20),
    ("4", 0x21), ("5", 0x22), ("6", 0x23), ("7", 0x24), ("8", 0x25),
    ("9", 0x26), ("0", 0x27), ("Enter", 0x28), ("Esc", 0x29),
    ("Backspace", 0x2A), ("Tab", 0x2B), ("Espaço", 0x2C), ("Menos", 0x2D),
    ("Igual", 0x2E), ("Colchete esquerdo", 0x2F), ("Colchete direito", 0x30),
    ("Barra invertida", 0x31), ("Ponto e vírgula", 0x33), ("Apóstrofo", 0x34),
    ("Vírgula", 0x36), ("Ponto", 0x37), ("Barra", 0x38), ("Caps Lock", 0x39),
    ("F1", 0x3A), ("F2", 0x3B), ("F3", 0x3C), ("F4", 0x3D), ("F5", 0x3E),
    ("F6", 0x3F), ("F7", 0x40), ("F8", 0x41), ("F9", 0x42), ("F10", 0x43),
    ("F11", 0x44), ("F12", 0x45), ("Print Screen", 0x46), ("Scroll Lock", 0x47),
    ("Pause", 0x48), ("Insert", 0x49), ("Home", 0x4A), ("Page Up", 0x4B),
    ("Delete", 0x4C), ("End", 0x4D), ("Page Down", 0x4E), ("Seta direita", 0x4F),
    ("Seta esquerda", 0x50), ("Seta baixo", 0x51), ("Seta cima", 0x52),
    ("Num Lock", 0x53), ("Num /", 0x54), ("Num *", 0x55), ("Num -", 0x56),
    ("Num +", 0x57), ("Num Enter", 0x58), ("Num 1", 0x59), ("Num 2", 0x5A),
    ("Num 3", 0x5B), ("Num 4", 0x5C), ("Num 5", 0x5D), ("Num 6", 0x5E),
    ("Num 7", 0x5F), ("Num 8", 0x60), ("Num 9", 0x61), ("Num 0", 0x62),
    ("Num ponto", 0x63), ("Ctrl esquerdo", 0xE0), ("Shift esquerdo", 0xE1),
    ("Alt esquerdo", 0xE2), ("Win esquerdo", 0xE3), ("Ctrl direito", 0xE4),
    ("Shift direito", 0xE5), ("Alt direito", 0xE6), ("Win direito", 0xE7),
]
MOUSE_CHOICES = [("Esquerdo", 1), ("Direito", 2), ("Meio", 4), ("Voltar", 8), ("Avançar", 16)]
LAYERS = [("Base", 0), ("Fn", 1), ("Fn2", 2)]
REPEATS = [
    ("Uma vez", "once"),
    ("Enquanto a tecla estiver pressionada", "while_held"),
    ("Até pressionar outra tecla", "until_other_key"),
]


class UcalMacroPanel:
    """Editor local; escrita em memória acontece exclusivamente por confirmação."""

    def __init__(self, win: "MainWindow", device) -> None:
        self.win, self.device = win, device
        self.store = UcalMacroStore()
        self.macros: list[MacroDefinition] = []
        self.selected_index = -1
        self.keymaps: list[bytes] | None = None
        self.layout_verified = False
        self.layout_error: str | None = None
        self.pending_assignments: dict[int, dict[int, tuple[int, str]]] = {}
        self.file_error: str | None = None
        try:
            self.macros = self.store.load()
        except Exception as exc:
            self.file_error = str(exc)

        self.box, root = section(
            "Macros do teclado",
            "Crie sequências de teclas e botões do mouse, configure pausas e repetição e associe cada macro "
            "a uma tecla na camada Base, Fn ou Fn2. O firmware não permite ler o catálogo de macros de volta.",
        )

        header = QHBoxLayout()
        self.status = label("", "muted", wrap=True)
        header.addWidget(self.status, 1)
        self.reload_button = button("Ler camadas")
        self.reload_button.clicked.connect(self._load_keymaps)
        header.addWidget(self.reload_button)
        root.addLayout(header)

        macro_row = QHBoxLayout()
        self.macro_select = QComboBox()
        self.macro_select.setAccessibleName("Lista de macros")
        self.macro_select.currentIndexChanged.connect(self._select_macro)
        macro_row.addWidget(self.macro_select, 1)
        self.add_macro_button = button("Novo macro")
        self.add_macro_button.clicked.connect(self._new_macro)
        self.remove_macro_button = button("Excluir")
        self.remove_macro_button.clicked.connect(self._delete_macro)
        macro_row.addWidget(self.add_macro_button)
        macro_row.addWidget(self.remove_macro_button)
        root.addLayout(macro_row)

        name_row = QHBoxLayout()
        name_row.addWidget(label("Nome", "field"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Nome do macro")
        self.name.editingFinished.connect(self._rename_macro)
        name_row.addWidget(self.name, 1)
        name_row.addWidget(label("Repetição", "field"))
        self.repeat = QComboBox()
        for title, code in REPEATS:
            self.repeat.addItem(title, code)
        self.repeat.currentIndexChanged.connect(self._repeat_changed)
        name_row.addWidget(self.repeat, 1)
        root.addLayout(name_row)

        self.steps = QListWidget()
        self.steps.setAccessibleName("Eventos do macro")
        self.steps.setMinimumHeight(110)
        root.addWidget(self.steps)

        event_row = QHBoxLayout()
        self.key_choice = QComboBox()
        for title, code in KEY_CHOICES:
            self.key_choice.addItem(title, code)
        self.delay = QSpinBox()
        self.delay.setRange(0, 0x7FFFF)
        self.delay.setSingleStep(10)
        self.delay.setSuffix(" ms")
        self.delay.setToolTip("Pausa depois do evento de soltar")
        event_row.addWidget(self.key_choice, 2)
        event_row.addWidget(self.delay, 1)
        self.add_tap_button = button("Adicionar toque")
        self.add_tap_button.clicked.connect(self._add_key_tap)
        event_row.addWidget(self.add_tap_button)
        self.add_key_down_button = button("Pressionar", "quiet")
        self.add_key_down_button.clicked.connect(lambda: self._add_key_event(False))
        event_row.addWidget(self.add_key_down_button)
        self.add_key_up_button = button("Soltar", "quiet")
        self.add_key_up_button.clicked.connect(lambda: self._add_key_event(True))
        event_row.addWidget(self.add_key_up_button)
        root.addLayout(event_row)

        mouse_row = QHBoxLayout()
        self.mouse_choice = QComboBox()
        for title, code in MOUSE_CHOICES:
            self.mouse_choice.addItem(title, code)
        mouse_row.addWidget(self.mouse_choice, 1)
        self.add_mouse_button = button("Adicionar clique do mouse")
        self.add_mouse_button.clicked.connect(self._add_mouse_tap)
        mouse_row.addWidget(self.add_mouse_button)
        self.add_mouse_down_button = button("Pressionar botão", "quiet")
        self.add_mouse_down_button.clicked.connect(lambda: self._add_mouse_event(False))
        mouse_row.addWidget(self.add_mouse_down_button)
        self.add_mouse_up_button = button("Soltar botão", "quiet")
        self.add_mouse_up_button.clicked.connect(lambda: self._add_mouse_event(True))
        mouse_row.addWidget(self.add_mouse_up_button)
        self.remove_step_button = button("Remover evento", "quiet")
        self.remove_step_button.clicked.connect(self._remove_step)
        self.move_up_button = button("↑", "quiet")
        self.move_up_button.clicked.connect(lambda: self._move_step(-1))
        self.move_down_button = button("↓", "quiet")
        self.move_down_button.clicked.connect(lambda: self._move_step(1))
        for control in (self.remove_step_button, self.move_up_button, self.move_down_button):
            mouse_row.addWidget(control)
        root.addLayout(mouse_row)

        root.addWidget(label("Associar macro a uma tecla", "h2"))
        assign_row = QHBoxLayout()
        self.layer = QComboBox()
        for title, code in LAYERS:
            self.layer.addItem(title, code)
        self.layer.currentIndexChanged.connect(self._refresh_bindings)
        self.key_to_assign = QComboBox()
        self.key_to_slot = {}
        for key_name, slot in sorted(default_mapping().items(), key=lambda item: item[1]):
            self.key_to_assign.addItem(key_name, slot)
            self.key_to_slot[key_name] = slot
        self.key_to_assign.currentIndexChanged.connect(self._refresh_bindings)
        self.assign_button = button("Vincular (rascunho)", "primary")
        self.assign_button.clicked.connect(self._assign_macro)
        assign_row.addWidget(self.layer)
        assign_row.addWidget(self.key_to_assign, 1)
        assign_row.addWidget(self.assign_button)
        root.addLayout(assign_row)
        self.binding_status = label("Leia as camadas para visualizar os vínculos existentes.", "muted", wrap=True)
        root.addWidget(self.binding_status)

        write_row = QHBoxLayout()
        self.write_button = button("Gravar macros e vínculos na memória", "primary")
        self.write_button.clicked.connect(self._write_device)
        write_row.addWidget(self.write_button)
        write_row.addStretch()
        root.addLayout(write_row)

        self._refresh_macro_list()
        self._refresh_macro()
        if self.file_error:
            self.status.setText(f"Arquivo local de macros não pôde ser lido; gravação bloqueada: {self.file_error}")
            self._set_editor_enabled(False)
        elif not getattr(device, "macro_supported", False):
            self.status.setText(
                getattr(device, "macro_status", "Modelo não identificado para macros.")
                + " Você pode preparar macros localmente; gravação e vínculos ficam bloqueados até validar o controlador."
            )
            self._set_editor_enabled(True)
            self.reload_button.setEnabled(False)
        else:
            self.status.setText("Ucal Pro identificado. Macros editáveis localmente; leia as camadas antes de vincular.")
            self._set_editor_enabled(True)
            self._load_keymaps()
        self._refresh_macro_list()

    def _set_editor_enabled(self, enabled: bool) -> None:
        for widget in (
            self.macro_select, self.add_macro_button, self.remove_macro_button, self.name, self.repeat,
            self.steps, self.key_choice, self.delay, self.add_tap_button, self.add_key_down_button,
            self.add_key_up_button, self.mouse_choice, self.add_mouse_button, self.add_mouse_down_button,
            self.add_mouse_up_button, self.remove_step_button, self.move_up_button, self.move_down_button,
            self.layer, self.key_to_assign,
        ):
            widget.setEnabled(enabled)
        self.reload_button.setEnabled(enabled)
        self.write_button.setEnabled(False)
        self.assign_button.setEnabled(False)

    def _macro(self) -> MacroDefinition | None:
        if 0 <= self.selected_index < len(self.macros):
            return self.macros[self.selected_index]
        return None

    def _refresh_macro_list(self) -> None:
        self.macro_select.blockSignals(True)
        self.macro_select.clear()
        for i, macro in enumerate(self.macros):
            self.macro_select.addItem(f"Macro {i + 1} · {macro.name} ({len(macro.steps)} eventos)", i)
        if self.macros:
            self.selected_index = max(0, min(self.selected_index, len(self.macros) - 1))
            self.macro_select.setCurrentIndex(self.selected_index)
        else:
            self.selected_index = -1
        self.macro_select.blockSignals(False)
        can_edit_local = self.file_error is None
        can_write = can_edit_local and bool(getattr(self.device, "macro_supported", False))
        self.add_macro_button.setEnabled(can_edit_local and len(self.macros) < 16)
        self.remove_macro_button.setEnabled(can_edit_local and bool(self.macros) and self.keymaps is not None)
        self.assign_button.setEnabled(can_write and self.keymaps is not None and self.layout_verified and bool(self.macros))
        self.write_button.setEnabled(can_write and self.keymaps is not None and self.layout_verified and bool(self.macros))

    def _select_macro(self, index: int) -> None:
        if index < 0:
            return
        self.selected_index = int(self.macro_select.itemData(index))
        self._refresh_macro()

    def _refresh_macro(self) -> None:
        macro = self._macro()
        self.steps.clear()
        if macro is None:
            self.name.setText("")
            self.name.setEnabled(False)
            self.repeat.setCurrentIndex(0)
            self._refresh_macro_list()
            return
        self.name.setEnabled(True)
        self.name.blockSignals(True)
        self.name.setText(macro.name)
        self.name.blockSignals(False)
        self.repeat.blockSignals(True)
        self.repeat.setCurrentIndex(max(0, self.repeat.findData(macro.repeat)))
        self.repeat.blockSignals(False)
        for i, step in enumerate(macro.steps):
            action = "soltar" if step.release else "pressionar"
            kind = "Mouse" if step.kind == "mouse" else "Tecla"
            delay = f" · pausa {step.delay_ms} ms" if step.delay_ms else ""
            self.steps.addItem(f"{i + 1:02d}. {kind} {step.label or step.code} · {action}{delay}")
        self._refresh_macro_list()
        self._refresh_bindings()

    def _save_local(self) -> None:
        if self.file_error:
            return
        try:
            self.store.save(self.macros)
            self.status.setText("Rascunho local salvo em macros.json. Ainda não foi enviado ao teclado.")
        except Exception as exc:
            self.file_error = str(exc)
            self.status.setText(f"Falha ao salvar o rascunho local: {exc}")
            self._refresh_macro_list()

    def _new_macro(self) -> None:
        if len(self.macros) >= 16 or self.file_error:
            return
        self.macros.append(MacroDefinition(f"Macro {len(self.macros) + 1}", "once", []))
        self.selected_index = len(self.macros) - 1
        self._save_local()
        self._refresh_macro_list()
        self._refresh_macro()

    def _delete_macro(self) -> None:
        macro = self._macro()
        if macro is None or self.keymaps is None:
            return
        repeat_name = {1: "once", 2: "until_other_key", 4: "while_held"}
        for layer, original in enumerate(self.keymaps):
            effective = bytearray(original)
            for slot, (macro_index, repeat) in self.pending_assignments.get(layer, {}).items():
                effective = bytearray(set_keymap_macro(bytes(effective), slot, macro_index, repeat))
            bindings = keymap_macro_bindings(bytes(effective))
            if any(index == self.selected_index for index, _mode in bindings.values()):
                self.status.setText(
                    "Este macro está associado a uma tecla. Reatribua essa tecla antes de excluí-lo."
                )
                return
            for slot, (macro_index, repeat) in bindings.items():
                if macro_index > self.selected_index:
                    mode = repeat_name.get(repeat)
                    if mode is None:
                        self.status.setText("A camada contém um modo de repetição desconhecido; exclusão bloqueada.")
                        return
                    self.pending_assignments.setdefault(layer, {})[slot] = (macro_index - 1, mode)
        answer = QMessageBox.question(
            self.box, "Excluir macro",
            f"Excluir '{macro.name}' do arquivo local? O teclado receberá a nova lista somente após gravar.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.macros.pop(self.selected_index)
        self.selected_index = min(self.selected_index, len(self.macros) - 1)
        self._save_local()
        self._refresh_macro_list()
        self._refresh_macro()

    def _rename_macro(self) -> None:
        macro = self._macro()
        if macro is not None:
            macro.name = self.name.text().strip() or macro.name
            self._save_local()
            self._refresh_macro_list()

    def _repeat_changed(self, index: int) -> None:
        macro = self._macro()
        if macro is not None and index >= 0:
            macro.repeat = str(self.repeat.itemData(index))
            self._save_local()

    def _add_key_event(self, release: bool) -> None:
        macro = self._macro()
        if macro is None:
            return
        title = self.key_choice.currentText()
        macro.steps.append(MacroStep(
            "key", int(self.key_choice.currentData()), release,
            int(self.delay.value()) if release else 0, title
        ))
        self._save_local()
        self._refresh_macro()

    def _add_key_tap(self) -> None:
        macro = self._macro()
        if macro is None:
            return
        title, code = self.key_choice.currentText(), int(self.key_choice.currentData())
        macro.steps.extend([MacroStep("key", code, False, 0, title),
                            MacroStep("key", code, True, int(self.delay.value()), title)])
        self._save_local()
        self._refresh_macro()

    def _add_mouse_event(self, release: bool) -> None:
        macro = self._macro()
        if macro is None:
            return
        title = self.mouse_choice.currentText()
        macro.steps.append(MacroStep(
            "mouse", int(self.mouse_choice.currentData()), release,
            int(self.delay.value()) if release else 0, title
        ))
        self._save_local()
        self._refresh_macro()

    def _add_mouse_tap(self) -> None:
        macro = self._macro()
        if macro is None:
            return
        title, code = self.mouse_choice.currentText(), int(self.mouse_choice.currentData())
        macro.steps.extend([MacroStep("mouse", code, False, 0, title),
                            MacroStep("mouse", code, True, int(self.delay.value()), title)])
        self._save_local()
        self._refresh_macro()

    def _remove_step(self) -> None:
        macro = self._macro()
        row = self.steps.currentRow()
        if macro is None or not 0 <= row < len(macro.steps):
            return
        macro.steps.pop(row)
        self._save_local()
        self._refresh_macro()
        self.steps.setCurrentRow(min(row, len(macro.steps) - 1))

    def _move_step(self, delta: int) -> None:
        macro = self._macro()
        row = self.steps.currentRow()
        target = row + delta
        if macro is None or not 0 <= row < len(macro.steps) or not 0 <= target < len(macro.steps):
            return
        macro.steps[row], macro.steps[target] = macro.steps[target], macro.steps[row]
        self._save_local()
        self._refresh_macro()
        self.steps.setCurrentRow(target)

    def _load_keymaps(self) -> None:
        if not getattr(self.device, "macro_supported", False):
            self.status.setText(getattr(self.device, "macro_status", "Modelo não validado."))
            return
        self.reload_button.setEnabled(False)
        self.status.setText("Lendo keymaps Base, Fn e Fn2…")

        def done(result, exc):
            self.reload_button.setEnabled(True)
            if exc is not None:
                self.status.setText(f"Não foi possível ler as camadas do teclado: {exc}")
                self.keymaps = None
            else:
                self.keymaps = list(result)
                self.pending_assignments.clear()
                try:
                    validate_ucal_keymap_layout(self.keymaps[0], self.key_to_slot)
                    self.layout_verified = True
                    self.layout_error = None
                    self.status.setText("Camadas lidas e geometria física confirmada.")
                except Exception as layout_exc:
                    self.layout_verified = False
                    self.layout_error = str(layout_exc)
                    self.status.setText(f"Leitura concluída, mas associação de teclas foi bloqueada: {layout_exc}")
            self._refresh_macro_list()
            self._refresh_bindings()

        self.win.worker.submit(self.device.read_all_keymaps, done)

    def _refresh_bindings(self) -> None:
        if self.keymaps is None:
            self.binding_status.setText("Leia as camadas para visualizar os vínculos existentes.")
            self.assign_button.setEnabled(False)
            return
        if not self.layout_verified:
            self.binding_status.setText(self.layout_error or "Geometria do keymap não foi validada.")
            self.assign_button.setEnabled(False)
            return
        layer = int(self.layer.currentData())
        payload = bytearray(self.keymaps[layer])
        for slot, (macro_index, repeat) in self.pending_assignments.get(layer, {}).items():
            payload = bytearray(set_keymap_macro(bytes(payload), slot, macro_index, repeat))
        inverse = {slot: name for name, slot in self.key_to_slot.items()}
        rows = [
            f"{inverse.get(slot, 'Slot ' + str(slot))} → Macro {index + 1}"
            for slot, (index, _repeat) in sorted(keymap_macro_bindings(bytes(payload)).items())
        ]
        self.binding_status.setText(
            "Vínculos nesta camada: " + (", ".join(rows) if rows else "nenhum macro associado.")
        )
        self.assign_button.setEnabled(bool(self._macro()) and self.file_error is None)
        self.write_button.setEnabled(bool(self.macros) and self.file_error is None)

    def _assign_macro(self) -> None:
        macro = self._macro()
        if macro is None:
            return
        layer = int(self.layer.currentData())
        slot = int(self.key_to_assign.currentData())
        self.pending_assignments.setdefault(layer, {})[slot] = (self.selected_index, macro.repeat)
        self._refresh_bindings()
        self.status.setText(
            "Vínculo preparado localmente. Clique em Gravar macros e vínculos na memória para aplicar no teclado."
        )

    def _write_device(self) -> None:
        if self.file_error:
            self.status.setText("Gravação bloqueada: recupere o arquivo local de macros primeiro.")
            return
        if not getattr(self.device, "macro_supported", False):
            self.status.setText(getattr(self.device, "macro_status", "Modelo não validado para macros."))
            return
        if self.pending_assignments and not self.layout_verified:
            self.status.setText(self.layout_error or "Keymap não validado; vínculos não serão gravados.")
            return
        try:
            snapshot = copy.deepcopy(self.macros)
            blob = build_macro_blob(snapshot)
        except Exception as exc:
            self.status.setText(f"Revise os macros antes de gravar: {exc}")
            return
        answer = QMessageBox.warning(
            self.box,
            "Gravar macros no Ucal Pro",
            "O firmware não permite ler o catálogo de macros de volta. O Syntra salvará uma cópia local e "
            "um backup das camadas antes de gravar. A gravação substitui o catálogo de macros no teclado.\\n\\n"
            "Continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.store.save(snapshot)
        except Exception as exc:
            self.status.setText(f"Gravação cancelada: backup local falhou: {exc}")
            return
        self.write_button.setEnabled(False)
        self.status.setText("Fazendo backup e gravando macros no controlador…")
        assignments = copy.deepcopy(self.pending_assignments)
        store = self.store

        key_slots = dict(self.key_to_slot)

        def job():
            keymaps = self.device.read_all_keymaps()
            validate_ucal_keymap_layout(keymaps[0], key_slots)
            backup = store.backup_keymaps(self.device.signature, keymaps)
            pages = self.device.write_macro_blob(blob)
            written_layers = []
            for layer, layer_assignments in assignments.items():
                payload = keymaps[layer]
                for slot, (macro_index, repeat) in layer_assignments.items():
                    payload = set_keymap_macro(payload, slot, macro_index, repeat)
                self.device.write_keymap_layer(layer, payload)
                written_layers.append(layer)
            return pages, backup, written_layers

        def done(result, exc):
            self.write_button.setEnabled(True)
            if exc is not None:
                self.status.setText(f"Falha na gravação: {exc}. O backup das camadas foi preservado quando possível.")
                self.win.toast("Falha ao gravar macros no Ucal Pro.", "error")
                return
            pages, backup, written_layers = result
            self.pending_assignments.clear()
            self.status.setText(
                f"Macros gravados em {pages} página(s). Camadas atualizadas: "
                f"{', '.join(str(x) for x in written_layers) if written_layers else 'nenhuma'}. "
                f"Backup: {backup.name}. O catálogo não pode ser relido do teclado."
            )
            self.win.toast("Macros gravados na memória do Ucal Pro.")
            self._load_keymaps()

        self.win.worker.submit(job, done)
