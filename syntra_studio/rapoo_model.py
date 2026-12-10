"""Rapoo VT9 PRO: IDs USB, variantes e rascunho das funções do software oficial (sem Qt).

Origem dos dados: o instalador do "Rapoo Game Dev Driver" 1.6.29 (enviado pelo usuário em 10/12/2026) foi **só aberto e
lido, sem executar nada**. O programa traz, como recursos, um ``<modelo>DefaultConfig.json`` e um ``<modelo>Layout.json`` por
aparelho (valores abaixo copiados deles; ``docs/hardware/rapoo-vt9-pro.md`` guarda a tabela completa). O VID é ``24AE``.

**Nada daqui é enviado ao mouse.** O protocolo HID do software (HidD_SetFeature/GetFeature/SetOutputReport no executável)
ainda não foi decifrado, e o Syntra não grava palpite em aparelho. O rascunho fica no ``ui.json``
(``devices["periph:..."]["rapoo"]``).

Hipóteses que o software não confirma (marcadas na tela): a unidade e a faixa de ``sleepTime``, ``keyDownDelay``/
``keyUpDelay`` e ``sensorAngle`` (os JSONs só trazem o valor de fábrica), e a unidade do LOD fino (10–20).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

VID = "24AE"
NAME = "Rapoo VT9 PRO"


@dataclass(frozen=True)
class Variant:
    key: str
    label: str
    polling: tuple[int, ...]
    sleep: int        # valor de fábrica de ``sleepTime`` (unidade não confirmada)
    lod_index: int    # valor de fábrica de ``silentHeight``: 0 = 1 mm, 1 = 2 mm
    has_restore: bool


POLL_1K = (125, 250, 500, 1000)
VARIANTS: dict[str, Variant] = {
    "classic": Variant("classic", "VT9 PRO (1000 Hz)", POLL_1K, 30, 0, True),
    "4k": Variant("4k", "VT9 PRO 4K", POLL_1K + (2000, 4000), 30, 0, True),
    "mini": Variant("mini", "VT9 PRO Mini", POLL_1K, 30, 0, True),
    "hsdm": Variant("hsdm", "VT9 PRO HSDM (8000 Hz)", POLL_1K + (2000, 4000, 8000), 10, 1, True),
}

# PID (VID 24AE) -> (variante, conexão, observação). Vem dos ``DefaultConfig.json`` do software oficial (campo "pid").
# Vários PIDs também aparecem em outro modelo da Rapoo no mesmo software: o nome "VT9 PRO" é a suposição pelo que o usuário tem.
PIDS: dict[str, tuple[str, str, str]] = {
    "418A": ("classic", "cabo USB", "também é o PID do V300PRO no software da Rapoo"),
    "185A": ("classic", "receptor 2.4G", "também é o PID do receptor do V300PRO"),
    "1601": ("4k", "receptor 2.4G (4K)", "também é o PID do receptor do V300PRO 4K"),
    "4146": ("mini", "cabo USB", ""),
    "1616": ("mini", "receptor 2.4G", ""),
    "1861": ("mini", "receptor 2.4G", ""),
    "4400": ("hsdm", "cabo USB", "também é o PID do VT9 Air HSDM"),
    "1200": ("hsdm", "receptor 2.4G", "também é o PID do receptor do VT9 Air HSDM"),
    "4411": ("hsdm", "cabo USB (8K)", "o software chama de VT9 PRO 4K, mas lista até 8000 Hz"),
    "1211": ("hsdm", "receptor 2.4G (8K)", "o software chama de VT9 PRO 4K, mas lista até 8000 Hz"),
}


def known_usb() -> dict[tuple[str, str], tuple[str, str, str]]:
    """Entradas para ``inventory.KNOWN_USB``."""
    out = {}
    for pid, (var, conn, extra) in PIDS.items():
        note = f"ID do software oficial da Rapoo (DefaultConfig.json): {VARIANTS[var].label}, {conn}"
        out[(VID, pid)] = ("mouse", NAME, note + (f"; {extra}" if extra else ""))
    return out


def variant_for(ids: str) -> Variant:
    """Variante pelos IDs do card (``"24AE:1200, 24AE:4400"``); sem ID conhecido, a clássica."""
    for part in (ids or "").split(","):
        vid, _, pid = part.strip().upper().partition(":")
        if vid == VID and pid in PIDS:
            return VARIANTS[PIDS[pid][0]]
    return VARIANTS["classic"]


def connections(ids: str) -> list[str]:
    """Como cada ID do card se conecta, segundo a tabela do software oficial (ex.: "receptor 2.4G")."""
    out = []
    for part in (ids or "").split(","):
        vid, _, pid = part.strip().upper().partition(":")
        if vid == VID and pid in PIDS:
            out.append(f"{PIDS[pid][1]} ({VARIANTS[PIDS[pid][0]].label})")
    return out


# -- DPI ------------------------------------------------------------------------------------------------------
DPI_MIN, DPI_MAX, DPI_STEP = 50, 26000, 50
DPI_STAGES = 7
DEFAULT_DPI = (400, 800, 1200, 1600, 3200, 6400, 26000)   # valores de fábrica do DefaultConfig.json
LOD_FINE = (10, 20)                                        # "newMinValue"/"newMaxValue" (unidade presumida: 0,1 mm)
MAX_MACRO_BYTES = 2720                                     # "MaxMacroLenth"
# faixas presumidas (o software só informa o valor de fábrica): servem só para limitar a caixa do rascunho
SLEEP_RANGE, DELAY_RANGE, ANGLE_RANGE = (1, 255), (0, 31), (-30, 30)

# botões do mouse (campo "key" do Layout.json) e a função de fábrica (campo "funcIndex" do DefaultConfig.json)
BUTTONS = (
    (0, "Esquerdo", 9), (1, "Direito", 11), (2, "Meio (roda)", 10), (7, "Avançar", 12), (8, "Voltar", 13),
    (5, "DPI +", 39), (6, "DPI −", 40), (11, "Roda para cima", 37), (12, "Roda para baixo", 38), (13, "Botão DIY", 36),
)
# funções que o software oferece ("baseFunctions" + as da roda); o número é o funcIndex
FUNCTIONS = (
    (9, "Botão esquerdo"), (11, "Botão direito"), (10, "Botão do meio"), (12, "Avançar"), (13, "Voltar"),
    (26, "Botão sniper"), (27, "Botão de disparo"), (36, "Alternar DPI"), (39, "DPI +"), (40, "DPI −"),
    (41, "Trocar macro"), (37, "Roda para cima"), (38, "Roda para baixo"),
)
MACRO_FUNC = -1   # o botão dispara um macro do rascunho
COMBO_FUNC = -2   # o botão digita uma combinação de teclas ("Combination button setting" do software)
OFF_FUNC = -3     # "Disable button/key": o botão não faz nada
SPECIAL_FUNCS = (MACRO_FUNC, COMBO_FUNC, OFF_FUNC)
# modos de repetição, com os textos do software oficial: ciclos N vezes, clicar para ligar/desligar, repetir enquanto segura
REPEAT_MODES = (("once", "Uma vez"), ("times", "Repetir N vezes"), ("until_release", "Enquanto segurar o botão"),
                ("toggle", "Clique liga, outro clique desliga"))
DIY_BUTTON = 13   # botão de baixo do mouse (``isBack`` no Layout.json)
MAX_PROFILES = 10
MAX_EVENTS = 200
MAX_MACROS = 20


def _clamp(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def snap_dpi(v) -> int:
    n = _clamp(v, DPI_MIN, DPI_MAX, 800)
    return max(DPI_MIN, min(DPI_MAX, int(n / DPI_STEP + 0.5) * DPI_STEP))


def _func(v, default: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if n in SPECIAL_FUNCS or any(n == f for f, _ in FUNCTIONS) else default


@dataclass
class Stage:
    enabled: bool = True
    x: int = 800
    y: int = 800

    @classmethod
    def from_dict(cls, d, default: int) -> "Stage":
        d = d if isinstance(d, dict) else {}
        x = snap_dpi(d.get("x", default))
        return cls(bool(d.get("enabled", True)), x, snap_dpi(d.get("y", x)))


@dataclass
class Event:
    """Um passo do macro: apertar ou soltar uma tecla/botão, depois de ``delay`` ms."""
    key: str = "A"
    down: bool = True
    delay: int = 20

    @classmethod
    def from_dict(cls, d) -> "Event":
        d = d if isinstance(d, dict) else {}
        return cls(str(d.get("key") or "A")[:24], bool(d.get("down", True)), _clamp(d.get("delay"), 0, 60000, 20))


@dataclass
class Macro:
    name: str = "Macro"
    repeat: str = "once"
    times: int = 1
    events: list[Event] = field(default_factory=list)
    ignore_event_delay: bool = False   # "Ignore delay between events"
    ignore_cycle_delay: bool = False   # "Ignore delay between times"
    first_delay: int = 0               # "First delay" (ms)

    @classmethod
    def from_dict(cls, d) -> "Macro":
        d = d if isinstance(d, dict) else {}
        rep = str(d.get("repeat"))
        raw = d.get("events") if isinstance(d.get("events"), list) else []
        return cls(str(d.get("name") or "Macro")[:40], rep if any(rep == k for k, _ in REPEAT_MODES) else "once",
                   _clamp(d.get("times"), 1, 999, 1), [Event.from_dict(e) for e in raw[:MAX_EVENTS]],
                   bool(d.get("ignore_event_delay", False)), bool(d.get("ignore_cycle_delay", False)),
                   _clamp(d.get("first_delay"), 0, 60000, 0))


@dataclass
class Draft:
    dpi: list[Stage] = field(default_factory=lambda: [Stage(True, v, v) for v in DEFAULT_DPI])
    dpi_active: int = 3
    dpi_xy: bool = False       # "openDPIXY": X e Y separados
    polling: int = 1000
    lod_index: int = 0         # "silentHeight": 0 = 1 mm, 1 = 2 mm
    lod_fine_on: bool = False
    lod_fine: int = 10
    sleep: int = 30
    down_delay: int = 3
    up_delay: int = 3
    straight_line: bool = False
    corrugation: bool = False
    motion_sync: bool = True
    sensor_angle: int = 0
    buttons: dict[int, int] = field(default_factory=lambda: {k: f for k, _, f in BUTTONS})
    macro_of: dict[int, int] = field(default_factory=dict)   # botão -> índice em ``macros`` (quando a função é macro)
    macros: list[Macro] = field(default_factory=list)
    combo_of: dict[int, str] = field(default_factory=dict)   # botão -> combinação ("Ctrl+C") quando a função é COMBO_FUNC

    @classmethod
    def defaults(cls, variant: Variant) -> "Draft":
        return cls(polling=1000, lod_index=variant.lod_index, sleep=variant.sleep)

    @classmethod
    def from_dict(cls, d, variant: Variant | None = None) -> "Draft":
        variant = variant or VARIANTS["classic"]
        base = cls.defaults(variant)
        d = d if isinstance(d, dict) else {}
        raw = d.get("dpi") if isinstance(d.get("dpi"), list) else []
        stages = [Stage.from_dict(raw[i] if i < len(raw) else None, DEFAULT_DPI[i]) for i in range(DPI_STAGES)]
        if not any(s.enabled for s in stages):
            stages[0].enabled = True
        active = _clamp(d.get("dpi_active"), 0, DPI_STAGES - 1, base.dpi_active)
        if not stages[active].enabled:
            active = next(i for i, s in enumerate(stages) if s.enabled)
        poll = _clamp(d.get("polling"), 0, 100000, base.polling)
        macros = [Macro.from_dict(m) for m in (d.get("macros") if isinstance(d.get("macros"), list) else [])[:MAX_MACROS]]
        raw_btn = d.get("buttons") if isinstance(d.get("buttons"), dict) else {}
        raw_mac = d.get("macro_of") if isinstance(d.get("macro_of"), dict) else {}
        raw_combo = d.get("combo_of") if isinstance(d.get("combo_of"), dict) else {}
        buttons, macro_of, combo_of = {}, {}, {}
        for key, _, default in BUTTONS:
            func = _func(raw_btn.get(str(key), raw_btn.get(key)), default)
            slot = _clamp(raw_mac.get(str(key), raw_mac.get(key)), -1, 999, -1)
            if func == MACRO_FUNC and not 0 <= slot < len(macros):   # macro apagado não deixa o botão apontando para o nada
                func, slot = default, -1
            combo = str(raw_combo.get(str(key), raw_combo.get(key)) or "")[:40].strip()
            if func == COMBO_FUNC and not combo:   # combinação vazia não faz nada: volta à função de fábrica
                func = default
            buttons[key] = func
            if func == MACRO_FUNC:
                macro_of[key] = slot
            if func == COMBO_FUNC:
                combo_of[key] = combo
        return cls(
            dpi=stages, dpi_active=active, dpi_xy=bool(d.get("dpi_xy", False)),
            polling=poll if poll in variant.polling else base.polling,
            lod_index=_clamp(d.get("lod_index"), 0, 1, base.lod_index),
            lod_fine_on=bool(d.get("lod_fine_on", False)),
            lod_fine=_clamp(d.get("lod_fine"), LOD_FINE[0], LOD_FINE[1], LOD_FINE[0]),
            sleep=_clamp(d.get("sleep"), *SLEEP_RANGE, base.sleep),
            down_delay=_clamp(d.get("down_delay"), *DELAY_RANGE, 3), up_delay=_clamp(d.get("up_delay"), *DELAY_RANGE, 3),
            straight_line=bool(d.get("straight_line", False)), corrugation=bool(d.get("corrugation", False)),
            motion_sync=bool(d.get("motion_sync", True)), sensor_angle=_clamp(d.get("sensor_angle"), *ANGLE_RANGE, 0),
            buttons=buttons, macro_of=macro_of, macros=macros, combo_of=combo_of)

    def to_dict(self) -> dict:
        from dataclasses import asdict
        d = asdict(self)
        d["buttons"] = {str(k): v for k, v in self.buttons.items()}
        d["macro_of"] = {str(k): v for k, v in self.macro_of.items()}
        d["combo_of"] = {str(k): v for k, v in self.combo_of.items()}
        return d

    def enabled_dpi(self) -> list[int]:
        return [i for i, s in enumerate(self.dpi) if s.enabled]


@dataclass
class Library:
    """Vários perfis ("configuration files" do software oficial) e o que está ativo. Só rascunhos locais."""
    profiles: list[Draft]
    names: list[str]
    active: int = 0

    @classmethod
    def new(cls, variant: Variant) -> "Library":
        return cls([Draft.defaults(variant)], ["Padrão"], 0)

    @classmethod
    def from_dict(cls, d, variant: Variant | None = None) -> "Library":
        """Aceita o formato novo (``profiles``) e o antigo (um rascunho solto, que vira o perfil "Padrão")."""
        variant = variant or VARIANTS["classic"]
        d = d if isinstance(d, dict) else {}
        raw = d.get("profiles")
        if not isinstance(raw, list):
            return cls([Draft.from_dict(d, variant)], ["Padrão"], 0)
        profiles, names = [], []
        for i, item in enumerate(raw[:MAX_PROFILES]):
            item = item if isinstance(item, dict) else {}
            profiles.append(Draft.from_dict(item.get("draft"), variant))
            names.append(str(item.get("name") or f"Perfil {i + 1}")[:30])
        if not profiles:
            return cls.new(variant)
        return cls(profiles, names, _clamp(d.get("active"), 0, len(profiles) - 1, 0))

    def to_dict(self) -> dict:
        return {"profiles": [{"name": n, "draft": p.to_dict()} for n, p in zip(self.names, self.profiles)], "active": self.active}

    @property
    def draft(self) -> Draft:
        return self.profiles[self.active]

    def add(self, variant: Variant, name: str | None = None, copy: bool = False) -> bool:
        if len(self.profiles) >= MAX_PROFILES:
            return False
        base = Draft.from_dict(self.draft.to_dict(), variant) if copy else Draft.defaults(variant)
        self.profiles.append(base)
        self.names.append((name or f"Perfil {len(self.profiles)}")[:30])
        self.active = len(self.profiles) - 1
        return True

    def delete(self, i: int) -> bool:
        if len(self.profiles) <= 1 or not 0 <= i < len(self.profiles):   # sempre fica um perfil
            return False
        del self.profiles[i], self.names[i]
        if self.active > i:
            self.active -= 1
        self.active = min(self.active, len(self.profiles) - 1)
        return True


FILE_TAG = "syntra-rapoo-profile"


def export_draft(draft: Draft) -> str:
    return json.dumps({"format": FILE_TAG, "version": 1, "draft": draft.to_dict()}, ensure_ascii=False, indent=2)


def import_draft(text: str, variant: Variant | None = None) -> Draft:
    """Lê um rascunho exportado pelo Syntra; levanta ``ValueError`` se o arquivo não for um."""
    try:
        raw = json.loads(text)
    except ValueError as e:
        raise ValueError("o arquivo não é um perfil do Rapoo do Syntra Studio") from e
    if not isinstance(raw, dict) or raw.get("format") != FILE_TAG or not isinstance(raw.get("draft"), dict):
        raise ValueError("o arquivo não é um perfil do Rapoo do Syntra Studio")
    return Draft.from_dict(raw["draft"], variant)
