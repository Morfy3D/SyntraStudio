"""Calibração de cor de um aparelho: quanto de vermelho, verde e azul ele recebe."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QSlider, QVBoxLayout, QWidget

from ..color import RGB
from .widgets import ChipGroup, Section, button, label

if TYPE_CHECKING:
    from .app import MainWindow

CHANNELS = ("Vermelho", "Verde", "Azul")
TESTS = (("", "Desligada", None), ("white", "Branco", RGB(255, 255, 255)), ("red", "Vermelho", RGB(255, 0, 0)),
         ("green", "Verde", RGB(0, 255, 0)), ("blue", "Azul", RGB(0, 0, 255)), ("cyan", "Ciano", RGB(0, 255, 255)),
         ("purple", "Roxo", RGB(150, 0, 255)), ("orange", "Laranja", RGB(255, 110, 0)))


class CalibrationBox(Section):
    def __init__(self, win: "MainWindow", device, collapsed: bool = False) -> None:
        """``collapsed``: uma linha só com o resumo e "Ajustar"; os controles abrem ao clicar (página do mouse)."""
        super().__init__()
        self.win, self.device = win, device
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 14 if collapsed else 18, 22, 14 if collapsed else 20)
        outer.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("Calibração de cor", "h2"), 0 if collapsed else 1)
        self.summary = label("", "small")
        if collapsed:
            head.addWidget(self.summary, 1)
        reset = button("Zerar", "quiet", tip="Voltar a mandar a cor sem correção")
        reset.clicked.connect(self._reset)
        head.addWidget(reset)
        self.toggle = button("Ajustar ▾", "quiet")
        self.toggle.setVisible(collapsed)
        self.toggle.clicked.connect(self._toggle_body)
        head.addWidget(self.toggle)
        outer.addLayout(head)
        self.body = QWidget()
        self.body.setObjectName("clear")
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        outer.addWidget(self.body)
        self.body.setVisible(not collapsed)
        lay.addWidget(label("Se este aparelho puxa para uma cor, baixe o canal dela até ficar no mesmo tom dos "
                            "outros. Vale só para ele.", "small", wrap=True))
        gains = win.manager.config.calibration.get(device.id) or [1.0, 1.0, 1.0]
        self.sliders: list[QSlider] = []
        self.values = []
        for name, gain in zip(CHANNELS, gains):
            row = QHBoxLayout()
            row.setSpacing(12)
            title = label(name, "field")
            title.setFixedWidth(76)
            row.addWidget(title)
            s = QSlider(Qt.Horizontal)
            s.setRange(10, 100)
            s.setValue(round(gain * 100))
            s.setAccessibleName(f"Calibração: {name.lower()}")
            row.addWidget(s, 1)
            value = label(f"{s.value()}%", "small")
            value.setFixedWidth(40)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.addWidget(value)
            lay.addLayout(row)
            self.sliders.append(s)
            self.values.append(value)
        for s in self.sliders:
            s.valueChanged.connect(lambda *_: self._changed(final=not any(x.isSliderDown() for x in self.sliders)))
            s.sliderReleased.connect(lambda: self._changed(final=True))
        lay.addWidget(label("Cor de teste, acesa em todos os aparelhos para comparar", "field", wrap=True))
        current = win.manager.engine.test_color
        self.test = ChipGroup([(key, text) for key, text, _ in TESTS],
                              next((key for key, _, color in TESTS if color == current), ""))
        self.test.changed.connect(self._test)
        lay.addWidget(self.test)
        self._summarize()

    def _toggle_body(self) -> None:
        show = not self.body.isVisibleTo(self)
        self.body.setVisible(show)
        self.toggle.setText("Fechar ▴" if show else "Ajustar ▾")

    def _summarize(self) -> None:
        values = [s.value() for s in self.sliders]
        self.summary.setText(" · ".join(f"{v}%" for v in values) + ("  (padrão)" if values == [100, 100, 100] else ""))

    def _test(self, key: str) -> None:
        self.win.manager.set_test_color(next((color for k, _, color in TESTS if k == key), None))
        self.test.set_value(key)

    def _changed(self, final: bool) -> None:
        for s, value in zip(self.sliders, self.values):
            value.setText(f"{s.value()}%")
        self._summarize()
        self.win.manager.set_calibration(self.device, [s.value() / 100 for s in self.sliders])
        if final:  # modos do próprio aparelho recebem a cor só ao aplicar
            if self.win.manager.settings(self.device).mode.startswith("hw:"):
                self.win._submit_apply([self.device.id], "")
            self.win._save_timer.start()

    def _reset(self) -> None:
        for s in self.sliders:
            s.blockSignals(True)
            s.setValue(100)
            s.blockSignals(False)
        self._changed(final=True)
