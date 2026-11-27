"""Detecção de dispositivos conectados."""

from __future__ import annotations

import logging
from typing import Callable

from ..transport import HidInfo, HidTransport, Transport, enumerate_hid
from . import nollie, razer
from .base import Device

log = logging.getLogger(__name__)

TransportFactory = Callable[[HidInfo], Transport]


def detect_devices(
    infos: list[HidInfo] | None = None,
    open_transport: TransportFactory | None = None,
    zone_sizes: dict[str, list[int]] | None = None,
) -> list[Device]:
    """Procura (pelos drivers próprios) teclados Razer e controladoras Nollie.

    ``zone_sizes`` mapeia o id do dispositivo -> LEDs por porta (vem da configuração).
    """
    infos = enumerate_hid() if infos is None else infos
    open_transport = open_transport or (lambda info: HidTransport(info.path))
    zone_sizes = zone_sizes or {}
    devices: list[Device] = []
    seen: set[tuple[int, int, str, bytes]] = set()

    for info in infos:
        key = (info.vendor_id, info.product_id, info.serial_number, info.path)
        if key in seen:
            continue
        rz = razer.match(info)
        nl = None if rz else nollie.match(info)
        if not (rz or nl):
            continue
        seen.add(key)
        try:
            transport = open_transport(info)
        except Exception as exc:  # permissão negada, dispositivo ocupado...
            log.warning("não foi possível abrir %s: %s", info.product_string or hex(info.product_id), exc)
            continue
        if rz:
            dev: Device = razer.RazerKeyboard(transport, rz, info.serial_number)
        else:
            dev_id = f"nollie:{info.serial_number or nl.name}"
            dev = nollie.NollieController(transport, nl, info.serial_number, zone_sizes.get(dev_id))
        dev.usb_ids = (info.vendor_id, info.product_id)
        dev.location = info.path.decode(errors="replace") if isinstance(info.path, bytes) else str(info.path)
        devices.append(dev)
    return devices
