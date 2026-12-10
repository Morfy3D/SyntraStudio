"""Editor de iluminação do Ucal Pro: as 7 cores do efeito nativo aparecem, são editáveis e escolhíveis."""

import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

from syntra_studio.config import DeviceSettings  # noqa: E402
from syntra_studio.devices import ucal  # noqa: E402
from syntra_studio.gui import theme  # noqa: E402
from syntra_studio.gui.editor import LightingEditor, settings_target  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


class _IO:
    def close(self):
        pass


def _editor(settings):
    device = ucal.UcalProDevice(_IO(), {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, True
    win = types.SimpleNamespace(prefs=types.SimpleNamespace(recent_colors=[]), palette=theme.resolve("syntra"),
                                remember_color=lambda c: None)
    editor = LightingEditor(win, settings_target(settings), lambda final: None, device, allow_hw=True, loose=True)
    editor.refresh()
    return editor


def test_palette_is_shown_for_native_color_effect_and_edits_reach_settings(qapp):
    s = DeviceSettings(mode="hw:native_2", palette=["#ff0000"] * 7, color_slot=2)
    editor = _editor(s)
    assert editor.palette_box.isVisibleTo(editor) and len(editor.pal_buttons) == 7
    editor.pal_buttons[3].committed.emit("#123456")
    assert s.palette[3] == "#123456" and s.color_slot == 2
    editor.slot_chips.buttons["3"].click()
    assert s.color_slot == 3 and s.colors[0] == "#123456"
    editor.slot_chips.buttons["7"].click()
    assert s.color_slot == 7


def test_palette_is_hidden_for_effects_without_color(qapp):
    editor = _editor(DeviceSettings(mode="hw:native_3"))  # Arco-íris: sem seletor de cor
    assert not editor.palette_box.isVisibleTo(editor)
