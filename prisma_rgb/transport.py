"""Camada de transporte HID.

Isola o acesso ao hidapi para que os drivers possam ser testados com um
transporte falso que apenas grava os pacotes enviados.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class HidInfo:
    path: bytes
    vendor_id: int
    product_id: int
    interface_number: int
    usage_page: int
    usage: int
    product_string: str = ""
    serial_number: str = ""


class Transport(Protocol):
    def write(self, data: bytes) -> int: ...
    def send_feature_report(self, data: bytes) -> int: ...
    def get_feature_report(self, report_id: int, length: int) -> bytes: ...
    def close(self) -> None: ...


class HidTransport:
    """Transporte real usando o pacote ``hidapi`` (módulo ``hid``)."""

    def __init__(self, path: bytes) -> None:
        import hid  # import tardio: permite usar o resto do pacote sem hidapi

        self._dev = hid.device()
        self._dev.open_path(path)

    def write(self, data: bytes) -> int:
        n = self._dev.write(bytes(data))
        if n < 0:
            raise OSError("falha ao escrever no dispositivo HID")
        return n

    def send_feature_report(self, data: bytes) -> int:
        n = self._dev.send_feature_report(bytes(data))
        if n < 0:
            raise OSError("falha ao enviar feature report")
        return n

    def get_feature_report(self, report_id: int, length: int) -> bytes:
        return bytes(self._dev.get_feature_report(report_id, length))

    def close(self) -> None:
        try:
            self._dev.close()
        except Exception:
            pass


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


def enumerate_hid() -> list[HidInfo]:
    try:
        import hid
    except ImportError:  # pragma: no cover - depende do ambiente
        return []
    result = []
    for d in hid.enumerate():
        result.append(
            HidInfo(
                path=d["path"],
                vendor_id=d["vendor_id"],
                product_id=d["product_id"],
                interface_number=d.get("interface_number", -1),
                usage_page=d.get("usage_page", 0),
                usage=d.get("usage", 0),
                product_string=d.get("product_string") or "",
                serial_number=d.get("serial_number") or "",
            )
        )
    return result
