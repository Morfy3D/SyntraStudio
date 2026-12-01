"""Editor de iluminação (efeito, cores, brilho, velocidade, direção) e a prévia das cores.

O mesmo editor serve para "Todos os dispositivos", para um dispositivo e para
cada saída com efeito próprio; muda só o alvo (``Target``).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QSlider, QWidget

from ..color import RGB
from ..devices.base import Device
from ..effects import EFFECTS_BY_ID, EffectState, render
from ..layers import apply_layers, key_input, parse_layers
from .widgets import ChipGroup, ColorButton, label

if TYPE_CHECKING:
    from .app import MainWindow

APP_EFFECTS = [("off", "Desligado"), ("static", "Estático"), ("gradient", "Gradiente"), ("breathing", "Respiração"),
               ("rainbow", "Arco-íris"), ("spectrum", "Ciclo de cores"), ("color_wave", "Onda de cor"),
               ("starlight", "Estrelas"), ("canvas", "Canvas"), ("custom", "Pintar teclas")]


def norm_mode(mode: str | None) -> str:
    """A configuração aceita "static" (sem prefixo) como "sw:static"."""
    mode = mode or "sw:static"
    return mode if ":" in mode else f"sw:{mode}"


def mode_info(device: Device | None, mode: str) -> dict:
    """O que o modo aceita: nº de cores, velocidade, direção, brilho; e se é do dispositivo."""
    mode = norm_mode(mode)
    kind, _, eff = mode.partition(":")
    hw = {e.id: e for e in device.hardware_effects()}.get(eff) if (kind == "hw" and device) else None
    if hw:
        return {"hw": True, "effect": eff, "name": hw.name, "colors": hw.colors, "speed": hw.has_speed,
                "direction": hw.has_direction, "brightness": hw.has_brightness}
    info = EFFECTS_BY_ID.get(eff) or EFFECTS_BY_ID["static"]
    return {"hw": False, "effect": info.id, "name": dict(APP_EFFECTS).get(info.id, info.name), "colors": info.colors,
            "speed": info.animated, "direction": False, "brightness": info.id != "off"}


def _approx(name: str, has_colors: bool) -> str:
    n = name.lower()
    for keys, eff in ((("off", "deslig"), "off"), (("breath", "respira", "pulse"), "breathing"),
                      (("star", "twinkle", "sparkle"), "starlight"), (("spectrum", "cycle", "ciclo"), "spectrum"),
                      (("wave", "onda", "rainbow", "marquee", "chase"), "rainbow"), (("static", "direct"), "static")):
        if any(k in n for k in keys):
            return eff
    return "static" if has_colors else "rainbow"


def _rgb(values) -> list[RGB]:
    out = []
    for v in values or []:
        try:
            out.append(RGB.from_hex(v))
        except ValueError:
            pass
    return out


def preview_frame(settings, device: Device, t: float, state: EffectState, canvas=None) -> dict[int, list[RGB]]:
    """Cores para as faixas de luz, igual ao que o motor envia (modos do dispositivo: aproximação)."""
    info = mode_info(device, settings.mode)
    eff = _approx(info["name"], bool(info["colors"])) if info["hw"] else info["effect"]
    colors = _rgb(settings.colors)
    custom = _rgb(settings.custom) if eff == "custom" else None
    out = {}
    for zi, z in enumerate(device.zones):
        zs = None if info["hw"] else (settings.zones or {}).get(str(zi))
        if zs:
            zinfo = mode_info(None, zs.get("mode", "sw:static"))
            if zinfo["effect"] == "canvas" and canvas is not None:
                zc = _rgb(zs.get("colors")) or colors
                out[zi] = canvas.sample(device.id, zi, z, t, zc[0] if zc else RGB(255, 255, 255),
                                        zc[1] if len(zc) > 1 else RGB(0, 0, 0), float(zs.get("speed", settings.speed)),
                                        max(0.12, float(zs.get("brightness", settings.brightness))))
                continue
            out[zi] = render(zinfo["effect"], zi, z, t, _rgb(zs.get("colors")) or colors, float(zs.get("speed", settings.speed)),
                             max(0.12, float(zs.get("brightness", settings.brightness))), None, state)
        else:
            if eff == "canvas" and canvas is not None:
                out[zi] = canvas.sample(device.id, zi, z, t, colors[0] if colors else RGB(255, 255, 255),
                                        colors[1] if len(colors) > 1 else RGB(0, 0, 0), settings.speed,
                                        max(0.12, settings.brightness))
                continue
            out[zi] = render(eff, zi, z, t, colors, settings.speed, max(0.12, settings.brightness), custom, state)
    lay = parse_layers(getattr(settings, "layers", None)) if not info["hw"] else []
    if lay:  # a prévia mostra as camadas também (a tecla acende na tela enquanto você digita)
        inp = key_input()
        now = time.monotonic()
        inp.poll(now)
        for zi, z in enumerate(device.zones):
            if z.matrix and zi in out:
                out[zi] = apply_layers(z, out[zi], lay, now, inp)
    return out


class Target:
    """Onde o editor lê e grava: um objeto com mode, colors, speed, brightness, direction."""

    def __init__(self, get: Callable[[], dict], put: Callable[[dict], None]) -> None:
        self.get = get
        self.put = put


def settings_target(s) -> Target:
    def get():
        return {"mode": s.mode, "colors": list(s.colors), "speed": s.speed, "brightness": s.brightness, "direction": s.direction}

    def put(changes: dict):
        for k, v in changes.items():
            setattr(s, k, v)
    return Target(get, put)


def speed_to_slider(speed: float) -> int:
    return max(1, min(100, round(1 + (float(speed) - 0.1) * 99 / 3.9)))


def slider_to_speed(v: int) -> float:
    return round(0.1 + (v - 1) * 3.9 / 99, 2)


class LightingEditor(QWidget):
    def __init__(self, win: "MainWindow", target: Target, on_change: Callable[[bool], None],
                 device: Device | None = None, allow_hw: bool = False, allow_custom: bool = False) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.win = win
        self.target = target
        self.on_change = on_change
        self.device = device
        self._block = False
        effects = [(k, t) for k, t in APP_EFFECTS if allow_custom or k != "custom"]
        hw = device.hardware_effects() if (device and allow_hw) else []

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(14)
        grid.setColumnMinimumWidth(0, 92)
        grid.setColumnStretch(1, 1)
        row = 0
        grid.addWidget(label("Efeito", "field"), row, 0, Qt.AlignTop)
        self.chips = ChipGroup(effects)
        self.chips.changed.connect(lambda k: self._set_mode(f"sw:{k}"))
        grid.addWidget(self.chips, row, 1)
        row += 1
        self.hw = None
        if hw:
            self.hw = QComboBox()
            self.hw.setAccessibleName("Modos do próprio dispositivo")
            self.hw.addItem("Escolher um modo do dispositivo…", "")
            for e in hw:
                self.hw.addItem(e.name, f"hw:{e.id}")
            self.hw.currentIndexChanged.connect(lambda *_: self.hw.currentData() and self._set_mode(self.hw.currentData()))
            grid.addWidget(label("Do dispositivo", "field"), row, 0)
            grid.addWidget(self.hw, row, 1)
            row += 1
            self.hw_note = label("Modos do dispositivo rodam no próprio firmware e continuam com o app fechado.", "small", wrap=True)
            grid.addWidget(self.hw_note, row, 1)
            row += 1

        self.colors_label = label("Cores", "field")
        colors = QHBoxLayout()
        colors.setSpacing(8)
        recent = lambda: win.prefs.recent_colors
        pal = lambda: win.palette
        self.c1 = ColorButton("#a98bff", "Cor principal", recent, pal)
        self.c2 = ColorButton("#ff3fae", "Segunda cor", recent, pal)
        for i, b in enumerate((self.c1, self.c2)):
            b.changing.connect(lambda c, i=i: self._set_color(i, c, final=False))
            b.committed.connect(lambda c, i=i: self._set_color(i, c, final=True))
            colors.addWidget(b)
        colors.addStretch()
        self.colors_box = QWidget()
        self.colors_box.setObjectName("clear")
        self.colors_box.setLayout(colors)
        colors.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(self.colors_label, row, 0)
        grid.addWidget(self.colors_box, row, 1)
        row += 1

        self.bright_label = label("Brilho", "field")
        self.bright, self.bright_value, bright_row = self._slider("Brilho", 0, 100)
        grid.addWidget(self.bright_label, row, 0)
        grid.addWidget(bright_row, row, 1)
        row += 1
        self.speed_label = label("Velocidade", "field")
        self.speed, self.speed_value, speed_row = self._slider("Velocidade", 1, 100)
        grid.addWidget(self.speed_label, row, 0)
        grid.addWidget(speed_row, row, 1)
        row += 1
        self.dir_label = label("Direção", "field")
        self.direction = ChipGroup([("1", "Esquerda para direita"), ("2", "Direita para esquerda")])
        self.direction.changed.connect(lambda k: self._put({"direction": int(k)}, True))
        grid.addWidget(self.dir_label, row, 0)
        grid.addWidget(self.direction, row, 1)
        row += 1
        self.note = label("", "small", wrap=True)
        grid.addWidget(self.note, row, 1)
        self.speed_row, self.bright_row = speed_row, bright_row
        self.refresh()

    def _slider(self, name: str, lo: int, hi: int):
        box = QWidget()
        box.setObjectName("clear")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setAccessibleName(name)
        s.setMaximumWidth(360)
        v = label("", "value")
        v.setMinimumWidth(40)
        lay.addWidget(s, 1)
        lay.addWidget(v)
        lay.addStretch()
        s.valueChanged.connect(lambda *_: self._slid(final=not s.isSliderDown()))
        s.sliderReleased.connect(lambda: self._slid(final=True))
        return s, v, box

    # -- estado -------------------------------------------------------------
    def refresh(self, mixed_colors: bool = False) -> None:
        d = self.target.get()
        info = mode_info(self.device, d["mode"])
        self._block = True
        self.chips.set_value(None if info["hw"] else info["effect"])
        if self.hw is not None:
            self.hw.setCurrentIndex(max(0, self.hw.findData(norm_mode(d["mode"]))) if info["hw"] else 0)
        cs = list(d["colors"]) + ["#ffffff", "#ff3fae"]
        self.c1.set_color(cs[0], mixed=mixed_colors)
        self.c2.set_color(cs[1])
        if not self.bright.isSliderDown():
            self.bright.setValue(round(float(d["brightness"]) * 100))
        if not self.speed.isSliderDown():
            self.speed.setValue(speed_to_slider(d["speed"]))
        self.direction.set_value(str(d.get("direction", 1) if d.get("direction") in (1, 2) else 1))
        self._block = False
        n = info["colors"]
        self.colors_label.setVisible(n > 0)
        self.colors_box.setVisible(n > 0)
        self.c2.setVisible(n > 1)
        for w in (self.bright_label, self.bright_row):
            w.setVisible(info["brightness"])
        for w in (self.speed_label, self.speed_row):
            w.setVisible(info["speed"])
        for w in (self.dir_label, self.direction):
            w.setVisible(info["direction"])
        missing = [n for n, ok in (("brilho", info["brightness"]), ("velocidade", info["speed"])) if not ok and info["hw"]]
        notes = []
        if missing:
            notes.append(f"Este modo do dispositivo não permite ajustar {' nem '.join(missing)}.")
        if not info["hw"] and info["speed"]:
            notes.append("Efeito animado pelo app: mantenha o Syntra Studio aberto (pode ficar na bandeja).")
        self.note.setText(" ".join(notes))
        self.note.setVisible(bool(notes))
        self.bright_value.setText(f"{self.bright.value()}%")
        self.speed_value.setText(f"{self.speed.value()}%")

    # -- alterações ---------------------------------------------------------
    def _put(self, changes: dict, final: bool) -> None:
        if self._block:
            return
        self.target.put(changes)
        self.refresh()
        self.on_change(final)

    def _set_mode(self, mode: str) -> None:
        self._put({"mode": mode}, True)

    def _set_color(self, i: int, color: str, final: bool) -> None:
        d = self.target.get()
        cs = (list(d["colors"]) + ["#ffffff", "#ff3fae"])[:2]
        cs[i] = color
        changes = {"colors": cs}
        if mode_info(self.device, d["mode"])["effect"] == "off":
            changes["mode"] = "sw:static"  # escolher cor com a luz apagada acende
        if final:
            self.win.remember_color(color)
        self._put(changes, final)

    def _slid(self, final: bool) -> None:
        self.bright_value.setText(f"{self.bright.value()}%")
        self.speed_value.setText(f"{self.speed.value()}%")
        self._put({"brightness": self.bright.value() / 100, "speed": slider_to_speed(self.speed.value())}, final)
