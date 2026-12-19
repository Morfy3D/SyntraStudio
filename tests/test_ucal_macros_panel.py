"""Tela de macros do Ucal Pro: montar a sequência, vincular a uma tecla e gravar (teclado simulado)."""

from syntra_studio.gui import dialogs  # noqa: E402
import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox, QPushButton  # noqa: E402

from syntra_studio import ucal_macros  # noqa: E402
from syntra_studio.devices import ucal  # noqa: E402
from syntra_studio.gui import theme  # noqa: E402
from syntra_studio.gui.ucal_macros_page import UcalMacroPanel  # noqa: E402
from syntra_studio.ucal_macros import (  # noqa: E402
    MAX_BLOB_BYTES, MacroDefinition, MacroStep, build_macro_blob, estimate_blob_size, keymap_macro_bindings,
)


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


class _SyncWorker:
    def submit(self, fn, done=None):
        try:
            result, exc = fn(), None
        except BaseException as e:  # noqa: BLE001 - como o worker real: o erro volta para a tela
            result, exc = None, e
        if done:
            done(result, exc)


class _Device:
    """Teclado simulado: três camadas com as teclas de referência no lugar."""

    signature = ucal.UCAL_PRO_SIGNATURE
    macro_status = "ok"

    def __init__(self, supported=True):
        self.macro_supported = supported
        slots = ucal.default_mapping()
        self.layers = []
        for _ in range(3):
            layer = bytearray(504)
            for name, usage in {"Escape": 0x29, "A": 0x04, "W": 0x1A, "Enter": 0x28, "Space": 0x2C}.items():
                layer[slots[name] * 4:slots[name] * 4 + 4] = bytes([0, 0, 0, usage])
            self.layers.append(bytes(layer))
        self.blobs, self.written = [], []

    def read_all_keymaps(self):
        return list(self.layers)

    def write_macro_blob(self, blob):
        self.blobs.append(blob)
        return 1

    def write_keymap_layer(self, layer, payload):
        self.written.append((layer, payload))
        self.layers[layer] = payload


def _panel(tmp_path, monkeypatch, supported=True, macros=None):
    monkeypatch.setattr(ucal_macros, "config_dir", lambda: tmp_path)
    toasts = []
    win = types.SimpleNamespace(palette=theme.resolve("syntra"), worker=_SyncWorker(),
                                toast=lambda text, kind="info": toasts.append((text, kind)))
    if macros:
        ucal_macros.UcalMacroStore().save(macros)
    device = _Device(supported)
    panel = UcalMacroPanel(win, device)
    panel.toasts = toasts
    return panel, device


def _pick(panel, text, kind="key"):
    if kind == "mouse":
        panel.kind.buttons["mouse"].click()
    panel.choice.setCurrentIndex(panel.choice.findText(text))


def _row_buttons(panel, row, tip):
    return [b for b in panel.rows.itemAt(row).widget().findChildren(QPushButton) if b.toolTip() == tip]


def test_empty_state_then_first_macro(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, supported=False)
    assert panel.empty.isVisibleTo(panel.box) and not panel.editor.isVisibleTo(panel.box)
    assert not panel.write_button.isEnabled() and not panel.assign_button.isEnabled()
    panel.add_macro_button.click()
    assert [m.name for m in panel.macros] == ["Macro 1"]
    assert panel.editor.isVisibleTo(panel.box) and not panel.empty.isVisibleTo(panel.box)
    assert panel.name.text() == "Macro 1" and panel.macro_chips.buttons["0"].isChecked()
    assert (tmp_path / "macros.json").exists()
    assert not panel.write_button.isEnabled()  # teclado não identificado: nada de gravar


def test_tap_adds_press_and_release_with_the_pause_on_the_release(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, supported=False)
    panel.add_macro_button.click()
    _pick(panel, "A")
    panel.pause.setText("30")
    panel.add_tap_button.click()
    steps = panel.macros[0].steps
    assert [(s.kind, s.code, s.release, s.delay_ms) for s in steps] == [("key", 0x04, False, 0), ("key", 0x04, True, 30)]
    _pick(panel, "Esquerdo", "mouse")
    panel.add_tap_button.click()
    assert [(s.kind, s.code) for s in panel.macros[0].steps[2:]] == [("mouse", 1), ("mouse", 1)]
    assert panel.rows.count() == 4 and panel.seq_count.text() == "4 eventos"


def test_single_events_and_per_row_controls(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, supported=False)
    panel.add_macro_button.click()
    _pick(panel, "Ctrl esquerdo")
    panel.pause.setText("500")
    panel.add_down_button.click()            # segurar Ctrl por 500 ms
    _pick(panel, "C")
    panel.add_tap_button.click()
    _pick(panel, "Ctrl esquerdo")
    panel.add_up_button.click()
    steps = panel.macros[0].steps
    assert [(s.code, s.release, s.delay_ms) for s in steps] == [
        (0xE0, False, 500), (0x06, False, 0), (0x06, True, 500), (0xE0, True, 500)]

    _row_buttons(panel, 0, "Descer")[0].click()
    assert [s.code for s in panel.macros[0].steps][:2] == [0x06, 0xE0]
    assert not _row_buttons(panel, 0, "Subir")[0].isEnabled() and not _row_buttons(panel, 3, "Descer")[0].isEnabled()
    _row_buttons(panel, 1, "Remover este evento")[0].click()
    assert len(panel.macros[0].steps) == 3

    field = panel.rows.itemAt(0).widget().findChild(QLineEdit)
    field.setText("10")
    field.textEdited.emit("10")                # a pessoa digitou 10 ms
    assert panel.macros[0].steps[0].delay_ms == 10
    field.setText("")
    field.textEdited.emit("")                  # campo vazio vale 0
    assert panel.macros[0].steps[0].delay_ms == 0
    field.setText("10")
    field.textEdited.emit("10")
    assert panel._save_timer.isActive()        # salva depois que a pessoa para de mexer
    panel._save_timer.stop()
    panel._save_local()
    assert ucal_macros.UcalMacroStore().load()[0].steps[0].delay_ms == 10


def test_name_edit_updates_chip_and_model_before_the_editor_loses_focus(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, supported=False)
    panel.add_macro_button.click()
    panel.name.setText("Copiar texto")
    assert panel.macros[0].name == "Copiar texto"
    assert "Copiar texto" in panel.macro_chips.buttons["0"].text()
    panel.name.setText("")
    panel.name.editingFinished.emit()
    assert panel.macros[0].name == "Macro 1" and panel.name.text() == "Macro 1"


def test_memory_meter_follows_the_real_blob_size_and_blocks_what_does_not_fit(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, supported=False)
    panel.add_macro_button.click()
    _pick(panel, "A")
    panel.add_tap_button.click()
    assert estimate_blob_size(panel.macros) == len(build_macro_blob(panel.macros))
    assert f"{estimate_blob_size(panel.macros)} de {MAX_BLOB_BYTES} bytes" in panel.usage.text()
    for _ in range(80):
        panel.add_tap_button.click()
    assert estimate_blob_size(panel.macros) <= MAX_BLOB_BYTES
    assert "Não cabe" in panel.status.text()
    assert panel.meter.ratio > 0.9


def test_only_the_proven_repeat_mode_can_be_chosen(qapp, tmp_path, monkeypatch):
    legacy = [MacroDefinition("Antigo", "while_held", [MacroStep("key", 4, False, 0, "A")])]
    panel, _ = _panel(tmp_path, monkeypatch, supported=False, macros=legacy)
    assert panel.macros[0].repeat == "once"
    assert panel.repeat.buttons["once"].isEnabled() and panel.repeat.buttons["once"].isChecked()
    assert not panel.repeat.buttons["while_held"].isEnabled()
    assert not panel.repeat.buttons["until_other_key"].isEnabled()


def test_fn_key_cannot_be_assigned_and_keys_have_portuguese_names(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch)
    shown = [panel.key_to_assign.itemText(i) for i in range(panel.key_to_assign.count())]
    assert "Fn" not in shown and "Esc" in shown and "Ctrl esquerdo" in shown and "Espaço" in shown
    assert panel.key_to_assign.count() == 81


def test_bind_and_write_flow_on_a_supported_keyboard(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: QMessageBox.Yes)
    legacy = [MacroDefinition("Copiar", "once", [MacroStep("key", 0xE0, False, 0, "Ctrl esquerdo"),
                                                  MacroStep("key", 0x06, False, 0, "C"),
                                                  MacroStep("key", 0x06, True, 20, "C"),
                                                  MacroStep("key", 0xE0, True, 0, "Ctrl esquerdo")])]
    panel, device = _panel(tmp_path, monkeypatch, macros=legacy)
    assert panel.layout_verified and "confirmada" in panel.status.text()
    assert panel.write_button.isEnabled() and panel.assign_button.isEnabled()
    assert "nenhuma tecla dispara macro" in panel.binding_status.text()

    panel.layer.buttons["1"].click()           # camada Fn
    panel.key_to_assign.setCurrentIndex(panel.key_to_assign.findText("F5"))
    panel.assign_button.click()
    assert "F5 → 1 · Copiar" in panel.binding_status.text()
    assert panel.dirty_label.text()

    panel.write_button.click()
    assert device.blobs == [build_macro_blob(legacy)]
    (layer, payload), = device.written
    assert layer == 1
    slot = ucal.default_mapping()["F5"]
    assert keymap_macro_bindings(payload) == {slot: (0, 1)}
    assert not panel.pending_assignments and not panel.dirty_label.text()
    assert panel.toasts[-1][0].startswith("Macros gravados")
    assert "Camadas atualizadas: Fn" in panel.status.text()      # a mensagem do resultado não é apagada
    assert "F5 → 1 · Copiar" in panel.binding_status.text()      # e o vínculo aparece lido do teclado


def test_cancelled_confirmation_writes_nothing(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: QMessageBox.No)
    panel, device = _panel(tmp_path, monkeypatch, macros=[MacroDefinition("Um", "once", [MacroStep("key", 4, False, 0, "A")])])
    panel.write_button.click()
    assert device.blobs == [] and device.written == []


def test_delete_is_blocked_while_bound_and_renumbers_the_others(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(dialogs, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: QMessageBox.Yes)
    step = [MacroStep("key", 4, False, 0, "A"), MacroStep("key", 4, True, 0, "A")]
    panel, device = _panel(tmp_path, monkeypatch, macros=[MacroDefinition(n, "once", list(step)) for n in "ABC"])
    # F5 -> macro C (índice 2) e F6 -> macro A (índice 0)
    panel.macro_chips.buttons["2"].click()
    panel.key_to_assign.setCurrentIndex(panel.key_to_assign.findText("F5"))
    panel.assign_button.click()
    panel.macro_chips.buttons["0"].click()
    panel.key_to_assign.setCurrentIndex(panel.key_to_assign.findText("F6"))
    panel.assign_button.click()

    panel.delete_button.click()                # A está vinculado a F6: não pode sair
    assert [m.name for m in panel.macros] == ["A", "B", "C"] and "vinculado" in panel.status.text()

    panel.macro_chips.buttons["1"].click()     # B não tem vínculo: sai e C vira o macro 2
    panel.delete_button.click()
    assert [m.name for m in panel.macros] == ["A", "C"]
    slots = ucal.default_mapping()
    assert panel.pending_assignments[0][slots["F5"]] == (1, "once")
    panel.write_button.click()
    bound = keymap_macro_bindings(device.layers[0])
    assert bound[slots["F5"]][0] == 1 and bound[slots["F6"]][0] == 0


def test_layer_read_failure_blocks_binding_and_writing_but_not_editing(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(ucal_macros, "config_dir", lambda: tmp_path)

    class Broken(_Device):
        def read_all_keymaps(self):
            raise OSError("HID ocupado")

    win = types.SimpleNamespace(palette=theme.resolve("syntra"), worker=_SyncWorker(), toast=lambda *a, **k: None)
    panel = UcalMacroPanel(win, Broken())
    assert "HID ocupado" in panel.status.text() and panel.status.objectName() == "error"
    panel.add_macro_button.click()
    assert panel.macros and not panel.write_button.isEnabled() and not panel.assign_button.isEnabled()
    assert panel.reload_button.isEnabled()
    panel.delete_button.click()                # sem ler as camadas não dá para conferir os vínculos
    assert len(panel.macros) == 1 and "Leia as camadas" in panel.status.text()


def test_panel_renders(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, macros=[MacroDefinition("Copiar", "once", [
        MacroStep("key", 0xE0, False, 0, "Ctrl esquerdo"), MacroStep("key", 0x06, False, 20, "C"),
        MacroStep("mouse", 1, False, 0, "Esquerdo")])])
    panel.box.resize(980, 900)
    panel.box.show()
    assert not panel.box.grab().isNull()
    panel.box.hide()


def test_appending_rows_matches_a_full_rebuild(qapp, tmp_path, monkeypatch):
    panel, _ = _panel(tmp_path, monkeypatch, supported=False)
    panel.add_macro_button.click()
    _pick(panel, "A")
    panel.add_tap_button.click()
    _pick(panel, "Ctrl esquerdo")
    panel.add_down_button.click()
    panel.add_tap_button.click()

    def snapshot():
        return [[(b.toolTip(), b.isEnabled()) for b in panel.rows.itemAt(i).widget().findChildren(QPushButton)]
                for i in range(panel.rows.count())]

    incremental = snapshot()
    panel._rebuild_steps()
    assert snapshot() == incremental and len(incremental) == 5
