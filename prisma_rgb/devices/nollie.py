"""Driver para controladoras ARGB Nollie (1, 8, 16, 32 canais e variantes).

As controladoras Nollie só têm modo direto: o PC envia a cor de cada LED.
Efeitos (onda, respiração...) são calculados pelo app em software.

Dois formatos de pacote (valores conferidos com o OpenRGB):

* "HS" (Nollie 16/32): um pacote HID de 1024 bytes por canal
      [1]=canal físico, [2]=flag, [3..4]=nº de LEDs (BE), [5..]=GRB
  Os canais são enviados em ordem crescente; os canais físicos 15 e 31 são
  sempre enviados com flag 1/2 e funcionam como "latch" de cada metade.

* "FS" (Nollie 1/8/28...): pacotes de 64 bytes com 21 LEDs cada
      [1]=packet_id (= índice + canal * intervalo), [2..]=cores
  seguidos de um pacote [1]=0xFF que aplica o quadro.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..color import BLACK, RGB
from ..transport import HidInfo, Transport
from .base import Device, Zone

HS_PACKET = 1024
FS_PACKET = 64
FS_LEDS_PER_PACKET = 21
FLAG1_CHANNEL = 15
FLAG2_CHANNEL = 31
MOS_TRIGGER_CH = 26
MOS_TRIGGER_LED = 20

_DFLT = list(range(32))
_CH32 = [5, 4, 3, 2, 1, 0, 15, 14, 26, 27, 28, 29, 30, 31, 8, 9, 19, 18, 17, 16, 7, 6, 25, 24, 23, 22, 21, 20, 13, 12, 11, 10]
_CH16 = [19, 18, 17, 16, 24, 25, 26, 27, 20, 21, 22, 23, 31, 30, 29, 28, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
_N16 = [3, 2, 1, 0, 8, 9, 10, 11, 4, 5, 6, 7, 15, 14, 13, 12]


@dataclass(frozen=True)
class NollieModel:
    vid: int
    pid: int
    name: str
    channels: int
    max_leds: int
    channel_index: tuple[int, ...]
    protocol: str  # "hs" ou "fs"
    packet_interval: int = 25  # só FS
    grb: bool = False  # só FS: ordem GRB em vez de RGB
    interface: int | None = None
    needs_led_init: bool = False  # Nollie 1 precisa ser informado do nº de LEDs
    has_mos: bool = False  # Nollie 32 original: canal 26 também é gatilho MOS

    def channel_name(self, port: int) -> str:
        if self.channels == 32:
            if port > 27:
                return f"EXT {port - 27}"
            if port > 21:
                return f"GPU {port - 21}"
            if port > 15:
                return f"ATX {port - 15}"
        return f"Canal {port + 1}"


def _m(vid, pid, name, ch, leds, idx, proto, **kw) -> NollieModel:
    return NollieModel(vid, pid, name, ch, leds, tuple(idx[:ch] if proto == "fs" else idx), proto, **kw)


_V16D2, _V3061, _OS2, _V3A59 = 0x16D2, 0x3061, 0x16D5, 0x3A59

MODELS: list[NollieModel] = [
    _m(_V3061, 0x4714, "Nollie 32CH", 32, 256, _CH32, "hs", has_mos=True),
    _m(_V3061, 0x4716, "Nollie 16CH", 16, 256, _CH16, "hs"),
    _m(_V16D2, 0x1F01, "Nollie 8CH", 8, 126, _DFLT, "fs", packet_interval=6, grb=True),
    _m(_V16D2, 0x1F11, "Nollie 1CH", 1, 630, _DFLT, "fs", packet_interval=30, grb=True, needs_led_init=True),
    _m(_V16D2, 0x1616, "Nollie 28 12", 1, 42, _DFLT, "fs", packet_interval=2),
    _m(_V16D2, 0x1617, "Nollie 28 L1", 8, 525, _DFLT, "fs"),
    _m(_V16D2, 0x1618, "Nollie 28 L2", 8, 525, _DFLT, "fs"),
    # Firmware NollieRGB OS2
    _m(_OS2, 0x4714, "Nollie 32CH (OS2)", 32, 256, _CH32, "hs"),
    _m(_OS2, 0x4716, "Nollie 16CH (OS2)", 16, 256, _N16, "hs"),
    _m(_OS2, 0x1F01, "Nollie 8CH (OS2)", 8, 126, _DFLT, "fs", packet_interval=25),
    _m(_OS2, 0x1F11, "Nollie 1CH (OS2)", 1, 630, _DFLT, "fs", packet_interval=25),
    # Firmware OS2.1 (dispositivo composto; RGB em interface específica)
    _m(_OS2, 0x2A32, "Nollie 32CH (OS2.1)", 32, 256, _CH32, "hs", interface=0),
    _m(_OS2, 0x2A16, "Nollie 16CH (OS2.1)", 16, 256, _N16, "hs", interface=0),
    _m(_OS2, 0x2A08, "Nollie 8CH (OS2.1)", 8, 126, _DFLT, "fs", packet_interval=6, grb=True, interface=2),
    _m(_OS2, 0x2C08, "Prism 8CH (OS2.1)", 8, 126, _DFLT, "fs", packet_interval=6, grb=True, interface=2),
    _m(_OS2, 0x2A01, "Nollie 1CH (OS2.1)", 1, 630, _DFLT, "fs", packet_interval=30, grb=True, interface=2),
    _m(_V3A59, 0x92A8, "Nollie 8 Plus", 8, 126, _DFLT, "fs", packet_interval=6, grb=True, interface=2),
]


def match(info: HidInfo) -> NollieModel | None:
    for m in MODELS:
        if (info.vendor_id, info.product_id) == (m.vid, m.pid):
            if m.interface is None or info.interface_number == m.interface:
                return m
    return None


class NollieController(Device):
    kind = "nollie"

    def __init__(self, transport: Transport, model: NollieModel, serial: str = "", led_counts: list[int] | None = None) -> None:
        super().__init__(transport, model.name, serial)
        self.model = model
        counts = list(led_counts or [])
        counts += [0] * (model.channels - len(counts))
        self._zones: list[Zone] = []
        self._mos: bool | None = None
        self.configure([min(max(0, c), model.max_leds) for c in counts[: model.channels]])

    @property
    def zones(self) -> list[Zone]:
        return self._zones

    @property
    def type_name(self) -> str:
        return "Controladora ARGB"

    def resizable_zones(self) -> list[tuple[int, int, int]]:
        return [(i, 0, self.model.max_leds) for i in range(self.model.channels)]

    def resize_zones(self, sizes: dict[int, int]) -> None:
        counts = self.led_counts
        for i, n in sizes.items():
            counts[i] = n
        self.configure(counts)

    @property
    def led_counts(self) -> list[int]:
        return [z.led_count for z in self._zones]

    def configure(self, led_counts: list[int]) -> None:
        """Define quantos LEDs há em cada porta (a controladora não detecta isso)."""
        m = self.model
        counts = [min(max(0, int(c)), m.max_leds) for c in led_counts[: m.channels]]
        counts += [0] * (m.channels - len(counts))
        self._zones = [Zone(m.channel_name(i), counts[i]) for i in range(m.channels)]
        with self.lock:
            if m.has_mos and m.channels > MOS_TRIGGER_CH:
                mos = counts[MOS_TRIGGER_CH] <= MOS_TRIGGER_LED
                if mos != self._mos:
                    self._write_small(bytes((0x80, int(mos))))
                    self._mos = mos
            if m.needs_led_init:
                payload = bytearray((0xFE, 0x03))
                for c in counts:
                    payload += bytes((c & 0xFF, (c >> 8) & 0xFF))
                self._write_small(bytes(payload))

    # -- envio -------------------------------------------------------------
    def _write_small(self, payload: bytes) -> None:
        buf = bytearray(FS_PACKET + 1)  # +1 = report ID
        buf[1 : 1 + len(payload)] = payload
        self.transport.write(bytes(buf))

    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        with self.lock:
            if self.model.protocol == "hs":
                self._send_hs(frame)
            else:
                self._send_fs(frame)

    def _colors_for(self, port: int, frame: dict[int, list[RGB]]) -> list[RGB]:
        n = self._zones[port].led_count
        colors = list(frame.get(port, []))[:n]
        return colors + [BLACK] * (n - len(colors))

    def _send_hs(self, frame: dict[int, list[RGB]]) -> None:
        idx = self.model.channel_index
        physical_to_port = {phys: port for port, phys in enumerate(idx[: self.model.channels])}
        send = []
        for port in range(self.model.channels):
            phys = idx[port]
            if self._zones[port].led_count > 0 or phys in (FLAG1_CHANNEL, FLAG2_CHANNEL):
                send.append(phys)
        for phys in sorted(send):
            port = physical_to_port[phys]
            colors = self._colors_for(port, frame)
            buf = bytearray(HS_PACKET + 1)
            buf[1] = phys
            buf[2] = 1 if phys == FLAG1_CHANNEL else 2 if phys == FLAG2_CHANNEL else 0
            buf[3] = len(colors) >> 8
            buf[4] = len(colors) & 0xFF
            for i, c in enumerate(colors):
                buf[5 + i * 3 : 8 + i * 3] = bytes((c.g, c.r, c.b))
            self.transport.write(bytes(buf))
            if buf[2]:
                time.sleep(0.008)  # o firmware precisa de um respiro após o latch

    def _send_fs(self, frame: dict[int, list[RGB]]) -> None:
        m = self.model
        for port in range(m.channels):
            if self._zones[port].led_count == 0:
                continue
            colors = self._colors_for(port, frame)
            for packet_idx in range(0, (len(colors) + FS_LEDS_PER_PACKET - 1) // FS_LEDS_PER_PACKET):
                chunk = colors[packet_idx * FS_LEDS_PER_PACKET : (packet_idx + 1) * FS_LEDS_PER_PACKET]
                buf = bytearray(FS_PACKET + 1)
                buf[1] = (packet_idx + port * m.packet_interval) & 0xFF
                for i, c in enumerate(chunk):
                    triple = (c.g, c.r, c.b) if m.grb else (c.r, c.g, c.b)
                    buf[2 + i * 3 : 5 + i * 3] = bytes(triple)
                self.transport.write(bytes(buf))
        self._write_small(b"\xff")
