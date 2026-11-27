"""Dispositivos simulados para testar a interface sem hardware."""

from __future__ import annotations

from ..config import Config
from ..devices import nollie, razer
from ..transport import FakeTransport


def demo_devices(config: Config):
    kb = razer.RazerKeyboard(FakeTransport(), razer.MODELS[0x024E], serial="DEMO", wait_s=0)
    model = next(m for m in nollie.MODELS if m.name == "Nollie 8CH")
    counts = config.zone_sizes.get("nollie:DEMO", [36, 24, 16, 0, 0, 0, 0, 0])
    nl = nollie.NollieController(FakeTransport(), model, serial="DEMO", led_counts=counts)
    return [kb, nl]


def demo_openrgb_backend():
    """OpenRGB do modo demo: o núcleo real com dispositivos de depuração, ou um simulado."""
    from ..config import config_dir
    from ..devices import openrgb

    lib = openrgb.find_library()
    if lib is not None:
        cfg = config_dir() / "openrgb-demo"
        devices = [
            {"type": "keyboard", "name": "Teclado (OpenRGB demo)", "keyboard": True, "single": False, "linear": False},
            {"type": "argb", "name": "Fita ARGB (OpenRGB demo)", "single": False, "linear": False, "resizable": True},
            {"type": "motherboard", "name": "Placa-mãe (OpenRGB demo)"},
            {"type": "mouse", "name": "Mouse (OpenRGB demo)"},
        ]
        openrgb.write_openrgb_settings(cfg, [], {"DebugDevices": {"devices": devices}})
        try:
            return openrgb.EmbeddedOpenRGB(lib, cfg)
        except Exception:
            pass
    from ..devices.openrgb_fake import FakeBackend

    return FakeBackend()
