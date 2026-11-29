"""Interface de transporte dos dispositivos (o OpenRGB embutido fala com o USB por conta própria)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class Transport(Protocol):
    def write(self, data: bytes) -> int: ...
    def send_feature_report(self, data: bytes) -> int: ...
    def get_feature_report(self, report_id: int, length: int) -> bytes: ...
    def close(self) -> None: ...


@dataclass
class FakeTransport:
    """Transporte de teste: guarda tudo que seria enviado ao hardware."""

    writes: list[bytes] = field(default_factory=list)
    features: list[bytes] = field(default_factory=list)
    closed: bool = False

    def write(self, data: bytes) -> int:
        self.writes.append(bytes(data))
        return len(data)

    def send_feature_report(self, data: bytes) -> int:
        self.features.append(bytes(data))
        return len(data)

    def get_feature_report(self, report_id: int, length: int) -> bytes:
        return bytes(length)

    def close(self) -> None:
        self.closed = True
