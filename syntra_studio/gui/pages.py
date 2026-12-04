"""Telas do Syntra Studio: Todos os dispositivos, um dispositivo, Perfis e Ajustes."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMenu, QMessageBox, QScrollArea, QSizePolicy,
    QSpinBox,
    QVBoxLayout, QWidget,
)

from .. import __version__, autostart, elevation
from ..color import RGB
from ..devices.base import Device
from ..effects import EffectState
from .editor import LightingEditor, Target, mode_info, norm_mode, preview_frame, settings_target
from .store import Profile
from .widgets import (
    DEVICE_ICONS, ZONE_KINDS, ChipGroup, Section, ElidedLabel, IconBadge, KeyMap, LightBar, Stepper, ToggleSwitch, button, clear_layout,
    default_icon, hline, icon_pixmap, label, make_icon,
)

if TYPE_CHECKING:
    from .app import MainWindow


# ================================================================ ajudantes
def page_scroll(content: QWidget) -> QScrollArea:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    # sempre presente: se aparecesse/sumisse ao abrir um painel, a largura mudaria e o texto/cards pulariam
    sc.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
    content.setObjectName("clear")
    sc.setWidget(content)
    return sc


def section(title: str | None = None, hint: str | None = None, action: QWidget | None = None) -> tuple[QFrame, QVBoxLayout]:
    f = Section()
    lay = QVBoxLayout(f)
    lay.setContentsMargins(22, 18, 22, 20)
    lay.setSpacing(14)
    if title:
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "h2"))
        if hint:
            col.addWidget(label(hint, "muted", wrap=True))
        head.addLayout(col, 1)
        if action is not None:
            head.addWidget(action, 0, Qt.AlignTop)
        lay.addLayout(head)
    return f, lay


def page_base(title_widget: QWidget, subtitle: str | QWidget = "", actions: list[QWidget] = ()) -> tuple[QWidget, QVBoxLayout]:
    """Página com rolagem; conteúdo limitado em largura para não esticar demais."""
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    content = QWidget()
    outer.addWidget(page_scroll(content))
    wrap = QHBoxLayout(content)
    wrap.setContentsMargins(40, 30, 40, 40)
    col = QWidget()
    col.setObjectName("clear")
    col.setMaximumWidth(1560)
    wrap.addWidget(col, 1)
    lay = QVBoxLayout(col)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(18)
    head = QHBoxLayout()
    head.setSpacing(12)
    t = QVBoxLayout()
    t.setSpacing(4)
    t.addWidget(title_widget)
    if isinstance(subtitle, QWidget):
        t.addWidget(subtitle)
    elif subtitle:
        t.addWidget(label(subtitle, "muted", wrap=True))
    head.addLayout(t, 1)
    for a in actions:
        head.addWidget(a, 0, Qt.AlignTop)
    lay.addLayout(head)
    return page, lay


def confirm(parent: QWidget, title: str, text: str, ok: str) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Question)
    yes = box.addButton(ok, QMessageBox.AcceptRole)
    cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is yes


class NameDialog(QDialog):
    def __init__(self, parent: QWidget, title: str, prompt: str, value: str, ok: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(8)
        lay.addWidget(label(title, "h2"))
        lay.addWidget(label(prompt, "muted", wrap=True))
        self.edit = QLineEdit(value)
        self.edit.setMaxLength(40)
        self.edit.setAccessibleName(prompt)
        lay.addWidget(self.edit)
        self.err = label("", "error")
        lay.addWidget(self.err)
        row = QHBoxLayout()
        row.addStretch()
        c = button("Cancelar", "quiet")
        c.clicked.connect(self.reject)
        s = button(ok, "primary")
        s.setDefault(True)
        s.clicked.connect(self._ok)
        self.edit.returnPressed.connect(self._ok)
        row.addWidget(c)
        row.addWidget(s)
        lay.addLayout(row)

    def _ok(self) -> None:
        if not self.edit.text().strip():
            self.err.setText("Digite um nome.")
            return
        self.accept()

    @classmethod
    def ask(cls, parent, title, prompt, value="", ok="Salvar") -> str | None:
        d = cls(parent, title, prompt, value, ok)
        d.edit.selectAll()
        return d.edit.text().strip() if d.exec() else None


def led_count(d: Device) -> int:
    return sum(sum(1 for x in z.labels if x) if z.matrix and z.labels else z.led_count for z in d.zones)


# ======================================================== Todos os dispositivos
class _ClickCard(QFrame):
    """Card inteiro clicável (a chave e outros controles dentro dele continuam funcionando)."""

    def __init__(self, on_click) -> None:
        super().__init__()
        self._on_click = on_click

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self._on_click()
        super().mouseReleaseEvent(ev)


class AllPage(QWidget):
    """Um efeito para todos os dispositivos marcados, de uma vez."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.power = button("Apagar tudo")
        self.power.clicked.connect(win.toggle_lights)
        page, lay = page_base(label("Todos os dispositivos", "h1"),
                              "Um efeito para todos os dispositivos marcados, no mesmo ritmo.", [self.power])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        self.empty, el = section("Nenhum dispositivo encontrado")
        self.empty_text = label("", "muted", wrap=True)
        el.addWidget(self.empty_text)
        retry = button("Procurar de novo", "primary")
        retry.clicked.connect(lambda: win.scan(rescan=True))
        el.addWidget(retry, 0, Qt.AlignLeft)
        lay.addWidget(self.empty)

        self.devs, self.devs_lay = section("Seus dispositivos",
                                           "Clique num dispositivo para ajustar só ele. A chave diz se ele segue o efeito "
                                           "de todos, logo abaixo.")
        self.rows = QGridLayout()
        self.rows.setHorizontalSpacing(12)
        self.rows.setVerticalSpacing(12)
        self.devs_lay.addLayout(self.rows)
        lay.addWidget(self.devs)

        self.lighting, ll = section("Efeito de todos")
        g = win.manager.config.global_settings
        self.editor = LightingEditor(win, settings_target(g), self._changed)
        ll.addWidget(self.editor)
        lay.addWidget(self.lighting)
        lay.addStretch()
        self.bars: dict[str, LightBar] = {}

    def rebuild(self) -> None:
        win = self.win
        clear_layout(self.rows)
        self.bars = {}
        cols = 3
        for i, d in enumerate(win.devices):
            card = _ClickCard(lambda d=d: win.go(f"dev:{d.id}"))
            card.setObjectName("zoneEditor")
            card.setCursor(Qt.PointingHandCursor)
            card.setToolTip(f"Abrir {win.device_name(d)}")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 14)
            cl.setSpacing(8)
            top = QHBoxLayout()
            top.setSpacing(10)
            badge = IconBadge(win.device_icon(d), 32)
            win.theme_widget(badge)
            top.addWidget(badge)
            col = QVBoxLayout()
            col.setSpacing(1)
            name = ElidedLabel(win.device_name(d))
            name.setObjectName("field")
            col.addWidget(name)
            s = win.manager.settings(d)
            state = ("Com o software do fabricante" if getattr(s, "released", False)
                     else mode_info(d, s.mode)["name"])
            col.addWidget(label(state, "small"))
            top.addLayout(col, 1)
            off = norm_mode(s.mode) == "sw:off"
            pw = button("", "icon", tip="Ligar este dispositivo" if off else "Desligar só este dispositivo", size=30,
                        icon=make_icon("power", win.palette.error if off else win.palette.text, 16))
            pw.setAccessibleName(f"Ligar ou desligar {win.device_name(d)}")
            pw.clicked.connect(lambda _=False, d=d: win.toggle_device_power(d))
            top.addWidget(pw, 0, Qt.AlignTop)
            sw = ToggleSwitch("", d.id not in win.prefs.all_excluded)
            sw.setAccessibleName(f"Incluir {win.device_name(d)} no efeito de todos")
            sw.setToolTip("Segue o efeito de todos")
            sw.toggled.connect(lambda on, d=d: win.set_included(d.id, on))
            win.theme_widget(sw)
            top.addWidget(sw, 0, Qt.AlignTop)
            cl.addLayout(top)
            bar = LightBar(6)
            win.theme_widget(bar)
            self.bars[d.id] = bar
            cl.addWidget(bar)
            self.rows.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            self.rows.setColumnStretch(c, 1)
        self.refresh()

    def refresh(self, source=None) -> None:
        win = self.win
        has = bool(win.devices)
        self.empty.setVisible(not has)
        self.empty_text.setText("Procurando dispositivos…" if win.scanning else (
            f"A detecção de dispositivos não está disponível: {win.manager.openrgb_error}." if win.manager.openrgb_error else
            "Feche o Razer Synapse, o software da Nollie e outros programas de RGB (eles disputam o USB) e procure de novo."))
        self.lighting.setVisible(has)
        self.devs.setVisible(has)
        self.power.setVisible(has)
        self.power.setText("Apagar tudo" if win.lights_on else "Acender tudo")
        self.power.setIcon(make_icon("power", win.palette.text, 16))
        if source is not self.editor:
            self.editor.refresh()

    def _changed(self, final: bool) -> None:
        self.win.apply_to_all(final)

    def tick(self) -> None:
        for dev_id, bar in self.bars.items():
            frame = self.win.frames.get(dev_id)
            if frame:
                bar.set_colors([c for zi in sorted(frame) for c in frame[zi]])


# ================================================================== Dispositivo
class ZoneRow(QFrame):
    """Uma saída do dispositivo (ex.: canal da Nollie): nome, tipo, LEDs, efeito próprio."""

    MIME = "application/x-syntra-zone"

    def _start_drag(self, _ev) -> None:
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        md = QMimeData()
        md.setData(self.MIME, f"{self.device.id}|{self.zi}".encode())
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.setPixmap(self.grab().scaledToWidth(min(self.width(), 480)))
        drag.exec(Qt.DropAction.MoveAction)

    def _src(self, ev):
        if not ev.mimeData().hasFormat(self.MIME):
            return None
        dev, zi = bytes(ev.mimeData().data(self.MIME)).decode().rsplit("|", 1)
        return int(zi) if dev == self.device.id else None

    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        if self._src(ev) is not None:
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:  # noqa: N802
        src = self._src(ev)
        if src is None or src == self.zi:
            return
        ev.acceptProposedAction()
        step = 1 if self.zi > src else -1
        for i in range(src, self.zi - step, step):  # desloca a peça até o lugar onde foi solta
            self.win.manager.move_zone(self.device, i, i + step)
        QTimer.singleShot(0, lambda: self.win.move_zone(self.device, self.zi - step, self.zi))

    def __init__(self, page: "DevicePage", zi: int, first: bool) -> None:
        super().__init__()
        self.setObjectName("row")
        self.setProperty("first", first)
        self.page = page
        self.win = win = page.win
        self.device = d = page.device
        self.zi = zi
        zone = d.zones[zi]
        meta = win.prefs.zone_meta(d.id, zi)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        if hasattr(d, "move_zone") and len(d.zones) > 1:  # alça para arrastar a saída para outra posição
            grip = label("⠿", "channel")
            grip.setToolTip("Arraste para mudar a ordem")
            grip.setCursor(Qt.CursorShape.OpenHandCursor)
            grip.mousePressEvent = self._start_drag
            top.addWidget(grip)
            self.setAcceptDrops(True)
        num = label(str(zi + 1), "channel")
        num.setFixedWidth(18)
        num.setToolTip(f"Saída {zi + 1} ({zone.name})")
        top.addWidget(num)
        self.kind = button("", "icon", tip="Tipo da saída", size=34)
        self.kind.setIconSize(QSize(20, 20))
        menu = QMenu(self.kind)
        for key, text in ZONE_KINDS:
            menu.addAction(QIcon(icon_pixmap(key, win.palette.text, 18)), text, lambda k=key: self._set_kind(k))
        self.kind.setMenu(menu)
        self.kind.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0; }")
        top.addWidget(self.kind)
        self.name = QLineEdit(meta.get("name", ""))
        self.name.setObjectName("inline")
        self.name.setPlaceholderText(zone.name)
        self.name.setAccessibleName(f"Nome da saída {zi + 1}")
        self.name.setToolTip("Dê um nome para esta saída (ex.: Bomba do water cooler)")
        self.name.editingFinished.connect(self._rename)
        top.addWidget(self.name, 1)
        resizable = {z: (lo, hi) for z, lo, hi in d.resizable_zones()}
        self.spin = None
        if zi in resizable:
            lo, hi = resizable[zi]
            self.spin = Stepper(lo, hi, zone.led_count, "LEDs", f"Quantidade de LEDs da saída {zi + 1}")
            self.spin.setToolTip(f"Quantos LEDs estão ligados nesta saída ({lo} a {hi})")
            self._resize_timer = QTimer(self, singleShot=True, interval=700)
            self._resize_timer.timeout.connect(self._resize)
            self.spin.valueChanged.connect(lambda *_: self._resize_timer.start())
            top.addWidget(self.spin)
        else:
            top.addWidget(label(f"{zone.led_count} LEDs", "value"))
        if hasattr(d, "move_zone") and len(d.zones) > 1:  # trocar a ordem: a saída 1 passa a ser a peça certa
            for text, delta, tip in (("↑", -1, "Subir esta saída"), ("↓", 1, "Descer esta saída")):
                mv = button(text, "square", tip=tip)
                mv.setFixedSize(30, 30)
                to = zi + delta
                mv.setEnabled(0 <= to < len(d.zones))
                mv.clicked.connect(lambda _=False, to=to: win.move_zone(d, zi, to))
                top.addWidget(mv)
        blink = button("", "icon", tip="Piscar só esta saída", size=34, icon=make_icon("light", win.palette.text, 18))
        blink.setAccessibleName(f"Piscar a saída {zi + 1}")
        blink.clicked.connect(lambda: win.identify(d, zi))
        top.addWidget(blink)
        self.power = button("", "icon", tip="Desligar só esta saída", size=34)
        self.power.setCheckable(True)
        self.power.setAccessibleName(f"Desligar a saída {zi + 1}")
        self.power.clicked.connect(self._toggle_power)
        top.addWidget(self.power)
        self.own = ToggleSwitch("Efeito próprio", str(zi) in (win.manager.settings(d).zones or {}))
        self.own.toggled.connect(self._toggle_own)
        win.theme_widget(self.own)
        top.addWidget(self.own)
        lay.addLayout(top)
        self.bar = LightBar(5)
        win.theme_widget(self.bar)
        bl = QHBoxLayout()
        bl.setContentsMargins(28, 0, 0, 0)
        bl.addWidget(self.bar)
        lay.addLayout(bl)
        self.editor_box = None
        self._update_kind()
        self._build_editor()
        self._sync_power()

    def _update_kind(self) -> None:
        kind = self.win.prefs.zone_meta(self.device.id, self.zi).get("kind", "strip")
        self.kind.setIcon(make_icon(kind, self.win.palette.text, 20))
        self.kind.setToolTip(f"Tipo: {dict(ZONE_KINDS).get(kind, 'Outro')} (clique para mudar)")

    def _set_kind(self, kind: str) -> None:
        self.win.prefs.set_zone(self.device.id, self.zi, kind=kind)
        self.win.save_prefs()
        self._update_kind()

    def _rename(self) -> None:
        self.win.prefs.set_zone(self.device.id, self.zi, name=self.name.text().strip())
        self.win.save_prefs()
        self.win.canvas_page.refresh()

    def _resize(self) -> None:
        if self.spin.value() != self.device.zones[self.zi].led_count:
            self.win.resize_zones(self.device, {self.zi: self.spin.value()})

    def _zones(self) -> dict:
        s = self.win.manager.settings(self.device)
        if s.zones is None:
            s.zones = {}
        return s.zones

    def _is_off(self) -> bool:
        z = (self.win.manager.settings(self.device).zones or {}).get(str(self.zi))
        return bool(z) and norm_mode(z.get("mode")) == "sw:off"

    def _sync_power(self) -> None:
        off = self._is_off()
        self.power.setChecked(off)
        self.power.setIcon(make_icon("power", self.win.palette.error if off else self.win.palette.text, 18))
        self.power.setToolTip("Ligar esta saída de novo" if off else "Desligar só esta saída")

    def _toggle_power(self) -> None:
        """Apaga só esta saída (um pente, uma fan); clicar de novo volta a seguir o dispositivo."""
        zones = self._zones()
        if self._is_off():
            zones.pop(str(self.zi), None)
        else:
            s = self.win.manager.settings(self.device)
            zones[str(self.zi)] = {"mode": "sw:off", "colors": list(s.colors[:2]), "speed": s.speed,
                                   "brightness": s.brightness}
        self.own.blockSignals(True)
        self.own.setChecked(str(self.zi) in zones)
        self.own.blockSignals(False)
        self._sync_power()
        self._build_editor()
        self.win.request_apply([self.device], f"zone:{self.device.id}", final=True, quiet=True)

    def _toggle_own(self, on: bool) -> None:
        s = self.win.manager.settings(self.device)
        zones = self._zones()
        if on:
            base = s.mode if not mode_info(self.device, s.mode)["hw"] else "sw:static"
            zones[str(self.zi)] = {"mode": norm_mode(base), "colors": list(s.colors[:2]), "speed": s.speed,
                                   "brightness": s.brightness}
        else:
            zones.pop(str(self.zi), None)
        self._build_editor()
        self.win.request_apply([self.device], f"zone:{self.device.id}", final=True, quiet=True)

    def _build_editor(self) -> None:
        if self.editor_box is not None:
            self.editor_box.hide()
            self.editor_box.deleteLater()
            self.editor_box = None
        hw_device = mode_info(self.device, self.win.manager.settings(self.device).mode)["hw"]
        self.own.setEnabled(not hw_device)
        self.own.setToolTip("Para usar efeito por saída, escolha um efeito do app no dispositivo (não um modo do dispositivo)."
                            if hw_device else "Esta saída deixa de seguir o dispositivo e ganha cor e efeito próprios.")
        if not self.own.isChecked() or hw_device:
            return
        z = self._zones().setdefault(str(self.zi), {})

        def get():
            s = self.win.manager.settings(self.device)
            return {"mode": z.get("mode", "sw:static"), "colors": list(z.get("colors") or s.colors),
                    "speed": z.get("speed", s.speed), "brightness": z.get("brightness", s.brightness), "direction": 1}

        def put(changes):
            z.update({k: v for k, v in changes.items() if k != "direction"})

        box = QFrame()
        box.setObjectName("zoneEditor")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(16, 14, 16, 14)
        ed = LightingEditor(self.win, Target(get, put),
                            lambda final: self.win.request_apply([self.device], f"zone:{self.device.id}:{self.zi}", final, quiet=True))
        bl.addWidget(ed)
        self.win.theme_widget(box)
        self.layout().addWidget(box)
        self.editor_box = box


class DevicePage(QWidget):
    def __init__(self, win: "MainWindow", device: Device) -> None:
        super().__init__()
        self.win = win
        self.device = d = device
        self.badge = IconBadge(win.device_icon(d), 44)
        self.icon_btn = button("", "icon", tip="Trocar o ícone", size=44)
        self.icon_btn.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0; }")
        ib = QHBoxLayout(self.icon_btn)
        ib.setContentsMargins(0, 0, 0, 0)
        ib.addWidget(self.badge)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        menu = QMenu(self.icon_btn)
        for key, text in DEVICE_ICONS:
            menu.addAction(QIcon(icon_pixmap(key, win.palette.text, 18)), text, lambda k=key: self._set_icon(k))
        menu.addSeparator()
        menu.addAction("Usar o ícone automático", lambda: self._set_icon(None))
        self.icon_btn.setMenu(menu)
        self.title = QLineEdit(win.device_name(d))
        self.title.setObjectName("title")
        self.title.setPlaceholderText(d.name)
        self.title.setAccessibleName("Nome do dispositivo")
        self.title.setToolTip("Clique para renomear; apague o nome para voltar ao original")
        self.title.editingFinished.connect(self._rename)
        head = QWidget()
        head.setObjectName("clear")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(12)
        hl.addWidget(self.icon_btn)
        hl.addWidget(self.title, 1)
        ident = button("Identificar", None, tip="Pisca o dispositivo em branco por 3 segundos para você achá-lo")
        ident.setIcon(make_icon("light", win.palette.text, 16))
        ident.setEnabled(not getattr(d, "static_only", False))
        if getattr(d, "static_only", False):
            ident.setToolTip("Este teclado grava na memória interna; use o botão Gravar na memória.")
        ident.clicked.connect(lambda: win.identify(d))
        hl.addWidget(ident)
        zones = [z for z in d.zones if z.led_count]
        n = led_count(d)
        sub = (f"{d.name}, " if win.device_name(d) != d.name else "") + f"{n} LED{'s' if n != 1 else ''}" + (
            f" em {len(d.zones)} saídas" if len(d.zones) > 1 else "")
        loc = getattr(getattr(d, "ctrl", None), "location", "")
        self.subtitle = label(sub, "muted")
        self.subtitle.setToolTip(loc)
        page, lay = page_base(head, self.subtitle)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.err = label("", "error")
        lay.addWidget(self.err)

        self.bar = LightBar(10)
        win.theme_widget(self.bar)
        lay.addWidget(self.bar)

        # Controle: o Syntra Studio pode soltar o dispositivo para o software do fabricante
        cs, cl = section()
        crow = QHBoxLayout()
        self.control = ToggleSwitch("Controlar pelo Syntra Studio", not win.manager.settings(d).released)
        self.control.setToolTip("Desligado: o Syntra Studio para de enviar cores e o software do fabricante assume")
        self.control.toggled.connect(self._toggle_control)
        win.theme_widget(self.control)
        crow.addWidget(self.control)
        cl.addLayout(crow)
        self.released_note = label("O Syntra Studio não está mandando nada para este dispositivo: ele fica com o software "
                                   "do fabricante (ex.: Razer Synapse, software da placa de vídeo). Ligue de novo para retomar.",
                                   "muted", wrap=True)
        cl.addWidget(self.released_note)
        lay.addWidget(cs)
        self._controlled: list[QWidget] = [self.bar]

        has_matrix = bool(d.zones and d.zones[0].matrix)
        sec, sl = section("Iluminação")
        self.editor = LightingEditor(win, settings_target(win.manager.settings(d)), self._changed, d,
                                     allow_hw=True, allow_custom=has_matrix)
        sl.addWidget(self.editor)
        lay.addWidget(sec)
        self._controlled.append(sec)
        self._ucal_edit_sections = [sec] if getattr(d, "kind", "") == "ucal" else []

        if getattr(d, "static_only", False):
            sl.addWidget(label("As alterações ficam no rascunho local. Nada é enviado ao teclado enquanto você edita. "
                               "Use a opção Gravar na memória do teclado para aplicar tudo em uma única gravação. "
                               "Efeitos animados viram uma imagem estática; para animação, use os efeitos internos "
                               "do teclado (Fn + teclas).",
                               "muted", wrap=True))
        self.layers_box = None
        if has_matrix and not getattr(d, "static_only", False):  # efeito personalizado: efeito + camadas
            from .layers_box import LayersBox

            ls, ll = section("Efeito personalizado", "Combine o efeito com camadas por cima, como no Razer Chroma "
                                                     "Studio: ex.: Arco-íris + a tecla acende em branco ao apertar.")
            self.layers_box = LayersBox(win, d, self._changed)
            ll.addWidget(self.layers_box)
            lay.addWidget(ls)
            self._controlled.append(ls)

        self.keys = None
        if has_matrix:
            ks, kl = section("Teclas", "Escolha o efeito Pintar teclas e clique ou arraste sobre as teclas para pintá-las com a cor principal.")
            self.keys = KeyMap(d.zones[0])
            self.keys.setAccessibleName("Mapa de teclas")
            self.keys.painted.connect(self._paint)
            win.theme_widget(self.keys)
            kl.addWidget(self.keys)
            tools = QHBoxLayout()
            self.fill = button("Pintar todas")
            self.fill.clicked.connect(self._fill)
            self.clear_btn = button("Apagar todas", "quiet")
            self.clear_btn.clicked.connect(self._clear)
            tools.addWidget(self.fill)
            tools.addWidget(self.clear_btn)
            tools.addStretch()
            kl.addLayout(tools)
            lay.addWidget(ks)
            self._controlled.append(ks)
            if getattr(d, "kind", "") == "ucal":
                self._ucal_edit_sections.append(ks)

        self.zone_rows: list[ZoneRow] = []
        empty = [d.zones[zi].name for zi, _lo, _hi in d.resizable_zones() if zi < len(d.zones) and not d.zones[zi].led_count]
        if empty:  # a cor não chega a lugar nenhum até a pessoa informar os LEDs
            warn = label(f"⚠ {len(empty)} saída(s) com 0 LEDs ({', '.join(empty[:4])}{'…' if len(empty) > 4 else ''}). "
                         "Este dispositivo não informa sozinho quantos LEDs há em cada saída: preencha o número de LEDs "
                         "em Saídas, logo abaixo, senão a luz não muda.", "error", wrap=True)
            lay.insertWidget(1, warn)
        if len(d.zones) > 1 or d.resizable_zones():
            zs, zl = section("Saídas", "Dê nome e tipo a cada saída (fan, bomba, fita…). Cada uma pode seguir o dispositivo ou ter efeito próprio.")
            for zi in range(len(d.zones)):
                if d.zones[zi].matrix and has_matrix and zi == 0:
                    continue
                r = ZoneRow(self, zi, first=not self.zone_rows)
                self.zone_rows.append(r)
                zl.addWidget(r)
            lay.addWidget(zs)
            self._controlled.append(zs)
        del zones
        self.ucal = None
        if getattr(d, "kind", "") == "ucal":  # Redragon Ucal Pro direto por USB: calibração tecla -> LED
            from .ucal_page import UcalCalibration
            from .ucal_macros_page import UcalMacroPanel

            self.ucal = UcalCalibration(win, d, editable_sections=self._ucal_edit_sections,
                                         on_store=self._store_ucal_memory)
            # Personalização, macros e calibração ficam no próprio painel do teclado.
            lay.insertWidget(3, self.ucal.memory_box)
            self.ucal_macros = UcalMacroPanel(win, d)
            lay.addWidget(self.ucal_macros.box)
            lay.addWidget(self.ucal.calibration_box)
            self._controlled.extend([
                self.ucal.memory_box, self.ucal_macros.box, self.ucal.calibration_box
            ])
        if getattr(d, "kind", "") == "icue":  # fans que não acendem: teste guiado com relatório
            dsec, dl = section("Diagnóstico", "As fans não acendem ou acendem errado? O teste acende de jeitos "
                                              "diferentes, pergunta o que você viu e cria um relatório para enviar.")
            diag = button("Testar as fans", "primary")

            def open_diag():
                from .icue_diag_dialog import IcueDiagDialog

                IcueDiagDialog(win, d).exec()
            diag.clicked.connect(open_diag)
            dl.addWidget(diag, 0, Qt.AlignLeft)
            lay.addWidget(dsec)
        lay.addStretch()
        self._hw = mode_info(d, win.manager.settings(d).mode)["hw"]
        self.refresh()

    def _store_ucal_memory(self) -> None:
        """Grava a configuração atual uma única vez, mediante confirmação explícita."""
        settings = self.win.manager.settings(self.device)
        info = mode_info(self.device, settings.mode)
        if info["hw"] and info["effect"] == "global":
            colors = list(settings.colors) or ["#ffffff"]
            color = RGB.from_hex(colors[0])
            job = lambda: self.device.store_global(color)
            success = "Cor única gravada na memória do Ucal Pro."
        elif info["hw"]:
            effect_id = int(str(info["effect"]).removeprefix("native_"))
            colors = list(settings.colors) or ["#ffffff"]
            color = RGB.from_hex(colors[0]) if info["colors"] else None
            job = lambda: self.device.store_native_effect(
                effect_id, color, brightness=float(settings.brightness), speed=float(settings.speed)
            )
            success = f"Modo RGB nativo {info['name']} gravado na memória do Ucal Pro."
        else:
            frame = preview_frame(settings, self.device, 0.0, EffectState(), self.win.manager.canvas)
            if info["effect"] == "custom":
                job = lambda: self.device.store_custom_frame(frame)
                success = "Personalização por tecla gravada na memória do Ucal Pro."
            else:
                job = lambda: self.device.store_frame(frame)
                success = "Imagem estática do efeito gravada na memória do Ucal Pro."
        if self.ucal is not None:
            self.ucal.set_saving()
        def done(result, exc):
            if exc is not None:
                if self.ucal is not None:
                    self.ucal.set_save_error(str(exc))
                self.win.toast(f"Falha ao gravar no Ucal Pro: {exc}", "error")
                return
            if self.ucal is not None:
                self.ucal.mark_saved()
            self.win.toast(success)
        self.win.worker.submit(job, done)

    def _set_icon(self, icon: str | None) -> None:
        self.win.prefs.set_device(self.device.id, icon=icon)
        self.win.save_prefs()
        self.badge.set_icon(self.win.device_icon(self.device))
        self.win.device_meta_changed()

    def _rename(self) -> None:
        name = self.title.text().strip()
        if not name:
            self.title.setText(self.device.name)
        self.win.prefs.set_device(self.device.id, name=None if name in ("", self.device.name) else name)
        self.win.save_prefs()
        self.win.device_meta_changed()

    def _changed(self, final: bool) -> None:
        if getattr(self.device, "kind", "") == "ucal":
            self.win._save_timer.start()
            if self.ucal is not None:
                self.ucal.mark_pending()
        else:
            self.win.request_apply([self.device], f"dev:{self.device.id}", final, quiet=True)
        hw = mode_info(self.device, self.win.manager.settings(self.device).mode)["hw"]
        if hw != self._hw:  # saídas com efeito próprio só valem com efeito do app
            self._hw = hw
            for r in self.zone_rows:
                r._build_editor()
        self._paint_state()

    def _paint_state(self) -> None:
        if self.keys is None:
            return
        s = self.win.manager.settings(self.device)
        on = mode_info(self.device, s.mode)["effect"] == "custom"
        self.keys.paint_enabled = on
        self.keys.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.fill.setVisible(on)
        self.clear_btn.setVisible(on)

    def _custom(self) -> list[str]:
        s = self.win.manager.settings(self.device)
        n = self.device.zones[0].led_count
        if len(s.custom) < n:
            s.custom = s.custom + ["#000000"] * (n - len(s.custom))
        return s.custom

    def _paint(self, led: int) -> None:
        s = self.win.manager.settings(self.device)
        custom = self._custom()
        if custom[led] != s.colors[0]:
            custom[led] = s.colors[0]
            if getattr(self.device, "kind", "") == "ucal":
                self.win._save_timer.start()
                if self.ucal is not None:
                    self.ucal.mark_pending()
            else:
                self.win.request_apply([self.device], f"paint:{self.device.id}", final=False, quiet=True)

    def _fill(self) -> None:
        s = self.win.manager.settings(self.device)
        s.custom = [s.colors[0]] * len(self._custom())
        if getattr(self.device, "kind", "") == "ucal":
            self.win._save_timer.start()
            if self.ucal is not None:
                self.ucal.mark_pending()
        else:
            self.win.request_apply([self.device], f"paint:{self.device.id}", final=True, quiet=True)

    def _clear(self) -> None:
        self.win.manager.settings(self.device).custom = ["#000000"] * len(self._custom())
        if getattr(self.device, "kind", "") == "ucal":
            self.win._save_timer.start()
            if self.ucal is not None:
                self.ucal.mark_pending()
        else:
            self.win.request_apply([self.device], f"paint:{self.device.id}", final=True, quiet=True)

    def _toggle_control(self, on: bool) -> None:
        self.win.manager.settings(self.device).released = not on
        self.win.request_apply([self.device], f"ctl:{self.device.id}", True,
                               "Syntra Studio controlando de novo" if on else "Dispositivo liberado para o software do fabricante")
        self.refresh()
        self.win.device_meta_changed()

    def refresh(self, source=None) -> None:
        released = self.win.manager.settings(self.device).released
        self.released_note.setVisible(released)
        for w in self._controlled:
            w.setVisible(not released)
        err = self.win.device_errors.get(self.device.id)
        self.err.setText(f"Não foi possível aplicar: {err}" if err else "")
        self.err.setVisible(bool(err))
        if source is not self.editor:
            self.editor.refresh()
        self._paint_state()

    def tick(self) -> None:
        frame = self.win.frames.get(self.device.id)
        if not frame:
            return
        self.bar.set_colors([c for zi in sorted(frame) for c in frame[zi]])
        if self.keys is not None:
            self.keys.colors = frame.get(0, [])
            self.keys.update()
        for r in self.zone_rows:
            r.bar.set_colors(frame.get(r.zi, []))


# =================================================================== Perfis
class ProfilesPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        save = button("Salvar perfil atual", "primary")
        save.clicked.connect(win.create_profile)
        page, lay = page_base(label("Perfis", "h1"),
                              "Guarde as cores, efeitos, saídas e LEDs de todos os dispositivos e volte a eles com um clique.", [save])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.list, self.list_lay = section()
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        self.list_lay.addLayout(self.rows)
        lay.addWidget(self.list)
        self.empty, el = section("Nenhum perfil ainda",
                                 "Ajuste as luzes como gosta e clique em Salvar perfil atual. Dispositivos desconectados são pulados ao aplicar.")
        lay.addWidget(self.empty)
        lay.addStretch()

    def rebuild(self) -> None:
        win = self.win
        clear_layout(self.rows)
        present = {d.id for d in win.devices}
        for i, p in enumerate(win.profiles.profiles):
            row = QFrame()
            row.setObjectName("row")
            row.setProperty("first", i == 0)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 12, 0, 12)
            rl.setSpacing(14)
            from ..color import RGB
            bar = LightBar(28)
            bar.setFixedWidth(64)
            bar.set_colors([RGB.from_hex(c) for c in (p.colors() or ["#000000"])])
            win.theme_widget(bar)
            rl.addWidget(bar)
            col = QVBoxLayout()
            col.setSpacing(2)
            name = ElidedLabel(p.name)
            name.setStyleSheet("font-weight: 600;")
            col.addWidget(name)
            missing = [sd.name for k, sd in p.devices.items() if k not in present] if not win.scanning else []
            when = time.strftime("%d/%m/%Y", time.localtime(p.updated or p.created))
            n = len(p.devices)
            info = f"{n} dispositivo{'s' if n != 1 else ''}, salvo em {when}"
            col.addWidget(label(info, "small"))
            if missing:
                w = label(f"Ausente agora: {', '.join(missing)} (será pulado)", "warn")
                w.setWordWrap(True)
                col.addWidget(w)
            rl.addLayout(col, 1)
            if win.current_profile == p.id:
                rl.addWidget(label("Em uso", "value"))
            apply = button("Aplicar")
            apply.clicked.connect(lambda _=False, p=p: win.apply_profile(p))
            rl.addWidget(apply)
            more = button("", "icon", tip="Mais ações", icon=make_icon("more", win.palette.text))
            more.setAccessibleName(f"Mais ações do perfil {p.name}")
            more.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0; }")
            m = QMenu(more)
            m.addAction("Renomear", lambda p=p: self._rename(p))
            m.addAction("Duplicar", lambda p=p: self._duplicate(p))
            m.addAction("Substituir pelo estado atual", lambda p=p: self._overwrite(p))
            m.addSeparator()
            m.addAction("Excluir", lambda p=p: self._delete(p))
            more.setMenu(m)
            rl.addWidget(more)
            self.rows.addWidget(row)
        has = bool(win.profiles.profiles)
        self.list.setVisible(has)
        self.empty.setVisible(not has)

    def _rename(self, p: Profile) -> None:
        name = NameDialog.ask(self, "Renomear perfil", "Novo nome do perfil", p.name, "Renomear")
        if name:
            self.win.profiles.rename(p.id, name)
            self.win.profiles_changed(f"Perfil renomeado para {self.win.profiles.get(p.id).name}")

    def _duplicate(self, p: Profile) -> None:
        c = self.win.profiles.duplicate(p.id)
        if c:
            self.win.profiles_changed(f"Perfil duplicado: {c.name}")

    def _overwrite(self, p: Profile) -> None:
        if confirm(self, "Substituir perfil", f"Substituir {p.name} pelas luzes atuais?", "Substituir"):
            self.win.profiles.overwrite(p.id, self.win.manager)
            self.win.profiles_changed(f"Perfil {p.name} substituído")

    def _delete(self, p: Profile) -> None:
        if confirm(self, "Excluir perfil", f"Excluir o perfil {p.name}? Não dá para desfazer.", "Excluir"):
            self.win.profiles.delete(p.id)
            if self.win.current_profile == p.id:
                self.win.current_profile = None
            self.win.profiles_changed(f"Perfil {p.name} excluído")

    def refresh(self, source=None) -> None:
        pass

    def tick(self) -> None:
        pass


# ================================================================== Ajustes
class _Bridge(QObject):
    """Leva o resultado de uma thread de volta para a interface."""

    done = Signal(object)


class SettingsPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        cfg = win.manager.config
        page, lay = page_base(label("Ajustes", "h1"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        s, sl = section("Geral")
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(12)
        g.setColumnMinimumWidth(0, 92)
        g.setColumnStretch(1, 1)
        g.addWidget(label("Tema", "field"), 0, 0)
        self.theme = ChipGroup([("light", "Diurno"), ("dark", "Noturno"), ("system", "Igual ao Windows")], win.prefs.theme)
        self.theme.changed.connect(win.set_theme_choice)
        g.addWidget(self.theme, 0, 1)
        g.addWidget(label("Animações", "field"), 1, 0)
        self.motion = ToggleSwitch("Reduzir animações da interface", win.reduce_motion)
        self.motion.setMaximumWidth(320)
        self.motion.toggled.connect(win.set_reduce_motion)
        g.addWidget(self.motion, 1, 1)
        sl.addLayout(g)
        sl.addSpacing(6)
        if autostart.supported():
            sl.addWidget(label("Ao ligar o computador", "field"))
            choices = ([("off", "Não abrir"), ("admin", "Abrir na bandeja (como administrador)")]
                       if autostart.always_admin() else
                       [("off", "Não abrir"), ("normal", "Abrir na bandeja"), ("admin", "Abrir como administrador")])
            self.autostart = ChipGroup(choices, autostart.mode())
            self.autostart.setToolTip("O Syntra Studio abre sempre como administrador: assim controla RAM, placa-mãe "
                                      "e fans. Ao ligar o computador ele abre sozinho, sem perguntar.")
            self.autostart.changed.connect(win.set_autostart_mode)
            sl.addWidget(self.autostart)
        lay.addWidget(s)

        s, sl = section("Dispositivos",
                        "O Syntra Studio reconhece seus dispositivos sozinho: não é preciso instalar nenhum outro programa.")
        self.status = label("", None)
        sl.addWidget(self.status)
        self.round5_usb_status = label("", "small", wrap=True)
        sl.addWidget(self.round5_usb_status)
        row = QHBoxLayout()
        self.rescan = button("Procurar dispositivos")
        self.rescan.clicked.connect(lambda: win.scan(rescan=True))
        row.addWidget(self.rescan)
        if elevation.supported() and not elevation.is_admin():
            admin = button("Reabrir como administrador")
            admin.setToolTip("Memória RAM e alguns componentes da placa-mãe só aparecem como administrador (e com o driver PawnIO)")
            admin.clicked.connect(win.relaunch_as_admin)
            row.addWidget(admin)
        row.addStretch()
        sl.addLayout(row)
        adv_btn = button("Opções avançadas  ▸", "quiet")
        sl.addWidget(adv_btn, 0, Qt.AlignLeft)
        adv = QWidget()
        adv.setObjectName("clear")
        sl.addWidget(adv)
        sl = QVBoxLayout(adv)  # o resto da seção fica dentro do bloco avançado
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(10)
        adv.setVisible(cfg.icue_enabled)
        adv_btn.setText("Opções avançadas  ▾" if cfg.icue_enabled else "Opções avançadas  ▸")
        adv_btn.clicked.connect(lambda: (adv.setVisible(not adv.isVisible()), adv_btn.setText(
            "Opções avançadas  ▾" if adv.isVisible() else "Opções avançadas  ▸")))
        sl.addWidget(label("Algum aparelho não apareceu? Busque todos os aparelhos USB do computador para ver quais o "
                           "Syntra Studio controla. Os sem suporte vêm com o ID (VID:PID): copie a lista para pedir.",
                           "small", wrap=True))
        row = QHBoxLayout()
        self.usb_btn = button("Buscar todos os aparelhos USB")
        self.usb_btn.clicked.connect(self._scan_usb)
        row.addWidget(self.usb_btn)
        self.usb_copy = button("Copiar lista", "quiet")
        self.usb_copy.clicked.connect(lambda: QApplication.clipboard().setText(self._usb_text) or
                                      win.toast("Lista copiada"))
        self.usb_copy.setVisible(False)
        row.addWidget(self.usb_copy)
        row.addStretch()
        sl.addLayout(row)
        self.usb_list = label("", "small", wrap=True)
        self.usb_list.setTextFormat(Qt.RichText)
        self.usb_list.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sl.addWidget(self.usb_list)
        self._usb_text = ""
        self._usb_bridge = _Bridge()
        self._usb_bridge.done.connect(self._usb_done)

        sl.addWidget(label("Aparelhos Corsair (ex.: Commander Core XT) que não respondem pelo OpenRGB podem ser "
                           "controlados pelo iCUE SDK oficial. O iCUE fica aberto, com \"Habilitar SDK\" ligado nas "
                           "configurações dele, e o Syntra manda as cores através dele.", "small", wrap=True))
        row = QHBoxLayout()
        self.icue = ToggleSwitch("Controlar aparelhos Corsair pelo iCUE", cfg.icue_enabled)
        self.icue.setMaximumWidth(380)
        self.icue.toggled.connect(self._icue_toggled)
        row.addWidget(self.icue)
        row.addStretch()
        sl.addLayout(row)
        self.icue_state = label("", "small", wrap=True)
        sl.addWidget(self.icue_state)
        self._icue_bridge = _Bridge()
        self._icue_bridge.done.connect(self._icue_downloaded)
        self._icue_note()

        lay.addWidget(s)

        s, sl = section("Atualizações")
        sl.addWidget(label(f"Versão instalada: {__version__}", "field"))
        self.upd_state = label("", "muted", wrap=True)
        sl.addWidget(self.upd_state)
        self.upd_notes = label("", "small", wrap=True)
        self.upd_notes.setTextFormat(Qt.PlainText)
        sl.addWidget(self.upd_notes)
        row = QHBoxLayout()
        self.upd_install = button("Instalar e reabrir", "primary")
        self.upd_install.clicked.connect(lambda: win.updates.release and win.updates.install(win.updates.release))
        row.addWidget(self.upd_install)
        chk = button("Procurar atualizações agora")
        chk.clicked.connect(lambda: win.updates.check(silent=False))
        row.addWidget(chk)
        row.addStretch()
        sl.addLayout(row)
        upd = ToggleSwitch("Procurar atualizações sozinho ao abrir", cfg.check_updates)
        upd.setMaximumWidth(380)
        upd.toggled.connect(win.set_check_updates)
        sl.addWidget(upd)
        lay.addWidget(s)

        s, sl = section("Drivers e programas", "O que o Syntra usa por fora. Tudo gratuito, instalado pelo pacote "
                                                     "oficial (winget).")
        self.drv_rows = {}
        for key, name, why in (("pawnio", "PawnIO", "RGB da memória RAM, partes da placa-mãe, fans e sensores"),
                               ("rtss", "RivaTuner", "overlay dentro de qualquer jogo, até em tela cheia exclusiva"),
                               ("vigembus", "ViGEmBus", "controle virtual da correção de drift (só com a correção "
                                                        "ligada)"),
                               ("hidhide", "HidHide", "esconde o controle real dos jogos quando a correção de "
                                                      "drift está ligada")):
            row = QHBoxLayout()
            st = label("", None)
            st.setMinimumWidth(360)
            row.addWidget(st)
            row.addWidget(label(why, "muted"), 1)
            b = button(f"Instalar o {name}", "primary")
            b.clicked.connect(lambda _=False, k=key: self._install_driver(k))
            row.addWidget(b)
            sl.addLayout(row)
            self.drv_rows[key] = (name, st, b)
        lay.addWidget(s)

        s, sl = section("Sobre")
        sl.addWidget(label(f"Syntra Studio {__version__}. Software livre, GPL-2.0 ou posterior. "
                           "Usa o núcleo do OpenRGB e o LibreHardwareMonitor.", "small", wrap=True))
        logs = button("Abrir pasta de logs", "quiet")
        logs.clicked.connect(win.open_log_folder)
        sl.addWidget(logs, 0, Qt.AlignLeft)
        lay.addWidget(s)
        lay.addStretch()

    def _install_driver(self, key: str) -> None:
        from .. import drivers, rtss

        name, _st, b = self.drv_rows[key]
        b.setEnabled(False)
        b.setText("Instalando…")
        fn = {"pawnio": drivers.install_pawnio, "rtss": rtss.install_with_winget,
              "vigembus": drivers.install_vigembus, "hidhide": drivers.install_hidhide}[key]

        def done(res, exc):
            ok, msg = res if exc is None else (False, str(exc))
            self.win.toast(msg if ok else f"Não deu para instalar o {name}: {msg}", "info" if ok else "error")
            b.setEnabled(True)
            b.setText(f"Instalar o {name}")
            if ok and key == "pawnio":
                self.win.driver_bar.hide()
                self.win.restart_bar.need_restart(msg)
            self._drivers_state()
        self.win.worker.submit(fn, done)

    def _drivers_state(self) -> None:
        from .. import drivers, rtss

        for key, ok in (("pawnio", drivers.pawnio_installed()), ("rtss", rtss.installed()),
                        ("vigembus", drivers.vigembus_installed()), ("hidhide", drivers.hidhide_installed())):
            name, st, b = self.drv_rows[key]
            st.setText(f"<b>{name}</b>&nbsp;&nbsp;" + ("<span style='color:#3fd47a'>● instalado</span>" if ok
                                                       else "<span style='color:#ffb020'>● não instalado</span>"))
            b.setVisible(not ok)

    def refresh(self, source=None) -> None:
        import time

        self._drivers_state()
        rel = self.win.updates.release
        self.upd_install.setVisible(rel is not None)
        if rel is not None:
            self.upd_state.setText(f"Versão {rel.version} disponível.")
            notes = (rel.notes or "").strip()
            self.upd_notes.setText(notes[:600] + ("…" if len(notes) > 600 else ""))
            self.upd_install.setText("Instalar e reabrir" if self.win.updates.can_install(rel)
                                     else "Abrir página de download")
        else:
            when = self.win.last_update_check
            self.upd_state.setText("Você está na versão mais recente."
                                   + (f" Última verificação às {time.strftime('%H:%M', time.localtime(when))}."
                                      if when else ""))
            self.upd_notes.setText("")
        self.upd_notes.setVisible(bool(self.upd_notes.text()))
        _kind, text = self.win.openrgb_state()
        self.status.setText(text)
        round5 = self.win.round5.status()
        if round5.detected:
            self.round5_usb_status.setText(
                f"ROUND5: identificado em {round5.port} · {round5.model} · "
                f"{round5.width}×{round5.height} · firmware {round5.firmware}"
            )
        else:
            detail = f" · {round5.error}" if round5.error else ""
            self.round5_usb_status.setText(f"ROUND5: {round5.state}{detail}")
        self.rescan.setEnabled(not self.win.scanning)
        self.rescan.setText("Procurando…" if self.win.scanning else "Procurar dispositivos")
        if not self.icue_state.text().startswith(("Baixando", "Não foi")):
            self._icue_note()

    def rebuild(self) -> None:
        self.refresh()

    def tick(self) -> None:
        pass

    def _icue_note(self, text: str | None = None) -> None:
        from ..devices import icue

        if text is None:
            if not self.win.manager.config.icue_enabled:
                text = ""
            elif not icue.available():
                text = "Falta baixar o iCUE SDK."
            else:
                n = sum(1 for d in self.win.devices if getattr(d, "kind", "") == "icue")
                text = (f"{n} aparelho(s) pelo iCUE." if n else
                        "Nenhum aparelho pelo iCUE ainda: abra o iCUE, ligue \"Habilitar SDK\" nas configurações "
                        "dele e clique em Procurar dispositivos.")
        self.icue_state.setText(text)
        self.icue_state.setVisible(bool(text))

    def _icue_toggled(self, on: bool) -> None:
        import threading

        from ..devices import icue

        self.win.manager.config.icue_enabled = on
        self.win._save_timer.start()
        if on and not icue.available():
            self._icue_note("Baixando o iCUE SDK oficial da Corsair…")

            def job():
                try:
                    icue.download()
                    self._icue_bridge.done.emit(None)
                except Exception as exc:
                    self._icue_bridge.done.emit(exc)

            threading.Thread(target=job, name="icue-sdk", daemon=True).start()
            return
        self.win.scan(rescan=True)
        self._icue_note()
        if not on:
            self.win.restart_bar.need_restart("Reinicie o Syntra para o OpenRGB voltar a controlar os aparelhos Corsair.")

    def _icue_downloaded(self, err) -> None:
        if err is not None:
            self._icue_note(f"Não foi possível baixar o iCUE SDK: {err}")
            return
        self.win.scan(rescan=True)
        self._icue_note()

    def _scan_usb(self) -> None:
        import threading

        from .. import usbscan

        self.usb_btn.setEnabled(False)
        self.usb_btn.setText("Buscando…")
        locs = [getattr(getattr(d, "ctrl", None), "location", "") or "" for d in self.win.devices]

        def job():
            try:
                self._usb_bridge.done.emit(usbscan.scan(locs))
            except Exception as exc:
                self._usb_bridge.done.emit(exc)

        threading.Thread(target=job, name="busca-usb", daemon=True).start()

    def _usb_done(self, result) -> None:
        from html import escape

        from .. import usbscan

        self.usb_btn.setEnabled(True)
        self.usb_btn.setText("Buscar de novo")
        if isinstance(result, Exception):
            self.usb_list.setText(f"Não foi possível listar os aparelhos: {escape(str(result))}")
            return
        p = self.win.palette
        lines = [f"<span style='color:{p.ok if d['supported'] else p.warn}'>{'●' if d['supported'] else '○'}</span> "
                 f"{escape(d['name'])} <span style='color:{p.muted}'>[{d['vid']}:{d['pid']}]"
                 f"{' — reconhecido' if d['supported'] else ' — sem suporte'}</span>" for d in result]
        self.usb_list.setText("<br>".join(lines) or "Nenhum aparelho USB encontrado.")
        self._usb_text = usbscan.as_text(result)
        self.usb_copy.setVisible(bool(result))

