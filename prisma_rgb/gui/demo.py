"""Dispositivos simulados para testar a interface sem hardware."""

from __future__ import annotations

from ..config import Config
from ..devices import nollie, razer
from ..transport import FakeTransport


def demo_devices(config: Config):
    kb = razer.RazerKeyboard(FakeTransport(), razer.MODELS[0x024E], serial="DEMO", wait_s=0)
    model = next(m for m in nollie.MODELS if m.name == "Nollie 8CH")
    counts = config.nollie_led_counts.get("nollie:DEMO", [36, 24, 16, 0, 0, 0, 0, 0])
    nl = nollie.NollieController(FakeTransport(), model, serial="DEMO", led_counts=counts)
    return [kb, nl]
