"""Cliente do servidor SDK do OpenRGB (protocolo de rede, porta 6742).

Com o OpenRGB aberto e o "SDK Server" ligado, o Prisma RGB passa a enxergar
e controlar todos os dispositivos que o OpenRGB reconhece.

Formato (little endian), conferido com o código do OpenRGB 0.9 / 1.x:

    cabeçalho (16 bytes): "ORGB" | dev_idx u32 | pkt_id u32 | pkt_size u32

Negociamos o protocolo 4 (OpenRGB 0.9); servidores mais novos respondem no
formato da versão pedida pelo cliente.
"""

from __future__ import annotations

import logging
import queue
import socket
import struct
import threading
from dataclasses import dataclass, field

from ..color import BLACK, RGB
from .base import Device, HardwareEffect, Zone

log = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 6742
CLIENT_PROTOCOL = 4
MAGIC = b"ORGB"
HEADER = struct.Struct("<4sIII")

PKT_CONTROLLER_COUNT = 0
PKT_CONTROLLER_DATA = 1
PKT_PROTOCOL_VERSION = 40
PKT_SET_CLIENT_NAME = 50
PKT_DEVICE_LIST_UPDATED = 100
PKT_RESIZE_ZONE = 1000
PKT_UPDATE_LEDS = 1050
PKT_SET_CUSTOM_MODE = 1100
PKT_UPDATE_MODE = 1101

FLAG_HAS_SPEED = 1 << 0
FLAG_HAS_DIRECTION_LR = 1 << 1
FLAG_HAS_DIRECTION_UD = 1 << 2
FLAG_HAS_DIRECTION_HV = 1 << 3
FLAG_HAS_BRIGHTNESS = 1 << 4
FLAG_HAS_PER_LED_COLOR = 1 << 5
FLAG_HAS_MODE_SPECIFIC_COLOR = 1 << 6
FLAG_HAS_RANDOM_COLOR = 1 << 7

COLORS_NONE, COLORS_PER_LED, COLORS_MODE_SPECIFIC, COLORS_RANDOM = 0, 1, 2, 3
ZONE_SINGLE, ZONE_LINEAR, ZONE_MATRIX = 0, 1, 2
NO_LED = 0xFFFFFFFF

DEVICE_TYPES = [
    "Placa-mãe", "Memória RAM", "Placa de vídeo", "Cooler", "Fita de LED", "Teclado", "Mouse",
    "Mousepad", "Headset", "Suporte de headset", "Controle", "Luz", "Caixa de som", "Virtual",
    "Armazenamento", "Gabinete", "Microfone", "Acessório", "Keypad", "Dispositivo",
]


# --------------------------------------------------------------------------
# Estruturas e (de)serialização
# --------------------------------------------------------------------------
@dataclass
class ORGBMode:
    name: str
    value: int
    flags: int
    speed_min: int
    speed_max: int
    brightness_min: int
    brightness_max: int
    colors_min: int
    colors_max: int
    speed: int
    brightness: int
    direction: int
    color_mode: int
    colors: list[RGB] = field(default_factory=list)


@dataclass
class ORGBZone:
    name: str
    type: int
    leds_min: int
    leds_max: int
    leds_count: int
    matrix: tuple[int, int, list[int]] | None = None  # (altura, largura, mapa)


@dataclass
class ORGBController:
    index: int
    type: int
    name: str
    vendor: str
    description: str
    version: str
    serial: str
    location: str
    active_mode: int
    modes: list[ORGBMode]
    zones: list[ORGBZone]
    led_names: list[str]
    colors: list[RGB]


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def take(self, fmt: str):
        s = struct.Struct("<" + fmt)
        values = s.unpack_from(self.data, self.pos)
        self.pos += s.size
        return values if len(values) > 1 else values[0]

    def string(self) -> str:
        n = self.take("H")
        raw = self.data[self.pos : self.pos + n]
        self.pos += n
        return raw.rstrip(b"\x00").decode("utf-8", errors="replace")

    def color(self) -> RGB:
        v = self.take("I")
        return RGB(v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF)


def pack_color(c: RGB) -> bytes:
    return struct.pack("<I", c.r | (c.g << 8) | (c.b << 16))


def _pack_string(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    return struct.pack("<H", len(raw)) + raw


def parse_mode(r: _Reader, proto: int) -> ORGBMode:
    name = r.string()
    value, flags, speed_min, speed_max = r.take("iIII")
    bmin = bmax = 0
    if proto >= 3:
        bmin, bmax = r.take("II")
    colors_min, colors_max, speed = r.take("III")
    brightness = r.take("I") if proto >= 3 else 0
    direction, color_mode = r.take("II")
    n = r.take("H")
    colors = [r.color() for _ in range(n)]
    return ORGBMode(name, value, flags, speed_min, speed_max, bmin, bmax, colors_min, colors_max,
                    speed, brightness, direction, color_mode, colors)


def pack_mode(m: ORGBMode, proto: int) -> bytes:
    out = _pack_string(m.name) + struct.pack("<iIII", m.value, m.flags, m.speed_min, m.speed_max)
    if proto >= 3:
        out += struct.pack("<II", m.brightness_min, m.brightness_max)
    out += struct.pack("<III", m.colors_min, m.colors_max, m.speed)
    if proto >= 3:
        out += struct.pack("<I", m.brightness)
    out += struct.pack("<IIH", m.direction, m.color_mode, len(m.colors))
    out += b"".join(pack_color(c) for c in m.colors)
    return out


def parse_controller(data: bytes, index: int, proto: int) -> ORGBController:
    r = _Reader(data)
    r.take("I")  # tamanho total
    dev_type = r.take("i")
    name = r.string()
    vendor = r.string() if proto >= 1 else ""
    description = r.string()
    version = r.string()
    serial = r.string()
    location = r.string()
    num_modes = r.take("H")
    active_mode = r.take("i")
    modes = [parse_mode(r, proto) for _ in range(num_modes)]
    zones = []
    for _ in range(r.take("H")):
        zname = r.string()
        ztype, lmin, lmax, lcount = r.take("iIII")
        matrix_len = r.take("H")
        matrix = None
        if matrix_len > 0:
            h, w = r.take("II")
            cells = [r.take("I") for _ in range(h * w)]
            matrix = (h, w, cells)
        if proto >= 4:
            for _ in range(r.take("H")):  # segmentos: lidos e ignorados
                r.string()
                r.take("iII")
        zones.append(ORGBZone(zname, ztype, lmin, lmax, lcount, matrix))
    led_names = []
    for _ in range(r.take("H")):
        led_names.append(r.string())
        r.take("I")
    colors = [r.color() for _ in range(r.take("H"))]
    return ORGBController(index, dev_type, name, vendor, description, version, serial, location,
                          active_mode, modes, zones, led_names, colors)


# --------------------------------------------------------------------------
# Cliente de rede
# --------------------------------------------------------------------------
class OpenRGBClient:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, name: str = "Prisma RGB", timeout: float = 1.0) -> None:
        self.host, self.port = host, port
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(None)
        self._send_lock = threading.Lock()
        self._replies: dict[int, queue.Queue] = {}
        self._closed = threading.Event()
        self.list_changed = threading.Event()
        self._thread = threading.Thread(target=self._read_loop, name="openrgb-reader", daemon=True)
        self._thread.start()
        try:
            server = self._request(PKT_PROTOCOL_VERSION, payload=struct.pack("<I", CLIENT_PROTOCOL), timeout=1.0)
            self.protocol = min(CLIENT_PROTOCOL, struct.unpack("<I", server)[0])
        except TimeoutError:
            self.protocol = 0  # servidores muito antigos não respondem
        self.send(PKT_SET_CLIENT_NAME, _pack_string(name)[2:])

    @property
    def connected(self) -> bool:
        return not self._closed.is_set()

    def send(self, pkt_id: int, payload: bytes = b"", dev_idx: int = 0) -> None:
        if self._closed.is_set():
            raise ConnectionError("conexão com o OpenRGB encerrada")
        with self._send_lock:
            self.sock.sendall(HEADER.pack(MAGIC, dev_idx, pkt_id, len(payload)) + payload)

    def _request(self, pkt_id: int, payload: bytes = b"", dev_idx: int = 0, timeout: float = 5.0) -> bytes:
        q = self._replies.setdefault(pkt_id, queue.Queue())
        while not q.empty():
            q.get_nowait()
        self.send(pkt_id, payload, dev_idx)
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError(f"OpenRGB não respondeu ao pacote {pkt_id}") from None

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("OpenRGB fechou a conexão")
            buf += chunk
        return bytes(buf)

    def _read_loop(self) -> None:
        try:
            while True:
                magic, _dev, pkt_id, size = HEADER.unpack(self._recv_exact(HEADER.size))
                if magic != MAGIC:
                    raise ConnectionError("pacote inválido do OpenRGB")
                data = self._recv_exact(size) if size else b""
                if pkt_id == PKT_DEVICE_LIST_UPDATED:
                    self.list_changed.set()
                else:
                    self._replies.setdefault(pkt_id, queue.Queue()).put(data)
        except (OSError, ConnectionError, struct.error) as exc:
            if not self._closed.is_set():
                log.info("conexão com o OpenRGB encerrada: %s", exc)
        finally:
            self._closed.set()

    def controller_count(self) -> int:
        return struct.unpack("<I", self._request(PKT_CONTROLLER_COUNT))[0]

    def controller(self, index: int) -> ORGBController:
        payload = struct.pack("<I", self.protocol) if self.protocol else b""
        data = self._request(PKT_CONTROLLER_DATA, payload, dev_idx=index)
        return parse_controller(data, index, self.protocol)

    def controllers(self) -> list[ORGBController]:
        return [self.controller(i) for i in range(self.controller_count())]

    def update_leds(self, index: int, colors: list[RGB]) -> None:
        body = struct.pack("<H", len(colors)) + b"".join(pack_color(c) for c in colors)
        self.send(PKT_UPDATE_LEDS, struct.pack("<I", 4 + len(body)) + body, index)

    def set_custom_mode(self, index: int) -> None:
        self.send(PKT_SET_CUSTOM_MODE, b"", index)

    def update_mode(self, index: int, mode_idx: int, mode: ORGBMode) -> None:
        body = struct.pack("<i", mode_idx) + pack_mode(mode, self.protocol)
        self.send(PKT_UPDATE_MODE, struct.pack("<I", 4 + len(body)) + body, index)

    def resize_zone(self, index: int, zone_idx: int, size: int) -> None:
        self.send(PKT_RESIZE_ZONE, struct.pack("<ii", zone_idx, size), index)

    def close(self) -> None:
        self._closed.set()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def connect(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, timeout: float = 0.5) -> OpenRGBClient | None:
    try:
        return OpenRGBClient(host, port, timeout=timeout)
    except OSError:
        return None


# --------------------------------------------------------------------------
# Dispositivo
# --------------------------------------------------------------------------
class _NullTransport:
    def close(self) -> None:
        pass


class OpenRGBDevice(Device):
    """Um dispositivo controlado através do OpenRGB."""

    kind = "openrgb"

    def __init__(self, client: OpenRGBClient, ctrl: ORGBController) -> None:
        super().__init__(_NullTransport(), ctrl.name, ctrl.serial)
        self.client = client
        self.ctrl = ctrl
        self._direct = False
        self._hw_mode: tuple[int, ORGBMode] | None = None  # modo do OpenRGB ativo
        self._build_zones()

    @property
    def id(self) -> str:
        key = self.ctrl.serial or self.ctrl.location or str(self.ctrl.index)
        return f"openrgb:{self.ctrl.name}:{key}"

    @property
    def type_name(self) -> str:
        t = self.ctrl.type
        return DEVICE_TYPES[t] if 0 <= t < len(DEVICE_TYPES) else DEVICE_TYPES[-1]

    def _build_zones(self) -> None:
        self._zones: list[Zone] = []
        self._maps: list[list[int] | None] = []  # célula da grade -> índice global do LED
        start = 0
        for z in self.ctrl.zones:
            names = self.ctrl.led_names[start : start + z.leds_count]
            if z.type == ZONE_MATRIX and z.matrix and z.leds_count:
                h, w, cells = z.matrix
                grid = [start + c if c != NO_LED and c < z.leds_count else -1 for c in cells]
                labels = [_short(names[c - start]) if c >= 0 else "" for c in grid]
                self._zones.append(Zone(z.name, h * w, (h, w), labels))
                self._maps.append(grid)
            else:
                self._zones.append(Zone(z.name, z.leds_count))
                self._maps.append(None)
            start += z.leds_count
        self.total_leds = start

    @property
    def zones(self) -> list[Zone]:
        return self._zones

    def zone_offsets(self) -> list[int]:
        out, start = [], 0
        for z in self.ctrl.zones:
            out.append(start)
            start += z.leds_count
        return out

    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        colors = [BLACK] * self.total_leds
        offsets = self.zone_offsets()
        for zi, zone in enumerate(self._zones):
            src = frame.get(zi, [])
            grid = self._maps[zi]
            if grid is None:
                for i, c in enumerate(src[: zone.led_count]):
                    colors[offsets[zi] + i] = c
            else:
                for cell, led in enumerate(grid):
                    if led >= 0 and cell < len(src):
                        colors[led] = src[cell]
        with self.lock:
            if not self._direct:
                self.client.set_custom_mode(self.ctrl.index)
                self._direct = True
            self.client.update_leds(self.ctrl.index, colors)

    # -- modos do próprio dispositivo (via OpenRGB) ---------------------------
    def hardware_effects(self) -> list[HardwareEffect]:
        out = []
        for i, m in enumerate(self.ctrl.modes):
            if m.name.lower() == "direct":
                continue
            ncolors = 0
            if m.flags & FLAG_HAS_MODE_SPECIFIC_COLOR:
                ncolors = max(1, min(2, m.colors_max or len(m.colors) or 1))
            elif m.flags & FLAG_HAS_PER_LED_COLOR:
                ncolors = 1
            has_dir = bool(m.flags & (FLAG_HAS_DIRECTION_LR | FLAG_HAS_DIRECTION_UD | FLAG_HAS_DIRECTION_HV))
            out.append(HardwareEffect(f"mode{i}", m.name, colors=ncolors,
                                      has_speed=bool(m.flags & FLAG_HAS_SPEED), has_direction=has_dir,
                                      has_brightness=bool(m.flags & FLAG_HAS_BRIGHTNESS)))
        return out

    def apply_hardware_effect(self, effect_id: str, colors: list[RGB] | None = None, speed: int = 2, direction: int = 1) -> None:
        idx = int(effect_id.removeprefix("mode"))
        base = self.ctrl.modes[idx]
        m = ORGBMode(**{**base.__dict__, "colors": list(base.colors)})
        colors = [c for c in (colors or []) if c is not None]
        if m.flags & FLAG_HAS_SPEED:
            frac = max(0.0, min(1.0, (speed - 1) / 7))
            m.speed = round(m.speed_min + (m.speed_max - m.speed_min) * frac)
        if m.flags & (FLAG_HAS_DIRECTION_LR | FLAG_HAS_DIRECTION_UD | FLAG_HAS_DIRECTION_HV):
            if m.flags & FLAG_HAS_DIRECTION_LR:
                m.direction = 0 if direction == 1 else 1
            elif m.flags & FLAG_HAS_DIRECTION_UD:
                m.direction = 2 if direction == 1 else 3
            else:
                m.direction = 4 if direction == 1 else 5
        per_led = False
        if colors and m.flags & FLAG_HAS_MODE_SPECIFIC_COLOR:
            n = max(m.colors_min, min(len(colors), m.colors_max or len(colors)))
            m.colors = (colors * n)[:n] if n else []
            m.color_mode = COLORS_MODE_SPECIFIC
        elif colors and m.flags & FLAG_HAS_PER_LED_COLOR:
            m.color_mode = COLORS_PER_LED
            per_led = True
        with self.lock:
            self._direct = False
            self._hw_mode = (idx, m)
            self.client.update_mode(self.ctrl.index, idx, m)
            if per_led:
                self.client.update_leds(self.ctrl.index, [colors[0]] * self.total_leds)

    def on_software_mode(self) -> None:
        self._hw_mode = None

    def set_brightness(self, value: float) -> bool:
        """Só existe brilho por hardware em alguns modos do OpenRGB; no modo direto o app escala as cores."""
        if self._hw_mode is None:
            return False
        idx, m = self._hw_mode
        if not m.flags & FLAG_HAS_BRIGHTNESS:
            return False
        m.brightness = round(m.brightness_min + (m.brightness_max - m.brightness_min) * max(0.0, min(1.0, value)))
        with self.lock:
            self.client.update_mode(self.ctrl.index, idx, m)
        return True

    # -- zonas de tamanho configurável (headers ARGB) ------------------------
    def resizable_zones(self) -> list[tuple[int, int, int]]:
        return [(i, z.leds_min, z.leds_max) for i, z in enumerate(self.ctrl.zones) if z.leds_min != z.leds_max]

    def resize_zones(self, sizes: dict[int, int]) -> None:
        with self.lock:
            for zi, size in sizes.items():
                z = self.ctrl.zones[zi]
                size = max(z.leds_min, min(z.leds_max, int(size)))
                if size != z.leds_count:
                    self.client.resize_zone(self.ctrl.index, zi, size)
            self.ctrl = self.client.controller(self.ctrl.index)
            self._direct = False
            self._build_zones()

    def close(self) -> None:
        pass  # a conexão é compartilhada e fechada pelo gerenciador


def _short(name: str) -> str:
    for prefix in ("Key: ", "Keyboard ", "LED "):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name if len(name) <= 6 else name[:6]
