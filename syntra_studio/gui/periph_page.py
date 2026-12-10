"""Página de um mouse ou fone identificado pelo Windows (``inventory``): nome, ID USB, foto e o que falta para a luz."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QSlider, QWidget

from .. import inventory, winmouse
from .device_photos import photo_menu
from .mouse_panel import MousePanel
from .rapoo_panel import RapooPanel
from .pages import page_base, section
from .widgets import ThemedWidget, ToggleSwitch, button, label, paint_device_card

KIND_ICON = {"mouse": "mouse", "headset": "headset", "keyboard": "keyboard"}
KIND_NAME = {"mouse": "Mouse", "headset": "Fone", "keyboard": "Teclado"}
# o que o software oficial de cada aparelho faz (telas enviadas pelo usuário) e o Syntra ainda não
PLANNED = {
    "mouse": ("<b>Botões</b> e <b>macros</b>, <b>DPI</b> (estágios), <b>taxa de polling</b>, <b>perfis</b>, <b>bateria</b> e "
              "<b>luz</b> (fixa, respiração, neon, fluxo, desligada; brilho, velocidade, cor RGB, efeito do logo e do DPI)."),
    "headset": ("<b>Equalizador</b>, <b>Footstep Booster</b>, <b>som espacial</b>, <b>microfone</b> (ganho e tom lateral), "
                "<b>iluminação</b>, volume e bateria."),
}


class _Card(QWidget, ThemedWidget):
    """O mesmo card do Início, em tamanho fixo, com a foto (ou o desenho) do aparelho."""

    def __init__(self, name: str, icon: str, photo) -> None:
        super().__init__()
        self.name, self.icon, self.photo = name, icon, photo
        self.setFixedSize(230, 168)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        paint_device_card(self, g, QRectF(self.rect()).adjusted(3, 3, -3, -3), self.palette_, self.name, self.icon,
                          self.photo(), [], False, "")


class PeriphPage(QWidget):
    def __init__(self, win, periph) -> None:
        super().__init__()
        self.win = win
        self.periph = periph
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        name = win.prefs.device_name(self.dev_id, periph.name)
        page, lay = page_base(label(name, "h1"), f"{KIND_NAME.get(periph.kind, 'Aparelho')} identificado pelo Windows")
        outer.addWidget(page)

        info, il = section("Identificação")
        self.card = _Card(name, KIND_ICON.get(periph.kind, "generic"), lambda: win.photos.image(self.dev_id))
        il.addWidget(self.card, 0, Qt.AlignLeft)
        rows = [("Nome", periph.name), ("ID USB (VID:PID)", periph.ids or "não aparece como USB (conexão sem fio ou Bluetooth)"),
                ("Como foi reconhecido", periph.note or "pelo ID")]
        for k, v in rows:
            il.addWidget(label(f"<b>{k}:</b> {v}", None, wrap=True))
        photo = button("Foto…", "quiet")
        photo.clicked.connect(lambda: photo_menu(win, self.dev_id, photo, photo.mapToGlobal(photo.rect().bottomLeft())))
        il.addWidget(photo, 0, Qt.AlignLeft)
        lay.addWidget(info)

        if periph.kind == "mouse" and winmouse.supported() and not periph.rapoo:   # no Rapoo vai depois do painel
            lay.addWidget(self._windows_section())
        if periph.kind == "keyboard":
            from .keyboard_boxes import AutoClickBox, MacrosBox, StickyLocksBox

            if periph.name == inventory.K619_NAME:
                from . import k619_light

                self.k619_light = k619_light.build(win)
                lay.addWidget(self.k619_light)
            self.keys_box = StickyLocksBox(win)
            lay.addWidget(self.keys_box)
            lay.addWidget(MacrosBox(win))
            lay.addWidget(AutoClickBox(win))
            if periph.name == inventory.K619_NAME:
                from . import k619_box

                box, self.k619 = k619_box.build(win)
                lay.addWidget(box)
            elif periph.name != inventory.GENERIC_KEYBOARD:
                note, nl = section("Luz do teclado", "O software oficial deste modelo controla a luz; o Syntra Studio ainda não.")
                nl.addWidget(label("O Syntra reconhece o modelo, mas o protocolo de luz dele ainda não foi mapeado: nada é enviado ao "
                                   "teclado. Tecla de Aderência, travas, macros e auto clique acima funcionam por software, no Windows.",
                                   "small", wrap=True))
                lay.addWidget(note)
        elif periph.controllable:
            self.panel = MousePanel(win, self.dev_id)
            lay.addWidget(self.panel)
        elif periph.rapoo:
            self.panel = RapooPanel(win, self.dev_id, periph.ids)
            lay.addWidget(self.panel)
            if winmouse.supported():   # o desenho do mouse vem primeiro; os ajustes do Windows ficam abaixo
                lay.addWidget(self._windows_section())
        elif periph.kind == "mouse":
            plain, pl = section("Recursos do aparelho", "O que o Syntra controla neste mouse.")
            pl.addWidget(label("O Syntra só controla DPI, bateria e luz do <b>Redragon Vampire Elite M686</b>. Neste mouse valem "
                               "os ajustes do Windows acima; nada é enviado ao aparelho.", "small", wrap=True))
            lay.addWidget(plain)
        else:
            light, ll = section("Recursos do aparelho", "O que o software do fabricante faz e o Syntra Studio ainda não.")
            todo = PLANNED.get(periph.kind, "")
            ll.addWidget(label(todo + "<br><br>O protocolo deste aparelho está em estudo: nada é enviado a ele por enquanto. "
                               "A luz, quando chegar, será personalizável (cores e efeitos à sua escolha).", "small", wrap=True))
            lay.addWidget(light)
        lay.addStretch()

    # -- ajustes do Windows (valem para qualquer mouse) --------------------------------------------------------
    def _windows_section(self) -> QWidget:
        box, bl = section("Ajustes do mouse no Windows",
                          "São os mesmos do Painel de Controle e valem para todos os mouses; o Windows guarda sozinho.")
        self.wm = winmouse.WinMouse()
        cur = self.wm.read()
        self._wm_busy = True

        def row(text: str, lo: int, hi: int, val: int, unit: str, on_change) -> None:
            line = QHBoxLayout()
            line.addWidget(label(text, "field"))
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(val)
            sl.setMinimumWidth(180)
            vl = label(f"{val}{unit}", "value")
            sl.valueChanged.connect(lambda v: vl.setText(f"{v}{unit}"))
            sl.valueChanged.connect(lambda v: None if self._wm_busy or sl.isSliderDown() else on_change(v))
            sl.sliderReleased.connect(lambda: on_change(sl.value()))
            line.addWidget(sl, 1)
            line.addWidget(vl)
            bl.addLayout(line)
            self._wm_rows.append((sl, vl, unit))

        self._wm_rows: list = []
        row("Velocidade do ponteiro", *winmouse.SPEED_RANGE, cur.speed, "", self.wm.set_speed)
        row("Rolagem (linhas por clique)", *winmouse.SCROLL_RANGE, cur.scroll, "", self.wm.set_scroll)
        row("Duplo clique", *winmouse.DOUBLE_CLICK_RANGE, cur.double_click, " ms", self.wm.set_double_click)
        self.precision = ToggleSwitch("Aceleração (aprimorar a precisão do ponteiro)", cur.precision)
        self.precision.toggled.connect(lambda on: None if self._wm_busy else self.wm.set_precision(on))
        bl.addWidget(self.precision)
        reset = button("Restaurar padrão do Windows", "quiet")
        reset.clicked.connect(self._wm_reset)
        bl.addWidget(reset, 0, Qt.AlignLeft)
        self._wm_busy = False
        return box

    def _wm_reset(self) -> None:
        self.wm.reset()
        cur = self.wm.read()
        self._wm_busy = True
        for (sl, vl, unit), v in zip(self._wm_rows, (cur.speed, cur.scroll, cur.double_click)):
            sl.setValue(v)
            vl.setText(f"{v}{unit}")
        self.precision.setChecked(cur.precision)
        self._wm_busy = False

    @property
    def dev_id(self) -> str:
        return self.periph.key

    def flush(self) -> None:
        panel = getattr(self, "panel", None)
        if panel is not None:
            panel.flush()

    def refresh(self, source=None) -> None:
        self.card.update()

    def tick(self) -> None:
        pass
