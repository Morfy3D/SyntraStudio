"""Liga configuração, dispositivos e motor de efeitos."""

from __future__ import annotations

import logging
from pathlib import Path

from .color import RGB
from .config import Config, DeviceSettings
from .devices import Device, detect_devices
from .devices.nollie import NollieController
from .effects import EFFECTS_BY_ID, DeviceJob, EffectEngine

log = logging.getLogger(__name__)


def mode_options(device: Device) -> list[tuple[str, str]]:
    """(id, nome) de todos os modos disponíveis para o dispositivo."""
    opts = [(f"sw:{e.id}", e.name) for e in EFFECTS_BY_ID.values()]
    opts += [(f"hw:{e.id}", f"{e.name} (hardware)") for e in device.hardware_effects() if e.id != "off"]
    return opts


def _parse_colors(values: list[str]) -> list[RGB]:
    out = []
    for v in values:
        try:
            out.append(RGB.from_hex(v))
        except ValueError:
            pass
    return out


class Manager:
    def __init__(self, config: Config | None = None, config_path: Path | None = None) -> None:
        self.config_path = config_path
        self.config = config or Config.load(config_path)
        self.devices: list[Device] = []
        self.engine = EffectEngine()
        self.errors: list[str] = []

        def on_error(device: Device, exc: Exception) -> None:
            self.errors.append(f"{device.name}: {exc}")

        self.engine.on_error = on_error

    def scan(self) -> list[Device]:
        for d in self.devices:
            self.engine.set_job(d, None)
            d.close()
        self.devices = detect_devices(nollie_led_counts=self.config.nollie_led_counts)
        return self.devices

    def settings(self, device: Device) -> DeviceSettings:
        return self.config.settings_for(device.id)

    def apply(self, device: Device) -> None:
        s = self.settings(device)
        colors = _parse_colors(s.colors)
        kind, _, effect = s.mode.partition(":")
        if kind == "hw":
            self.engine.set_job(device, None)
            hw = {e.id: e for e in device.hardware_effects()}
            if effect not in hw:
                raise ValueError(f"{device.name} não tem o efeito {effect}")
            device.apply_hardware_effect(effect, colors[: hw[effect].colors], speed=round(s.speed * 2) or 1, direction=s.direction)
            device.set_brightness(s.brightness)
            return
        if effect not in EFFECTS_BY_ID:
            effect = "static"
        # Brilho por hardware quando existir; senão escala as cores em software
        hw_brightness = device.set_brightness(s.brightness)
        self.engine.set_job(
            device,
            DeviceJob(
                effect=effect,
                colors=colors,
                speed=s.speed,
                brightness=1.0 if hw_brightness else s.brightness,
                custom=_parse_colors(s.custom),
            ),
        )

    def apply_all(self) -> None:
        for d in self.devices:
            try:
                self.apply(d)
            except Exception as exc:
                log.warning("falha ao aplicar em %s: %s", d.name, exc)
                self.errors.append(f"{d.name}: {exc}")

    def configure_nollie(self, device: NollieController, counts: list[int]) -> None:
        device.configure(counts)
        self.config.nollie_led_counts[device.id] = device.led_counts
        self.apply(device)

    def save(self) -> None:
        self.config.save(self.config_path)

    def start(self) -> None:
        self.engine.start()

    def shutdown(self) -> None:
        self.engine.stop()
        for d in self.devices:
            d.close()
