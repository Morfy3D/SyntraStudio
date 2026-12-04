"""Barra de luz do DualSense como dispositivo do Syntra (entra em "Todos os dispositivos" e nos efeitos).

Quem fala com o controle é o ``GamepadService`` (mesmo relatório de saída dos gatilhos e LEDs). Aqui só
repassamos a cor do motor de efeitos. ``set_frame`` nunca levanta exceção: o motor largaria o aparelho.
"""
from __future__ import annotations

import logging

from ..color import RGB
from ..transport import FakeTransport
from .base import Device, Zone

log = logging.getLogger(__name__)


class DualSenseLight(Device):
    kind = "dualsense"

    def __init__(self, service, pad_id: str, name: str) -> None:
        super().__init__(FakeTransport(), name, serial=pad_id)
        self.service = service
        self.pad_id = pad_id
        self._zones = [Zone("Barra de luz", 1)]

    @property
    def zones(self) -> list[Zone]:
        return self._zones

    @property
    def type_name(self) -> str:
        return "Controle de jogo"

    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        try:
            colors = frame.get(0) or []
            if colors:
                c = colors[0]
                self.service.set_sync_color(self.pad_id, (c.r, c.g, c.b))
        except Exception as exc:  # noqa: BLE001
            log.debug("DualSense %s: %s", self.pad_id, exc)

    def close(self) -> None:
        pass
