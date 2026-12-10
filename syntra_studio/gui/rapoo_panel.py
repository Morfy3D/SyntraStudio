"""Rascunho das funções do Rapoo VT9 PRO (as do software oficial "Rapoo Game Dev Driver"), no estilo do Syntra.

Nada aqui é enviado ao mouse: o protocolo HID do software ainda não foi decifrado (``docs/hardware/rapoo-vt9-pro.md``) e o
Syntra não grava palpite em aparelho. O que a pessoa escolhe fica no ``ui.json`` (``rapoo_model.Draft``).
O VT9 PRO não tem luz controlável no software (``hasLight: false``): por isso não há aba de luz.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QListWidget, QSlider, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import rapoo_model as rm
from .pages import section
from .widgets import ChipGroup, SegmentedTabs, ToggleSwitch, button, label

NOTE = ("O Syntra reconhece o mouse e reproduz as funções do software oficial da Rapoo, mas <b>ainda não envia nada ao mouse</b>: "
        "o protocolo dele não foi decifrado e o Syntra não grava palpite no aparelho. Tudo abaixo fica guardado aqui como rascunho "
        "(ponto de partida para quando o envio existir).")


def _slider(lo: int, hi: int, val: int, step: int = 1) -> QSlider:
    sl = QSlider(Qt.Horizontal)
    sl.setRange(lo, hi)
    sl.setSingleStep(step)
    sl.setPageStep(step * 5)
    sl.setValue(val)
    sl.setMinimumWidth(180)
    return sl


def _spin(lo: int, hi: int) -> QSpinBox:
    sp = QSpinBox()
    sp.setRange(lo, hi)
    return sp


class RapooPanel(QWidget):
    def __init__(self, win, dev_id: str, ids: str = "") -> None:
        super().__init__()
        self.setObjectName("clear")
        self.win, self.dev_id = win, dev_id
        self.variant = rm.variant_for(ids)
        self.draft = rm.Draft.from_dict(win.prefs.devices.get(dev_id, {}).get("rapoo"), self.variant)
        self._busy = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._flush)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(16)
        col.addWidget(self._build_memory())
        self.tabs = SegmentedTabs([("dpi", "DPI", "pulse"), ("buttons", "Botões", "mouse"), ("perf", "Desempenho", "settings"),
                                   ("macros", "Macros", "play")], "dpi")
        self.tabs.changed.connect(self.show_tab)
        col.addWidget(self.tabs, 0, Qt.AlignLeft)
        self.tab_pages: dict[str, QWidget] = {}
        for key, build in (("dpi", self._build_dpi), ("buttons", self._build_buttons), ("perf", self._build_perf),
                           ("macros", self._build_macros)):
            page = QWidget()
            page.setObjectName("clear")
            pl = QVBoxLayout(page)
            pl.setContentsMargins(0, 0, 0, 0)
            pl.setSpacing(16)
            pl.addWidget(build())
            col.addWidget(page)
            self.tab_pages[key] = page
        self._busy = False
        self.show_tab("dpi")
        self._load()

    def show_tab(self, key: str) -> None:
        self.tabs.set_value(key)
        for k, page in self.tab_pages.items():
            page.setVisible(k == key)

    # -- estado ------------------------------------------------------------------------------------------------
    def _changed(self) -> None:
        if not self._busy:
            self._timer.start()

    def _flush(self) -> None:
        self.win.prefs.set_device(self.dev_id, rapoo=self.draft.to_dict())
        self.win.prefs.save()

    def flush(self) -> None:
        self._timer.stop()
        self._flush()

    def hideEvent(self, ev) -> None:  # noqa: N802
        if self._timer.isActive():
            self.flush()
        super().hideEvent(ev)

    def _load(self) -> None:
        """Mostra o rascunho em todos os controles."""
        was, self._busy = self._busy, True
        d = self.draft
        self.dpi_xy.setChecked(d.dpi_xy)
        for i, row in enumerate(self.dpi_rows):
            s = d.dpi[i]
            row["on"].setChecked(s.enabled)
            row["x"].setValue(s.x)
            row["xv"].setText(f"{s.x}")
            row["y"].setValue(s.y)
            row["yv"].setText(f"{s.y}")
        self._dpi_visibility()
        self.dpi_active.set_value(str(d.dpi_active))
        self.polling.set_value(str(d.polling))
        self.lod.set_value(str(d.lod_index))
        self.lod_fine_on.setChecked(d.lod_fine_on)
        self.lod_fine.setValue(d.lod_fine)
        self.lod_fine_val.setText(self._lod_text(d.lod_fine))
        self.lod_fine.setEnabled(d.lod_fine_on)
        self.sleep.setValue(d.sleep)
        self.down.setValue(d.down_delay)
        self.up.setValue(d.up_delay)
        self.straight.setChecked(d.straight_line)
        self.corrug.setChecked(d.corrugation)
        self.motion.setChecked(d.motion_sync)
        self.angle.setValue(d.sensor_angle)
        self._fill_macro_list()
        self._refill_button_macros()
        for key, _name, _f in rm.BUTTONS:
            self._show_button(key)
        self._busy = was

    # -- memória -----------------------------------------------------------------------------------------------
    def _build_memory(self) -> QWidget:
        box, bl = section("Memória do mouse", "Rascunho das funções do software oficial da Rapoo.", icon="mouse")
        self.state_pill = label("Somente rascunho: nada é enviado ao mouse", "syncPill")
        self.state_pill.setProperty("tone", "warn")
        self.state_pill.setAccessibleName("Estado da gravação no mouse")
        pill = QHBoxLayout()
        pill.addWidget(self.state_pill)
        pill.addStretch(1)
        bl.addLayout(pill)
        bl.addWidget(label(f"<b>Modelo reconhecido:</b> {self.variant.label} (pelo ID USB; vários IDs da Rapoo se repetem entre "
                           f"modelos, então confira se é o seu).", wrap=True))
        bl.addWidget(label(NOTE, "small", wrap=True))
        row = QHBoxLayout()
        self.write_btn = button("Gravar no mouse", "primary")
        self.write_btn.setEnabled(False)
        self.write_btn.setToolTip("Desligado: o protocolo de gravação ainda não foi decifrado.")
        row.addWidget(self.write_btn)
        for text, fn in (("Importar perfil…", self._import), ("Exportar perfil…", self._export),
                         ("Restaurar padrão do software", self._restore)):
            b = button(text, "quiet")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        bl.addLayout(row)
        return box

    def _restore(self) -> None:
        self.draft = rm.Draft.defaults(self.variant)
        self._load()
        self._changed()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Exportar perfil", "rapoo-vt9-pro.json", "Perfil (*.json)")
        if path:
            Path(path).write_text(rm.export_draft(self.draft), encoding="utf-8")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Importar perfil", "", "Perfil (*.json)")
        if not path:
            return
        try:
            self.draft = rm.import_draft(Path(path).read_text(encoding="utf-8"), self.variant)
        except (OSError, ValueError) as e:
            self.win.toast(f"Não deu para importar: {e}")
            return
        self._load()
        self._changed()

    # -- DPI ---------------------------------------------------------------------------------------------------
    def _build_dpi(self) -> QWidget:
        box, bl = section("DPI", f"Sete estágios de {rm.DPI_MIN} a {rm.DPI_MAX} DPI, de {rm.DPI_STEP} em {rm.DPI_STEP}; os desligados "
                          "são pulados ao trocar de DPI.", icon="pulse")
        self.dpi_xy = ToggleSwitch("Eixos X e Y separados", False)
        self.dpi_xy.toggled.connect(self._dpi_xy)
        bl.addWidget(self.dpi_xy)
        self.dpi_rows: list[dict] = []
        for i in range(rm.DPI_STAGES):
            line = QHBoxLayout()
            on = ToggleSwitch(f"Estágio {i + 1}", True)
            on.setMinimumWidth(150)
            x = _slider(rm.DPI_MIN, rm.DPI_MAX, 800, rm.DPI_STEP)
            xv = label("800", "value")
            xv.setMinimumWidth(46)
            y = _slider(rm.DPI_MIN, rm.DPI_MAX, 800, rm.DPI_STEP)
            yv = label("800", "value")
            yv.setMinimumWidth(46)
            on.toggled.connect(lambda v, i=i: self._dpi_on(i, v))
            x.valueChanged.connect(lambda v, i=i: self._dpi_value(i, "x", v))
            y.valueChanged.connect(lambda v, i=i: self._dpi_value(i, "y", v))
            line.addWidget(on)
            line.addWidget(x, 1)
            line.addWidget(xv)
            line.addWidget(y, 1)
            line.addWidget(yv)
            bl.addLayout(line)
            self.dpi_rows.append({"on": on, "x": x, "xv": xv, "y": y, "yv": yv})
        bl.addWidget(label("Estágio ao ligar", "field"))
        self.dpi_active = ChipGroup([(str(i), f"{i + 1}") for i in range(rm.DPI_STAGES)])
        self.dpi_active.changed.connect(self._dpi_active)
        bl.addWidget(self.dpi_active)
        return box

    def _dpi_visibility(self) -> None:
        for row in self.dpi_rows:
            row["y"].setVisible(self.draft.dpi_xy)
            row["yv"].setVisible(self.draft.dpi_xy)

    def _dpi_xy(self, on: bool) -> None:
        if self._busy:
            return
        self.draft.dpi_xy = on
        if not on:   # sem eixos separados o Y acompanha o X
            for s in self.draft.dpi:
                s.y = s.x
            self._load()
        self._dpi_visibility()
        self._changed()

    def _dpi_on(self, i: int, on: bool) -> None:
        if self._busy:
            return
        if not on and len(self.draft.enabled_dpi()) <= 1:   # um estágio ligado é o mínimo
            self._busy = True
            self.dpi_rows[i]["on"].setChecked(True)
            self._busy = False
            return
        self.draft.dpi[i].enabled = on
        if not on and self.draft.dpi_active == i:
            self.draft.dpi_active = self.draft.enabled_dpi()[0]
            self.dpi_active.set_value(str(self.draft.dpi_active))
        self._changed()

    def _dpi_value(self, i: int, axis: str, v: int) -> None:
        v = rm.snap_dpi(v)
        row, s = self.dpi_rows[i], self.draft.dpi[i]
        row[axis + "v"].setText(f"{v}")
        setattr(s, axis, v)
        if axis == "x" and not self.draft.dpi_xy:
            s.y = v
            row["yv"].setText(f"{v}")
            row["y"].blockSignals(True)
            row["y"].setValue(v)
            row["y"].blockSignals(False)
        self._changed()

    def _dpi_active(self, key: str) -> None:
        i = int(key)
        if not self.draft.dpi[i].enabled:
            self.dpi_active.set_value(str(self.draft.dpi_active))
            return
        self.draft.dpi_active = i
        self.dpi_active.set_value(key)
        self._changed()

    # -- botões ------------------------------------------------------------------------------------------------
    def _build_buttons(self) -> QWidget:
        box, bl = section("Botões", "Função de cada botão do mouse, com as mesmas opções do software oficial.", icon="mouse")
        self.button_rows: dict[int, dict] = {}
        for key, name, _default in rm.BUTTONS:
            line = QHBoxLayout()
            line.addWidget(label(name, "field"))
            act = QComboBox()
            for f, t in rm.FUNCTIONS:
                act.addItem(t, f)
            act.addItem("Macro", rm.MACRO_FUNC)
            mac = QComboBox()
            mac.setVisible(False)
            act.currentIndexChanged.connect(lambda _=0, k=key: self._button(k))
            mac.currentIndexChanged.connect(lambda _=0, k=key: self._button(k))
            line.addWidget(act, 1)
            line.addWidget(mac, 1)
            bl.addLayout(line)
            self.button_rows[key] = {"act": act, "mac": mac}
        bl.addWidget(label("Combinação de teclas e multimídia ainda não estão aqui: só as funções que o software oficial "
                           "lista para este modelo e os macros.", "small", wrap=True))
        return box

    def _show_button(self, key: str | int) -> None:
        row = self.button_rows[key]
        func = self.draft.buttons[key]
        row["act"].setCurrentIndex(max(0, row["act"].findData(func)))
        row["mac"].setVisible(func == rm.MACRO_FUNC)
        row["mac"].setCurrentIndex(max(0, self.draft.macro_of.get(key, 0)))

    def _button(self, key: int) -> None:
        if self._busy:
            return
        row = self.button_rows[key]
        func = row["act"].currentData()
        default = next(f for k, _n, f in rm.BUTTONS if k == key)
        if func == rm.MACRO_FUNC and not self.draft.macros:   # sem macro criado não há o que ligar
            self.draft.buttons[key] = default
            self.draft.macro_of.pop(key, None)
            self._busy = True
            self._show_button(key)
            self._busy = False
            self.win.toast("Crie um macro antes de ligá-lo a um botão.")
        else:
            self.draft.buttons[key] = func
            if func == rm.MACRO_FUNC:
                self.draft.macro_of[key] = max(0, row["mac"].currentIndex())
            else:
                self.draft.macro_of.pop(key, None)
            row["mac"].setVisible(func == rm.MACRO_FUNC)
        self._changed()

    def _refill_button_macros(self) -> None:
        for key, row in self.button_rows.items():
            row["mac"].blockSignals(True)
            row["mac"].clear()
            row["mac"].addItems([m.name for m in self.draft.macros])
            row["mac"].blockSignals(False)

    # -- desempenho --------------------------------------------------------------------------------------------
    @staticmethod
    def _lod_text(v: int) -> str:
        return f"{v / 10:.1f} mm".replace(".", ",")

    def _build_perf(self) -> QWidget:
        box, bl = section("Desempenho do sensor", "As opções que o software oficial oferece para este modelo.", icon="settings")
        bl.addWidget(label("Taxa de polling", "field"))
        self.polling = ChipGroup([(str(r), f"{r} Hz") for r in self.variant.polling])
        self.polling.changed.connect(self._poll)
        bl.addWidget(self.polling)
        bl.addWidget(label("Altura de descolagem (LOD)", "field"))
        self.lod = ChipGroup([("0", "1 mm"), ("1", "2 mm")])
        self.lod.changed.connect(self._lod)
        bl.addWidget(self.lod)
        self.lod_fine_on = ToggleSwitch("Ajuste fino do LOD (firmware novo)", False)
        self.lod_fine_on.toggled.connect(self._lod_fine_on)
        bl.addWidget(self.lod_fine_on)
        line = QHBoxLayout()
        self.lod_fine = _slider(*rm.LOD_FINE, 1)
        self.lod_fine_val = label(self._lod_text(rm.LOD_FINE[0]), "value")
        self.lod_fine.valueChanged.connect(self._lod_fine)
        line.addWidget(self.lod_fine, 1)
        line.addWidget(self.lod_fine_val)
        bl.addLayout(line)
        bl.addWidget(label("A faixa do ajuste fino é 10 a 20 no software; a unidade (0,1 mm) é presumida.", "small", wrap=True))
        self.straight = ToggleSwitch("Correção de linha reta", False)
        self.corrug = ToggleSwitch("Controle de ondulação", False)
        self.motion = ToggleSwitch("Sincronização de movimento", True)
        for sw, attr in ((self.straight, "straight_line"), (self.corrug, "corrugation"), (self.motion, "motion_sync")):
            sw.toggled.connect(lambda v, a=attr: self._flag(a, v))
            bl.addWidget(sw)
        self.sleep, self.down, self.up = _spin(*rm.SLEEP_RANGE), _spin(*rm.DELAY_RANGE), _spin(*rm.DELAY_RANGE)
        self.angle = _spin(*rm.ANGLE_RANGE)
        for text, sp, attr in (("Tempo para dormir", self.sleep, "sleep"), ("Atraso ao apertar (debounce)", self.down, "down_delay"),
                               ("Atraso ao soltar (debounce)", self.up, "up_delay"), ("Ângulo do sensor", self.angle, "sensor_angle")):
            line = QHBoxLayout()
            line.addWidget(label(text, "field"))
            line.addWidget(sp)
            line.addStretch(1)
            sp.valueChanged.connect(lambda v, a=attr: self._flag(a, v))
            bl.addLayout(line)
        bl.addWidget(label("Tempo para dormir, atrasos e ângulo: o software só informa o valor de fábrica; a unidade e a faixa "
                           "destas quatro caixas são presumidas.", "small", wrap=True))
        return box

    def _flag(self, attr: str, v) -> None:
        if not self._busy:
            setattr(self.draft, attr, v)
            self._changed()

    def _poll(self, key: str) -> None:
        self.draft.polling = int(key)
        self.polling.set_value(key)
        self._changed()

    def _lod(self, key: str) -> None:
        self.draft.lod_index = int(key)
        self.lod.set_value(key)
        self._changed()

    def _lod_fine_on(self, on: bool) -> None:
        if self._busy:
            return
        self.draft.lod_fine_on = on
        self.lod_fine.setEnabled(on)
        self._changed()

    def _lod_fine(self, v: int) -> None:
        self.lod_fine_val.setText(self._lod_text(v))
        if not self._busy:
            self.draft.lod_fine = v
            self._changed()

    # -- macros ------------------------------------------------------------------------------------------------
    def _build_macros(self) -> QWidget:
        box, bl = section("Macros", f"Lista e repetição (o mouse guarda até {rm.MAX_MACRO_BYTES} bytes de macros). A gravação das "
                          "teclas chega junto com o envio ao mouse.", icon="play")
        self.macro_list = QListWidget()
        self.macro_list.setMinimumHeight(110)
        self.macro_list.currentRowChanged.connect(self._macro_selected)
        bl.addWidget(self.macro_list)
        row = QHBoxLayout()
        for text, fn in (("Novo macro", self._macro_new), ("Renomear", self._macro_rename), ("Excluir", self._macro_delete)):
            b = button(text, "quiet")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        bl.addLayout(row)
        self.repeat = ChipGroup(list(rm.REPEAT_MODES))
        self.repeat.changed.connect(self._macro_repeat)
        bl.addWidget(self.repeat)
        line = QHBoxLayout()
        line.addWidget(label("Número de vezes", "field"))
        self.times = _spin(1, 999)
        self.times.valueChanged.connect(self._macro_times)
        line.addWidget(self.times)
        line.addStretch(1)
        bl.addLayout(line)
        return box

    def _fill_macro_list(self, keep: int = 0) -> None:
        self.macro_list.blockSignals(True)
        self.macro_list.clear()
        self.macro_list.addItems([m.name for m in self.draft.macros])
        self.macro_list.blockSignals(False)
        if self.draft.macros:
            self.macro_list.setCurrentRow(max(0, min(keep, len(self.draft.macros) - 1)))
        self._macro_selected(self.macro_list.currentRow())

    def _macro_selected(self, row: int) -> None:
        m = self.draft.macros[row] if 0 <= row < len(self.draft.macros) else None
        was, self._busy = self._busy, True
        for w in (self.repeat, self.times):
            w.setEnabled(m is not None)
        if m:
            self.repeat.set_value(m.repeat)
            self.times.setValue(m.times)
        self._busy = was

    def _cur_macro(self) -> rm.Macro | None:
        r = self.macro_list.currentRow()
        return self.draft.macros[r] if 0 <= r < len(self.draft.macros) else None

    def _macro_new(self) -> None:
        self.draft.macros.append(rm.Macro(name=f"Macro {len(self.draft.macros) + 1}"))
        self._fill_macro_list(len(self.draft.macros) - 1)
        self._refill_keep()
        self._changed()

    def _macro_rename(self) -> None:
        m = self._cur_macro()
        if not m:
            return
        name, ok = QInputDialog.getText(self, "Renomear macro", "Nome do macro:", text=m.name)
        if ok and name.strip():
            m.name = name.strip()[:40]
            self._fill_macro_list(self.macro_list.currentRow())
            self._refill_keep()
            self._changed()

    def _macro_delete(self) -> None:
        r = self.macro_list.currentRow()
        if not 0 <= r < len(self.draft.macros):
            return
        del self.draft.macros[r]
        for key, _n, default in rm.BUTTONS:
            if self.draft.buttons[key] == rm.MACRO_FUNC:
                slot = self.draft.macro_of.get(key, -1)
                if slot == r:
                    self.draft.buttons[key] = default
                    self.draft.macro_of.pop(key, None)
                elif slot > r:
                    self.draft.macro_of[key] = slot - 1
        self._load()
        self._changed()

    def _refill_keep(self) -> None:
        was, self._busy = self._busy, True
        self._refill_button_macros()
        for key, _n, _f in rm.BUTTONS:
            self._show_button(key)
        self._busy = was

    def _macro_repeat(self, key: str) -> None:
        if (m := self._cur_macro()):
            m.repeat = key
            self.repeat.set_value(key)
            self._changed()

    def _macro_times(self, v: int) -> None:
        if (m := self._cur_macro()) and not self._busy:
            m.times = v
            self._changed()
