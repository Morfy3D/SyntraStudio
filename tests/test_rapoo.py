"""Rapoo VT9 PRO: tabela de IDs, variantes e rascunho (sem Qt)."""
import json
import sys

from syntra_studio import inventory, rapoo_model as rm


def _rows(vidpid, with_keyboard=True, with_mouse=True):
    vid, pid = vidpid.split(":")
    rows = [{"FriendlyName": "Dispositivo de Entrada USB", "InstanceId": f"USB\\VID_{vid}&PID_{pid}\\5", "Class": "HIDClass",
             "Desc": "2.4G Wireless Receiver"}]
    if with_keyboard:
        rows.append({"FriendlyName": "Teclado HID", "InstanceId": f"HID\\VID_{vid}&PID_{pid}&MI_00\\6", "Class": "Keyboard"})
    if with_mouse:
        rows.append({"FriendlyName": "Mouse compatível com HID", "InstanceId": f"HID\\VID_{vid}&PID_{pid}&MI_01\\7", "Class": "Mouse"})
    return rows


def test_every_vt9_pro_pid_is_the_same_mouse_card():
    pnp = []
    for pid in ("418A", "185A", "4400", "1200"):
        pnp += _rows(f"24AE:{pid}")
    found = inventory.parse({"pnp": pnp}).peripherals
    assert [(p.kind, p.name) for p in found] == [("mouse", "Rapoo VT9 PRO")]          # um card só para cabo e receptor
    p = found[0]
    assert p.rapoo and not p.controllable and p.known and p.key == "mouse-rapoo-vt9-pro"
    assert p.ids == "24AE:1200, 24AE:185A, 24AE:418A, 24AE:4400"          # lista ordenada, sem repetir
    assert "software oficial da Rapoo" in p.note


def test_the_2_4g_receiver_with_a_keyboard_interface_is_the_mouse_not_the_generic_keyboard():
    """O receptor 24AE:1200 expõe teclado + mouse e o Desc não diz "mouse": a tabela de IDs vale antes da classe."""
    found = inventory.parse({"pnp": _rows("24AE:1200")}).peripherals
    assert [(p.kind, p.name) for p in found] == [("mouse", "Rapoo VT9 PRO")]
    only_keyboard = inventory.parse({"pnp": _rows("24AE:1200", with_mouse=False)}).peripherals
    assert [(p.kind, p.name) for p in only_keyboard] == [("mouse", "Rapoo VT9 PRO")]


def test_other_rapoo_ids_are_not_claimed():
    found = inventory.parse({"pnp": _rows("24AE:4191")}).peripherals          # VT9 (sem Pro) no software da Rapoo
    assert all(p.name != "Rapoo VT9 PRO" for p in found)


def test_variant_comes_from_the_pid():
    assert rm.variant_for("24AE:418A").key == "classic"
    assert rm.variant_for("24AE:1601").key == "4k" and rm.variant_for("24AE:1601").polling[-1] == 4000
    assert rm.variant_for("24AE:4146").key == "mini"
    hs = rm.variant_for("24AE:1200, 24AE:4400")
    assert hs.key == "hsdm" and hs.polling == (125, 250, 500, 1000, 2000, 4000, 8000) and hs.lod_index == 1
    assert rm.variant_for("").key == "classic" and rm.variant_for("1234:5678").key == "classic"


def test_pid_table_matches_the_software_values():
    assert set(rm.PIDS) == {"418A", "185A", "1601", "4146", "1616", "1861", "4400", "1200", "4411", "1211"}
    assert rm.VID == "24AE" and int("24AE", 16) == 9390 and int("418A", 16) == 16778 and int("1200", 16) == 4608


def test_default_draft_is_the_factory_config():
    d = rm.Draft.defaults(rm.VARIANTS["classic"])
    assert [s.x for s in d.dpi] == [400, 800, 1200, 1600, 3200, 6400, 26000] and d.dpi_active == 3
    assert (d.sleep, d.down_delay, d.up_delay, d.motion_sync) == (30, 3, 3, True)
    assert rm.Draft.defaults(rm.VARIANTS["hsdm"]).sleep == 10
    assert d.buttons[0] == 9 and d.buttons[13] == 36 and d.buttons[5] == 39


def test_draft_roundtrip_and_hostile_input():
    v = rm.VARIANTS["hsdm"]
    d = rm.Draft.defaults(v)
    d.polling, d.dpi[1].x, d.dpi_xy = 8000, 1250, True
    d.dpi[1].y = 1300
    d.macros = [rm.Macro("Rajada", "times", 5)]
    d.buttons[13] = rm.MACRO_FUNC
    d.macro_of[13] = 0
    back = rm.Draft.from_dict(json.loads(json.dumps(d.to_dict())), v)
    assert back.to_dict() == d.to_dict()
    bad = rm.Draft.from_dict({"dpi": "x", "dpi_active": 99, "polling": 8000, "sleep": -5, "buttons": {"0": 12345, "13": -1},
                              "macro_of": {"13": 4}, "macros": [{"repeat": "?"}], "sensor_angle": 999, "lod_fine": 1}, None)
    assert bad.polling == 1000                                  # 8000 Hz não existe na variante clássica
    assert bad.dpi_active == 6 and bad.sleep == 1 and bad.sensor_angle == 30 and bad.lod_fine == 10
    assert bad.buttons[0] == 9                                  # função desconhecida volta à de fábrica
    assert bad.buttons[13] == 36 and 13 not in bad.macro_of     # macro 4 não existe: volta à função de fábrica
    assert rm.Draft.from_dict(None).dpi_active == 3 and rm.Draft.from_dict([]).polling == 1000


def test_macro_button_without_a_macro_falls_back():
    d = rm.Draft.from_dict({"buttons": {"13": -1}, "macro_of": {"13": 0}})
    assert d.buttons[13] == 36 and 13 not in d.macro_of


def test_at_least_one_dpi_stage_stays_on_and_active_is_on():
    d = rm.Draft.from_dict({"dpi": [{"enabled": False}] * 7, "dpi_active": 2})
    assert d.enabled_dpi() == [0] and d.dpi_active == 0
    e = rm.Draft.from_dict({"dpi": [{"enabled": i != 3} for i in range(7)], "dpi_active": 3})
    assert e.dpi_active != 3 and e.dpi[e.dpi_active].enabled


def test_dpi_snaps_to_the_software_step_and_range():
    assert [rm.snap_dpi(v) for v in (0, 49, 74, 75, 26001, 123456, "x")] == [50, 50, 50, 100, 26000, 26000, 800]


def test_export_import_and_bad_file():
    d = rm.Draft.defaults(rm.VARIANTS["classic"])
    d.polling = 500
    assert rm.import_draft(rm.export_draft(d)).polling == 500
    for text in ("não é json", "[]", json.dumps({"format": "outro"})):
        try:
            rm.import_draft(text)
        except ValueError:
            continue
        raise AssertionError("aceitou arquivo inválido")


def test_model_never_touches_hardware():
    assert "hidwin" not in sys.modules.get("syntra_studio.rapoo_model").__dict__
    src = open(rm.__file__, encoding="utf-8").read()
    for word in ("hidwin", "k619_hid", "mouse_hid", "PySide6", "SetFeature"):
        assert word not in src.replace("SetFeature/GetFeature/SetOutputReport", "")


def test_library_reads_the_old_single_draft_and_keeps_one_profile():
    from syntra_studio import rapoo_model as rm

    v = rm.VARIANTS["classic"]
    lib = rm.Library.from_dict({"dpi_active": 2, "polling": 500}, v)   # formato antigo: um rascunho solto
    assert lib.names == ["Padrão"] and lib.draft.dpi_active == 2 and lib.draft.polling == 500
    assert rm.Library.from_dict(None, v).names == ["Padrão"] and rm.Library.from_dict({"profiles": []}, v).names == ["Padrão"]
    assert rm.Library.from_dict({"profiles": "x"}, v).active == 0
    for _ in range(20):
        lib.add(v)
    assert len(lib.profiles) == rm.MAX_PROFILES and lib.active == rm.MAX_PROFILES - 1 and not lib.add(v)
    again = rm.Library.from_dict(lib.to_dict(), v)
    assert again.to_dict() == lib.to_dict()
    lib.active = 3
    assert lib.delete(1) and lib.active == 2          # apagar um antes do ativo desloca o índice
    lib.active = 2
    assert lib.delete(2) and lib.active == 2          # apagar o ativo escolhe o vizinho
    while len(lib.profiles) > 1:
        lib.delete(0)
    assert not lib.delete(0) and len(lib.profiles) == 1
    assert rm.Library.from_dict({"profiles": [{"draft": {}}], "active": 99}, v).active == 0


def test_new_actions_events_and_ota_flag_are_validated():
    from syntra_studio import rapoo_model as rm

    v4, vc = rm.VARIANTS["4k"], rm.VARIANTS["classic"]
    raw = {"ota_8k": True, "buttons": {"0": rm.COMBO_FUNC, "1": rm.OFF_FUNC, "2": rm.COMBO_FUNC, "7": -9},
           "combo_of": {"0": "Ctrl+C", "2": "  "},
           "macros": [{"name": "m", "repeat": "toggle", "first_delay": 99999999, "ignore_event_delay": 1,
                       "events": [{"key": "A", "down": False, "delay": -5}] + [{}] * 500}]}
    d = rm.Draft.from_dict(raw, v4)
    assert d.ota_8k and d.buttons[0] == rm.COMBO_FUNC and d.combo_of == {0: "Ctrl+C"}
    assert d.buttons[1] == rm.OFF_FUNC
    assert d.buttons[2] == 10 and 2 not in d.combo_of          # combinação vazia volta à função de fábrica
    assert d.buttons[7] == 12                                   # função desconhecida volta à de fábrica
    m = d.macros[0]
    assert m.repeat == "toggle" and len(m.events) == rm.MAX_EVENTS and m.events[0].delay == 0 and not m.events[0].down
    assert m.first_delay == 60000 and m.ignore_event_delay
    assert not rm.Draft.from_dict(raw, vc).ota_8k               # OTA 8K só existe no receptor 4K
    assert rm.Draft.from_dict(d.to_dict(), v4).to_dict() == d.to_dict()
