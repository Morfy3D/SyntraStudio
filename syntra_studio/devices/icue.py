"""Aparelhos Corsair pelo iCUE SDK oficial (v4).

O Syntra não embute a DLL da Corsair: ela é baixada pela pessoa, do repositório oficial
(github.com/CorsairOfficial/cue-sdk), para a pasta de configurações. O iCUE precisa estar aberto
com "Habilitar SDK" ligado nas configurações dele: quem fala com o aparelho é o próprio iCUE.
"""

from __future__ import annotations

import ctypes
import io
import json
import logging
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from ..color import RGB
from ..config import config_dir
from .base import Device, Zone

log = logging.getLogger(__name__)

DLL_NAME = "iCUESDK.x64_2019.dll"
RELEASES = "https://api.github.com/repos/CorsairOfficial/cue-sdk/releases/latest"
S, M = 64, 128
CSS_CONNECTED = 6
# tipos do iCUE SDK v4 (iCUESDK.h, CorsairDeviceType)
TYPES = {0x1: "Teclado", 0x2: "Mouse", 0x4: "Mousepad", 0x8: "Headset", 0x10: "Suporte de headset",
         0x20: "Controladora de fans", 0x40: "Controladora de LEDs", 0x80: "Memória", 0x100: "Water cooler",
         0x200: "Placa-mãe", 0x400: "Placa de vídeo", 0x800: "Touchbar", 0x1000: "Controle"}
MEMORY = 0x80
CLG_DIY1 = 11  # grupo dos LEDs do canal 1 (12 e 13 para os canais 2 e 3); o grupo fica nos 16 bits de cima do id
# CorsairChannelDeviceType -> nome da parte
CHANNEL_TYPES = {1: "Fan HD", 2: "Fan SP", 3: "Fan LL", 4: "Fan ML", 5: "Fan QL", 6: "Fan", 7: "Fita",
                 8: "DAP", 9: "Bomba", 10: "Memória", 11: "Water block", 12: "Fan QX"}
CDPI_DEVICE_LEDS, CDPI_DEVICE_TYPES, CT_INT32_ARRAY = 12, 13, 17


def dll_path() -> Path:
    return config_dir() / "icue" / DLL_NAME


def available() -> bool:
    return sys.platform == "win32" and dll_path().exists()


def download() -> Path:
    """Baixa o SDK oficial (última versão) e extrai só a DLL de 64 bits."""
    req = urllib.request.Request(RELEASES, headers={"User-Agent": "SyntraStudio"})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 - endereço fixo da Corsair
        rel = json.loads(r.read().decode("utf-8"))
    asset = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".zip")), None)
    if asset is None:
        raise RuntimeError("a página da Corsair não tem o pacote do SDK")
    req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "SyntraStudio"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        member = next((n for n in z.namelist() if n.replace("\\", "/").endswith("x64/" + DLL_NAME)
                       or n.endswith(DLL_NAME)), None)
        if member is None:
            raise RuntimeError(f"{DLL_NAME} não está no pacote")
        target = dll_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(z.read(member))
    log.info("iCUE SDK %s baixado", rel.get("tag_name", "?"))
    return target


# --------------------------------------------------------------- estruturas C
class _Details(ctypes.Structure):
    _fields_ = [("clientVersion", ctypes.c_char * S), ("serverVersion", ctypes.c_char * S),
                ("serverHostVersion", ctypes.c_char * S)]


class _StateChanged(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("details", _Details)]


class _Filter(ctypes.Structure):
    _fields_ = [("deviceTypeMask", ctypes.c_int)]


class _DeviceInfo(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("id", ctypes.c_char * M), ("serial", ctypes.c_char * M),
                ("model", ctypes.c_char * M), ("ledCount", ctypes.c_int), ("channelCount", ctypes.c_int)]


class _LedPosition(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint32), ("cx", ctypes.c_double), ("cy", ctypes.c_double)]


class _LedColor(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint32), ("r", ctypes.c_ubyte), ("g", ctypes.c_ubyte), ("b", ctypes.c_ubyte),
                ("a", ctypes.c_ubyte)]


class _IntArray(ctypes.Structure):
    _fields_ = [("items", ctypes.c_void_p), ("count", ctypes.c_uint)]


class _Value(ctypes.Union):
    _fields_ = [("boolean", ctypes.c_bool), ("int32", ctypes.c_int32), ("float64", ctypes.c_double),
                ("string", ctypes.c_char_p), ("array", _IntArray)]


class _Property(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("value", _Value)]


_HANDLER = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(_StateChanged))


class ICueSession:
    """Conexão com o iCUE (uma por processo)."""

    def __init__(self) -> None:
        self.dll = ctypes.CDLL(str(dll_path()))
        self.state = 0
        self.lock = threading.Lock()
        self._cb = _HANDLER(self._on_state)  # guardado: o iCUE chama de volta depois
        err = self.dll.CorsairConnect(self._cb, None)
        if err != 0:
            raise RuntimeError(f"iCUE recusou a conexão (erro {err})")
        t0 = time.monotonic()
        while self.state != CSS_CONNECTED and time.monotonic() - t0 < 5:
            time.sleep(0.05)
        if self.state != CSS_CONNECTED:
            raise RuntimeError("o iCUE não respondeu: abra o iCUE e ligue 'Habilitar SDK' nas configurações dele")

    def _on_state(self, _ctx, ev) -> None:
        self.state = ev.contents.state

    def devices(self) -> list["ICueDevice"]:
        arr = (_DeviceInfo * 64)()
        n = ctypes.c_int(0)
        flt = _Filter(-1)
        if self.dll.CorsairGetDevices(ctypes.byref(flt), 64, arr, ctypes.byref(n)) != 0:
            return []
        out = []
        log.info("iCUE SDK informou: %s", [(i.model.decode("utf-8", "ignore"), hex(i.type), i.ledCount,
                                             f"{i.channelCount} canais") for i in arr[: n.value]])
        for info in arr[: n.value]:
            # placa-mãe e placa de vídeo ficam com o OpenRGB (no iCUE são plugins de terceiros: viraria duplicata)
            if info.ledCount <= 0 or info.type in (0x200, 0x400):  # placa-mãe e GPU
                continue
            pos = (_LedPosition * max(1, info.ledCount))()
            m = ctypes.c_int(0)
            self.dll.CorsairGetLedPositions(info.id, info.ledCount, pos, ctypes.byref(m))
            leds = [(p.id, p.cx, p.cy) for p in pos[: m.value]]
            channels = [self._channel(info.id, c) for c in range(max(0, info.channelCount))]
            out.append(ICueDevice(self, info, leds, channels))
        return out

    def _int_array(self, device_id: bytes, prop: int, index: int) -> list[int] | None:
        p = _Property()
        try:
            if self.dll.CorsairReadDeviceProperty(device_id, prop, ctypes.c_uint(index), ctypes.byref(p)) != 0:
                return None
            if p.type != CT_INT32_ARRAY or not p.value.array.items:
                return None
            arr = ctypes.cast(p.value.array.items, ctypes.POINTER(ctypes.c_int32))
            return [int(arr[i]) for i in range(p.value.array.count)]
        except Exception as exc:
            log.debug("propriedade %d do iCUE: %s", prop, exc)
            return None
        finally:
            try:
                self.dll.CorsairFreeProperty(ctypes.byref(p))
            except Exception:
                pass

    def _channel(self, device_id: bytes, index: int) -> list[tuple[int, int]]:
        """(LEDs, tipo) de cada aparelho ligado no canal, na ordem em que o iCUE mostra."""
        leds = self._int_array(device_id, CDPI_DEVICE_LEDS, index) or []
        types = self._int_array(device_id, CDPI_DEVICE_TYPES, index) or []
        return [(n, types[i] if i < len(types) else 0) for i, n in enumerate(leds) if n > 0]

    def set_colors(self, device_id: bytes, ids: list[int], colors: list[RGB]) -> None:
        n = min(len(ids), len(colors))
        arr = (_LedColor * max(1, n))()
        for i in range(n):
            c = colors[i]
            arr[i] = _LedColor(ids[i], c.r, c.g, c.b, 255)
        with self.lock:
            err = self.dll.CorsairSetLedColors(device_id, n, arr)
        if err != 0:
            raise OSError(f"iCUE recusou as cores (erro {err})")

    def close(self) -> None:
        try:
            self.dll.CorsairDisconnect()
        except Exception:
            pass


class _NoTransport:
    def close(self) -> None:
        pass


MODULE_SIZES = (12, 11, 10, 6, 8)  # LEDs por pente: Dominator Platinum 12, Titanium 11, Vengeance Pro 10, RS 6


def _clusters(leds: list[tuple[int, float, float]]) -> list[list[tuple[int, float, float]]]:
    """Separa por posição: no layout do iCUE cada fan fica num bloco, com um espaço maior até o próximo."""
    n = len(leds)
    if n < 4:
        return [leds]

    def d(a, b):
        return ((a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5

    nn = sorted(min(d(leds[i], leds[j]) for j in range(n) if j != i) for i in range(n))
    thr = max(nn[n // 2] * 1.5, 1e-6)  # vizinho bem mais longe que o normal = outra fan
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            if d(leds[i], leds[j]) <= thr:
                parent[find(i)] = find(j)
    groups: dict[int, list] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(leds[i])
    out = sorted(groups.values(), key=lambda g: (min(p[1] for p in g), min(p[2] for p in g)))
    if not 1 < len(out) <= 12 or min(len(g) for g in out) < 2:
        return [leds]
    return out


def split_zones(device_type: int, leds: list[tuple[int, float, float]],
                channels: list[list[tuple[int, int]]] | None = None) -> list[tuple[str, list[int]]]:
    """(nome, ids na ordem) de cada parte do aparelho: pente, canal, fan.

    ``channels``: o que o próprio iCUE informa por canal, [(LEDs, tipo), ...] de cada fan/fita na ordem.
    """
    if not leds:
        return []
    ordered = sorted(leds, key=lambda p: p[0])
    if device_type == MEMORY:  # memória: um pente por bloco de LEDs do mesmo tamanho
        n = len(ordered)
        size = next((s for s in MODULE_SIZES if n % s == 0 and 1 < n // s <= 8), 0)
        if size:
            return [(f"Pente {i + 1}", [p[0] for p in ordered[i * size:(i + 1) * size]]) for i in range(n // size)]
        return [("LEDs", [p[0] for p in ordered])]
    groups: dict[int, list] = {}
    for p in ordered:
        groups.setdefault(p[0] >> 16, []).append(p)  # o iCUE guarda o grupo/canal nos 16 bits de cima do id
    zones = []
    multi = len(groups) > 1
    for gi, (g, items) in enumerate(sorted(groups.items()), 1):
        base = f"Canal {gi}" if multi else ""
        ch = g - CLG_DIY1
        info = channels[ch] if channels and 0 <= ch < len(channels) else []
        # do jeito que o iCUE mostra; o canal costuma ter mais LEDs reservados do que os ligados (ex.: 284 para
        # 6 fans LL de 16): os que sobram não pertencem a nenhuma fan e ficam de fora
        if info and sum(n for n, _t in info) <= len(items):
            count: dict[str, int] = {}
            pos = 0
            for n, t in info:
                tname = CHANNEL_TYPES.get(t, "Parte")
                count[tname] = count.get(tname, 0) + 1
                label_ = f"{tname} {count[tname]}"
                zones.append((f"{base} · {label_}" if base else label_, [p[0] for p in items[pos:pos + n]]))
                pos += n
            continue
        parts = _clusters(items)  # reserva: posição no layout
        for fi, part in enumerate(parts, 1):
            ids = [p[0] for p in sorted(part, key=lambda p: p[0])]
            if len(parts) > 1:
                name = f"{base} · Fan {fi}" if base else f"Fan {fi}"
            else:
                name = base or "LEDs"
            zones.append((name, ids))
    return zones


class ICueDevice(Device):
    kind = "icue"

    def __init__(self, session: ICueSession, info: _DeviceInfo, leds: list[tuple[int, float, float]],
                 channels: list[list[tuple[int, int]]] | None = None) -> None:
        name = info.model.decode("utf-8", "ignore").strip() or "Aparelho Corsair"
        super().__init__(_NoTransport(), name, info.serial.decode("utf-8", "ignore").strip())
        self.session = session
        self.device_id = bytes(info.id)
        self._type = TYPES.get(info.type, "Corsair")
        parts = split_zones(info.type, leds, channels) or [("LEDs", [p[0] for p in leds])]
        if channels:
            log.info("%s: canais do iCUE %s", name, channels)
        self._names = [n for n, _ids in parts]
        self._base = [ids for _n, ids in parts]  # na ordem em que o iCUE entrega
        self._all = [p[0] for p in leds]  # todos os LEDs, como era antes da divisão (reserva se o iCUE recusar)
        self.order = list(range(len(parts)))
        self._apply()
        log.info("%s: %s", name, ", ".join(f"{n}={len(ids)}" for n, ids in parts))

    def _apply(self) -> None:
        # o nome fica na posição ("Pente 1"), os LEDs vêm da peça escolhida para ela
        self.zone_ids = [self._base[k] for k in self.order]
        self._zones = [Zone(self._names[i], len(ids)) for i, ids in enumerate(self.zone_ids)]

    def set_order(self, order: list[int] | None) -> None:
        """Ordem salva das peças (ex.: [2, 1, 0, 3] = a peça do slot 3 vira o Pente 1)."""
        if order and sorted(order) == list(range(len(self._base))):
            self.order = list(order)
            self._apply()

    def move_zone(self, i: int, j: int) -> list[int]:
        if 0 <= i < len(self.order) and 0 <= j < len(self.order):
            self.order[i], self.order[j] = self.order[j], self.order[i]
            self._apply()
        return list(self.order)

    @property
    def id(self) -> str:
        return f"icue:{self.serial or self.name}"

    @property
    def type_name(self) -> str:
        return self._type

    @property
    def zones(self) -> list[Zone]:
        return self._zones

    def on_software_mode(self) -> None:
        # controle exclusivo da luz: sem isso o perfil do iCUE se mistura com as cores do Syntra
        try:
            self.session.dll.CorsairRequestControl(self.device_id, 1)
        except Exception as exc:
            log.debug("controle exclusivo do iCUE indisponível: %s", exc)

    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        ids: list[int] = []
        colors: list[RGB] = []
        for zi, zids in enumerate(self.zone_ids):
            cs = frame.get(zi) or []
            n = min(len(zids), len(cs))
            ids += zids[:n]
            colors += cs[:n]
        try:
            self.session.set_colors(self.device_id, ids, colors)
        except OSError as exc:
            # um id recusado derruba o lote inteiro: manda zona por zona para as outras continuarem acendendo
            if not getattr(self, "_warned", False):
                log.warning("%s: %s; enviando por zona", self.name, exc)
                self._warned = True
            for zi, zids in enumerate(self.zone_ids):
                cs = frame.get(zi) or []
                n = min(len(zids), len(cs))
                try:
                    self.session.set_colors(self.device_id, zids[:n], cs[:n])
                except OSError:
                    break
            else:
                return
            # nem por zona: manda para todos os LEDs na ordem do iCUE, como antes da divisão em fans
            flat = [c for zi in range(len(self.zone_ids)) for c in (frame.get(zi) or [])]
            try:
                self.session.set_colors(self.device_id, self._all[:len(flat)], flat[:len(self._all)])
            except OSError as exc2:
                log.warning("%s: iCUE recusou também o envio geral: %s", self.name, exc2)


_session: ICueSession | None = None


def scan() -> list[ICueDevice]:
    """Aparelhos Corsair pelo iCUE; vazio (com aviso no log) se o SDK ou o iCUE não estiverem prontos."""
    global _session
    if not available():
        return []
    try:
        if _session is None:
            _session = ICueSession()
        return _session.devices()
    except Exception as exc:
        log.warning("iCUE SDK indisponível: %s", exc)
        _session = None
        return []


def shutdown() -> None:
    global _session
    if _session is not None:
        _session.close()
        _session = None
