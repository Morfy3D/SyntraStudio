"""Camadas por cima do efeito do teclado (efeito personalizado): a tecla acende ao pressionar, onda ao pressionar.

As teclas são lidas pela posição física (scan code), então o mesmo mapa vale para os nomes do OpenRGB (posição do
teclado americano) e para o Ucal Pro (legendas ABNT2). Nada é gravado: só o instante em que cada tecla foi
pressionada e solta, para a luz.
"""

from __future__ import annotations

import math
import sys
import threading
import time
from dataclasses import dataclass

from .color import RGB, interned

try:  # camadas em Rust (native/syntra_native); sem ele, tudo continua em Python
    import syntra_native as _native

    if not hasattr(_native, "apply_layer"):
        _native = None
except ImportError:  # pragma: no cover - sem o módulo nativo
    _native = None

LAYER_TYPES = {"reactive": "Tecla acende ao pressionar", "ripple": "Onda ao pressionar"}

# Teclas com o mesmo código em qualquer layout: VK -> nomes possíveis no teclado
_FIXED: dict[int, tuple[str, ...]] = {
    0x1B: ("escape",), 0x08: ("backspace",), 0x09: ("tab",), 0x0D: ("enter", "enter (iso)", "number pad enter"),
    0x14: ("caps lock",), 0x20: ("space",), 0xA0: ("left shift",), 0xA1: ("right shift",),
    0xA2: ("left control",), 0xA3: ("right control",), 0xA4: ("left alt",), 0xA5: ("right alt",),
    0x5B: ("left windows",), 0x5C: ("right windows",), 0x5D: ("menu",), 0x2C: ("print screen",),
    0x91: ("scroll lock",), 0x13: ("pause/break",), 0x2D: ("insert",), 0x24: ("home",), 0x21: ("page up",),
    0x2E: ("delete",), 0x23: ("end",), 0x22: ("page down",), 0x25: ("left arrow",), 0x26: ("up arrow",),
    0x27: ("right arrow",), 0x28: ("down arrow",), 0x90: ("num lock",), 0x6A: ("number pad *",),
    0x6B: ("number pad +",), 0x6D: ("number pad -",), 0x6E: ("number pad .",), 0x6C: ("number pad .",),
    0x6F: ("number pad /",), 0xB3: ("media play/pause",), 0xB1: ("media previous",), 0xB0: ("media next",),
    0xB2: ("media stop",), 0xAD: ("media mute",), 0xAE: ("media volume -",), 0xAF: ("media volume +",),
}
_FIXED.update({0x70 + i: (f"f{i + 1}",) for i in range(24)})
_FIXED.update({0x30 + i: (str(i),) for i in range(10)})
_FIXED.update({0x41 + i: (chr(0x61 + i),) for i in range(26)})
_FIXED.update({0x60 + i: (f"number pad {i}",) for i in range(10)})
# Teclas de pontuação: o código muda com o layout, a posição física (scan code) não
_OEM_VKS = (0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xC1, 0xC2, 0xDB, 0xDC, 0xDD, 0xDE, 0xE2)
_BY_SCAN_US = {0x29: ("`", "´ `", "²"), 0x0C: ("-", "- _"), 0x0D: ("=", "+"), 0x1A: ("[",), 0x1B: ("]",),
               0x2B: ("\\", "\\ (ansi)", "#"), 0x27: (";",), 0x28: ("'",), 0x33: (",",), 0x34: (".",),
               0x35: ("/",), 0x56: ("\\ (iso)", "< >"), 0x73: ("/",), 0x7E: ("number pad .",)}
_BY_SCAN_ABNT = {0x29: ("'",), 0x0C: ("-",), 0x0D: ("=",), 0x1A: ("´",), 0x1B: ("[",), 0x2B: ("]",),
                 0x27: ("ç",), 0x28: ("~",), 0x33: (",",), 0x34: (".",), 0x35: (";",), 0x56: ("\\",),
                 0x73: ("/",), 0x7E: ("number pad .",)}


@dataclass(frozen=True)
class Layer:
    kind: str        # reactive | ripple
    color: RGB
    duration: float  # segundos até apagar depois de soltar (reação) ou da onda sumir


def parse_layers(raw) -> list[Layer]:
    out = []
    for d in raw or []:
        if not isinstance(d, dict) or d.get("type") not in LAYER_TYPES or d.get("on") is False:
            continue
        try:
            color = RGB.from_hex(str(d.get("color") or "#ffffff"))
        except ValueError:
            color = RGB(255, 255, 255)
        out.append(Layer(d["type"], color, max(0.05, min(5.0, float(d.get("duration", 0.6))))))
    return out


class KeyInput:
    """Estado das teclas lido do Windows (GetAsyncKeyState), no máximo a cada 10 ms."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.down: set[int] = set()            # VKs pressionadas agora
        self.released: dict[int, float] = {}   # VK -> quando soltou
        self.presses: list[tuple[int, float]] = []  # (VK, quando pressionou), recentes
        self._at = 0.0
        self._scan: dict[int, int] = {}
        self._scan_at = -1e9
        self._user32 = None
        if sys.platform == "win32":
            import ctypes

            self._user32 = ctypes.WinDLL("user32")

    def scan_codes(self) -> dict[int, int]:
        """VK das teclas de pontuação -> scan code no layout atual (refeito a cada 30 s)."""
        now = time.monotonic()
        if self._user32 is not None and now - self._scan_at > 30:
            self._scan = {vk: int(self._user32.MapVirtualKeyW(vk, 0)) for vk in _OEM_VKS}
            self._scan_at = now
        return self._scan

    def poll(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self._user32 is None or now - self._at < 0.01:
            return
        self._at = now
        get = self._user32.GetAsyncKeyState
        down = {vk for vk in VKS if get(vk) & 0x8001}
        self.update(down, now)

    def update(self, down: set[int], now: float) -> None:
        with self.lock:
            for vk in down - self.down:
                self.presses.append((vk, now))
            for vk in self.down - down:
                self.released[vk] = now
            self.down = down
            self.presses = [p for p in self.presses if now - p[1] < 6.0][-64:]


VKS = tuple(sorted(set(_FIXED) | set(_OEM_VKS)))
_input: KeyInput | None = None


def key_input() -> KeyInput:
    global _input
    if _input is None:
        _input = KeyInput()
    return _input


def zone_keymap(zone, scan: dict[int, int]) -> dict[int, list[int]]:
    """VK -> LEDs da zona (pelo nome da tecla), guardado na zona."""
    cache = zone.__dict__.get("_vk_map")
    if cache is not None and cache[0] == scan:
        return cache[1]
    abnt = getattr(zone, "naming", "") == "abnt"
    names: dict[str, list[int]] = {}
    for i in range(zone.led_count):
        n = (zone.keys[i] if i < len(zone.keys) and zone.keys[i] else
             zone.labels[i] if i < len(zone.labels) else "")
        if n:
            names.setdefault(n.lower(), []).append(i)
    out: dict[int, list[int]] = {}
    for vk in VKS:
        cands = _FIXED.get(vk)
        if cands is None:
            sc = scan.get(vk, 0)
            cands = (_BY_SCAN_ABNT if abnt else _BY_SCAN_US).get(sc, ())
        leds = [i for c in cands for i in names.get(c, [])]
        if leds:
            out[vk] = sorted(set(leds))
    zone.__dict__["_vk_map"] = (dict(scan), out)
    return out


def _centers(zone) -> list[tuple[float, float]]:
    cached = zone.__dict__.get("_centers")
    if cached is not None:
        return cached
    geo = getattr(zone, "geometry", None)
    if geo:
        pts = [((g[0] + g[2] / 2), (g[1] + g[3] / 2)) if g else (-99.0, -99.0) for g in geo]
    else:
        cols = zone.matrix[1] if zone.matrix else max(1, zone.led_count)
        pts = [(float(i % cols), float(i // cols)) for i in range(zone.led_count)]
    zone.__dict__["_centers"] = pts
    return pts


def apply_layers(zone, colors: list[RGB], layers: list[Layer], now: float, inp: KeyInput) -> list[RGB]:
    """Pinta as camadas por cima das cores do efeito base."""
    if not layers or not zone.matrix:
        return colors
    vkmap = zone_keymap(zone, inp.scan_codes())
    with inp.lock:
        down, released, presses = set(inp.down), dict(inp.released), list(inp.presses)
    if _native is not None:
        return _apply_native(zone, colors, layers, now, vkmap, down, released, presses)
    out = list(colors)
    for layer in layers:
        if layer.kind == "reactive":
            for vk, leds in vkmap.items():
                if vk in down:
                    k = 1.0
                else:
                    t = released.get(vk)
                    if t is None or now - t >= layer.duration:
                        continue
                    k = 1 - (now - t) / layer.duration
                for i in leds:
                    if i < len(out):
                        out[i] = out[i].lerp(layer.color, k)
        elif layer.kind == "ripple":
            pts = _centers(zone)
            speed = 16.0  # teclas por segundo
            for vk, at in presses:
                age = now - at
                if age >= layer.duration or vk not in vkmap:
                    continue
                cx = sum(pts[i][0] for i in vkmap[vk]) / len(vkmap[vk])
                cy = sum(pts[i][1] for i in vkmap[vk]) / len(vkmap[vk])
                r = age * speed
                fade = 1 - age / layer.duration
                for i, (x, y) in enumerate(pts[: len(out)]):
                    d = math.hypot(x - cx, y - cy)
                    k = fade * math.exp(-((d - r) / 0.9) ** 2)
                    if k > 0.02:
                        out[i] = out[i].lerp(layer.color, min(1.0, k))
    return out


def _apply_native(zone, colors, layers, now, vkmap, down, released, presses) -> list[RGB]:
    """Mesmas contas de ``apply_layers``, com a mistura LED a LED em Rust (a onda mexe em todas as teclas, por toque)."""
    buf = bytes(v for c in colors for v in (c.r, c.g, c.b))
    pts_packed = None
    for layer in layers:
        reactive: list[tuple[float, list[int]]] = []
        ripples: list[tuple[float, float, float, float]] = []
        if layer.kind == "reactive":
            for vk, leds in vkmap.items():
                if vk in down:
                    k = 1.0
                else:
                    t = released.get(vk)
                    if t is None or now - t >= layer.duration:
                        continue
                    k = 1 - (now - t) / layer.duration
                reactive.append((k, leds))
        elif layer.kind == "ripple":
            pts = _centers(zone)
            for vk, at in presses:
                age = now - at
                if age >= layer.duration or vk not in vkmap:
                    continue
                cx = sum(pts[i][0] for i in vkmap[vk]) / len(vkmap[vk])
                cy = sum(pts[i][1] for i in vkmap[vk]) / len(vkmap[vk])
                ripples.append((cx, cy, age * 16.0, 1 - age / layer.duration))
            if ripples and pts_packed is None:
                cached = zone.__dict__.get("_centers_packed")
                if cached is None:
                    import array

                    cached = zone.__dict__["_centers_packed"] = array.array("d", [v for p in pts for v in p]).tobytes()
                pts_packed = cached
        if reactive or ripples:
            buf = _native.apply_layer(buf, (layer.color.r, layer.color.g, layer.color.b), reactive,
                                      pts_packed or b"", ripples)
    return [interned(k) for k in zip(buf[0::3], buf[1::3], buf[2::3])]
