"""Página de um controle: desenho ao vivo (botões, gatilhos e analógicos em %) e ajustes do DualSense."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QSlider, QVBoxLayout, QWidget

from .. import gamepad as gp
from .pad_view import PadView
from .pages import page_base, section
from .widgets import ChipGroup, ColorButton, ToggleSwitch, button, label


NAMES = {
    "ps": {"south": "✕", "east": "○", "west": "□", "north": "△", "l1": "L1", "r1": "R1", "l2b": "L2", "r2b": "R2",
           "select": "Create", "start": "Options", "l3": "L3", "r3": "R3", "home": "PS", "touch": "Touchpad",
           "mute": "Mudo", "up": "↑", "down": "↓", "left": "←", "right": "→", "fn_l": "Fn esq.", "fn_r": "Fn dir.",
           "paddle_l": "Pá esq.", "paddle_r": "Pá dir."},
    "xbox": {"south": "A", "east": "B", "west": "X", "north": "Y", "l1": "LB", "r1": "RB", "l2b": "LT", "r2b": "RT",
             "select": "View", "start": "Menu", "l3": "LS", "r3": "RS", "home": "Xbox", "up": "↑", "down": "↓",
             "left": "←", "right": "→"},
    "generic": {"up": "↑", "down": "↓", "left": "←", "right": "→"},
}


def style_of(pad) -> str:
    return "ps" if pad.family in ("ps5", "ps4") else "xbox" if pad.family == "xbox" else "generic"


class GamepadPage(QWidget):
    """Uma página por controle conectado (recriada ao trocar de controle, como a página de dispositivo)."""

    def __init__(self, win, pad_id: str) -> None:
        super().__init__()
        self.win = win
        self.pad_id = pad_id
        self._seen = -1.0
        pad = win.gamepads.pad(pad_id)
        self.title = label(pad.name if pad else "Controle", "h1")
        self.sub = label("", "muted")
        page, lay = page_base(self.title, self.sub)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        live, ll = section("Ao vivo", "Aperte qualquer botão: ele acende no desenho. Gatilhos e analógicos mostram quanto "
                                     "estão apertados/inclinados.")
        self.view = PadView()
        ll.addWidget(self.view)
        self.pressed = label("Nenhum botão apertado", "muted")
        ll.addWidget(self.pressed)
        lay.addWidget(live)

        cfg = self._cfg()
        if pad is not None and pad.has_light:
            box, bl = section("Luz", "A barra de luz pode seguir os efeitos do Syntra (\"Todos os dispositivos\") "
                                     "ou ficar numa cor fixa.")
            self.light = ChipGroup([("sync", "Seguir efeitos do Syntra"), ("color", "Cor fixa"), ("off", "Apagada")],
                                   cfg.get("light", "sync"))
            self.light.changed.connect(lambda v: self._set(light=v))
            bl.addWidget(self.light)
            row = QHBoxLayout()
            row.addWidget(label("Cor fixa", "field"))
            self.color = ColorButton(cfg.get("color", "#5FE1FF"), "Cor da barra de luz",
                                     lambda: self.win.prefs.recent_colors, lambda: self.win.palette)
            self.color.committed.connect(lambda c: self._set(color=c, light="color"))
            self.color.changing.connect(lambda c: self._set(color=c, light="color", save=False))
            row.addWidget(self.color)
            row.addStretch()
            bl.addLayout(row)
            bl.addWidget(label("LEDs de jogador", "field"))
            players = cfg.get("players")
            self.players = ChipGroup([("keep", "Não mexer"), ("0", "Apagados"), ("1", "1"), ("2", "2"), ("3", "3"),
                                      ("4", "4")], "keep" if players is None else str(players))
            self.players.changed.connect(lambda v: self._set(players=None if v == "keep" else int(v)))
            bl.addWidget(self.players)
            bl.addWidget(label("LED do microfone", "field"))
            mute = cfg.get("mute")
            self.mute = ChipGroup([("keep", "Não mexer"), ("0", "Apagado"), ("1", "Aceso"), ("2", "Piscando")],
                                  "keep" if mute is None else str(mute))
            self.mute.changed.connect(lambda v: self._set(mute=None if v == "keep" else int(v)))
            bl.addWidget(self.mute)
            lay.addWidget(box)

        if pad is not None and pad.has_triggers:
            box, tl = section("Gatilhos adaptativos",
                              "\"O jogo controla\" deixa o jogo mandar nos gatilhos. Os outros ficam valendo em tudo, "
                              "inclusive fora dos jogos, até você trocar.")
            for side, name in (("l", "L2"), ("r", "R2")):
                tl.addWidget(self._trigger_row(side, name, cfg.get(f"t{side}") or {}))
            lay.addWidget(box)

        if pad is not None:
            lay.addWidget(self._drift_section(cfg.get("drift") or {}))

        if pad is not None and pad.has_rumble:
            box, rl = section("Vibração")
            row = QHBoxLayout()
            for text, lv, rv in (("Testar fraca", .35, .35), ("Testar forte", 1.0, 1.0)):
                b = button(text)
                b.clicked.connect(lambda _=False, a=lv, c=rv: self.win.gamepads.rumble(self.pad_id, a, c, 0.7))
                row.addWidget(b)
            row.addStretch()
            rl.addLayout(row)
            lay.addWidget(box)

        note, nl = section("Bom saber")
        text = ("Se o Steam (Steam Input) ou o DS4Windows estiverem abertos, eles também mandam no controle e podem "
                "trocar a luz e os gatilhos. ")
        if pad is not None and pad.family == "xbox":
            text = ("Controles no modo Xbox (inclusive GameSir, 8BitDo e outros) usam o desenho do Xbox. Botões extras "
                    "(pás traseiras, M1/M2) são resolvidos pelo próprio controle e não aparecem aqui.")
        elif pad is not None and pad.family == "generic":
            text = ("Este controle não está no modo Xbox: os botões aparecem numerados, na ordem que ele informa. "
                    "Se ele tiver modo Xbox/XInput (geralmente segurando um botão ao ligar), o desenho fica completo.")
        nl.addWidget(label(text, "muted", wrap=True))
        lay.addWidget(note)
        lay.addStretch()

        self.view.set_theme(win.palette)
        self.refresh()

    # -- ajustes -----------------------------------------------------------------------------
    def _cfg(self) -> dict:
        return self.win.prefs.devices.get(self.pad_id, {}).get("pad", {})

    def _set(self, save: bool = True, **values) -> None:
        cfg = dict(self._cfg())
        for k, v in values.items():
            if v is None:
                cfg.pop(k, None)
            else:
                cfg[k] = v
        self.win.prefs.set_device(self.pad_id, pad=cfg)
        if "light" in values and hasattr(self, "light"):
            self.light.set_value(cfg.get("light", "sync"))
        self.win.gamepads.apply(self.pad_id)
        if save:
            self.win.prefs.save()

    def _trigger_row(self, side: str, name: str, t: dict) -> QWidget:
        w = QWidget()
        w.setObjectName("clear")
        col = QVBoxLayout(w)
        col.setContentsMargins(0, 0, 0, 6)
        col.setSpacing(8)
        col.addWidget(label(name, "h2"))
        chips = ChipGroup(list(gp.TRIGGER_PRESETS.items()), t.get("preset", "game"))
        col.addWidget(chips)
        sliders = {}
        row = QHBoxLayout()
        for key, text, lo, hi, val in (("strength", "Força", 1, 8, t.get("strength", 5)),
                                       ("start", "Começa em", 0, 9, t.get("start", 3)),
                                       ("freq", "Frequência", 5, 80, t.get("freq", 30))):
            row.addWidget(label(text, "field"))
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(int(val))
            s.setMinimumWidth(120)
            row.addWidget(s, 1)
            sliders[key] = s
        col.addLayout(row)

        def sync(_=None) -> None:
            preset = chips.value() or "game"
            for k, s in sliders.items():
                s.setEnabled(preset not in ("game", "off") and (k != "freq" or preset == "vibrate"))
            self._set(**{f"t{side}": {"preset": preset, **{k: s.value() for k, s in sliders.items()}}})

        chips.changed.connect(sync)
        for s in sliders.values():
            s.sliderReleased.connect(sync)
            s.valueChanged.connect(lambda _v, s=s: None if s.isSliderDown() else sync())
        preset = t.get("preset", "game")
        for k, s in sliders.items():
            s.setEnabled(preset not in ("game", "off") and (k != "freq" or preset == "vibrate"))
        return w

    # -- correção de drift -------------------------------------------------------------------
    def _drift_section(self, d: dict) -> QWidget:
        box, dl = section("Correção de drift",
                          "Zona morta e centro calibrado para analógicos que mexem sozinhos. Solte os analógicos e "
                          "clique em Calibrar: o Syntra mede o drift e ajusta a zona morta.")
        self._cal_until = 0.0
        self._cal = {"l": [], "r": []}
        self.drift_on = ToggleSwitch("Correção de drift", bool(d.get("on")))
        self.drift_on.toggled.connect(lambda on: self._set_drift(on=on))
        dl.addWidget(self.drift_on)
        self.drift_sliders: dict[str, QSlider] = {}
        self.drift_live: dict[str, object] = {}
        for side, title in (("l", "Analógico esquerdo"), ("r", "Analógico direito")):
            cal = d.get(side) or {}
            head = QHBoxLayout()
            head.addWidget(label(title, "h2"))
            head.addStretch()
            self.drift_live[side] = label("", "muted")
            head.addWidget(self.drift_live[side])
            dl.addLayout(head)
            row = QHBoxLayout()
            for key, text, lo, hi, val in (("inner", "Zona morta", 0, 40, round(cal.get("inner", 0) * 100)),
                                           ("outer", "Alcance máximo", 60, 100, round(cal.get("outer", 1) * 100))):
                row.addWidget(label(text, "field"))
                sl = QSlider(Qt.Horizontal)
                sl.setRange(lo, hi)
                sl.setValue(int(val))
                sl.setMinimumWidth(140)
                sl.valueChanged.connect(lambda _v, sd=side: self._drift_sliders_changed(sd))
                row.addWidget(sl, 1)
                val_lbl = label(f"{sl.value()}%", "value")
                sl.valueChanged.connect(lambda v, lb=val_lbl: lb.setText(f"{v}%"))
                row.addWidget(val_lbl)
                self.drift_sliders[f"{side}.{key}"] = sl
            dl.addLayout(row)
        row = QHBoxLayout()
        for side, text in (("lt", "Zona morta do gatilho E"), ("rt", "Zona morta do gatilho D")):
            row.addWidget(label(text, "field"))
            sl = QSlider(Qt.Horizontal)
            sl.setRange(0, 30)
            sl.setValue(round(float(d.get(side, 0)) * 100))
            sl.valueChanged.connect(lambda _v: self._drift_sliders_changed(None))
            row.addWidget(sl, 1)
            val_lbl = label(f"{sl.value()}%", "value")
            sl.valueChanged.connect(lambda v, lb=val_lbl: lb.setText(f"{v}%"))
            row.addWidget(val_lbl)
            self.drift_sliders[side] = sl
        dl.addLayout(row)
        row = QHBoxLayout()
        self.cal_btn = button("Calibrar (solte os analógicos)", "primary")
        self.cal_btn.clicked.connect(self._start_calibration)
        row.addWidget(self.cal_btn)
        reset = button("Zerar")
        reset.clicked.connect(self._reset_drift)
        row.addWidget(reset)
        row.addStretch()
        dl.addLayout(row)
        self.cal_result = label("", "muted", wrap=True)
        dl.addWidget(self.cal_result)
        self.virtual_info = label("", "muted", wrap=True)
        dl.addWidget(self.virtual_info)
        row = QHBoxLayout()
        self.drivers_btn = button("Instalar drivers (Ajustes)")
        self.drivers_btn.clicked.connect(lambda: self.win.go("settings"))
        row.addWidget(self.drivers_btn)
        row.addStretch()
        dl.addLayout(row)
        dl.addWidget(label("Com a correção ligada, o Syntra cria um controle de Xbox virtual já corrigido para os "
                           "jogos e esconde o real com o HidHide (precisa do ViGEmBus e do HidHide, em Ajustes > "
                           "Drivers e programas). Desligada, não existe controle virtual. Recursos próprios do "
                           "DualSense (gatilhos adaptativos e vibração HD no jogo) não passam pelo controle virtual; "
                           "anti-cheats podem implicar com controle virtual.", "muted", wrap=True))
        self._update_virtual_info()
        return box

    def _update_virtual_info(self) -> None:
        if not hasattr(self, "virtual_info"):
            return
        from .. import drivers

        self.virtual_info.setText(self.win.gamepads.virtual_status(self.pad_id))
        missing = not (drivers.vigembus_installed() and drivers.hidhide_installed())
        self.drivers_btn.setVisible(missing and self.drift_on.isChecked())

    def _drift_cfg(self) -> dict:
        return dict(self._cfg().get("drift") or {})

    def _set_drift(self, **values) -> None:
        d = self._drift_cfg()
        d.update(values)
        self._set(drift=d)
        self._seen = -1

    def _drift_sliders_changed(self, _side) -> None:
        d = self._drift_cfg()
        for side in ("l", "r"):
            cal = dict(d.get(side) or {})
            cal["inner"] = self.drift_sliders[f"{side}.inner"].value() / 100
            cal["outer"] = self.drift_sliders[f"{side}.outer"].value() / 100
            d[side] = cal
        d["lt"] = self.drift_sliders["lt"].value() / 100
        d["rt"] = self.drift_sliders["rt"].value() / 100
        self._set(drift=d, save=False)
        self.win.prefs.save()
        self._seen = -1

    def _start_calibration(self) -> None:
        self._cal = {"l": [], "r": []}
        self._cal_until = time.monotonic() + 2.5
        self.cal_btn.setEnabled(False)
        self.cal_result.setText("Medindo… não toque nos analógicos.")

    def _finish_calibration(self) -> None:
        self._cal_until = 0.0
        self.cal_btn.setEnabled(True)
        d = self._drift_cfg()
        parts, sugg = [], []
        for side, name in (("l", "esquerdo"), ("r", "direito")):
            samples = self._cal[side]
            if not samples:
                continue
            res = gp.suggest_calibration(samples)
            cal = dict(d.get(side) or {})
            cal.update(res)
            cal.setdefault("outer", 1.0)
            d[side] = cal
            parts.append(f"{name} {round(gp.drift_amount(samples) * 100)}%")
            sugg.append(f"{name} {round(res['inner'] * 100)}%")
            for key in ("inner", "outer"):
                sl = self.drift_sliders[f"{side}.{key}"]
                sl.blockSignals(True)
                sl.setValue(round(cal[key] * 100))
                sl.blockSignals(False)
        if not parts:
            self.cal_result.setText("Não chegou leitura do controle. Confira se ele está conectado.")
            return
        d["on"] = True
        self.drift_on.blockSignals(True)
        self.drift_on.setChecked(True)
        self.drift_on.blockSignals(False)
        self._set(drift=d)
        self._seen = -1
        self.cal_result.setText(f"Drift medido (analógico solto): {', '.join(parts)}. Zona morta ajustada: "
                                f"{', '.join(sugg)}. Correção ligada.")

    def _reset_drift(self) -> None:
        self._set(drift={"on": False})
        for key, sl in self.drift_sliders.items():
            sl.blockSignals(True)
            sl.setValue(100 if key.endswith("outer") else 0)
            sl.blockSignals(False)
        self.drift_on.blockSignals(True)
        self.drift_on.setChecked(False)
        self.drift_on.blockSignals(False)
        self.cal_result.setText("Correção zerada.")
        self._seen = -1

    def corrected(self, pad):
        d = self._cfg().get("drift") or {}
        return gp.apply_drift(pad.state, d) if d.get("on") else pad.state

    # -- ao vivo (chamado pelo relógio de 40 ms da janela) ------------------------------------
    def tick(self) -> None:
        self._tick()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        pad = self.win.gamepads.pad(self.pad_id)
        if pad is None:
            self.sub.setText("Controle desconectado")
            self.view.set_pad(None)
            return
        if self._cal_until:
            st = pad.state
            self._cal["l"].append((st.lx, st.ly))
            self._cal["r"].append((st.rx, st.ry))
            if time.monotonic() >= self._cal_until:
                self._finish_calibration()
        now = time.monotonic()
        if now - getattr(self, "_vinfo_at", 0) > 1.0:
            self._vinfo_at = now
            self._update_virtual_info()
        if pad.updated != self._seen:
            self._seen = pad.updated
            self._draw(pad)
            names = NAMES.get(style_of(pad), {})
            s = pad.state
            parts = [names.get(b, b) for b in sorted(s.buttons)] + [f"Botão {n}" for n in s.raw_buttons]
            self.pressed.setText("Apertado: " + ", ".join(parts) if parts else "Nenhum botão apertado")
            self._update_sub(pad)

    def _draw(self, pad) -> None:
        cfg = self._cfg()
        state = self.corrected(pad)
        raw = pad.state if state is not pad.state else None
        light = None
        if pad.has_light:
            rgb = self.win.gamepads.output_for(self.pad_id).lightbar
            light = QColor(*rgb) if rgb else None
        self.view.set_pad(pad, state, raw, light, cfg.get("players"), cfg.get("mute"))
        for side in ("l", "r"):
            lab = self.drift_live.get(side) if hasattr(self, "drift_live") else None
            if lab is None:
                continue
            rx, ry = (pad.state.lx, pad.state.ly) if side == "l" else (pad.state.rx, pad.state.ry)
            cx, cy = (state.lx, state.ly) if side == "l" else (state.rx, state.ry)
            r_mag, c_mag = round(min(1, (rx * rx + ry * ry) ** .5) * 100), round(min(1, (cx * cx + cy * cy) ** .5) * 100)
            lab.setText(f"agora: {r_mag}% cru → {c_mag}% corrigido" if raw is not None else f"agora: {r_mag}%")

    def _update_sub(self, pad) -> None:
        bits = [{"ps5": "PlayStation 5", "ps4": "PlayStation 4", "xbox": "Modo Xbox", "generic": "Genérico"}[pad.family],
                pad.connection]
        s = pad.state
        if s.battery is not None:
            bits.append(f"Bateria {s.battery}%" + (" · carregando" if s.charging else ""))
        elif s.charging:
            bits.append("Com fio")
        self.sub.setText(" · ".join(bits))

    def refresh(self, source=None) -> None:
        pad = self.win.gamepads.pad(self.pad_id)
        if pad is not None:
            self.title.setText(self.win.prefs.device_name(self.pad_id, pad.name))
            self._draw(pad)
            self._update_sub(pad)

    def set_theme(self, p) -> None:
        self.view.set_theme(p)
