"""Efeito personalizado do teclado: o efeito escolhido + camadas que reagem às teclas (ex.: arco-íris e a tecla
acendendo em branco enquanto você aperta)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QSlider, QVBoxLayout, QWidget

from ..layers import LAYER_TYPES
from .widgets import ColorButton, button, label, make_icon

if TYPE_CHECKING:
    from .app import MainWindow

PRESETS = [("Tecla acende em branco", {"type": "reactive", "color": "#ffffff", "duration": 0.5}),
           ("Onda ciano ao digitar", {"type": "ripple", "color": "#00e5ff", "duration": 0.9})]


class LayersBox(QWidget):
    """Lista de camadas da configuração do dispositivo; cada mudança aplica na hora."""

    def __init__(self, win: "MainWindow", device, on_change) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.win, self.device, self.on_change = win, device, on_change
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        self.lay.addLayout(self.rows)
        self.note = label("", "muted", wrap=True)
        self.lay.addWidget(self.note)
        add = QHBoxLayout()
        add.setSpacing(8)
        for text, layer in PRESETS:
            b = button(f"+ {text}")
            b.clicked.connect(lambda _=False, layer=layer: self._add(dict(layer)))
            add.addWidget(b)
        add.addStretch()
        self.lay.addLayout(add)
        self.build()

    @property
    def layers(self) -> list[dict]:
        s = self.win.manager.settings(self.device)
        if not isinstance(s.layers, list):
            s.layers = []
        return s.layers

    def _changed(self, final: bool = True) -> None:
        self.on_change(final)

    def _add(self, layer: dict) -> None:
        self.layers.append(layer)
        self.build()
        self._changed()

    def _remove(self, i: int) -> None:
        del self.layers[i]
        self.build()
        self._changed()

    def _set(self, i: int, key: str, value, final: bool = True) -> None:
        self.layers[i][key] = value
        self._changed(final)

    def build(self) -> None:
        while self.rows.count():
            w = self.rows.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for i, layer in enumerate(self.layers):
            self.rows.addWidget(self._row(i, layer))
        self.note.setText(
            "Nenhuma camada: só o efeito acima. Adicione uma para combinar, por exemplo, o Arco-íris com a tecla "
            "acendendo enquanto você aperta." if not self.layers else
            "As camadas valem com os efeitos do app (não com os modos gravados no próprio teclado). "
            "O Syntra só usa as teclas para acender a luz; nada do que você digita é guardado.")

    def _row(self, i: int, layer: dict) -> QWidget:
        w = QWidget()
        w.setObjectName("clear")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        h.addWidget(label(f"{i + 1}", "channel"))
        kind = QComboBox()
        for k, name in LAYER_TYPES.items():
            kind.addItem(name, k)
        kind.setCurrentIndex(max(0, kind.findData(layer.get("type", "reactive"))))
        kind.currentIndexChanged.connect(lambda _n, i=i, kind=kind: self._set(i, "type", kind.currentData()))
        h.addWidget(kind)
        color = ColorButton(layer.get("color", "#ffffff"), "Cor da camada",
                            lambda: self.win.prefs.recent_colors, lambda: self.win.palette)
        color.changing.connect(lambda c, i=i: self._set(i, "color", c, final=False))
        color.committed.connect(lambda c, i=i: self._set(i, "color", c))
        h.addWidget(color)
        h.addWidget(label("Duração", "field"))
        dur = QSlider(Qt.Horizontal)
        dur.setRange(5, 300)  # centésimos de segundo
        dur.setValue(round(float(layer.get("duration", 0.6)) * 100))
        dur.setMaximumWidth(220)
        val = label(f"{dur.value() / 100:.1f} s", "value")
        dur.valueChanged.connect(lambda v, i=i, val=val: (val.setText(f"{v / 100:.1f} s"),
                                                           self._set(i, "duration", v / 100, final=False)))
        dur.sliderReleased.connect(lambda: self._changed(True))
        h.addWidget(dur, 1)
        h.addWidget(val)
        rm = button("", "icon", tip="Remover esta camada", size=30, icon=make_icon("close", self.win.palette.text, 14))
        rm.clicked.connect(lambda _=False, i=i: self._remove(i))
        h.addWidget(rm)
        self.win.theme_widget(w)
        return w
