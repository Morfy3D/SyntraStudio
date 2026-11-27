"""Liga configuração, dispositivos e motor de efeitos."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from .color import RGB
from .config import Config, DeviceSettings, config_dir
from .devices import Device, detect_devices
from .devices import openrgb
from .effects import EFFECTS_BY_ID, DeviceJob, EffectEngine

log = logging.getLogger(__name__)


def mode_options(device: Device) -> list[tuple[str, str]]:
    """(id, nome) de todos os modos disponíveis para o dispositivo."""
    opts = [(f"sw:{e.id}", e.name) for e in EFFECTS_BY_ID.values()]
    suffix = "(OpenRGB)" if isinstance(device, openrgb.OpenRGBDevice) else "(hardware)"
    opts += [(f"hw:{e.id}", f"{e.name} {suffix}") for e in device.hardware_effects() if e.id != "off"]
    return opts


def _parse_colors(values: list[str]) -> list[RGB]:
    out = []
    for v in values:
        try:
            out.append(RGB.from_hex(v))
        except ValueError:
            pass
    return out


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", name.lower()))


def same_device(native: Device, ctrl: openrgb.ORGBController) -> bool:
    """O controlador do OpenRGB é o mesmo hardware que um dispositivo do driver próprio?"""
    loc = ctrl.location.lower()
    if native.location and native.location.lower() in loc:
        return True
    if native.usb_ids:
        vid, pid = native.usb_ids
        if f"vid_{vid:04x}" in loc and f"pid_{pid:04x}" in loc:
            return True
        if f"{vid:04x}:{pid:04x}" in loc:
            return True
    if native.serial and ctrl.serial and native.serial == ctrl.serial:
        return True
    return bool(_norm(native.name)) and _norm(native.name) == _norm(ctrl.name)


class Manager:
    def __init__(self, config: Config | None = None, config_path: Path | None = None, openrgb_backend=None) -> None:
        self.config_path = config_path
        self.config = config or Config.load(config_path)
        self.devices: list[Device] = []
        self.engine = EffectEngine()
        self.errors: list[str] = []
        # Núcleo do OpenRGB embutido (ou um substituto nos testes/demo)
        self.openrgb = openrgb_backend
        self.openrgb_error = ""
        self._seen_version = -1

        def on_error(device: Device, exc: Exception) -> None:
            self.errors.append(f"{device.name}: {exc}")

        self.engine.on_error = on_error

    # -- detecção ----------------------------------------------------------
    @property
    def openrgb_status(self) -> str:
        if not self.config.openrgb_enabled:
            return "desativado"
        if self.openrgb is None or not self.openrgb.connected:
            return "indisponível"
        if self.openrgb.is_detecting():
            return f"procurando… {self.openrgb.detection_percent()}%"
        n = sum(isinstance(d, openrgb.OpenRGBDevice) for d in self.devices)
        return f"{n} dispositivo(s)"

    def openrgb_list_changed(self) -> bool:
        """True quando o OpenRGB terminou uma detecção ainda não refletida na lista."""
        b = self.openrgb
        if b is None or not b.connected or not self.config.openrgb_enabled:
            return False
        return not b.is_detecting() and b.list_version() != self._seen_version

    def _release(self) -> None:
        for d in self.devices:
            self.engine.set_job(d, None)
            d.close()
        self.devices = []

    def _ensure_openrgb(self, native: list[Device]) -> None:
        """Liga o núcleo do OpenRGB na primeira vez (uma vez por processo)."""
        if not self.config.openrgb_enabled:
            return
        if self.openrgb is None:
            lib = openrgb.find_library()
            if lib is None:
                self.openrgb_error = "biblioteca do OpenRGB não encontrada"
                log.warning("OpenRGB embutido indisponível: %s", self.openrgb_error)
                return
            try:
                self.openrgb = openrgb.EmbeddedOpenRGB(lib, config_dir() / "openrgb")
            except Exception as exc:
                self.openrgb_error = str(exc)
                log.warning("OpenRGB embutido indisponível: %s", exc)
                return
        if not self.openrgb.connected:
            config_path = getattr(self.openrgb, "config_dir", None)
            if config_path is not None:
                # O driver próprio fica com o Razer/Nollie encontrados: o OpenRGB nem abre esses aparelhos
                disabled = [] if self.config.prefer_openrgb else openrgb.detectors_for(native)
                openrgb.write_openrgb_settings(Path(config_path), disabled)
            self.openrgb.start()

    def scan(self, native: list[Device] | None = None, rescan: bool = False) -> list[Device]:
        """Detecta tudo de novo. ``native`` substitui a detecção USB (usado no modo demo)."""
        self._release()
        if native is None:
            native = detect_devices(zone_sizes=self.config.zone_sizes)
        ctrls: list[openrgb.ORGBController] = []
        self._ensure_openrgb(native)
        b = self.openrgb if self.config.openrgb_enabled else None
        if b is not None and b.connected:
            if rescan:
                b.rescan()
            self._seen_version = b.list_version()
            try:
                ctrls = b.controllers()
            except Exception as exc:
                log.warning("falha ao listar dispositivos do OpenRGB: %s", exc)
            if ctrls:
                log.info("OpenRGB: %s", [c.name for c in ctrls])
        self.devices = self.merge_openrgb(native, ctrls)
        return self.devices

    def merge_openrgb(self, native: list[Device], ctrls: list[openrgb.ORGBController]) -> list[Device]:
        """Junta os dois mundos sem duplicar o mesmo hardware."""
        result = list(native)
        for ctrl in ctrls:
            dup = next((d for d in native if same_device(d, ctrl)), None)
            if dup and not self.config.prefer_openrgb:
                log.info("%s: usando o driver próprio (também visto no OpenRGB)", dup.name)
                continue
            if dup:
                log.info("%s: usando o OpenRGB (preferência do usuário)", dup.name)
                result.remove(dup)
                dup.close()
            dev = openrgb.OpenRGBDevice(self.openrgb, ctrl)
            saved = self.config.zone_sizes.get(dev.id)
            if saved and dev.resizable_zones():
                try:
                    dev.resize_zones({i: n for i, n in enumerate(saved) if i < len(ctrl.zones)})
                except Exception as exc:
                    log.warning("não foi possível restaurar zonas de %s: %s", dev.name, exc)
            result.append(dev)
        return result

    # -- aplicação ---------------------------------------------------------
    def settings(self, device: Device) -> DeviceSettings:
        return self.config.settings_for(device.id)

    def apply(self, device: Device) -> None:
        s = self.settings(device)
        colors = _parse_colors(s.colors)
        kind, _, effect = s.mode.partition(":")
        if kind == "hw":
            hw = {e.id: e for e in device.hardware_effects()}
            if effect in hw:
                self.engine.set_job(device, None)
                device.apply_hardware_effect(effect, colors[: hw[effect].colors], speed=round(s.speed * 2) or 1, direction=s.direction)
                device.set_brightness(s.brightness)
                return
            # modo de outro dispositivo (ex.: sincronizado): cai para um efeito em software
            effect = "rainbow"
        if effect not in EFFECTS_BY_ID:
            effect = "static"
        device.on_software_mode()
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

    def resize_zones(self, device: Device, sizes: dict[int, int]) -> None:
        self.engine.set_job(device, None)
        device.resize_zones(sizes)
        if isinstance(device, openrgb.OpenRGBDevice):
            self.config.zone_sizes[device.id] = [z.leds_count for z in device.ctrl.zones]
        else:
            self.config.zone_sizes[device.id] = [z.led_count for z in device.zones]
        self.apply(device)

    def save(self) -> None:
        self.config.save(self.config_path)

    def start(self) -> None:
        self.engine.start()

    def shutdown(self) -> None:
        self.engine.stop()
        self._release()
        if self.openrgb is not None:
            self.openrgb.shutdown()
