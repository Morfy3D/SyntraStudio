"""Luz do Redragon Horus K619 RGB: 22 modos e o teclado inteiro para selecionar teclas e pintar cada uma.

**Só rascunho.** O formato da memória do teclado ainda não foi decifrado (``docs/hardware/redragon-k619.md``): nada
daqui é enviado ao aparelho. O que a pessoa escolhe fica guardado (``k619-luz.json``) e a tela mostra uma aproximação.
A gravação só será ligada depois de uma leitura real do teclado, com lista branca, releitura e backup.
"""

from __future__ import annotations

import dataclasses

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QSlider, QVBoxLayout, QWidget

from .. import k619_model as km
from ..color import RGB
from .effect_tiles import EffectTiles
from .pages import section
from .widgets import ColorButton, KeyMap, button, label

FRAME_MS = 50


class Pills(QWidget):
    """Escolha única em fichas lado a lado (mesma interface do ``ChipGroup``, sem quebrar linha)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str | None = None) -> None:
        super().__init__()
        self.setObjectName("clear")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.buttons = {}
        for key, text in options:
            b = button(text, "chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: (self.set_value(k), self.changed.emit(k)))
            lay.addWidget(b)
            self.buttons[key] = b
        self.set_value(value)

    def set_value(self, value: str | None) -> None:
        for k, b in self.buttons.items():
            b.setChecked(k == value)


class SelectableKeys(KeyMap):
    """Teclado grande: as teclas selecionadas ganham contorno de destaque (a cor da tecla não muda)."""

    def __init__(self, zone) -> None:
        super().__init__(zone)
        self.selected: set[int] = set()
        self.paint_enabled = True
        self.drag_paint = True
        self._last: int | None = None   # última tecla emitida neste arrasto: cada tecla conta uma vez por arrasto
        self.is_drag = False            # True quando o sinal vem de arrastar (não do clique inicial)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        self._last, self.is_drag = None, False
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        self._last, self.is_drag = None, False
        super().mouseReleaseEvent(ev)

    def _paint(self, pos) -> None:
        if not self.paint_enabled:
            return
        i = self._hit(pos)
        if i is None or i == self._last:
            return
        self.is_drag = self._last is not None
        self._last = i
        self.painted.emit(i)

    def paintEvent(self, ev) -> None:  # noqa: N802
        super().paintEvent(ev)
        if not self.selected:
            return
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setBrush(Qt.NoBrush)
        pen = QPen(QColor(self.palette_.accent), 2.2)
        g.setPen(pen)
        radius = max(3.0, self._unit() * 0.16)
        for i, rect in self._cells():
            if i in self.selected and not self._empty(i):
                g.drawRoundedRect(QRectF(rect).adjusted(-1.5, -1.5, 1.5, 1.5), radius, radius)
        g.end()


class K619Light(QWidget):
    """Seção completa: modos, ajustes, teclado inteiro e o aviso de que ainda não grava."""

    def __init__(self, win, draft: km.Draft | None = None, persist: bool = True) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.win = win
        self.persist = persist
        self.draft = draft if draft is not None else km.load()
        self.zone = km.layout_zone()
        self.mirror = km.mirror_map(self.zone)
        self.index = {k: i for i, k in enumerate(self.zone.keys) if k}
        self.tool = "paint"
        self.t = 0.0
        self._block = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # ----- modos ---------------------------------------------------------------------------------
        self.modes_box, ml = section("Modos de luz", "Os 22 modos do software oficial. O Personalizado deixa pintar tecla por tecla.")
        self.pill = label("Rascunho: nada é enviado ao teclado", "syncPill")
        self.pill.setProperty("tone", "info")
        pill_row = QHBoxLayout()
        pill_row.addWidget(self.pill)
        pill_row.addStretch()
        ml.addLayout(pill_row)
        self.tiles = EffectTiles([(str(i), n) for i, n in km.MODES], columns=6)
        self.tiles.changed.connect(lambda k: self._set_mode(int(k)))
        ml.addWidget(self.tiles)
        root.addWidget(self.modes_box)

        # ----- ajustes ---------------------------------------------------------------------------------
        self.adjust_box, al = section("Cor, brilho e velocidade")
        recent = lambda: win.prefs.recent_colors
        pal = lambda: win.palette
        crow = QHBoxLayout()
        crow.setSpacing(10)
        self.color_label = label("Cor", "field")
        self.color = ColorButton(self.draft.color, "Cor do efeito", recent, pal)
        self.color.committed.connect(self._color_committed)
        self.color.changing.connect(self._color_changing)
        self.multi = Pills([("one", "Uma cor"), ("multi", "Várias cores")])
        self.multi.changed.connect(lambda k: self._set("multicolor", k == "multi"))
        crow.addWidget(self.color_label)
        crow.addWidget(self.color)
        crow.addWidget(self.multi)
        crow.addStretch()
        al.addLayout(crow)
        self.bright, self.bright_v = self._slider(al, "Brilho", 0, 100, lambda v: self._set("brightness", v / 100))
        self.speed, self.speed_v = self._slider(al, "Velocidade", 0, 100, lambda v: self._set("speed", v / 100))
        drow = QHBoxLayout()
        self.dir_label = label("Direção", "field")
        self.direction = Pills([("left", "Para a esquerda"), ("right", "Para a direita")])
        self.direction.changed.connect(lambda k: self._set("direction", k))
        drow.addWidget(self.dir_label)
        drow.addWidget(self.direction)
        drow.addStretch()
        al.addLayout(drow)
        root.addWidget(self.adjust_box)

        # ----- teclado inteiro ---------------------------------------------------------------------
        self.keys_box, kl = section("Teclado", "Clique para pintar ou selecionar. Pintar usa a cor escolhida acima e passa o modo para Personalizado.")
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.tools = Pills([("paint", "Pintar"), ("select", "Selecionar")], "paint")
        self.tools.changed.connect(self._set_tool)
        tools.addWidget(self.tools)
        self.btn_all = button("Selecionar tudo")
        self.btn_none = button("Limpar seleção", "quiet")
        self.btn_apply = button("Pintar seleção com a cor", "primary")
        self.btn_fill = button("Pintar todas")
        self.btn_off = button("Apagar todas", "quiet")
        self.btn_rainbow = button("Arco-íris por coluna")
        for b, fn in ((self.btn_all, self._select_all), (self.btn_none, self._select_none), (self.btn_apply, self._apply_selection),
                      (self.btn_fill, self._fill_all), (self.btn_off, self._clear_all), (self.btn_rainbow, self._rainbow)):
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addStretch()
        kl.addLayout(tools)
        self.keys = SelectableKeys(self.zone)
        self.keys.painted.connect(self._key_clicked)
        win.theme_widget(self.keys)
        kl.addWidget(self.keys)
        self.sel_info = label("", "muted", wrap=True)
        kl.addWidget(self.sel_info)
        root.addWidget(self.keys_box)

        # ----- memória do teclado ------------------------------------------------------------------
        self.memory_box, mm = section("Memória do teclado")
        mm.addWidget(label("O que você escolhe aqui fica salvo no Syntra, mas ainda não vai para o teclado: o formato da memória dele "
                           "ainda não foi decifrado e o Syntra não manda nada que não tenha sido confirmado. Use \"Ler do teclado\" "
                           "(abaixo) e envie o arquivo para liberar a gravação.", "small", wrap=True))
        row = QHBoxLayout()
        self.store_btn = button("Gravar no teclado", "primary")
        self.store_btn.setEnabled(False)
        self.store_btn.setToolTip("Indisponível: o formato da memória do K619 ainda não foi confirmado.")
        row.addWidget(self.store_btn)
        row.addStretch()
        mm.addLayout(row)
        root.addWidget(self.memory_box)

        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self._tick)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save)
        self.refresh()

    # -- construção -----------------------------------------------------------------------------------
    def _slider(self, lay, name: str, lo: int, hi: int, fn):
        row = QHBoxLayout()
        caption = label(name, "field")
        caption.setMinimumWidth(90)
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setAccessibleName(name)
        v = label("", "value")
        v.setMinimumWidth(44)
        v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        s.valueChanged.connect(lambda x: (v.setText(f"{x}%"), None if self._block else fn(x)))
        row.addWidget(caption)
        row.addWidget(s, 1)
        row.addWidget(v)
        lay.addLayout(row)
        s.caption = caption  # type: ignore[attr-defined]
        return s, v

    # -- estado -----------------------------------------------------------------------------------------
    def _set(self, field: str, value) -> None:
        setattr(self.draft, field, value)
        self._changed()

    def _set_mode(self, mode: int) -> None:
        self.draft.mode = mode
        self._changed()

    def _set_tool(self, tool: str) -> None:
        self.tool = tool
        self.refresh()

    def _color_changing(self, c: str) -> None:
        self.draft.color = QColor(c).name()
        self._frame()

    def _color_committed(self, c: str) -> None:
        self.draft.color = QColor(c).name()
        self._changed()

    def _changed(self) -> None:
        self.refresh()
        if self.persist:
            self._save_timer.start()

    def _save(self) -> None:
        try:
            km.save(self.draft)
        except OSError as exc:  # sem gravar o rascunho a pessoa perde só a escolha, nada mais
            self.win.toast(f"Não foi possível salvar a luz do K619: {exc}", "error")

    def refresh(self) -> None:
        d, mode = self.draft, self.draft.mode
        self._block = True
        self.tiles.set_value(str(mode))
        self.color.set_color(d.color)
        self.multi.set_value("multi" if d.multicolor else "one")
        self.bright.setValue(round(d.brightness * 100))
        self.speed.setValue(round(d.speed * 100))
        self.direction.set_value(d.direction)
        self._block = False
        has_color = mode not in km.NO_COLOR
        for w in (self.color_label, self.color):
            w.setEnabled(has_color or mode == km.CUSTOM)
        self.multi.setEnabled(has_color)
        self.bright.setEnabled(mode != km.OFF)
        self.speed.setEnabled(mode not in km.NO_SPEED)
        self.speed.caption.setEnabled(mode not in km.NO_SPEED)  # type: ignore[attr-defined]
        self.dir_label.setEnabled(mode in km.DIRECTIONAL)
        self.direction.setEnabled(mode in km.DIRECTIONAL)
        self.btn_apply.setEnabled(bool(self.keys.selected))
        self.btn_none.setEnabled(bool(self.keys.selected))
        self._selection_text()
        self._frame()
        animated = mode not in (km.CUSTOM, km.OFF, 1) and self.isVisible()
        if animated and not self.timer.isActive():
            self.timer.start()
        elif not animated:
            self.timer.stop()

    def _selection_text(self) -> None:
        n = len(self.keys.selected)
        if self.draft.mode == km.CUSTOM:
            painted = sum(1 for k, v in self.draft.keys.items() if v.lower() != "#000000")
            base = f"Personalizado: {painted} teclas com cor."
        else:
            base = f"{km.MODE_NAME.get(self.draft.mode, '')}: prévia aproximada do que o teclado faz sozinho."
        self.sel_info.setText(base + (f" {n} selecionadas." if n else ""))

    # -- animação -------------------------------------------------------------------------------------------
    def _frame(self) -> None:
        self.keys.colors = km.preview(self.draft, self.zone, self.t, self.mirror)
        self.keys.update()

    def _tick(self) -> None:
        self.t += FRAME_MS / 1000
        self._frame()

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self.refresh()

    def hideEvent(self, ev) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(ev)

    # -- teclas -----------------------------------------------------------------------------------------------
    def _enter_custom(self) -> None:
        """Pintar ou apagar tecla vira Personalizado; ao entrar, o que está na tela vira ponto de partida."""
        if self.draft.mode != km.CUSTOM:
            if not self.draft.keys:
                shown = dataclasses.replace(self.draft, brightness=1.0)  # o brilho vale uma vez só, na prévia
                for i, c in enumerate(km.preview(shown, self.zone, self.t, self.mirror)):
                    k = self.zone.keys[i]
                    if k and (c.r + c.g + c.b) > 12 and self.draft.mode != km.OFF:
                        self.draft.keys[k] = c.to_hex()
            self.draft.mode = km.CUSTOM

    def _key_clicked(self, i: int) -> None:
        name = self.zone.keys[i] if i < len(self.zone.keys) else ""
        if not name:
            return
        if self.tool == "select":
            if self.keys.is_drag:   # arrastar por cima de outras teclas só soma à seleção
                self.keys.selected.add(i)
            else:
                self.keys.selected ^= {i}
            self.keys.update()
            self.btn_apply.setEnabled(bool(self.keys.selected))
            self.btn_none.setEnabled(bool(self.keys.selected))
            self._selection_text()
            return
        self._enter_custom()
        self.draft.keys[name] = self.draft.color
        self._changed()

    def _select_all(self) -> None:
        self.tool = "select"
        self.tools.set_value("select")
        self.keys.selected = {i for i, k in enumerate(self.zone.keys) if k}
        self.refresh()
        self.keys.update()

    def _select_none(self) -> None:
        self.keys.selected = set()
        self.refresh()
        self.keys.update()

    def _apply_selection(self) -> None:
        if not self.keys.selected:
            return
        self._enter_custom()
        for i in self.keys.selected:
            self.draft.keys[self.zone.keys[i]] = self.draft.color
        self._changed()

    def _fill_all(self) -> None:
        self._enter_custom()
        self.draft.keys = {k: self.draft.color for k in self.zone.keys if k}
        self._changed()

    def _clear_all(self) -> None:
        self._enter_custom()
        self.draft.keys = {}
        self._changed()

    def _rainbow(self) -> None:
        self._enter_custom()
        width = max(g[0] + g[2] for g in self.zone.geometry if g)
        self.draft.keys = {k: RGB.from_hsv(g[0] / width).to_hex()
                           for k, g in zip(self.zone.keys, self.zone.geometry) if k and g}
        self._changed()


def build(win, draft: km.Draft | None = None, persist: bool = True) -> K619Light:
    return K619Light(win, draft, persist)

