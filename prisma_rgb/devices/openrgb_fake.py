"""Servidor SDK do OpenRGB simulado (para testes e para o modo demo).

Serializa controladores no formato do protocolo 4 e registra o que o
cliente envia.
"""

from __future__ import annotations

import socket
import struct
import threading
from dataclasses import dataclass, field

from ..color import RGB
from . import openrgb as o


def _s(text: str) -> bytes:
    raw = text.encode() + b"\x00"
    return struct.pack("<H", len(raw)) + raw


def serialize_controller(c: o.ORGBController, proto: int = 4) -> bytes:
    body = struct.pack("<i", c.type) + _s(c.name)
    if proto >= 1:
        body += _s(c.vendor)
    body += _s(c.description) + _s(c.version) + _s(c.serial) + _s(c.location)
    body += struct.pack("<Hi", len(c.modes), c.active_mode)
    body += b"".join(o.pack_mode(m, proto) for m in c.modes)
    body += struct.pack("<H", len(c.zones))
    for z in c.zones:
        body += _s(z.name) + struct.pack("<iIII", z.type, z.leds_min, z.leds_max, z.leds_count)
        if z.matrix:
            h, w, cells = z.matrix
            body += struct.pack("<HII", 8 + 4 * h * w, h, w) + struct.pack(f"<{h * w}I", *cells)
        else:
            body += struct.pack("<H", 0)
        if proto >= 4:
            body += struct.pack("<H", 0)
    body += struct.pack("<H", len(c.led_names))
    for i, n in enumerate(c.led_names):
        body += _s(n) + struct.pack("<I", i)
    body += struct.pack("<H", len(c.colors)) + b"".join(o.pack_color(x) for x in c.colors)
    return struct.pack("<I", 4 + len(body)) + body


def mode(name: str, flags: int = 0, colors: int = 0, color_mode: int = o.COLORS_NONE) -> o.ORGBMode:
    return o.ORGBMode(name, 0, flags, 1, 5, 0, 100, colors, colors, 3, 100, 0, color_mode, [RGB(255, 0, 0)] * colors)


def sample_controllers() -> list[o.ORGBController]:
    """Um mouse, uma placa-mãe com header ARGB e uma memória RAM, como o OpenRGB mostraria."""
    mouse_modes = [
        mode("Direct", o.FLAG_HAS_PER_LED_COLOR, color_mode=o.COLORS_PER_LED),
        mode("Static", o.FLAG_HAS_MODE_SPECIFIC_COLOR, 1, o.COLORS_MODE_SPECIFIC),
        mode("Spectrum Cycle", o.FLAG_HAS_SPEED),
    ]
    mouse = o.ORGBController(0, 6, "Logitech G502 HERO", "Logitech", "Mouse", "", "M123", "HID: mouse",
                             0, mouse_modes, [o.ORGBZone("Logo", o.ZONE_SINGLE, 1, 1, 1), o.ORGBZone("Scroll", o.ZONE_SINGLE, 1, 1, 1)],
                             ["Logo", "Scroll"], [RGB(0, 0, 0)] * 2)
    mb_modes = [
        mode("Direct", o.FLAG_HAS_PER_LED_COLOR, color_mode=o.COLORS_PER_LED),
        mode("Rainbow Wave", o.FLAG_HAS_SPEED | o.FLAG_HAS_DIRECTION_LR),
    ]
    mb = o.ORGBController(1, 0, "ASUS ROG STRIX B550-F", "ASUS", "Motherboard", "", "", "I2C: /dev/i2c-1",
                          0, mb_modes,
                          [o.ORGBZone("Aura Mainboard", o.ZONE_LINEAR, 6, 6, 6), o.ORGBZone("Aura Addressable 1", o.ZONE_LINEAR, 0, 120, 0)],
                          [f"Mainboard LED {i}" for i in range(6)], [RGB(0, 0, 0)] * 6)
    ram = o.ORGBController(2, 1, "Corsair Vengeance RGB PRO", "Corsair", "DRAM", "", "", "I2C: 0x58",
                           0, [mode("Direct", o.FLAG_HAS_PER_LED_COLOR, color_mode=o.COLORS_PER_LED)],
                           [o.ORGBZone("RAM", o.ZONE_LINEAR, 10, 10, 10)], [f"LED {i}" for i in range(10)], [RGB(0, 0, 0)] * 10)
    return [mouse, mb, ram]


@dataclass
class Received:
    pkt_id: int
    dev_idx: int
    payload: bytes


@dataclass
class FakeOpenRGBServer:
    controllers: list[o.ORGBController] = field(default_factory=sample_controllers)
    protocol: int = 4
    received: list[Received] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        self.port = self._srv.getsockname()[1]
        self._conns: list[socket.socket] = []
        self._event = threading.Condition()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            self._conns.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _send(self, conn: socket.socket, pkt_id: int, payload: bytes, dev: int = 0) -> None:
        conn.sendall(o.HEADER.pack(o.MAGIC, dev, pkt_id, len(payload)) + payload)

    def _serve(self, conn: socket.socket) -> None:
        def exact(n: int) -> bytes:
            buf = b""
            while len(buf) < n:
                chunk = conn.recv(n - len(buf))
                if not chunk:
                    raise ConnectionError
                buf += chunk
            return buf

        client_proto = 0
        try:
            while True:
                _m, dev, pid, size = o.HEADER.unpack(exact(o.HEADER.size))
                data = exact(size) if size else b""
                with self._event:
                    self.received.append(Received(pid, dev, data))
                    self._event.notify_all()
                if pid == o.PKT_PROTOCOL_VERSION:
                    client_proto = struct.unpack("<I", data)[0]
                    self._send(conn, pid, struct.pack("<I", self.protocol))
                elif pid == o.PKT_CONTROLLER_COUNT:
                    self._send(conn, pid, struct.pack("<I", len(self.controllers)))
                elif pid == o.PKT_CONTROLLER_DATA:
                    proto = min(client_proto, self.protocol)
                    self._send(conn, pid, serialize_controller(self.controllers[dev], proto), dev)
                elif pid == o.PKT_RESIZE_ZONE:
                    zi, n = struct.unpack("<ii", data)
                    z = self.controllers[dev].zones[zi]
                    z.leds_count = n
                    c = self.controllers[dev]
                    total = sum(zz.leds_count for zz in c.zones)
                    c.led_names = [f"LED {i}" for i in range(total)]
                    c.colors = [RGB(0, 0, 0)] * total
        except (ConnectionError, OSError):
            pass

    def wait_for(self, pkt_id: int, count: int = 1, timeout: float = 2.0) -> list[Received]:
        with self._event:
            self._event.wait_for(lambda: sum(r.pkt_id == pkt_id for r in self.received) >= count, timeout)
            return [r for r in self.received if r.pkt_id == pkt_id]

    def notify_list_changed(self) -> None:
        for c in self._conns:
            try:
                self._send(c, o.PKT_DEVICE_LIST_UPDATED, b"")
            except OSError:
                pass

    def close(self) -> None:
        self._srv.close()
        for c in self._conns:
            try:
                c.close()
            except OSError:
                pass
