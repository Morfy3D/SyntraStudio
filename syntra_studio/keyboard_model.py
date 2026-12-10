"""Teclado genérico: combinações de teclas, macros e auto clique (sem Qt, sem Windows).

Tudo aqui é dado puro: nomes de tecla ↔ códigos virtuais do Windows (VK), a validação das combinações e a configuração
guardada em ``config.keyboard``. Quem fala com o Windows é ``keyboard_win`` (envio/estado) e ``hotkeys`` (atalhos globais).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MODS = ("Ctrl", "Shift", "Alt", "Win")  # ordem canônica de exibição
MOD_BITS = {"Alt": 0x1, "Ctrl": 0x2, "Shift": 0x4, "Win": 0x8}  # bits do RegisterHotKey
MOD_VKS = {"Ctrl": 0x11, "Shift": 0x10, "Alt": 0x12, "Win": 0x5B}
MOD_ALIASES = {"ctrl": "Ctrl", "control": "Ctrl", "shift": "Shift", "alt": "Alt", "win": "Win", "windows": "Win",
               "meta": "Win", "super": "Win"}


def _build_keys() -> dict[str, int]:
    keys: dict[str, int] = {c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"}
    keys.update({f"F{i}": 0x6F + i for i in range(1, 25)})
    keys.update({f"Num{i}": 0x60 + i for i in range(10)})
    keys.update({
        "Space": 0x20, "Tab": 0x09, "Enter": 0x0D, "Backspace": 0x08, "Esc": 0x1B, "Insert": 0x2D, "Delete": 0x2E,
        "Home": 0x24, "End": 0x23, "PgUp": 0x21, "PgDown": 0x22, "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28,
        "Pause": 0x13, "ScrollLock": 0x91, "PrtSc": 0x2C, "Num*": 0x6A, "Num+": 0x6B, "Num-": 0x6D, "Num.": 0x6E,
        "Num/": 0x6F, ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB,
        "\\": 0xDC, "]": 0xDD, "'": 0xDE,
    })
    return keys


KEYS: dict[str, int] = _build_keys()
VK_NAMES: dict[int, str] = {v: k for k, v in KEYS.items()}
_ALIASES = {"pageup": "PgUp", "pagedown": "PgDown", "page up": "PgUp", "page down": "PgDown", "return": "Enter",
            "escape": "Esc", "del": "Delete", "ins": "Insert", "print": "PrtSc", "printscreen": "PrtSc",
            "scroll lock": "ScrollLock", "scroll": "ScrollLock", "bksp": "Backspace", "spacebar": "Space"}
_LOOKUP = {k.lower(): k for k in KEYS} | _ALIASES

# Teclas que podem ser atalho sozinhas (sem Ctrl/Shift/Alt/Win): não atrapalham a digitação de ninguém.
SAFE_ALONE = frozenset({*(f"F{i}" for i in range(1, 25)), "Pause", "ScrollLock", "Insert", "Delete", "Home", "End",
                        "PgUp", "PgDown", "PrtSc", *(f"Num{i}" for i in range(10)), "Num*", "Num+", "Num-", "Num.",
                        "Num/"})

MACRO_KINDS = (("text", "Digitar um texto"), ("keys", "Apertar teclas"), ("open", "Abrir programa, arquivo ou site"))
CLICK_BUTTONS = (("left", "Esquerdo"), ("right", "Direito"), ("middle", "Do meio"))
INTERVAL_RANGE = (10, 60000)  # ms entre cliques
DELAY_RANGE = (0, 5000)       # ms entre os passos de um macro de teclas
TEXT_LIMIT = 2000
MACRO_LIMIT = 50


@dataclass(frozen=True)
class Combo:
    mods: tuple[str, ...]  # subconjunto de MODS, na ordem canônica
    key: str               # nome em KEYS

    @property
    def vk(self) -> int:
        return KEYS[self.key]

    @property
    def bits(self) -> int:
        return sum(MOD_BITS[m] for m in self.mods)

    @property
    def label(self) -> str:
        return "+".join([*self.mods, self.key])


def key_name(vk: int) -> str | None:
    return VK_NAMES.get(int(vk))


def parse_combo(text: str) -> Combo | None:
    """"ctrl+shift+f5" -> Combo(("Ctrl", "Shift"), "F5"). ``None`` se algo não for reconhecido."""
    raw = str(text or "").strip()
    if not raw:
        return None
    # "+" também é o nome de uma tecla do teclado numérico ("Num+"), por isso só separa em "+" que não faz parte dele
    parts = [p.strip() for p in re.split(r"(?<!Num)\+(?!$)", raw, flags=re.I) if p.strip()]
    if not parts:
        return None
    key = _LOOKUP.get(parts[-1].lower())
    if key is None:
        return None
    mods: set[str] = set()
    for part in parts[:-1]:
        mod = MOD_ALIASES.get(part.lower())
        if mod is None:
            return None
        mods.add(mod)
    return Combo(tuple(m for m in MODS if m in mods), key)


def combo_from_capture(mods: list[str] | set[str] | tuple[str, ...], vk: int) -> Combo | None:
    name = key_name(vk)
    if name is None:
        return None
    wanted = {MOD_ALIASES.get(m.lower(), m) for m in mods}
    return Combo(tuple(m for m in MODS if m in wanted), name)


def parse_sequence(text: str) -> list[Combo] | None:
    """"Ctrl+C Ctrl+V" -> duas combinações. ``None`` se alguma não for reconhecida ou se estiver vazio."""
    parts = str(text or "").split()
    seq = [parse_combo(p) for p in parts]
    return seq if seq and all(seq) else None  # type: ignore[return-value]


def validate_combo(combo: Combo | None) -> str:
    """Texto do problema ou "" quando a combinação serve como atalho global."""
    if combo is None:
        return "Combinação não reconhecida."
    if not combo.mods and combo.key not in SAFE_ALONE:
        return "Use Ctrl, Shift, Alt ou Win junto (sozinha só vale uma tecla F1–F24, Insert, Delete, Home, End, PgUp, PgDn, Pause…)."
    return ""


def clamp(value, lo_hi: tuple[int, int], default: int) -> int:
    try:
        return max(lo_hi[0], min(lo_hi[1], int(value)))
    except (TypeError, ValueError):
        return default


@dataclass
class Macro:
    id: str
    name: str = ""
    combo: str = ""          # "Ctrl+Shift+F5"
    kind: str = "text"       # "text" | "keys" | "open"
    value: str = ""          # texto a digitar / "Ctrl+C Ctrl+V" / caminho ou site
    delay_ms: int = 30       # entre as combinações do macro de teclas
    enabled: bool = True

    def problem(self) -> str:
        """Por que este macro não pode rodar (vazio = pode)."""
        if not self.value.strip():
            return "Falta dizer o que o macro faz."
        if self.kind == "keys" and parse_sequence(self.value) is None:
            return "Teclas não reconhecidas (ex.: Ctrl+C ou Ctrl+Shift+Esc)."
        return validate_combo(parse_combo(self.combo))

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "combo": self.combo, "kind": self.kind, "value": self.value,
                "delay_ms": self.delay_ms, "enabled": self.enabled}


@dataclass
class AutoClick:
    enabled: bool = False
    combo: str = "F6"
    interval_ms: int = 100
    button: str = "left"

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "combo": self.combo, "interval_ms": self.interval_ms, "button": self.button}


@dataclass
class KeyboardConfig:
    macros: list[Macro] = field(default_factory=list)
    autoclick: AutoClick = field(default_factory=AutoClick)

    @classmethod
    def from_dict(cls, raw) -> "KeyboardConfig":
        raw = raw if isinstance(raw, dict) else {}
        kinds = {k for k, _ in MACRO_KINDS}
        macros: list[Macro] = []
        seen: set[str] = set()
        for item in (raw.get("macros") if isinstance(raw.get("macros"), list) else [])[:MACRO_LIMIT]:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "")
            if not mid or mid in seen:
                mid = new_id(seen)
            seen.add(mid)
            combo = parse_combo(str(item.get("combo") or ""))
            macros.append(Macro(
                id=mid, name=str(item.get("name") or "")[:60], combo=combo.label if combo else "",
                kind=item.get("kind") if item.get("kind") in kinds else "text",
                value=str(item.get("value") or "")[:TEXT_LIMIT], delay_ms=clamp(item.get("delay_ms"), DELAY_RANGE, 30),
                enabled=bool(item.get("enabled", True))))
        ac = raw.get("autoclick") if isinstance(raw.get("autoclick"), dict) else {}
        combo = parse_combo(str(ac.get("combo") or "F6"))
        autoclick = AutoClick(
            enabled=bool(ac.get("enabled", False)), combo=combo.label if combo else "F6",
            interval_ms=clamp(ac.get("interval_ms"), INTERVAL_RANGE, 100),
            button=ac.get("button") if ac.get("button") in {k for k, _ in CLICK_BUTTONS} else "left")
        return cls(macros, autoclick)

    def to_dict(self) -> dict:
        return {"macros": [m.to_dict() for m in self.macros], "autoclick": self.autoclick.to_dict()}


def new_id(taken) -> str:
    n = 1
    while f"m{n}" in taken:
        n += 1
    return f"m{n}"


def bindings(cfg: KeyboardConfig) -> tuple[dict[str, Combo], dict[str, str]]:
    """Atalhos a registrar (id -> combinação) e os que não dá: (id -> motivo). Combinação repetida: vale a primeira."""
    wanted: list[tuple[str, str, str]] = []  # (id, combinação, nome mostrado)
    for m in cfg.macros:
        if m.enabled:
            wanted.append((f"macro:{m.id}", m.combo, m.name or f"macro {m.id}"))
    if cfg.autoclick.enabled:
        wanted.append(("autoclick", cfg.autoclick.combo, "o auto clique"))
    ok: dict[str, Combo] = {}
    bad: dict[str, str] = {}
    owner: dict[str, str] = {}
    macros = {f"macro:{m.id}": m for m in cfg.macros}
    for bid, text, shown in wanted:
        combo = parse_combo(text)
        problem = macros[bid].problem() if bid in macros else validate_combo(combo)
        if problem:
            bad[bid] = problem
            continue
        assert combo is not None
        if combo.label in owner:
            bad[bid] = f"Já usada por {owner[combo.label]}."
            continue
        owner[combo.label] = shown
        ok[bid] = combo
    return ok, bad
