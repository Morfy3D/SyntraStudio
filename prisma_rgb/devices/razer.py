"""Driver para teclados Razer da família BlackWidow V3 (protocolo "extended matrix").

Formato do relatório Razer (90 bytes, enviado como HID feature report 0):

    0      status (0x00 ao enviar)
    1      transaction id
    2-3    remaining packets (big endian)
    4      protocol type
    5      data size (bytes de argumento usados)
    6      command class
    7      command id
    8-87   argumentos (80 bytes)
    88     CRC = XOR dos bytes 2..87
    89     reservado

Constantes conferidas com os projetos OpenRazer e OpenRGB (apenas os
valores do protocolo; o código é próprio).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..color import BLACK, RGB
from ..transport import HidInfo, Transport
from .base import Device, HardwareEffect, Zone

RAZER_VID = 0x1532

REPORT_LEN = 90
VARSTORE = 0x01
NOSTORE = 0x00
BACKLIGHT_LED = 0x05

# Classe/comandos do protocolo extended matrix
CMD_CLASS_EXT_MATRIX = 0x0F
CMD_EFFECT = 0x02
CMD_CUSTOM_FRAME = 0x03
CMD_BRIGHTNESS = 0x04

EFFECT_NONE = 0x00
EFFECT_STATIC = 0x01
EFFECT_BREATHING = 0x02
EFFECT_SPECTRUM = 0x03
EFFECT_WAVE = 0x04
EFFECT_REACTIVE = 0x05
EFFECT_STARLIGHT = 0x07
EFFECT_CUSTOM = 0x08

# Status devolvido pelo teclado no byte 0 da resposta
STATUS_NAMES = {
    0x00: "novo",
    0x01: "ocupado",
    0x02: "ok",
    0x03: "falha",
    0x04: "timeout",
    0x05: "não suportado",
}


@dataclass(frozen=True)
class RazerModel:
    pid: int
    name: str
    transaction_id: int
    rows: int
    cols: int
    interface: int
    usage_page: int
    usage: int


MODELS: dict[int, RazerModel] = {
    m.pid: m
    for m in (
        RazerModel(0x024E, "Razer BlackWidow V3", 0x3F, 6, 22, 3, 0x0C, 0x01),
        RazerModel(0x025A, "Razer BlackWidow V3 Pro (cabo)", 0x3F, 6, 22, 2, 0x01, 0x02),
        RazerModel(0x025C, "Razer BlackWidow V3 Pro (sem fio)", 0x3F, 6, 22, 3, 0x0C, 0x01),
        RazerModel(0x0A24, "Razer BlackWidow V3 TKL", 0x3F, 6, 18, 2, 0x01, 0x02),
        RazerModel(0x0258, "Razer BlackWidow V3 Mini (cabo)", 0x1F, 5, 16, 3, 0x0C, 0x01),
        RazerModel(0x0271, "Razer BlackWidow V3 Mini (sem fio)", 0x9F, 5, 16, 3, 0x0C, 0x01),
    )
}


def crc(report: bytes | bytearray) -> int:
    value = 0
    for b in report[2:88]:
        value ^= b
    return value


def build_report(transaction_id: int, command_class: int, command_id: int, args: bytes, data_size: int | None = None) -> bytes:
    if len(args) > 80:
        raise ValueError("argumentos excedem 80 bytes")
    r = bytearray(REPORT_LEN)
    r[1] = transaction_id
    r[5] = len(args) if data_size is None else data_size
    r[6] = command_class
    r[7] = command_id
    r[8 : 8 + len(args)] = args
    r[88] = crc(r)
    return bytes(r)


def _effect_args(storage: int, effect: int, size: int, extra: dict[int, int] | None = None) -> tuple[bytes, int]:
    args = bytearray(size)
    args[0] = storage
    args[1] = BACKLIGHT_LED
    args[2] = effect
    for i, v in (extra or {}).items():
        args[i] = v
    return bytes(args), size


def _colors_args(colors: list[RGB], base: int = 6) -> dict[int, int]:
    out: dict[int, int] = {5: len(colors)}
    for n, c in enumerate(colors):
        out[base + n * 3] = c.r
        out[base + n * 3 + 1] = c.g
        out[base + n * 3 + 2] = c.b
    return out


# Rótulos aproximados da matriz 6x22 do BlackWidow V3 (layout ANSI).
_V3_LAYOUT = [
    ["", "Esc", "", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12", "PrtSc", "ScrLk", "Pause", "", "", "", ""],
    ["", "`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Bksp", "Ins", "Home", "PgUp", "Num", "/", "*", "-"],
    ["", "Tab", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]", "\\", "Del", "End", "PgDn", "7", "8", "9", "+"],
    ["", "Caps", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'", "", "Enter", "", "", "", "4", "5", "6", ""],
    ["", "Shift", "", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "", "Shift", "", "↑", "", "1", "2", "3", "Ent"],
    ["", "Ctrl", "Win", "Alt", "", "", "Space", "", "", "", "Alt", "Logo", "Fn", "Menu", "Ctrl", "←", "↓", "→", "", "0", ".", ""],
]


def _labels(model: RazerModel) -> list[str]:
    if (model.rows, model.cols) == (6, 22):
        return [label for row in _V3_LAYOUT for label in row]
    return [f"{r},{c}" for r in range(model.rows) for c in range(model.cols)]


class RazerKeyboard(Device):
    kind = "razer"

    def __init__(self, transport: Transport, model: RazerModel, serial: str = "", wait_s: float = 0.001) -> None:
        super().__init__(transport, model.name, serial)
        self.model = model
        self.wait_s = wait_s
        self._zones = [Zone("Teclado", model.rows * model.cols, (model.rows, model.cols), _labels(model))]

    @property
    def zones(self) -> list[Zone]:
        return self._zones

    # -- baixo nível -------------------------------------------------------
    def _send(self, command_class: int, command_id: int, args: bytes, data_size: int | None = None) -> None:
        report = build_report(self.model.transaction_id, command_class, command_id, args, data_size)
        # hidapi espera o report ID (0) como primeiro byte
        self.transport.send_feature_report(b"\x00" + report)
        if self.wait_s:
            time.sleep(self.wait_s)

    def read_status(self) -> str:
        data = self.transport.get_feature_report(0, REPORT_LEN + 1)
        if not data:
            return "sem resposta"
        # alguns backends devolvem o report ID na frente
        status = data[1] if len(data) > REPORT_LEN else data[0]
        return STATUS_NAMES.get(status, f"0x{status:02x}")

    def _effect(self, effect: int, size: int, extra: dict[int, int] | None = None, storage: int = VARSTORE) -> None:
        args, data_size = _effect_args(storage, effect, size, extra)
        self._send(CMD_CLASS_EXT_MATRIX, CMD_EFFECT, args, data_size)

    # -- modo direto (por tecla) ------------------------------------------
    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        colors = frame.get(0, [])
        rows, cols = self.model.rows, self.model.cols
        with self.lock:
            for row in range(rows):
                rgb = bytearray()
                for col in range(cols):
                    i = row * cols + col
                    c = colors[i] if i < len(colors) else BLACK
                    rgb += bytes((c.r, c.g, c.b))
                args = bytes((0x00, 0x00, row, 0, cols - 1)) + bytes(rgb)
                self._send(CMD_CLASS_EXT_MATRIX, CMD_CUSTOM_FRAME, args, data_size=0x47)
            # Ativa o modo "custom frame": NOSTORE, LED 0, efeito 0x08
            args = bytes((NOSTORE, 0x00, EFFECT_CUSTOM)) + bytes(9)
            self._send(CMD_CLASS_EXT_MATRIX, CMD_EFFECT, args, 0x0C)

    # -- efeitos de hardware ----------------------------------------------
    def hardware_effects(self) -> list[HardwareEffect]:
        return [
            HardwareEffect("off", "Desligado"),
            HardwareEffect("static", "Estático", colors=1),
            HardwareEffect("breathing", "Respiração", colors=2),
            HardwareEffect("breathing_random", "Respiração aleatória"),
            HardwareEffect("spectrum", "Ciclo de espectro"),
            HardwareEffect("wave", "Onda", has_direction=True),
            HardwareEffect("reactive", "Reativo", colors=1, has_speed=True),
            HardwareEffect("starlight", "Starlight", colors=2, has_speed=True),
        ]

    def apply_hardware_effect(self, effect_id: str, colors: list[RGB] | None = None, speed: int = 2, direction: int = 1) -> None:
        colors = [c for c in (colors or []) if c is not None]
        with self.lock:
            if effect_id == "off":
                self._effect(EFFECT_NONE, 0x06)
            elif effect_id == "static":
                c = colors[0] if colors else RGB(255, 255, 255)
                self._effect(EFFECT_STATIC, 0x09, _colors_args([c]))
            elif effect_id == "breathing":
                cs = colors[:2] or [RGB(0, 255, 0)]
                extra = _colors_args(cs)
                extra[3] = len(cs)
                self._effect(EFFECT_BREATHING, 0x09 if len(cs) == 1 else 0x0C, extra)
            elif effect_id == "breathing_random":
                self._effect(EFFECT_BREATHING, 0x06)
            elif effect_id == "spectrum":
                self._effect(EFFECT_SPECTRUM, 0x06)
            elif effect_id == "wave":
                d = 0x02 if direction == 2 else 0x01
                self._effect(EFFECT_WAVE, 0x06, {3: d, 4: 0x28})
            elif effect_id == "reactive":
                c = colors[0] if colors else RGB(0, 255, 0)
                extra = _colors_args([c])
                extra[4] = max(1, min(4, speed))
                self._effect(EFFECT_REACTIVE, 0x09, extra)
            elif effect_id == "starlight":
                s = max(1, min(3, speed))
                if not colors:
                    self._effect(EFFECT_STARLIGHT, 0x06, {4: s})
                else:
                    cs = colors[:2]
                    extra = _colors_args(cs)
                    extra[4] = s
                    self._effect(EFFECT_STARLIGHT, 0x09 if len(cs) == 1 else 0x0C, extra)
            else:
                raise ValueError(f"efeito desconhecido: {effect_id}")

    def set_brightness(self, value: float) -> bool:
        level = round(max(0.0, min(1.0, value)) * 255)
        with self.lock:
            self._send(CMD_CLASS_EXT_MATRIX, CMD_BRIGHTNESS, bytes((VARSTORE, BACKLIGHT_LED, level)))
        return True


def match(info: HidInfo) -> RazerModel | None:
    """Retorna o modelo se ``info`` for a interface de controle de um teclado suportado."""
    if info.vendor_id != RAZER_VID:
        return None
    model = MODELS.get(info.product_id)
    if model is None or info.interface_number != model.interface:
        return None
    # No Windows/macOS cada interface expõe várias coleções; escolhemos a certa.
    # No Linux (hidraw) usage_page costuma vir 0 — aceitamos nesse caso.
    if info.usage_page and (info.usage_page, info.usage) != (model.usage_page, model.usage):
        return None
    return model
