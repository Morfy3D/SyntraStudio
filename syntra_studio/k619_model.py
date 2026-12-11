"""Luz do Redragon Horus K619 RGB: layout, modos e rascunho (sem Qt, sem USB).

O rascunho guarda o que a pessoa escolheu e desenha uma APROXIMAÇÃO na tela. Desde 11/12/2026 o modo, o brilho, a velocidade e a cor
(``k619_proto.py``, decifrado e conferido com uma leitura real do teclado) podem ser gravados na memória do teclado, só pelo botão
"Gravar no teclado". O modo Personalizado (cor por tecla) também: as cores vão nas páginas CC/D0 (decifradas só do disassembly,
sem leitura de volta) e o teclado passa para o modo 21.

* Os 22 modos e a ordem vêm do ``text.xml`` (Portuguese) do software oficial K619-RGB v1.6.6.
* O desenho do teclado (ANSI, como na imagem enviada pelo usuário: G1-G5 e M1-M4/MR redondos, Enter largo, numérico, botões de mídia,
  indicadores e roda de volume) segue essa imagem e o ``skins/keyimg.png`` do software oficial. As posições são em "unidades de tecla".
* A animação dos modos 1-18 reaproveita a prévia do Ucal Pro (``ucal_preview``), porque os nomes e a ordem são os
  mesmos; é só uma aproximação visual, não a coreografia real do firmware. Colisão e Perfeito não têm desenho próprio.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from . import k619_proto as proto
from .color import BLACK, RGB
from .devices.base import Zone

FILE = "k619-luz.json"
DEFAULT_COLOR = "#a98bff"

# (id, nome). Mesma ordem do software oficial.
MODES: list[tuple[int, str]] = [
    (1, "Fixo"), (2, "Respiração"), (3, "Arco-íris"), (4, "Piscante"), (5, "Pingos de chuva"),
    (6, "Roda de arco-íris"), (7, "Ondas brilhantes"), (8, "Estrelas cintilantes"), (9, "Sombra oculta"),
    (10, "Cobra inversa"), (11, "Fluxo neon"), (12, "Reação"), (13, "Onda senoidal"), (14, "Varredura lateral"),
    (15, "Moinho girando"), (16, "Cachoeira colorida"), (17, "Florescer"), (18, "Furacão"), (19, "Colisão"),
    (20, "Perfeito"), (21, "Personalizado"), (22, "Desligado"),
]
MODE_NAME = dict(MODES)
CUSTOM, OFF = 21, 22
# O que o software oficial permite em cada modo (``LedOptN`` do ``Cfg.ini``, ver ``k619_proto.MODE_OPTS``): velocidade, cor e
# colorido. Nenhum modo do K619 tem controle de direção, então ``DIRECTIONAL`` fica vazio.
NO_SPEED = {m for m, o in proto.MODE_OPTS.items() if not o.speed}
NO_COLOR = {m for m, o in proto.MODE_OPTS.items() if not (o.color or o.multi)}
RAINBOW_ONLY = NO_COLOR - {CUSTOM, OFF}   # sempre arco-íris: Arco-íris, Roda de arco-íris, Moinho, Cachoeira, Florescer
DIRECTIONAL: set[int] = set()


def _row(y, start, keys):
    """keys: nome ou (nome, largura[, altura]) ou ("+", espaço)."""
    out, x = [], start
    for k in keys:
        name, w, h = (k, 1, 1) if isinstance(k, str) else (k + (1,))[:3] if len(k) == 2 else k
        if name != "+":
            out.append((name, x, y, w, h))
        x += w
    return out


# Desenho conferido com a imagem do teclado enviada pelo usuário (ANSI, 22,7 x 7,35 "unidades de tecla" de ~46 px):
# G1-G5 e M1-M4/MR são botões REDONDOS com anel aceso (entram como teclas pintáveis); os 4 botões redondos de mídia
# (volume/mudo, anterior, play, próxima), os 4 indicadores, a roda de volume e a plaqueta REDRAGON não têm anel e ficam só
# no desenho (``DECOR``). Se no teclado real G/M não acenderem, é só tirar de ``ROUND`` e ``GEOMETRY``.
ROUND = {f"G{i}" for i in range(1, 6)} | {"M1", "M2", "M3", "M4", "MR"}
SUB = {"1": "BT1", "2": "BT2", "3": "BT3", "4": "2.4G", "5": "USB", "Up Arrow": "W", "Left Arrow": "A",
       "Down Arrow": "S", "Right Arrow": "D"}
NUM_SUB = {"Num 7": "Home", "Num 8": "↑", "Num 9": "PgUp", "Num 4": "←", "Num 6": "→", "Num 1": "End", "Num 2": "↓",
           "Num 3": "PgDn", "Num 0": "Ins", "Num .": "Del"}
NAV = 15.37   # onde começa o bloco de navegação (Ins/Home/PgUp)
NUM = 18.72   # onde começa o teclado numérico


def _k(name, x, y, w=1.0, h=1.0):
    return (name, round(x, 3), y, w, h)


def _seq(names, x, y, w=1.0):
    return [_k(n, x + i * w, y) for i, n in enumerate(names)]


Y_F, Y_1, Y_T, Y_C, Y_S, Y_B = 1.05, 2.15, 3.2, 4.25, 5.3, 6.35
_G = [_k(f"G{i + 1}", 1.34 + 0.97 * i - 0.39, 0.04, 0.78, 0.78) for i in range(5)]
_M = [_k(n, 13.28 + 0.97 * i - 0.39, 0.04, 0.78, 0.78) for i, n in enumerate(["M1", "M2", "M3", "M4", "MR"])]
GEOMETRY = [
    _G + _M,
    [_k("Escape", 0, Y_F)] + _seq(["F1", "F2", "F3", "F4"], 1.85, Y_F) + _seq(["F5", "F6", "F7", "F8"], 6.3, Y_F)
    + _seq(["F9", "F10", "F11", "F12"], 10.85, Y_F) + _seq(["PrtSc", "Scroll Lock", "Pause"], NAV, Y_F),
    _seq(["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="], 0, Y_1) + [_k("Backspace", 13, Y_1, 2)]
    + _seq(["Insert", "Home", "Page Up"], NAV, Y_1) + _seq(["Num Lock", "Num /", "Num *", "Num -"], NUM, Y_1),
    [_k("Tab", 0, Y_T, 1.5)] + _seq(["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]"], 1.5, Y_T)
    + [_k("\\", 13.5, Y_T, 1.5)] + _seq(["Delete", "End", "Page Down"], NAV, Y_T)
    + _seq(["Num 7", "Num 8", "Num 9"], NUM, Y_T) + [_k("Num +", NUM + 3, Y_T, 1, 2)],
    [_k("Caps Lock", 0, Y_C, 1.75)] + _seq(["A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'"], 1.75, Y_C)
    + [_k("Enter", 12.75, Y_C, 2.25)] + _seq(["Num 4", "Num 5", "Num 6"], NUM, Y_C),
    [_k("Left Shift", 0, Y_S, 2.25)] + _seq(["Z", "X", "C", "V", "B", "N", "M", ",", ".", "/"], 2.25, Y_S)
    + [_k("Right Shift", 12.25, Y_S, 2.75), _k("Up Arrow", NAV + 1, Y_S)]
    + _seq(["Num 1", "Num 2", "Num 3"], NUM, Y_S) + [_k("Num Enter", NUM + 3, Y_S, 1, 2)],
    [_k("Left Control", 0, Y_B, 1.25), _k("Left Windows", 1.25, Y_B, 1.25), _k("Left Alt", 2.5, Y_B, 1.25),
     _k("Space", 3.75, Y_B, 6.25), _k("Right Alt", 10, Y_B, 1.25), _k("Fn", 11.25, Y_B, 1.25),
     _k("Menu", 12.5, Y_B, 1.25), _k("Right Control", 13.75, Y_B, 1.25)]
    + _seq(["Left Arrow", "Down Arrow", "Right Arrow"], NAV, Y_B) + [_k("Num 0", NUM, Y_B, 2), _k("Num .", NUM + 2, Y_B)],
]
# Só desenho (sem LED): (tipo, x, y, largura, altura, texto) em unidades de tecla.
DECOR = [("plate", 8.47, 0.15, 1.55, 0.6, "REDRAGON"), ("wheel", 20.2, 0.0, 1.9, 0.72, "")] \
    + [("dot", 18.19 + 0.52 * i - 0.1, 0.28, 0.2, 0.2, t) for i, t in enumerate(["1", "A", "•", "M"])] \
    + [("round", 19.14 + 0.97 * i - 0.37, 1.18, 0.74, 0.74, t) for i, t in enumerate(["Vol", "⏮", "⏯", "⏭"])]
SHORT = {"Escape": "Esc", "Insert": "Ins", "Delete": "Del", "Backspace": "Bksp", "Page Up": "PgUp", "Page Down": "PgDn",
         "Caps Lock": "Caps", "Left Shift": "Shift", "Right Shift": "Shift", "Left Control": "Ctrl",
         "Right Control": "Ctrl", "Left Windows": "Win", "Left Alt": "Alt", "Right Alt": "Alt", "Up Arrow": "↑",
         "Down Arrow": "↓", "Left Arrow": "←", "Right Arrow": "→", "Space": "", "Scroll Lock": "ScrLk",
         "Num Lock": "Num", "Num Enter": "Enter", "Menu": "☰", "`": "~\n`", "\\": "\\ |"}
for _n in range(10):
    SHORT[f"Num {_n}"] = str(_n)
SHORT.update({"Num /": "/", "Num *": "*", "Num -": "-", "Num +": "+", "Num .": "."})


def _label(key: str) -> str:
    base = SHORT.get(key, key)
    sub = SUB.get(key) or NUM_SUB.get(key)
    return f"{base}\n{sub}" if sub and not key.endswith("Arrow") else base


def layout_zone() -> Zone:
    """Zona do teclado inteiro (uma célula por tecla, em grade de linhas x colunas só para o índice)."""
    cols = max(len(r) for r in GEOMETRY)
    keys, geo = [], []
    for r in GEOMETRY:
        for i in range(cols):
            k = r[i] if i < len(r) else None
            keys.append(k[0] if k else "")
            geo.append(tuple(k[1:]) if k else None)
    labels = [_label(k) if k else "" for k in keys]
    z = Zone("Teclado", len(keys), (len(GEOMETRY), cols), labels, keys, geo)
    z.decor = list(DECOR)  # type: ignore[attr-defined]  # só no desenho, sem LED
    z.round = set(ROUND)   # type: ignore[attr-defined]  # teclas desenhadas como círculo
    return z


def key_names() -> list[str]:
    return [k[0] for r in GEOMETRY for k in r]


# --------------------------------------------------------------------------- rascunho
def _hex(value, default: str) -> str:
    try:
        return RGB.from_hex(str(value)).to_hex()
    except (ValueError, TypeError):
        return default


def _unit(value, default: float) -> float:
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return default


@dataclass
class Draft:
    mode: int = 1
    brightness: float = 1.0
    speed: float = 0.5
    direction: str = "right"
    color: str = DEFAULT_COLOR
    multicolor: bool = False
    keys: dict[str, str] = field(default_factory=dict)  # nome da tecla -> "#rrggbb" (só vale no modo Personalizado)
    mode_colors: dict[int, str] = field(default_factory=dict)  # modo -> cor já enviada para a paleta do teclado ("#rrggbb")

    @classmethod
    def from_dict(cls, raw) -> "Draft":
        raw = raw if isinstance(raw, dict) else {}
        valid = set(key_names())
        keys = {k: _hex(v, "#000000") for k, v in (raw.get("keys") or {}).items() if k in valid} \
            if isinstance(raw.get("keys"), dict) else {}
        mode = raw.get("mode")
        sent = raw.get("mode_colors") if isinstance(raw.get("mode_colors"), dict) else {}
        mode_colors = {int(k): _hex(v, "#000000") for k, v in sent.items()
                       if str(k).isdigit() and int(k) in MODE_NAME and int(k) not in (CUSTOM, OFF)}
        return cls(mode=mode if mode in MODE_NAME else 1, brightness=_unit(raw.get("brightness"), 1.0),
                   speed=_unit(raw.get("speed"), 0.5), direction="left" if raw.get("direction") == "left" else "right",
                   color=_hex(raw.get("color"), DEFAULT_COLOR), multicolor=bool(raw.get("multicolor", False)), keys=keys,
                   mode_colors=mode_colors)

    def to_dict(self) -> dict:
        return {"mode": self.mode, "brightness": round(self.brightness, 3), "speed": round(self.speed, 3),
                "direction": self.direction, "color": self.color, "multicolor": self.multicolor, "keys": dict(self.keys),
                "mode_colors": {str(k): v for k, v in sorted(self.mode_colors.items())}}


def path() -> Path:
    return config.config_dir() / FILE


def load(file: Path | None = None) -> Draft:
    try:
        return Draft.from_dict(json.loads((file or path()).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return Draft()


def save(draft: Draft, file: Path | None = None) -> None:
    target = file or path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(draft.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(target)


# --------------------------------------------------------------------------- prévia
def mirror_map(zone: Zone) -> list[int]:
    """Para cada LED, o índice do LED espelhado na mesma fileira (esquerda <-> direita), para inverter a direção."""
    geo = zone.geometry or []
    width = max((g[0] + g[2] for g in geo if g), default=1.0)
    out = list(range(zone.led_count))
    for i, g in enumerate(geo):
        if not g:
            continue
        cx = width - (g[0] + g[2] / 2)
        best = min((j for j, h in enumerate(geo) if h and abs(h[1] - g[1]) < 0.01),
                   key=lambda j: abs(geo[j][0] + geo[j][2] / 2 - cx), default=i)
        out[i] = best
    return out


def preview(draft: Draft, zone: Zone, t: float, mirror: list[int] | None = None) -> list[RGB]:
    """Cor de cada LED na tela (aproximação). ``mirror`` inverte a direção dos modos que andam para um lado."""
    n = zone.led_count
    if draft.mode == OFF:
        return [BLACK] * n
    if draft.mode == CUSTOM:
        # no Personalizado o teclado mostra exatamente a cor pintada em cada tecla (não há par de brilho/velocidade do modo 21)
        out = [BLACK] * n
        for i, k in enumerate(zone.keys):
            if k and k in draft.keys:
                out[i] = RGB.from_hex(draft.keys[k])
        return out
    from .gui.ucal_preview import native_preview  # só cálculo, sem Qt

    look = look_for(draft)
    effect = draft.mode if draft.mode <= 18 else 1  # Colisão/Perfeito: sem desenho próprio, cor escolhida parada
    # velocidade e brilho como o teclado os guarda (4 e 10 níveis), para a prévia mostrar o que será gravado
    speed = proto.speed_value(look.speed)
    bright = proto.bright_value(look.bright)
    cells = native_preview(effect, zone, t, preview_palette(draft), look.color, 0.4 + 1.6 * speed, max(0.05, bright))
    if mirror and draft.direction == "left" and draft.mode in DIRECTIONAL:
        cells = [cells[j] for j in mirror]
    return cells


# --------------------------------------------------------------------------- gravação (a tradução fica em k619_proto)
def writable(draft: Draft) -> bool:
    """Todos os 22 modos podem ser gravados (o Personalizado grava a imagem por tecla)."""
    return draft.mode in MODE_NAME


def custom_colors(draft: Draft) -> dict[str, tuple[int, int, int]]:
    """As cores pintadas que têm LED conhecido (G1-G5 e M1-M4/MR ficam de fora), prontas para ``k619_proto.custom_table``."""
    return {k: _rgb(c) for k, c in draft.keys.items() if k in proto.KEY_SLOTS and c.lower() != "#000000"}


def skipped_keys(draft: Draft) -> list[str]:
    """Teclas pintadas que o software oficial não mapeia (não são gravadas)."""
    return sorted(k for k, c in draft.keys.items() if k not in proto.KEY_SLOTS and c.lower() != "#000000")


def look_for(draft: Draft) -> proto.Look:
    """O visual do rascunho no formato do teclado: velocidade 1-4, brilho 0-9, cor = posição 0 da paleta ou colorido (7)."""
    opt = proto.MODE_OPTS.get(draft.mode)
    multi = bool(opt and opt.multi and (draft.multicolor or not opt.color))
    return proto.Look(speed=proto.speed_level(draft.speed), bright=proto.bright_level(draft.brightness),
                      color=proto.MULTI if multi else 0)


def preview_palette(draft: Draft) -> list[RGB]:
    """As 7 cores que o teclado vai usar no modo: a paleta de fábrica do software oficial, com a posição 0 trocada pela cor
    escolhida (uma cor só) ou pela que já foi enviada para o modo (colorido). É o mesmo que ``palette_for`` grava."""
    pal = [RGB(*c) for c in proto.DEFAULT_PALETTE]
    sent = palette_for(draft).get(draft.mode)
    if sent is not None:
        pal[0] = RGB(*sent)
    return pal


def palette_for(draft: Draft) -> dict[int, tuple[int, int, int]]:
    """Cores escolhidas por modo que vão para a paleta C8: as já enviadas antes mais a do modo atual (se usa uma cor só)."""
    out = {m: _rgb(c) for m, c in draft.mode_colors.items()}
    opt = proto.MODE_OPTS.get(draft.mode)
    if opt and opt.color and not look_for(draft).color == proto.MULTI:
        out[draft.mode] = _rgb(draft.color)
    return out


def _rgb(hex_color: str) -> tuple[int, int, int]:
    c = RGB.from_hex(hex_color)
    return (c.r, c.g, c.b)


def remember_sent_color(draft: Draft) -> None:
    """Depois de gravar com sucesso: guarda a cor que ficou na paleta do modo (para reenviar nas próximas gravações)."""
    opt = proto.MODE_OPTS.get(draft.mode)
    if opt and opt.color and look_for(draft).color != proto.MULTI:
        draft.mode_colors[draft.mode] = draft.color


def adopt(draft: Draft, data: bytes) -> bool:
    """Passa para o rascunho o que o teclado guarda (modo, velocidade, brilho e cor). Devolve se entendeu o bloco."""
    try:
        proto.validate(data)
    except proto.ProtocolError:
        return False
    mode = proto.mode_of(data)
    if mode is None:
        return False
    draft.mode = mode
    look = proto.read_look(data, mode)
    if look is None:
        return True
    opt = proto.MODE_OPTS[mode]
    if opt.light:
        draft.brightness = proto.bright_value(look.bright)
    if opt.speed:
        draft.speed = proto.speed_value(look.speed)
    if opt.color or opt.multi:
        draft.multicolor = look.color == proto.MULTI
        if look.color == 0 and mode in draft.mode_colors:
            draft.color = draft.mode_colors[mode]
        elif 0 <= look.color < proto.PAL_SLOTS:
            r, g, b = proto.DEFAULT_PALETTE[look.color]
            draft.color = RGB(r, g, b).to_hex()
    return True
