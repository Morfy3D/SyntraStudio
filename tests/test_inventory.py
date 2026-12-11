"""Inventário de hardware (SSD, pentes de RAM, mouse, fone): só a interpretação, com dados simulados do Windows."""

from syntra_studio import inventory

RAW = {
    "disks": [
        {"FriendlyName": "Samsung SSD 980 PRO 1TB", "MediaType": "SSD", "BusType": "NVMe", "Size": 1000204886016,
         "HealthStatus": "Healthy", "SerialNumber": "S5GXNX0T123456A"},
        {"FriendlyName": "ST2000DM008", "MediaType": "HDD", "BusType": "SATA", "Size": 2000398934016,
         "HealthStatus": "Healthy", "SerialNumber": "ZFL1ABCD"},
    ],
    "ram": [
        {"Manufacturer": "Corsair", "PartNumber": "CMK32GX4M2B3200C16 ", "Capacity": 17179869184, "Speed": 3200,
         "ConfiguredClockSpeed": 3200, "DeviceLocator": "DIMM_B2", "SerialNumber": "0000A2"},
        {"Manufacturer": "029E", "PartNumber": "CMK16GX4M2D3600C18", "Capacity": 8589934592, "Speed": 3600,
         "ConfiguredClockSpeed": 3200, "DeviceLocator": "DIMM_A1", "SerialNumber": "0000B1"},
        {"Manufacturer": "Corsair", "PartNumber": "CMK32GX4M2B3200C16", "Capacity": 17179869184, "Speed": 3200,
         "ConfiguredClockSpeed": 3200, "DeviceLocator": "DIMM_B1", "SerialNumber": "0000A1"},
        {"Manufacturer": "Corsair", "PartNumber": "CMK16GX4M2D3600C18", "Capacity": 8589934592, "Speed": 3600,
         "ConfiguredClockSpeed": 3200, "DeviceLocator": "DIMM_A2", "SerialNumber": "0000B2"},
    ],
    "pnp": [
        {"FriendlyName": "HID-compliant mouse", "InstanceId": "HID\\VID_25A7&PID_FA35&MI_00\\7&1", "Class": "Mouse"},
        {"FriendlyName": "USB Input Device", "InstanceId": "USB\\VID_25A7&PID_FA35\\5&2", "Class": "USB"},
        {"FriendlyName": "HID-compliant mouse", "InstanceId": "HID\\VID_046D&PID_C077\\7&9", "Class": "Mouse"},
        {"FriendlyName": "Headset (JBL Quantum 610 Wireless)", "InstanceId": "SWD\\MMDEVAPI\\{0.0.0}", "Class": "AudioEndpoint"},
        {"FriendlyName": "Speakers (JBL Quantum 610 Wireless)", "InstanceId": "SWD\\MMDEVAPI\\{0.0.1}", "Class": "AudioEndpoint"},
        {"FriendlyName": "Speakers (Realtek Audio)", "InstanceId": "SWD\\MMDEVAPI\\{0.0.2}", "Class": "AudioEndpoint"},
    ],
}


def test_disks_are_identified_by_kind_and_size():
    inv = inventory.parse(RAW)
    assert [(d.name, d.kind, d.size_gb) for d in inv.disks] == [
        ("Samsung SSD 980 PRO 1TB", "SSD NVMe", 1000), ("ST2000DM008", "HD", 2000)]
    assert inv.disks[0].serial_tail == "456A"


def test_ram_sticks_are_listed_one_by_one_and_grouped_in_two_kits():
    inv = inventory.parse(RAW)
    assert [s.slot for s in inv.sticks] == ["DIMM_A1", "DIMM_A2", "DIMM_B1", "DIMM_B2"]
    kits = inv.kits()
    assert sorted(kits) == ["Kit A", "Kit B"]
    # pentes do mesmo produto ficam juntos; o código JEDEC do fabricante vira o nome
    assert [s.slot for s in kits["Kit A"]] == ["DIMM_A1", "DIMM_A2"]
    assert [s.slot for s in kits["Kit B"]] == ["DIMM_B1", "DIMM_B2"]
    assert {s.maker for s in inv.sticks} == {"Corsair"}
    assert [s.gb for s in inv.sticks] == [8, 8, 16, 16]
    assert inv.sticks[2].part == "CMK32GX4M2B3200C16" and inv.sticks[3].part == "CMK32GX4M2B3200C16"


def test_mouse_by_known_id_and_other_mice_listed_with_their_ids():
    inv = inventory.parse(RAW)
    mice = {p.ids: p for p in inv.peripherals if p.kind == "mouse"}
    assert mice["25A7:FA35"].name == "Redragon Vampire Elite M686"
    assert "046D:C077" in mice and "sem nome conhecido" in mice["046D:C077"].note
    # a interface "USB Input Device" do mesmo ID não vira um segundo mouse
    assert sum(1 for p in inv.peripherals if p.ids == "25A7:FA35") == 1


def test_headset_found_by_name_once_even_with_two_endpoints():
    heads = [p for p in inventory.parse(RAW).peripherals if p.kind == "headset"]
    assert [p.name for p in heads] == ["JBL Quantum 610"]


def test_mouse_recognised_by_name_when_its_id_is_unknown():
    raw = {"pnp": [{"FriendlyName": "Redragon M686 Mouse", "InstanceId": "USB\\VID_258A&PID_0001\\1", "Class": "Mouse"}]}
    p = inventory.parse(raw).peripherals
    assert [(x.name, x.ids) for x in p] == [("Redragon Vampire Elite M686", "258A:0001")]


def test_empty_and_single_item_results_do_not_break():
    inv = inventory.parse({"disks": {"FriendlyName": "X", "Size": 0}, "ram": None})  # PowerShell dá objeto, não lista
    assert len(inv.disks) == 1 and inv.sticks == [] and inv.peripherals == []
    assert "nenhum encontrado" in inventory.as_text(inventory.Inventory())


def test_as_text_lists_kits_and_devices():
    text = inventory.as_text(inventory.parse(RAW))
    assert "Kit A · DIMM_A1" in text and "Kit B · DIMM_B2" in text
    assert "Redragon Vampire Elite M686 [25A7:FA35]" in text and "JBL Quantum 610" in text


def test_query_is_empty_off_windows(monkeypatch):
    monkeypatch.setattr(inventory.sys, "platform", "linux")
    assert inventory.query() == inventory.Inventory()


def test_disk_enums_as_numbers_and_headset_name_without_space():
    raw = {"disks": [{"FriendlyName": "NVMe X", "MediaType": 4, "BusType": 17, "Size": 500107862016, "HealthStatus": 0},
                     {"FriendlyName": "SATA SSD", "MediaType": "4", "BusType": 11, "Size": 250059350016, "HealthStatus": 1},
                     {"FriendlyName": "Velho", "MediaType": 3, "BusType": 11, "Size": 1000204886016, "HealthStatus": 2}],
           "pnp": [{"FriendlyName": "Speakers (JBL Quantum610 Wireless)", "InstanceId": "SWD\\MMDEVAPI\\1", "Class": "AudioEndpoint"}]}
    inv = inventory.parse(raw)
    assert [(d.kind, d.health, d.bus) for d in inv.disks] == [
        ("SSD NVMe", "Healthy", "NVME"), ("SSD", "Warning", "SATA"), ("HD", "Unhealthy", "SATA")]
    assert [p.name for p in inv.peripherals] == ["JBL Quantum 610"]


def test_headset_known_id_from_the_users_usb_list():
    raw = {"pnp": [{"FriendlyName": "JBL Quantum610 Wireless Chat", "InstanceId": "USB\\VID_0ECB&PID_205C&MI_02\\6&1", "Class": "MEDIA"},
                   {"FriendlyName": "Speakers (JBL Quantum610 Wireless Game)", "InstanceId": "SWD\\MMDEVAPI\\1", "Class": "AudioEndpoint"}]}
    p = inventory.parse(raw).peripherals
    assert [(x.kind, x.name, x.ids) for x in p] == [("headset", "JBL Quantum 610", "0ECB:205C")]
    assert p[0].location == "vid_0ecb&pid_205c"


def _dongle(state):
    return {"pnp": [
        {"FriendlyName": "JBL Quantum610 Wireless Chat", "InstanceId": "USB\\VID_0ECB&PID_205C&MI_02\\6&1", "Class": "MEDIA"},
        {"FriendlyName": "Headset (JBL Quantum610 Wireless Chat)", "InstanceId": "SWD\\MMDEVAPI\\{0.0.1.0}.{AAA}", "Class": "AudioEndpoint", "State": state},
        {"FriendlyName": "Speakers (JBL Quantum610 Wireless Game)", "InstanceId": "SWD\\MMDEVAPI\\{0.0.0.0}.{BBB}", "Class": "AudioEndpoint", "State": state}]}


def test_two_usb_ids_of_the_same_mouse_become_one_card():
    raw = {"pnp": [{"FriendlyName": "HID-compliant consumer control device", "InstanceId": "HID\\VID_3554&PID_FA09&MI_01\\7", "Class": "Mouse"},
                   {"FriendlyName": "Dispositivo definido pelo fornecedor", "InstanceId": "HID\\VID_25A7&PID_FA34&MI_00\\8", "Class": "Mouse"}]}
    mice = inventory.parse(raw).peripherals
    assert len(mice) == 1 and mice[0].name == "Redragon Vampire Elite M686"
    assert mice[0].ids == "25A7:FA34, 3554:FA09"
    assert "vid_3554&pid_fa09" in mice[0].location and "vid_25a7&pid_fa34" in mice[0].location
    only_cable = inventory.parse({"pnp": raw["pnp"][:1]}).peripherals[0]
    assert only_cable.key == mice[0].key          # trocar de modo de conexão não troca a foto/nome guardados


def test_headset_disappears_when_its_audio_endpoints_are_not_active():
    assert [p.name for p in inventory.parse(_dongle(1)).peripherals] == ["JBL Quantum 610"]      # ativo
    for state in (4, 8, 2):                                                                    # ausente, desconectado, desativado
        assert inventory.parse(_dongle(state)).peripherals == []
    # sem informação de estado (leitura antiga) o fone continua aparecendo
    raw = _dongle(None)
    assert [p.name for p in inventory.parse(raw).peripherals] == ["JBL Quantum 610"]


def test_keyboard_with_a_mouse_interface_is_a_keyboard_not_a_second_mouse():
    """Teclado USB que expõe uma interface de mouse (macros/mídia) vira o card de teclado; o mouse de verdade segue mouse."""
    raw = {"pnp": [
        {"FriendlyName": "Dispositivo de Entrada USB", "InstanceId": "USB\\VID_046D&PID_C05A\\5", "Class": "HIDClass", "Desc": "USB Optical Mouse"},
        {"FriendlyName": "Mouse compatível com HID", "InstanceId": "HID\\VID_046D&PID_C05A\\6", "Class": "Mouse"},
        {"FriendlyName": "HID-compliant consumer control device", "InstanceId": "HID\\VID_1A2C&PID_0E24&MI_01\\7", "Class": "Mouse"},
        {"FriendlyName": "Teclado HID", "InstanceId": "HID\\VID_1A2C&PID_0E24&MI_00\\8", "Class": "Keyboard"}]}
    found = inventory.parse(raw).peripherals
    assert [(p.kind, p.name, p.ids) for p in found] == [("mouse", "Logitech M90", "046D:C05A"),
                                                         ("keyboard", "Teclado Genérico", "1A2C:0E24")]
    assert not found[0].controllable


def test_unknown_mouse_takes_the_name_windows_shows():
    raw = {"pnp": [
        {"FriendlyName": "Dispositivo de Entrada USB", "InstanceId": "USB\\VID_046D&PID_C077\\5", "Class": "HIDClass", "Desc": "USB Optical Mouse"},
        {"FriendlyName": "Mouse compatível com HID", "InstanceId": "HID\\VID_046D&PID_C077\\6", "Class": "Mouse"}]}
    [m] = inventory.parse(raw).peripherals
    assert (m.name, m.ids, m.known) == ("USB Optical Mouse", "046D:C077", False)
    # sem o nome do USB, usa o do item de mouse (não o "Dispositivo de Entrada USB")
    raw["pnp"][0].pop("Desc")
    assert inventory.parse(raw).peripherals[0].name == "Mouse compatível com HID"


def test_only_the_m686_is_controllable():
    mice = [p for p in inventory.parse(RAW).peripherals if p.kind == "mouse"]
    assert {p.ids: p.controllable for p in mice}["25A7:FA35"] is True
    assert not any(p.controllable for p in mice if p.ids != "25A7:FA35")


def test_powershell_script_is_balanced_and_guards_the_usb_name_lookup():
    """Sem PowerShell aqui, só dá para garantir o básico: blocos fechados e a consulta do nome USB dentro de try/catch."""
    ps = inventory.PS.replace("\\{", "").replace("\\}", "")      # chaves escapadas de regex não contam
    for a, b in ("{}", "()", "[]"):
        assert ps.count(a) == ps.count(b), (a, b)
    assert ps.count("'") % 2 == 0
    assert "try { $d = (Get-PnpDeviceProperty" in ps and "catch { $d = $null }" in ps
    assert "Desc = $d" in ps and "$mouseIds" in ps


def _kb(vidpid, desc="USB Keyboard", with_mouse_interface=False):
    vid, pid = vidpid.split(":")
    rows = [{"FriendlyName": "Dispositivo de Entrada USB", "InstanceId": f"USB\\VID_{vid}&PID_{pid}\\5", "Class": "HIDClass", "Desc": desc},
            {"FriendlyName": "Teclado HID", "InstanceId": f"HID\\VID_{vid}&PID_{pid}&MI_00\\6", "Class": "Keyboard"}]
    if with_mouse_interface:
        rows.append({"FriendlyName": "Mouse compatível com HID", "InstanceId": f"HID\\VID_{vid}&PID_{pid}&MI_01\\7", "Class": "Mouse"})
    return rows


def test_every_generic_usb_keyboard_becomes_the_same_card_named_teclado_generico():
    found = inventory.parse({"pnp": _kb("1A2C:0E24") + _kb("04F2:0112", desc="USB Keyboard")}).peripherals
    assert [(p.kind, p.name) for p in found] == [("keyboard", "Teclado Genérico")]          # um card só
    assert found[0].ids == "04F2:0112, 1A2C:0E24" and not found[0].controllable
    assert found[0].key == "keyboard-teclado-generico"                                      # a chave não depende do ID
    assert "vid_1a2c&pid_0e24" in found[0].location


def test_combo_receiver_that_calls_itself_a_mouse_stays_a_mouse():
    found = inventory.parse({"pnp": _kb("046D:C52B", desc="USB Optical Mouse", with_mouse_interface=True)}).peripherals
    assert [(p.kind, p.name) for p in found] == [("mouse", "USB Optical Mouse")]
    quiet = inventory.parse({"pnp": _kb("046D:C52B", desc="USB Receiver", with_mouse_interface=True)}).peripherals
    assert [(p.kind, p.name) for p in quiet] == [("keyboard", "Teclado Genérico")]


def test_laptop_and_bluetooth_keyboards_without_a_usb_id_are_not_listed():
    raw = {"pnp": [{"FriendlyName": "Teclado padrão PS/2", "InstanceId": "ACPI\\PNP0303\\4&1", "Class": "Keyboard"}]}
    assert inventory.parse(raw).peripherals == []


def test_redragon_k619_is_named_by_its_usb_id_and_not_merged_into_the_generic_keyboard():
    """258A:0049 vem do Cfg.ini do software oficial K619-RGB; outro teclado USB continua "Teclado Genérico"."""
    found = inventory.parse({"pnp": _kb("258A:0049", desc="USB Keyboard") + _kb("1A2C:0E24")}).peripherals
    assert sorted((p.kind, p.name, p.ids) for p in found) == [
        ("keyboard", "Redragon Horus K619 RGB", "258A:0049"), ("keyboard", "Teclado Genérico", "1A2C:0E24")]
    k619 = next(p for p in found if p.name == "Redragon Horus K619 RGB")
    assert k619.known and not k619.controllable and k619.key == "keyboard-redragon-horus-k619-rgb"
    assert "Cfg.ini" in k619.note


def test_k619_is_also_recognised_by_its_windows_name_without_a_usb_id():
    raw = {"pnp": [{"FriendlyName": "Redragon Horus K619 RGB", "InstanceId": "BTHENUM\\DEV_1\\7", "Class": "Keyboard"}]}
    assert [(p.kind, p.name) for p in inventory.parse(raw).peripherals] == [("keyboard", "Redragon Horus K619 RGB")]


def test_same_mouse_listed_with_two_names_is_one_card_and_a_wacom_tablet_is_not_a_mouse():
    raw = {"pnp": [
        {"FriendlyName": "Logitech G203 Lightsync", "InstanceId": "HID\\VID_046D&PID_C092&MI_00\\7", "Class": "Mouse"},
        {"FriendlyName": "Mouse HID", "InstanceId": "USB\\VID_046D&PID_C092\\5", "Class": "USB", "Desc": "G203 LIGHTSYNC Gaming Mouse"},
        {"FriendlyName": "Logitech G203 Lightsync", "InstanceId": "HID\\VID_046D&PID_C09D&MI_00\\8", "Class": "Mouse",
         "Desc": "G203 LIGHTSYNC Gaming Mouse"},
        {"FriendlyName": "HID-compliant mouse", "InstanceId": "HID\\VID_056A&PID_037A&MI_00\\9", "Class": "Mouse", "Desc": "CTL-472"},
    ]}
    found = inventory.parse(raw).peripherals
    mice = [p for p in found if p.kind == "mouse"]
    assert len(mice) == 1 and "G203" in mice[0].name
    assert set(mice[0].ids.split(", ")) == {"046D:C092", "046D:C09D"}
    assert not any("CTL-472" in p.name for p in found)


def test_generic_named_mouse_of_the_same_vendor_is_another_interface_of_the_named_one():
    raw = {"pnp": [
        {"FriendlyName": "Logitech G203 Lightsync", "InstanceId": "HID\\VID_046D&PID_C092&MI_00\\7", "Class": "Mouse"},
        {"FriendlyName": "HID-compliant mouse", "InstanceId": "HID\\VID_046D&PID_C539&MI_00\\8", "Class": "Mouse", "Desc": "2.4G Mouse"},
    ]}
    mice = [p for p in inventory.parse(raw).peripherals if p.kind == "mouse"]
    assert len(mice) == 1 and "G203" in mice[0].name and set(mice[0].ids.split(", ")) == {"046D:C092", "046D:C539"}
    # outro fabricante: continua sendo um aparelho à parte (pode ser um mouse de verdade)
    raw["pnp"][1]["InstanceId"] = "HID\\VID_1234&PID_0001&MI_00\\8"
    assert len([p for p in inventory.parse(raw).peripherals if p.kind == "mouse"]) == 2
