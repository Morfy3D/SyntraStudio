"""Luz do Redragon Horus K619 RGB: layout, modos e rascunho (sem Qt, sem USB).

**Tudo aqui é rascunho.** O formato dos blocos de configuração do teclado ainda não foi decifrado (ver
``docs/hardware/redragon-k619.md``), então nada daqui é enviado ao aparelho: o modelo só guarda o que a pessoa
escolheu e desenha uma APROXIMAÇÃO na tela. Quando o formato for confirmado com uma leitura real, a gravação entra
com lista branca, releitura e backup.

* Os 22 modos e a ordem vêm do ``text.xml`` (Portuguese) do software oficial K619-RGB v1.6.6.
* O desenho do teclado (ABNT2, 106 teclas com LED; G1-G5, M1-M5 e as teclas de mídia só aparecem no desenho) segue a imagem ``skins/keyimg.png`` do
  mesmo software e a foto do aparelho. As posições são em "unidades de tecla".
* A animação dos modos 1-18 reaproveita a prévia do Ucal Pro (``ucal_preview``), porque os nomes e a ordem são os
  mesmos; é só uma aproximação visual, não a coreografia real do firmware. Colisão e Perfeito não têm desenho próprio.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import config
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
# HIPÓTESES, não confirmadas no K619: quais modos aceitam cor/velocidade/direção. Vieram do Ucal Pro (mesma família de
# firmware, mesmos nomes e ordem) e do desenho dos modos; só servem para ligar/desligar controles na tela.
# Modos sem escolha de cor no software do fabricante (sempre arco-íris), como no Ucal Pro.
RAINBOW_ONLY = {3, 15, 16, 17}
NO_SPEED = {1, CUSTOM, OFF}
NO_COLOR = RAINBOW_ONLY | {CUSTOM, OFF}
# Modos que andam para um lado (HIPÓTESE: o software oficial tem controle de direção, mas não se sabe em quais modos vale).
DIRECTIONAL = {7, 10, 11, 13, 14}


def _row(y, start, keys):
    """keys: nome ou (nome, largura[, altura]) ou ("+", espaço)."""
    out, x = [], start
    for k in keys:
        name, w, h = (k, 1, 1) if isinstance(k, str) else (k + (1,))[:3] if len(k) == 2 else k
        if name != "+":
            out.append((name, x, y, w, h))
        x += w
    return out


# G1-G5, M1-M5 e as 3 teclas de mídia são botões redondos sem LED: nenhuma lista de teclas acesas do software oficial
# (``ET/*.txt``, ``Cartoon/*.txt``) os cita e a foto não mostra brilho neles. Ficam só no desenho (não pintáveis).
UNLIT = ([(0.5 + 1.1 * i, 0.0, 1.0, 0.8) for i in range(5)] + [(12.6 + 1.1 * i, 0.0, 1.0, 0.8) for i in range(5)]
         + [(18.5 + i, 1.1, 1.0, 1.0) for i in range(3)])

GEOMETRY = [
    _row(1.1, 0, ["Escape", ("+", 1), "F1", "F2", "F3", "F4", ("+", .5), "F5", "F6", "F7", "F8", ("+", .5),
                  "F9", "F10", "F11", "F12", ("+", .25), "PrtSc", "Scroll Lock", "Pause"]),
    _row(2.35, 0, ["'", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", ("Backspace", 2),
                   ("+", .25), "Insert", "Home", "Page Up", ("+", .25), "Num Lock", "Num /", "Num *", "Num -"]),
    _row(3.35, 0, [("Tab", 1.5), "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "´", "[",
                   ("+", .25), ("Enter", 1.25, 2), ("+", .25), "Delete", "End", "Page Down", ("+", .25),
                   "Num 7", "Num 8", "Num 9", ("Num +", 1, 2)]),
    _row(4.35, 0, [("Caps Lock", 1.75), "A", "S", "D", "F", "G", "H", "J", "K", "L", "Ç", "~", "]",
                   ("+", 4.75), "Num 4", "Num 5", "Num 6"]),
    _row(5.35, 0, [("Left Shift", 1.25), "\\", "Z", "X", "C", "V", "B", "N", "M", ",", ".", ";", "/",
                   ("Right Shift", 1.75), ("+", 1.25), "Up Arrow", ("+", 1.25), "Num 1", "Num 2", "Num 3", ("Num Enter", 1, 2)]),
    _row(6.35, 0, [("Left Control", 1.25), ("Left Windows", 1.25), ("Left Alt", 1.25), ("Space", 6.25),
                   ("Right Alt", 1.25), ("Fn", 1.25), ("Menu", 1.25), ("Right Control", 1.25), ("+", .25), "Left Arrow", "Down Arrow", "Right Arrow",
                   ("+", .25), ("Num 0", 2), "Num ."]),
]
SHORT = {"Escape": "Esc", "Insert": "Ins", "Delete": "Del", "Backspace": "Bksp", "Page Up": "PgUp", "Page Down": "PgDn",
         "Caps Lock": "Caps", "Left Shift": "Shift", "Right Shift": "Shift", "Left Control": "Ctrl", "Right Control": "Ctrl",
         "Left Windows": "Win", "Left Alt": "Alt", "Right Alt": "AltGr", "Up Arrow": "↑", "Down Arrow": "↓",
         "Left Arrow": "←", "Right Arrow": "→", "Space": "", "Scroll Lock": "ScrLk", "Num Lock": "Num",
         "Num Enter": "Ent", "Menu": "☰"}
for _n in range(10):
    SHORT[f"Num {_n}"] = str(_n)
SHORT.update({"Num /": "/", "Num *": "*", "Num -": "-", "Num +": "+", "Num .": "."})


def layout_zone() -> Zone:
    """Zona do teclado inteiro (uma célula por tecla, em grade de linhas x colunas só para o índice)."""
    cols = max(len(r) for r in GEOMETRY)
    keys, geo = [], []
    for r in GEOMETRY:
        for i in range(cols):
            k = r[i] if i < len(r) else None
            keys.append(k[0] if k else "")
            geo.append(tuple(k[1:]) if k else None)
    labels = [SHORT.get(k, k) for k in keys]
    z = Zone("Teclado", len(keys), (len(GEOMETRY), cols), labels, keys, geo)
    z.knobs = list(UNLIT)  # type: ignore[attr-defined]  # só no desenho, sem LED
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

    @classmethod
    def from_dict(cls, raw) -> "Draft":
        raw = raw if isinstance(raw, dict) else {}
        valid = set(key_names())
        keys = {k: _hex(v, "#000000") for k, v in (raw.get("keys") or {}).items() if k in valid} \
            if isinstance(raw.get("keys"), dict) else {}
        mode = raw.get("mode")
        return cls(mode=mode if mode in MODE_NAME else 1, brightness=_unit(raw.get("brightness"), 1.0),
                   speed=_unit(raw.get("speed"), 0.5), direction="left" if raw.get("direction") == "left" else "right",
                   color=_hex(raw.get("color"), DEFAULT_COLOR), multicolor=bool(raw.get("multicolor", False)), keys=keys)

    def to_dict(self) -> dict:
        return {"mode": self.mode, "brightness": round(self.brightness, 3), "speed": round(self.speed, 3),
                "direction": self.direction, "color": self.color, "multicolor": self.multicolor, "keys": dict(self.keys)}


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
        out = [BLACK] * n
        for i, k in enumerate(zone.keys):
            if k and k in draft.keys:
                out[i] = RGB.from_hex(draft.keys[k]).scaled(draft.brightness)
        return out
    from .gui.ucal_preview import native_preview  # só cálculo, sem Qt

    color = RGB.from_hex(draft.color)
    effect = draft.mode if draft.mode <= 18 else 1  # Colisão/Perfeito: sem desenho próprio, cor escolhida parada
    cells = native_preview(effect, zone, t, [color], 7 if draft.multicolor else 0,
                           0.4 + 1.6 * draft.speed, max(0.05, draft.brightness))
    if mirror and draft.direction == "left" and draft.mode in DIRECTIONAL:
        cells = [cells[j] for j in mirror]
    return cells
