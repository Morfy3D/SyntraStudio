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
    assert {key for key, _ in pump_rpm_options(snapshot)} == {"pump"}
    assert {key for key, _ in fan_rpm_options(snapshot)} == {"fan1", "fan2"}


def test_selected_values_reject_ids_from_the_wrong_sensor_category():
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

    assert values == {"temperature": None, "pump_rpm": None, "fan_rpm": None}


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
