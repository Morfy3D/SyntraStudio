"""Protocolo dos controles: leitura dos botões e comandos do DualSense (sem tocar em hardware).

Tudo aqui é puro (bytes entram, estado/bytes saem) para dar para testar sem controle conectado.
A parte que fala com o Windows (HID e XInput) fica em ``gamepad_win``; a que junta tudo em ``gamepads``.

Referências públicas: driver hid-playstation do Linux (formato dos relatórios do DualSense) e a
documentação da comunidade dos efeitos de gatilho (modos 0x21/0x25/0x26).
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field

SONY = 0x054C
DUALSENSE_PIDS = {0x0CE6: "DualSense", 0x0DF2: "DualSense Edge"}
DS4_PIDS = {0x05C4: "DualShock 4", 0x09CC: "DualShock 4", 0x0BA0: "DualShock 4 (adaptador)"}

# Marca pelo VID USB (controles no modo Xbox aparecem todos como "Controller (XBOX 360 For Windows)")
BRANDS = {
    0x045E: "Xbox", 0x3537: "GameSir", 0x2DC8: "8BitDo", 0x0E6F: "PDP", 0x24C6: "PowerA", 0x20D6: "PowerA",
    0x0F0D: "Hori", 0x046D: "Logitech", 0x1532: "Razer", 0x0738: "Mad Catz", 0x2563: "ShanWan",
    0x057E: "Nintendo", 0x2F24: "Flydigi", 0x04B4: "Flydigi", 0x1949: "EasySMX", 0x11C0: "Betop",
    0x0079: "DragonRise", 0x081F: "Genérico", 0x054C: "Sony", 0x28DE: "Valve", 0x2E24: "Hyperkin",
}
XBOX_PIDS = {
    0x028E: "Controle Xbox 360", 0x02D1: "Controle Xbox One", 0x02DD: "Controle Xbox One",
    0x02EA: "Controle Xbox One S", 0x02FD: "Controle Xbox One S", 0x0B12: "Controle Xbox Series X|S",
    0x0B13: "Controle Xbox Series X|S", 0x0B20: "Controle Xbox Series X|S", 0x0B00: "Xbox Elite Série 2",
    0x0B05: "Xbox Elite Série 2", 0x0B22: "Xbox Elite Série 2", 0x02E3: "Xbox Elite", 0x0B0A: "Adaptive Controller",
}

HAT = {0: "up", 1: "up right", 2: "right", 3: "down right", 4: "down", 5: "down left", 6: "left", 7: "up left"}


def brand_name(vid: int, pid: int, product: str = "") -> str:
    """Nome amigável de um controle pelo VID/PID (e pelo nome que o próprio aparelho informa)."""
    if vid == SONY and pid in DUALSENSE_PIDS:
        return DUALSENSE_PIDS[pid]
    if vid == SONY and pid in DS4_PIDS:
        return DS4_PIDS[pid]
    if vid == 0x045E:
        return XBOX_PIDS.get(pid, "Controle Xbox")
    brand = BRANDS.get(vid)
    generic = not product or "xbox 360 for windows" in product.lower() or product.lower() in ("controller", "gamepad")
    if brand and generic:
        return f"Controle {brand}"
    if product and not generic:
        return product if not brand or brand.lower() in product.lower() else f"{brand} {product}"
    return "Controle"


@dataclass
class PadState:
    """Estado de um controle num instante. Eixos de -1 a 1 (Y para baixo positivo), gatilhos de 0 a 1."""

    buttons: set[str] = field(default_factory=set)
    lx: float = 0.0
    ly: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    lt: float = 0.0
    rt: float = 0.0
    touch: tuple[float, float] | None = None  # 0-1 no touchpad do PlayStation
    battery: int | None = None                # %
    charging: bool = False
    # controles genéricos (DirectInput): botões numerados de 1 em diante e eixos crus
    raw_buttons: list[int] = field(default_factory=list)
    raw_axes: dict[str, float] = field(default_factory=dict)


def _axis(v: int) -> float:
    return max(-1.0, min(1.0, (v - 128) / 127.5))


def _hat(state: PadState, v: int) -> None:
    for part in HAT.get(v & 0x0F, "").split():
        state.buttons.add(part)


def _ps_buttons(state: PadState, b0: int, b1: int, b2: int, edge: bool = False) -> None:
    _hat(state, b0)
    for bit, name in ((4, "west"), (5, "south"), (6, "east"), (7, "north")):
        if b0 >> bit & 1:
            state.buttons.add(name)
    for bit, name in enumerate(("l1", "r1", "l2b", "r2b", "select", "start", "l3", "r3")):
        if b1 >> bit & 1:
            state.buttons.add(name)
    names = ["home", "touch", "mute"] + (["", "fn_l", "fn_r", "paddle_l", "paddle_r"] if edge else [])
    for bit, name in enumerate(names):
        if name and b2 >> bit & 1:
            state.buttons.add(name)


def parse_dualsense(report: bytes, edge: bool = False) -> PadState | None:
    """Relatório de entrada do DualSense: USB 0x01 (64 bytes), Bluetooth 0x31 (completo) ou 0x01 (simples)."""
    if not report:
        return None
    rid = report[0]
    if rid == 0x01 and len(report) >= 64:
        d = report[1:]
    elif rid == 0x31 and len(report) >= 55:
        d = report[2:]
    elif rid == 0x01 and len(report) >= 10:  # Bluetooth antes do modo completo
        s = PadState(lx=_axis(report[1]), ly=_axis(report[2]), rx=_axis(report[3]), ry=_axis(report[4]),
                     lt=report[8] / 255, rt=report[9] / 255)
        _ps_buttons(s, report[5], report[6], report[7], edge)
        return s
    else:
        return None
    s = PadState(lx=_axis(d[0]), ly=_axis(d[1]), rx=_axis(d[2]), ry=_axis(d[3]), lt=d[4] / 255, rt=d[5] / 255)
    _ps_buttons(s, d[7], d[8], d[9], edge)
    if not d[32] & 0x80:  # primeiro dedo no touchpad
        x = d[33] | (d[34] & 0x0F) << 8
        y = d[34] >> 4 | d[35] << 4
        s.touch = (min(1.0, x / 1919), min(1.0, y / 1079))
    status = d[52]
    s.battery = min(100, (status & 0x0F) * 10 + 5) if (status >> 4) != 2 else 100
    s.charging = (status >> 4) in (1, 2)
    return s


def parse_ds4(report: bytes) -> PadState | None:
    """DualShock 4: USB 0x01 (64 bytes) ou Bluetooth 0x11 (mesmo formato com 2 bytes a mais no começo)."""
    if not report:
        return None
    if report[0] == 0x11 and len(report) >= 34:
        d = report[2:]
    elif report[0] == 0x01 and len(report) >= 32:
        d = report
    else:
        return None
    s = PadState(lx=_axis(d[1]), ly=_axis(d[2]), rx=_axis(d[3]), ry=_axis(d[4]), lt=d[8] / 255, rt=d[9] / 255)
    _ps_buttons(s, d[5], d[6], d[7] & 0x03)
    status = d[30]
    cable = bool(status & 0x10)
    level = status & 0x0F
    s.battery = min(100, level * 10 + 5) if cable else min(100, level * 10 + 10)
    s.charging = cable and level < 11
    return s


# --------------------------------------------------------------------------------------------- XInput
XINPUT_BITS = {
    0x0001: "up", 0x0002: "down", 0x0004: "left", 0x0008: "right", 0x0010: "start", 0x0020: "select",
    0x0040: "l3", 0x0080: "r3", 0x0100: "l1", 0x0200: "r1", 0x0400: "home", 0x1000: "south", 0x2000: "east",
    0x4000: "west", 0x8000: "north",
}
XINPUT_BATTERY = {0: 5, 1: 30, 2: 65, 3: 100}


def parse_xinput(buttons: int, lt: int, rt: int, lx: int, ly: int, rx: int, ry: int) -> PadState:
    def ax(v: float) -> float:
        return max(-1.0, min(1.0, v / 32767))

    s = PadState(lx=ax(lx), ly=ax(-ly), rx=ax(rx), ry=ax(-ry), lt=lt / 255, rt=rt / 255)
    s.buttons = {name for bit, name in XINPUT_BITS.items() if buttons & bit}
    s.buttons |= {"l2b"} if lt > 30 else set()
    s.buttons |= {"r2b"} if rt > 30 else set()
    return s


# --------------------------------------------------------------------------------------- DualSense: saída
PLAYER_LEDS = {0: 0x00, 1: 0x04, 2: 0x0A, 3: 0x15, 4: 0x1B, 5: 0x1F}

TRIGGER_PRESETS = {
    "game": "O jogo controla",
    "off": "Sem resistência",
    "resist": "Resistência",
    "weapon": "Gatilho de arma",
    "vibrate": "Vibração",
}


def trigger_effect(preset: str, strength: int = 5, start: int = 3, frequency: int = 30) -> bytes | None:
    """11 bytes do efeito de um gatilho. ``strength`` 1-8, ``start`` 0-9 (posição no curso), None = o jogo manda."""
    strength = max(1, min(8, int(strength)))
    start = max(0, min(9, int(start)))
    out = bytearray(11)
    if preset == "game":
        return None
    if preset == "off":
        out[0] = 0x05
    elif preset == "resist":
        active, forces = 0, 0
        for i in range(start, 10):
            active |= 1 << i
            forces |= (strength - 1) << (3 * i)
        out[0] = 0x21
        out[1:3] = active.to_bytes(2, "little")
        out[3:7] = forces.to_bytes(4, "little")
    elif preset == "weapon":
        s = max(2, min(7, start))
        zones = (1 << s) | (1 << min(8, s + 3))
        out[0] = 0x25
        out[1:3] = zones.to_bytes(2, "little")
        out[3] = strength - 1
    elif preset == "vibrate":
        active, amps = 0, 0
        for i in range(start, 10):
            active |= 1 << i
            amps |= (strength - 1) << (3 * i)
        out[0] = 0x26
        out[1:3] = active.to_bytes(2, "little")
        out[3:7] = amps.to_bytes(4, "little")
        out[9] = max(1, min(255, int(frequency)))
    else:
        return None
    return bytes(out)


@dataclass
class DualSenseOutput:
    """O que o Syntra manda para o DualSense. None = não mexe (fica com o jogo / com o que já estava)."""

    lightbar: tuple[int, int, int] | None = None
    player_leds: int | None = None   # 0-5 LEDs acesos
    mute_led: int | None = None      # 0 apagado, 1 aceso, 2 piscando
    left_trigger: bytes | None = None
    right_trigger: bytes | None = None
    rumble: tuple[int, int] | None = None  # (motor esquerdo/forte, direito/fraco) 0-255
    release_lightbar: bool = False   # primeiro envio: apaga a animação azul de quando liga


def _common(o: DualSenseOutput) -> bytearray:
    c = bytearray(47)
    if o.rumble is not None:
        c[0] |= 0x01 | 0x02
        c[3], c[2] = (max(0, min(255, v)) for v in o.rumble)
        c[38] |= 0x04  # vibração compatível nos firmwares novos
    if o.right_trigger is not None:
        c[0] |= 0x04
        c[10:21] = o.right_trigger[:11]
    if o.left_trigger is not None:
        c[0] |= 0x08
        c[21:32] = o.left_trigger[:11]
    if o.mute_led is not None:
        c[1] |= 0x01
        c[8] = max(0, min(2, o.mute_led))
    if o.lightbar is not None:
        c[1] |= 0x04
        c[44], c[45], c[46] = (max(0, min(255, int(v))) for v in o.lightbar)
    if o.player_leds is not None:
        c[1] |= 0x10
        c[43] = PLAYER_LEDS.get(max(0, min(5, o.player_leds)), 0) | 0x20  # 0x20: sem animação
        c[42] = 0x00  # brilho alto
    if o.release_lightbar:
        c[38] |= 0x02
        c[41] = 0x02
    return c


def dualsense_report(o: DualSenseOutput, bluetooth: bool, seq: int = 0) -> bytes:
    """Relatório de saída: USB 0x02 (48 bytes) ou Bluetooth 0x31 (78 bytes com CRC32 no fim)."""
    common = _common(o)
    if not bluetooth:
        return bytes([0x02]) + bytes(common)
    r = bytearray(78)
    r[0] = 0x31
    r[1] = (seq & 0x0F) << 4
    r[2] = 0x10
    r[3:3 + len(common)] = common
    crc = zlib.crc32(bytes([0xA2]) + bytes(r[:74])) & 0xFFFFFFFF
    r[74:78] = crc.to_bytes(4, "little")
    return bytes(r)


def check_bt_crc(report: bytes, seed: int = 0xA2) -> bool:
    """Confere o CRC32 dos 4 últimos bytes de um relatório Bluetooth (entrada usa seed 0xA1)."""
    if len(report) < 5:
        return False
    crc = zlib.crc32(bytes([seed]) + bytes(report[:-4])) & 0xFFFFFFFF
    return crc.to_bytes(4, "little") == bytes(report[-4:])


# ------------------------------------------------------------------------------------ correção de drift
def correct_stick(x: float, y: float, cal: dict | None) -> tuple[float, float]:
    """Centro calibrado + zona morta radial (com reescala, sem "degrau") + alcance máximo.

    ``cal``: {"cx", "cy"} centro medido em repouso, {"inner"} zona morta (0-0.5), {"outer"} alcance (0.5-1).
    """
    if not cal:
        return x, y
    x -= float(cal.get("cx", 0.0))
    y -= float(cal.get("cy", 0.0))
    inner = max(0.0, min(0.5, float(cal.get("inner", 0.0))))
    outer = max(inner + 0.05, min(1.0, float(cal.get("outer", 1.0))))
    mag = (x * x + y * y) ** 0.5
    if mag <= inner or mag == 0:
        return 0.0, 0.0
    scaled = min(1.0, (mag - inner) / (outer - inner))
    return x / mag * scaled, y / mag * scaled


def correct_trigger(v: float, deadzone: float) -> float:
    dz = max(0.0, min(0.5, float(deadzone or 0)))
    return 0.0 if v <= dz else min(1.0, (v - dz) / (1 - dz))


def apply_drift(state: PadState, cfg: dict | None) -> PadState:
    """Estado corrigido (cópia). ``cfg`` = {"l": cal, "r": cal, "lt": zona, "rt": zona}."""
    if not cfg:
        return state
    from dataclasses import replace

    lx, ly = correct_stick(state.lx, state.ly, cfg.get("l"))
    rx, ry = correct_stick(state.rx, state.ry, cfg.get("r"))
    return replace(state, buttons=set(state.buttons), lx=lx, ly=ly, rx=rx, ry=ry,
                   lt=correct_trigger(state.lt, cfg.get("lt", 0)), rt=correct_trigger(state.rt, cfg.get("rt", 0)))


def suggest_calibration(samples: list[tuple[float, float]]) -> dict:
    """Com o analógico solto: centro médio e a menor zona morta que cobre o tremor (com folga)."""
    if not samples:
        return {"cx": 0.0, "cy": 0.0, "inner": 0.05}
    cx = sum(s[0] for s in samples) / len(samples)
    cy = sum(s[1] for s in samples) / len(samples)
    noise = max(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 for x, y in samples)
    inner = round(max(0.03, min(0.35, noise * 1.5 + 0.03)), 2)
    return {"cx": round(cx, 4), "cy": round(cy, 4), "inner": inner}


def drift_amount(samples: list[tuple[float, float]]) -> float:
    """Quanto o analógico solto foge do centro (0-1): pior caso das amostras."""
    return max((((x * x + y * y) ** 0.5) for x, y in samples), default=0.0)


# ------------------------------------------------------------------------------------ controle virtual
XUSB_BITS = {name: bit for bit, name in XINPUT_BITS.items()}
DS4_BITS = {"west": 1 << 4, "south": 1 << 5, "east": 1 << 6, "north": 1 << 7, "l1": 1 << 8, "r1": 1 << 9,
            "l2b": 1 << 10, "r2b": 1 << 11, "select": 1 << 12, "start": 1 << 13, "l3": 1 << 14, "r3": 1 << 15}
_HAT_OF = {("up",): 0, ("right", "up"): 1, ("right",): 2, ("down", "right"): 3, ("down",): 4, ("down", "left"): 5,
           ("left",): 6, ("left", "up"): 7}


def _s16(v: float) -> int:
    return max(-32768, min(32767, int(round(v * 32767))))


def _u8(v: float) -> int:
    return max(0, min(255, int(round(v * 255))))


def to_xusb(s: PadState) -> tuple[int, int, int, int, int, int, int]:
    """(botões, LT, RT, LX, LY, RX, RY) no formato do XInput (Y para cima positivo)."""
    buttons = 0
    for name in s.buttons:
        buttons |= XUSB_BITS.get(name, 0)
    return buttons, _u8(s.lt), _u8(s.rt), _s16(s.lx), _s16(-s.ly), _s16(s.rx), _s16(-s.ry)


def to_ds4(s: PadState) -> tuple[int, int, int, int, int, int, int, int]:
    """(LX, LY, RX, RY, botões com hat, especiais, L2, R2) no formato do DualShock 4 (0-255, Y para baixo)."""
    def axis(v: float) -> int:
        return max(0, min(255, int(round(128 + v * 127.5))))

    hat = _HAT_OF.get(tuple(sorted(d for d in ("up", "down", "left", "right") if d in s.buttons)), 8)
    buttons = hat
    for name in s.buttons:
        buttons |= DS4_BITS.get(name, 0)
    special = (1 if "home" in s.buttons else 0) | (2 if "touch" in s.buttons else 0)
    return axis(s.lx), axis(s.ly), axis(s.rx), axis(s.ry), buttons, special, _u8(s.lt), _u8(s.rt)


def instance_id(hid_path: str) -> str:
    """Caminho de interface HID (hid#vid_..#..#{guid}) -> instance path do dispositivo (HID/VID_../..)."""
    p = hid_path.lstrip("/\\")
    if p[:1] in ("?", ".") and p[1:2] in ("/", "\\"):
        p = p[2:]
    parts = p.split("#")
    if len(parts) >= 3 and parts[-1].startswith("{"):
        parts = parts[:-1]
    return "\\".join(parts).upper()
