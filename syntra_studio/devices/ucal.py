"""Redragon Ucal Pro (258A:010C) direto por USB HID, com os relatórios capturados no software original.

Fatos (captura): Feature Report 0x06 de 520 bytes na interface MI_01.
- Global: 0x84 -> 0x04(global) -> 0x0A, com R/G/B nos offsets 29/30/31 do 0x0A.
- Individual: 0x84 -> 0x04(individual) -> 0x06, três planos de 126 bytes: A=8+N, B=134+N, C=260+N.
Hipóteses (precisam de teste no teclado): A=R, C=G, B=B; valores intermediários (0-255) por canal;
começar do snapshot com os três planos zerados como estado "tudo apagado".
Não se inventa nenhum byte: os relatórios saem dos templates (ucal_pro.json) e só os offsets acima mudam.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path

from ..color import BLACK, RGB
from .base import Device, HardwareEffect, Zone

log = logging.getLogger(__name__)

VID, PID, INTERFACE, LENGTH = 0x258A, 0x010C, "mi_01", 520
GLOBAL_RGB = (29, 30, 31)
PLANE_A, PLANE_B, PLANE_C, SLOTS = 8, 134, 260, 126
CHANNEL_PLANES = {"r": PLANE_A, "g": PLANE_C, "b": PLANE_B}  # inferência condicional (ver docstring)
TAIL = (386, 520)
MIN_INTERVAL = 0.1  # no máximo 10 transações por segundo


def templates() -> dict[str, bytes]:
    """Os 6 relatórios capturados, conferidos pelo SHA-256 antes de qualquer uso."""
    data = json.loads((Path(__file__).with_name("ucal_pro.json")).read_text(encoding="utf-8"))
    out = {}
    for key, t in data["templates"].items():
        body = bytes.fromhex(t["hex"])
        if len(body) != LENGTH or body[0] != 0x06 or hashlib.sha256(body).hexdigest() != t["sha256"]:
            raise ValueError(f"template {key} inválido")
        out[key] = body
    return out


def build_global(t: dict[str, bytes], color: RGB) -> list[bytes]:
    """0x84 -> 0x04 -> 0x0A com os templates globais; só os 3 bytes RGB do 0x0A mudam."""
    body = bytearray(t["global:0x0a"])
    body[GLOBAL_RGB[0]], body[GLOBAL_RGB[1]], body[GLOBAL_RGB[2]] = color.r, color.g, color.b
    return [t["global:0x84"], t["global:0x04"], bytes(body)]


def blank_individual(t: dict[str, bytes]) -> bytes:
    """Snapshot capturado com os três planos zerados (cabeçalho e cauda 386-519 preservados)."""
    body = bytearray(t["individual:0x06"])
    for start in (PLANE_A, PLANE_B, PLANE_C):
        body[start:start + SLOTS] = bytes(SLOTS)
    return bytes(body)


def build_individual(t: dict[str, bytes], base: bytes, slots: dict[int, RGB]) -> list[bytes]:
    """0x84 -> 0x04 -> 0x06 com os templates individuais; só os bytes dos slots pedidos mudam."""
    body = bytearray(base)
    for n, c in slots.items():
        if not 0 <= n < SLOTS:
            raise ValueError(f"slot {n} fora de 0-{SLOTS - 1}")
        body[CHANNEL_PLANES["r"] + n] = c.r
        body[CHANNEL_PLANES["g"] + n] = c.g
        body[CHANNEL_PLANES["b"] + n] = c.b
    return [t["individual:0x84"], t["individual:0x04"], bytes(body)]


# --------------------------------------------------------------- layout físico
# Disposição 75% do Ucal Pro (fileira F, números, letras, navegação à direita, setas). O knob não tem LED.
ROWS = [
    ["Escape", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12", "Delete", ""],
    ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Backspace", "Home"],
    ["Tab", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]", "\\", "Page Up"],
    ["Caps Lock", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'", "Enter", "", "Page Down"],
    ["Left Shift", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "Right Shift", "", "Up Arrow", "End"],
    ["Left Control", "Left Windows", "Left Alt", "", "", "", "Space", "", "", "Right Alt", "Fn", "Right Control",
     "Left Arrow", "Down Arrow", "Right Arrow"],
]
SHORT = {"Escape": "Esc", "Delete": "Del", "Backspace": "Bksp", "Page Up": "PgUp", "Page Down": "PgDn",
         "Caps Lock": "Caps", "Left Shift": "Shift", "Right Shift": "Shift", "Left Control": "Ctrl",
         "Right Control": "Ctrl", "Left Windows": "Win", "Left Alt": "Alt", "Right Alt": "Alt", "Up Arrow": "↑",
         "Down Arrow": "↓", "Left Arrow": "←", "Right Arrow": "→"}


def layout_zone() -> Zone:
    cols = len(ROWS[0])
    keys = [k for row in ROWS for k in row]
    labels = [SHORT.get(k, k) for k in keys]
    return Zone("Teclado", len(ROWS) * cols, (len(ROWS), cols), labels, keys)


# ------------------------------------------------------------------- aparelho
class _NoTransport:
    def close(self) -> None:
        pass


class UcalTransport:
    """Abre a coleção certa e escreve transações inteiras, uma de cada vez (sem intercalar)."""

    def __init__(self, path: str) -> None:
        from . import hidwin

        self.hid = hidwin
        self.path = path
        self.handle = None
        self.lock = threading.Lock()

    def send(self, reports: list[bytes]) -> None:
        with self.lock:
            for attempt in (1, 2):  # uma reconexão se o handle caiu (teclado desconectado/reconectado)
                if self.handle is None:
                    self.handle = self.hid.open_path(self.path)
                    if self.handle is None:
                        raise OSError("não foi possível abrir o Ucal Pro (desconectado ou em uso)")
                ok = True
                for r in reports:
                    if len(r) != LENGTH or r[0] != 0x06:
                        raise ValueError("relatório fora do formato capturado")
                    if not self.hid.set_feature(self.handle, r):
                        ok = False
                        break
                if ok:
                    return
                log.warning("Ucal Pro: falha ao escrever o relatório 0x%02X (tentativa %d)", r[1], attempt)
                self.close()
            raise OSError("o Ucal Pro recusou o relatório")

    def close(self) -> None:
        if self.handle is not None:
            self.hid.close(self.handle)
            self.handle = None


class UcalProDevice(Device):
    kind = "ucal"

    def __init__(self, transport, mapping: dict[str, int] | None = None) -> None:
        super().__init__(_NoTransport(), "Redragon Ucal Pro", "258A:010C")
        self.io = transport
        self.t = templates()
        self.base = blank_individual(self.t)
        # nome da tecla -> slot HID (calibrado pela pessoa); o mesmo dicionário da configuração, para salvar
        self.mapping = mapping if mapping is not None else {}
        self._zone = layout_zone()
        self._last: dict[int, RGB] | None = None
        self._last_at = 0.0

    @property
    def id(self) -> str:
        return "ucal:258A:010C"

    @property
    def type_name(self) -> str:
        return "Teclado"

    @property
    def zones(self) -> list[Zone]:
        return [self._zone]

    def hardware_effects(self) -> list[HardwareEffect]:
        return [HardwareEffect("global", "Cor única (comando global do teclado)", 1, False, False, False)]

    def apply_hardware_effect(self, effect_id, colors=None, speed=2, direction=1) -> None:
        if effect_id == "global":
            self.io.send(build_global(self.t, (colors or [RGB(255, 255, 255)])[0]))
            self._last = None

    def slots_for(self, colors: list[RGB]) -> dict[int, RGB]:
        """Cor de cada slot calibrado; teclas sem calibração não recebem nada."""
        out = {}
        for i, key in enumerate(self._zone.keys):
            n = self.mapping.get(key)
            if n is not None and i < len(colors):
                out[n] = colors[i]
        return out

    def send_slots(self, slots: dict[int, RGB]) -> None:
        self.io.send(build_individual(self.t, self.base, slots))

    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        slots = self.slots_for(frame.get(0) or [])
        now = time.monotonic()
        if slots == self._last or (now - self._last_at < MIN_INTERVAL and self._last is not None):
            return
        self.send_slots(slots)
        self._last, self._last_at = slots, now

    def close(self) -> None:
        self.io.close()


def detect(mapping: dict[str, int] | None = None) -> UcalProDevice | None:
    from . import hidwin

    try:
        info = hidwin.find(VID, PID, INTERFACE, LENGTH)
    except Exception as exc:
        log.warning("Ucal Pro: falha ao listar HID: %s", exc)
        return None
    if info is None:
        return None
    log.info("Ucal Pro encontrado: %s (usage page 0x%04X, usage 0x%04X)", info.path, info.usage_page, info.usage)
    return UcalProDevice(UcalTransport(info.path), mapping)
