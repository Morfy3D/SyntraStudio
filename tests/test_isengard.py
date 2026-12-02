import pytest

from syntra_studio.config import Config
from syntra_studio.fans import RpmSensor, Snapshot, Temp
from syntra_studio.isengard import (
    IsengardService,
    PortCandidate,
    ProtocolNotVerifiedError,
    USB_PID,
    USB_VID,
    fan_rpm_options,
    pump_rpm_options,
    selected_values,
    temperature_options,
)


class FakeFanService:
    def snapshot(self):
        return Snapshot(available=True)


def test_detection_matches_only_the_expected_ch340_vid_pid():
    ports = [
        PortCandidate("COM3", "USB-SERIAL CH340", USB_VID, USB_PID),
        PortCandidate("COM4", "Another serial adapter", 0x1234, 0x5678),
    ]
    service = IsengardService(FakeFanService(), Config(), port_provider=lambda: ports)

    status = service.scan()

    assert status.detected
    assert status.port == "COM3"
    assert len(status.candidates) == 1


def test_saved_com_port_is_preferred_when_multiple_ch340_adapters_exist():
    cfg = Config(isengard={"port": "COM8"})
    ports = [
        PortCandidate("COM3", "CH340 A", USB_VID, USB_PID),
        PortCandidate("COM8", "CH340 B", USB_VID, USB_PID),
    ]
    service = IsengardService(FakeFanService(), cfg, port_provider=lambda: ports)

    assert service.scan().port == "COM8"


def test_sensor_lists_never_mix_temperature_pump_and_fan_categories():
    snapshot = Snapshot(
        available=True,
        temps=[
            Temp("cpu-temp", "CPU Package", "Intel CPU", 42.0),
            Temp("gpu-temp", "GPU Core", "NVIDIA GPU", 49.0),
        ],
        rpm_sensors=[
            RpmSensor("pump", "AIO Pump", "SuperFrame", 1800),
            RpmSensor("fan1", "CPU Fan", "Motherboard", 1100),
            RpmSensor("fan2", "System Fan #1", "Motherboard", 950),
        ],
    )

    assert {key for key, _ in temperature_options(snapshot)} == {"cpu-temp", "gpu-temp"}
    # Both RPM fields expose the full inventory. LHM can report the pump as "Fan".
    expected_rpm = {"pump", "fan1", "fan2"}
    assert {key for key, _ in pump_rpm_options(snapshot)} == expected_rpm
    assert {key for key, _ in fan_rpm_options(snapshot)} == expected_rpm


def test_selected_values_reject_temperature_ids_in_rpm_fields_but_accept_generic_fan_as_pump():
    snapshot = Snapshot(
        available=True,
        temps=[Temp("cpu-temp", "CPU Package", "CPU", 42.0)],
        rpm_sensors=[
            RpmSensor("pump", "AIO Pump", "Cooler", 1800),
            RpmSensor("fan", "Radiator Fan", "Cooler", 1100),
        ],
    )

    values = selected_values(snapshot, {
        "temperature_sensor": "pump",
        "pump_rpm_sensor": "fan",
        "fan_rpm_sensor": "pump",
    })

    # A SensorType.Fan entry may physically be the pump; it remains a valid RPM choice.
    assert values == {"temperature": None, "pump_rpm": 1100, "fan_rpm": 1800}


def test_valid_selected_sources_return_their_own_units():
    snapshot = Snapshot(
        available=True,
        temps=[Temp("cpu-temp", "CPU Package", "CPU", 42.0)],
        rpm_sensors=[
            RpmSensor("pump", "AIO Pump", "Cooler", 1800),
            RpmSensor("fan", "Radiator Fan", "Cooler", 1100),
        ],
    )

    values = selected_values(snapshot, {
        "temperature_sensor": "cpu-temp",
        "pump_rpm_sensor": "pump",
        "fan_rpm_sensor": "fan",
    })

    assert values == {"temperature": 42.0, "pump_rpm": 1800, "fan_rpm": 1100}


def test_serial_write_is_blocked_until_protocol_is_verified():
    service = IsengardService(FakeFanService(), Config(), port_provider=lambda: [])

    with pytest.raises(ProtocolNotVerifiedError):
        service.write_display_update({"temperature": 42.0, "pump_rpm": 1800, "fan_rpm": 1100})


def test_custom_fan_and_component_names_are_reflected_in_both_rpm_selectors():
    snapshot = Snapshot(
        available=True,
        rpm_sensors=[RpmSensor("/lpc/nct/fan/1", "Fan #1", "SuperFrame Controller", 1800)],
    )
    fan_config = {
        "controls": {"/lpc/nct/control/1": {"name": "Bomba do Water Cooler"}},
        "components": {"SuperFrame Controller": "Water Cooler"},
    }

    pump = dict(pump_rpm_options(snapshot, fan_config))
    fans = dict(fan_rpm_options(snapshot, fan_config))

    assert pump == fans
    assert pump["/lpc/nct/fan/1"] == "Bomba do Water Cooler · Water Cooler"


def test_display_refresh_interval_defaults_to_one_second():
    service = IsengardService(FakeFanService(), Config(), port_provider=lambda: [])

    assert service.display_refresh_interval() == 1.0


def test_display_refresh_interval_is_configurable_clamped_and_persisted():
    config = Config()
    service = IsengardService(FakeFanService(), config, port_provider=lambda: [])

    assert service.set_display_refresh_interval(2.5) == 2.5
    assert config.isengard["display_refresh_interval"] == 2.5
    assert service.display_refresh_interval() == 2.5
    assert service.set_display_refresh_interval(0.1) == 0.5
    assert service.set_display_refresh_interval(99) == 10.0


def test_display_updates_obey_the_configured_interval():
    service = IsengardService(FakeFanService(), Config(), port_provider=lambda: [])
    service.set_display_refresh_interval(1.5)
    sent = []
    service.write_display_update = lambda values: sent.append(values)
    values = {"temperature": 42.0, "pump_rpm": 1800, "fan_rpm": 1100}

    assert service.update_display_if_due(values, now=10.0)
    assert not service.update_display_if_due(values, now=11.4)
    assert service.update_display_if_due(values, now=11.5)
    assert sent == [values, values]


def test_update_interval_change_resets_the_send_schedule():
    service = IsengardService(FakeFanService(), Config(), port_provider=lambda: [])
    service.set_display_refresh_interval(2.0)
    sent = []
    service.write_display_update = lambda values: sent.append(values)

    assert service.update_display_if_due({}, now=10.0)
    assert not service.update_display_if_due({}, now=11.0)
    service.set_display_refresh_interval(3.0)
    assert service.update_display_if_due({}, now=11.0)
    assert len(sent) == 2
