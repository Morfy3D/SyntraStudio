from pathlib import Path

import pytest

from syntra_studio.ucal_macros import (
    MacroDefinition,
    MacroStep,
    UcalMacroStore,
    build_macro_blob,
    encode_step,
    keymap_macro_bindings,
    macro_keycode,
    validate_ucal_keymap_layout,
    paged_macro_frames,
    set_keymap_macro,
)


def test_encode_step_key_mouse_release_and_20_bit_delay():
    assert encode_step(MacroStep("key", 4, False, 0)) == bytes([0, 0, 0, 4])
    assert encode_step(MacroStep("key", 0xE1, True, 0x12345)) == bytes([0x91, 0x23, 0x45, 0xE1])
    assert encode_step(MacroStep("mouse", 1, True, 25)) == bytes([0xA0, 0, 25, 1])


def test_macro_catalog_offsets_utf8_and_event_layout():
    macros = [
        MacroDefinition("Abrir", "once", [
            MacroStep("key", 4, False, 10, "A down"),
            MacroStep("key", 4, True, 20, "A up"),
        ]),
        MacroDefinition("Dois", "while_held", [
            MacroStep("mouse", 1, False, 0, "Left down"),
            MacroStep("mouse", 1, True, 0, "Left up"),
        ]),
    ]
    blob = build_macro_blob(macros)
    first_offset = 8
    first_len = 1 + len("Abrir".encode("utf-8")) + 2 * 4
    second_offset = first_offset + first_len
    second_len = 1 + len("Dois".encode("utf-8")) + 2 * 4
    assert blob[0:2] == first_offset.to_bytes(2, "little")
    assert blob[2:4] == first_len.to_bytes(2, "little")
    assert blob[4:6] == second_offset.to_bytes(2, "little")
    assert blob[6:8] == second_len.to_bytes(2, "little")
    assert blob[first_offset] == 5
    assert blob[first_offset + 1:first_offset + 6] == b"Abrir"


def test_macro_name_is_truncated_without_splitting_utf8():
    blob = build_macro_blob([MacroDefinition("á" * 20, "once", [MacroStep("key", 4)])])
    name_len = blob[4]
    name = blob[5:5 + name_len]
    assert name_len <= 24
    assert name.decode("utf-8")
    assert len(name) == name_len


def test_macro_page_splitting_and_size_guards():
    assert paged_macro_frames(b"x" * 513) == [b"x" * 512, b"x"]
    with pytest.raises(ValueError):
        paged_macro_frames(b"")
    with pytest.raises(ValueError):
        build_macro_blob([MacroDefinition("empty", "once", [])])


def test_keymap_macro_encoding_and_repeat_roundtrip():
    keymap = bytes(126 * 4)
    changed = set_keymap_macro(keymap, 91, 3, "while_held")
    assert changed[91 * 4:91 * 4 + 4] == bytes([3, 4, 1, 3])
    assert keymap_macro_bindings(changed) == {91: (3, 4)}
    assert macro_keycode(5, "until_other_key") == bytes([3, 2, 1, 5])
    with pytest.raises(ValueError):
        set_keymap_macro(keymap, 126, 0, "once")


def test_keymap_layout_validation_requires_matching_physical_anchors():
    from syntra_studio.devices.ucal import default_mapping

    mapping = default_mapping()
    payload = bytearray(126 * 4)
    for name, usage in {"Escape": 0x29, "A": 0x04, "W": 0x1A, "Enter": 0x28, "Space": 0x2C}.items():
        slot = mapping[name]
        start = slot * 4
        payload[start:start + 4] = bytes([0, 0, usage, 0])
    validate_ucal_keymap_layout(bytes(payload), mapping)

    bad = bytearray(payload)
    slot = mapping["W"]
    bad[slot * 4 + 2] = 0x04
    with pytest.raises(ValueError, match="posição física"):
        validate_ucal_keymap_layout(bytes(bad), mapping)


def test_store_persists_empty_macro_draft_before_events_are_added(tmp_path: Path):
    store = UcalMacroStore(tmp_path / "macros.json")
    draft = [MacroDefinition("Novo macro", "once", [])]
    store.save(draft)
    assert store.load() == draft
    with pytest.raises(ValueError, match="ao menos um evento"):
        build_macro_blob(draft)


def test_store_roundtrip_and_backup_is_preserved(tmp_path: Path):
    store = UcalMacroStore(tmp_path / "macros.json")
    macros = [MacroDefinition("Login", "once", [MacroStep("key", 4, False, 10, "A down")])]
    store.save(macros)
    assert store.load() == macros
    store.save([MacroDefinition("Login 2", "once", [MacroStep("key", 5)])])
    assert store.backup_path.exists()
    assert '"Login"' in store.backup_path.read_text(encoding="utf-8")


def test_store_refuses_corrupt_json_without_overwriting(tmp_path: Path):
    path = tmp_path / "macros.json"
    path.write_text("{invalid", encoding="utf-8")
    store = UcalMacroStore(path)
    with pytest.raises(Exception):
        store.load()
    assert path.read_text(encoding="utf-8") == "{invalid"
