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


# Vetores derivados à mão do serializador do OemDrv.exe (desmontado em 0x48e5a0-0x48e66f):
# byte0 = (0x80 se PRESSIONAR) | tipo<<4 | atraso[19:16]; byte1/2 = atraso; byte3 = código.
# Tipo 0 tecla, 1 modificador (E0-E7), 2 mouse. Atraso limitado a 0xFFFFF. Nome: até 30 caracteres UTF-16LE.
def test_encode_step_down_is_0x80_and_up_is_clear():
    assert encode_step(MacroStep("key", 4, False, 10)) == bytes.fromhex("80000a04")   # pressionar A
    assert encode_step(MacroStep("key", 4, True, 20)) == bytes.fromhex("00001404")    # soltar A


def test_encode_step_modifier_mouse_and_20_bit_delay():
    assert encode_step(MacroStep("key", 0xE1, False, 0xFFFFF)) == bytes.fromhex("9fffffe1")
    assert encode_step(MacroStep("key", 0xE7, True, 0)) == bytes.fromhex("100000e7")
    assert encode_step(MacroStep("mouse", 1, False, 25)) == bytes.fromhex("a0001901")
    assert encode_step(MacroStep("mouse", 16, True, 0)) == bytes.fromhex("20000010")


def test_abnt2_extra_keys_are_plain_keys_not_modifiers():
    # 0x64 (\ ABNT2) e 0x87 (/ ?) não são modificadores: tipo 0.
    assert encode_step(MacroStep("key", 0x64, False, 0))[0] == 0x80
    assert encode_step(MacroStep("key", 0x87, False, 0))[0] == 0x80


def test_delay_above_20_bits_is_rejected():
    with pytest.raises(ValueError):
        MacroStep("key", 4, False, 0x100000).validate()


def test_single_macro_catalog_golden_bytes_utf16_name():
    blob = build_macro_blob([MacroDefinition("TESTE", "once", [
        MacroStep("key", 4, False, 10), MacroStep("key", 4, True, 20)])])
    body = bytes.fromhex("0a54004500530054004500" + "80000a04" + "00001404")
    assert blob == bytes.fromhex("04001300") + body
    assert len(body) == 19


def test_macro_catalog_offsets_and_two_macros():
    macros = [
        MacroDefinition("Abrir", "once", [MacroStep("key", 4, False, 10), MacroStep("key", 4, True, 20)]),
        MacroDefinition("Dois", "once", [MacroStep("mouse", 1, False, 0), MacroStep("mouse", 1, True, 0)]),
    ]
    blob = build_macro_blob(macros)
    first_len = 1 + 2 * len("Abrir") + 8
    second_len = 1 + 2 * len("Dois") + 8
    assert blob[0:4] == (8).to_bytes(2, "little") + first_len.to_bytes(2, "little")
    assert blob[4:8] == (8 + first_len).to_bytes(2, "little") + second_len.to_bytes(2, "little")
    assert blob[8] == 10 and blob[9:19] == "Abrir".encode("utf-16-le")


def test_macro_name_is_truncated_to_30_chars_utf16le():
    blob = build_macro_blob([MacroDefinition("á" * 40, "once", [MacroStep("key", 4)])])
    name_len = blob[4]
    assert name_len == 60
    assert blob[5:5 + name_len].decode("utf-16-le") == "á" * 30


def test_catalog_larger_than_one_page_is_refused():
    steps = [MacroStep("key", 4, i % 2 == 1, 1) for i in range(130)]
    with pytest.raises(ValueError, match="limite"):
        build_macro_blob([MacroDefinition("Grande", "once", steps)])


def test_unproven_repeat_modes_are_refused_for_keymap():
    with pytest.raises(ValueError, match="não foi comprovado"):
        macro_keycode(0, "while_held")


def test_macro_page_splitting_and_size_guards():
    assert paged_macro_frames(b"x" * 512) == [b"x" * 512]
    with pytest.raises(ValueError):
        paged_macro_frames(b"x" * 513)
    with pytest.raises(ValueError):
        paged_macro_frames(b"")
    with pytest.raises(ValueError):
        build_macro_blob([MacroDefinition("empty", "once", [])])


def test_keymap_macro_encoding_and_repeat_roundtrip():
    keymap = bytes(126 * 4)
    changed = set_keymap_macro(keymap, 91, 3, "once")
    assert changed[91 * 4:91 * 4 + 4] == bytes([3, 1, 1, 3])
    assert keymap_macro_bindings(changed) == {91: (3, 1)}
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
