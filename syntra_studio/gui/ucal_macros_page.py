"""Editor de macros persistentes e associação a teclas do Redragon Ucal Pro.

Tudo é rascunho local até o botão "Gravar macros e vínculos na memória": só ele escreve no teclado.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIntValidator, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from . import dialogs
from ..devices.ucal import default_mapping
from ..ucal_macros import (
    EVENT_SIZE, MAX_BLOB_BYTES, MAX_DELAY_MS, MAX_MACROS, MAX_NAME_CHARS, PROVEN_REPEATS, MacroDefinition, MacroStep,
    UcalMacroStore, build_macro_blob, estimate_blob_size, keymap_macro_bindings, set_keymap_macro,
    validate_ucal_keymap_layout,
)
from .pages import section
from .widgets import ChipGroup, FlowLayout, ThemedWidget, button, clear_layout, hline, label, make_icon, repolish

if TYPE_CHECKING:
    from .app import MainWindow

KEY_CHOICES = [
    ("A", 0x04), ("B", 0x05), ("C", 0x06), ("D", 0x07), ("E", 0x08), ("F", 0x09),
    ("G", 0x0A), ("H", 0x0B), ("I", 0x0C), ("J", 0x0D), ("K", 0x0E), ("L", 0x0F),
    ("M", 0x10), ("N", 0x11), ("O", 0x12), ("P", 0x13), ("Q", 0x14), ("R", 0x15),
    ("S", 0x16), ("T", 0x17), ("U", 0x18), ("V", 0x19), ("W", 0x1A), ("X", 0x1B),
    ("Y", 0x1C), ("Z", 0x1D), ("1", 0x1E), ("2", 0x1F), ("3", 0x20),
    ("4", 0x21), ("5", 0x22), ("6", 0x23), ("7", 0x24), ("8", 0x25),
    ("9", 0x26), ("0", 0x27), ("Enter", 0x28), ("Esc", 0x29),
    ("Backspace", 0x2A), ("Tab", 0x2B), ("Espaço", 0x2C), ("Menos", 0x2D),
    ("Igual", 0x2E), ("Colchete esquerdo", 0x2F), ("Colchete direito", 0x30),
    ("Barra invertida", 0x31), ("Ponto e vírgula", 0x33), ("Apóstrofo", 0x34),
    ("Vírgula", 0x36), ("Ponto", 0x37), ("Barra", 0x38), ("Caps Lock", 0x39),
    ("F1", 0x3A), ("F2", 0x3B), ("F3", 0x3C), ("F4", 0x3D), ("F5", 0x3E),
    ("F6", 0x3F), ("F7", 0x40), ("F8", 0x41), ("F9", 0x42), ("F10", 0x43),
    ("F11", 0x44), ("F12", 0x45), ("Print Screen", 0x46), ("Scroll Lock", 0x47),
    ("Pause", 0x48), ("Insert", 0x49), ("Home", 0x4A), ("Page Up", 0x4B),
    ("Delete", 0x4C), ("End", 0x4D), ("Page Down", 0x4E), ("Seta direita", 0x4F),
    ("Seta esquerda", 0x50), ("Seta baixo", 0x51), ("Seta cima", 0x52),
    ("Num Lock", 0x53), ("Num /", 0x54), ("Num *", 0x55), ("Num -", 0x56),
    ("Num +", 0x57), ("Num Enter", 0x58), ("Num 1", 0x59), ("Num 2", 0x5A),
    ("Num 3", 0x5B), ("Num 4", 0x5C), ("Num 5", 0x5D), ("Num 6", 0x5E),
    ("Num 7", 0x5F), ("Num 8", 0x60), ("Num 9", 0x61), ("Num 0", 0x62),
    ("Num ponto", 0x63), ("Ctrl esquerdo", 0xE0), ("Shift esquerdo", 0xE1),
    ("Alt esquerdo", 0xE2), ("Win esquerdo", 0xE3), ("Ctrl direito", 0xE4),
    ("Shift direito", 0xE5), ("Alt direito", 0xE6), ("Win direito", 0xE7),
]
# faixas de códigos de uso que viram um grupo na lista (letras, números, edição, F1-F12, navegação, numérico, modificadores)
KEY_GROUPS = ((0x04, 0x1D), (0x1E, 0x27), (0x28, 0x39), (0x3A, 0x45), (0x46, 0x52), (0x53, 0x63), (0xE0, 0xE7))
MOUSE_CHOICES = [("Esquerdo", 1), ("Direito", 2), ("Meio", 4), ("Voltar", 8), ("Avançar", 16)]
LAYERS = [("Base", 0), ("Fn", 1), ("Fn2", 2)]
REPEATS = [
    ("once", "Uma vez", None),
    ("while_held", "Até soltar a tecla", "O teclado oferece este modo, mas o código dele ainda não foi validado no K673."),
    ("until_other_key", "Até apertar outra tecla", "O teclado oferece este modo, mas o código dele ainda não foi validado no K673."),
]
# Nomes das teclas do desenho (inglês, como o OpenRGB) em português para a lista de teclas que disparam um macro.
KEY_NAMES = {
    "Escape": "Esc", "Insert": "Insert", "Delete": "Delete", "Left Control": "Ctrl esquerdo",
    "Right Control": "Ctrl direito", "Left Shift": "Shift esquerdo", "Left Alt": "Alt esquerdo",
    "Right Alt": "Alt direito", "Left Windows": "Win esquerdo", "Space": "Espaço", "Up Arrow": "Seta cima",
    "Down Arrow": "Seta baixo", "Left Arrow": "Seta esquerda", "Right Arrow": "Seta direita",
}
# O Fn troca de camada no próprio firmware: um macro nele tiraria o acesso às camadas Fn e Fn2.
NOT_ASSIGNABLE = {"Fn"}
STEP_ROW_HEIGHT = 46
DEFAULT_PAUSE_MS = 20


def _key_group(code: int) -> int:
    for n, (lo, hi) in enumerate(KEY_GROUPS):
        if lo <= code <= hi:
            return n
    return len(KEY_GROUPS)


class _Meter(QWidget, ThemedWidget):
    """Faixa fina que mostra quanto da memória de macros do teclado está em uso."""

    def __init__(self, on_theme=None) -> None:
        super().__init__()
        self.ratio = 0.0
        self.on_theme = on_theme  # o painel refaz as linhas com as cores do tema novo
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_theme(self, p) -> None:
        super().set_theme(p)
        if self.on_theme is not None:
            self.on_theme()

    def set_ratio(self, ratio: float) -> None:
        self.ratio = max(0.0, ratio)
        self.update()

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(p.line))
        g.drawRoundedRect(r, rad, rad)
        if self.ratio > 0:
            fill = QRectF(r.left(), r.top(), max(r.height(), r.width() * min(1.0, self.ratio)), r.height())
            if self.ratio > 1.0:
                g.setBrush(QColor(p.error))
            elif self.ratio > 0.85:
                g.setBrush(QColor(p.warn))
            else:
                grad = QLinearGradient(fill.topLeft(), fill.topRight())
                grad.setColorAt(0, QColor(p.accent))
                grad.setColorAt(1, QColor(p.amber))
                g.setBrush(grad)
            g.drawRoundedRect(fill, rad, rad)
        g.end()


class _Segmented(QWidget):
    """Escolha única em uma linha só (ChipGroup quebra em linhas; aqui as opções ficam lado a lado)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str) -> None:
        super().__init__()
        self.setObjectName("clear")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = button(text, "chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            lay.addWidget(b)
            self.buttons[key] = b
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.set_value(value)

    def _pick(self, key: str) -> None:
        self.set_value(key)
        self.changed.emit(key)

    def set_value(self, value: str | None) -> None:
        for k, b in self.buttons.items():
            b.setChecked(k == value)

    def value(self) -> str | None:
        return next((k for k, b in self.buttons.items() if b.isChecked()), None)


def _pause_field(value: int, name: str) -> QLineEdit:
    """Campo de pausa em milissegundos (só números)."""
    edit = QLineEdit(str(int(value)))
    edit.setValidator(QIntValidator(0, MAX_DELAY_MS, edit))
    edit.setFixedWidth(72)
    edit.setAlignment(Qt.AlignCenter)
    edit.setAccessibleName(name)
    edit.editingFinished.connect(lambda: edit.setText(str(_pause_value(edit))))
    return edit


def _pause_value(edit: QLineEdit) -> int:
    text = edit.text().strip()
    return min(MAX_DELAY_MS, int(text)) if text.isdigit() else 0


def _heading(number: str, title: str, hint: str = "") -> QVBoxLayout:
    """Título de cada etapa: número em destaque, nome e uma linha de ajuda."""
    box = QVBoxLayout()
    box.setSpacing(2)
    line = QHBoxLayout()
    line.setSpacing(10)
    line.addWidget(label(number, "channel"))
    line.addWidget(label(title, "rowTitle"), 1)
    box.addLayout(line)
    if hint:
        indent = QHBoxLayout()
        indent.setContentsMargins(22, 0, 0, 0)
        indent.addWidget(label(hint, "muted", wrap=True))
        box.addLayout(indent)
    return box


def _card() -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("zoneEditor")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(12)
    return card, lay


class UcalMacroPanel:
    """Editor local; escrita em memória acontece exclusivamente por confirmação."""

    def __init__(self, win: "MainWindow", device) -> None:
        self.win, self.device = win, device
        self.store = UcalMacroStore()
        self.macros: list[MacroDefinition] = []
        self.selected_index = -1
        self.keymaps: list[bytes] | None = None
        self.layout_verified = False
        self.layout_error: str | None = None
        self.pending_assignments: dict[int, dict[int, tuple[int, str]]] = {}
        self.file_error: str | None = None
        self._dirty = False
        try:
            self.macros = self.store.load()
        except Exception as exc:
            self.file_error = str(exc)
        for macro in self.macros:  # modos de repetição não validados no teclado viram "Uma vez"
            if macro.repeat not in PROVEN_REPEATS:
                macro.repeat = "once"
        self.selected_index = 0 if self.macros else -1

        self.box, root = section(
            "Macros do teclado",
            "Monte uma sequência de teclas e cliques, escolha a tecla que a dispara e grave no teclado. "
            "Nada vai ao teclado antes do botão Gravar.",
            icon="keyboard", tone="accent",
        )
        self._save_timer = QTimer(self.box)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_local)

        # ---------------------------------------------------------------- 1. o macro e a sequência
        root.addLayout(_heading("1", "Monte o macro"))
        self.top = QWidget()
        self.top.setObjectName("clear")
        top = QHBoxLayout(self.top)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.chips_host = QVBoxLayout()
        self.chips_host.setContentsMargins(0, 0, 0, 0)
        self.macro_chips: ChipGroup | None = None
        top.addLayout(self.chips_host, 1)
        self.count_label = label("", "small")
        top.addWidget(self.count_label, 0, Qt.AlignTop)
        self.add_macro_button = button("Novo macro", "primary", tip="Cria um macro vazio")
        self.add_macro_button.clicked.connect(self._new_macro)
        top.addWidget(self.add_macro_button, 0, Qt.AlignTop)
        root.addWidget(self.top)

        self.empty, el = _card()
        el.addWidget(label("Nenhum macro ainda", "rowTitle"))
        el.addWidget(label("Um macro é uma sequência de teclas e cliques do mouse que o teclado executa sozinho, "
                           "de uma vez, quando você aperta a tecla que escolher.", "muted", wrap=True))
        self.first_button = button("Criar o primeiro macro", "primary")
        self.first_button.clicked.connect(self._new_macro)
        el.addWidget(self.first_button, 0, Qt.AlignLeft)
        root.addWidget(self.empty)

        self.editor, ed = _card()
        name_row = QHBoxLayout()
        name_row.setSpacing(10)
        name_row.addWidget(label("Nome", "field"))
        self.name = QLineEdit()
        self.name.setMaxLength(MAX_NAME_CHARS)
        self.name.setPlaceholderText("Nome do macro")
        self.name.setAccessibleName("Nome do macro")
        self.name.textChanged.connect(self._rename_macro)
        self.name.editingFinished.connect(self._name_done)
        name_row.addWidget(self.name, 1)
        self.delete_button = button("Excluir", None, tip="Apaga este macro do rascunho local",
                                    icon=make_icon("trash", win.palette.text, 16))
        self.delete_button.clicked.connect(self._delete_macro)
        name_row.addWidget(self.delete_button)
        ed.addLayout(name_row)

        repeat_row = QHBoxLayout()
        repeat_row.setSpacing(10)
        repeat_row.addWidget(label("Repetição", "field"))
        self.repeat = ChipGroup([(key, text) for key, text, _why in REPEATS], "once")
        for key, _text, why in REPEATS:
            if key not in PROVEN_REPEATS:
                self.repeat.buttons[key].setEnabled(False)
                self.repeat.buttons[key].setToolTip(why)
        self.repeat.changed.connect(self._repeat_changed)
        repeat_row.addWidget(self.repeat, 1)
        ed.addLayout(repeat_row)
        ed.addWidget(hline())

        # barra de adição: tecla ou mouse, o que, e a pausa
        add_head = QHBoxLayout()
        add_head.addWidget(label("Adicionar à sequência", "field"))
        add_head.addStretch()
        ed.addLayout(add_head)
        pick = QHBoxLayout()
        pick.setSpacing(10)
        self.kind = _Segmented([("key", "Tecla"), ("mouse", "Mouse")], "key")
        self.kind.changed.connect(self._fill_choices)
        pick.addWidget(self.kind)
        self.choice = QComboBox()
        self.choice.setAccessibleName("Tecla ou botão do mouse")
        self.choice.setMaxVisibleItems(14)
        self.choice.setMinimumWidth(160)
        pick.addWidget(self.choice, 1)
        ed.addLayout(pick)
        actions_host = QWidget()
        actions_host.setObjectName("clear")
        actions = FlowLayout(8)
        actions_host.setLayout(actions)
        self.add_tap_button = button("Toque", "primary", tip="Aperta e solta, um depois do outro")
        self.add_tap_button.clicked.connect(self._add_tap)
        self.add_down_button = button("Só apertar", None, tip="Aperta e mantém apertado até um evento Soltar")
        self.add_down_button.clicked.connect(lambda: self._add_single(False))
        self.add_up_button = button("Só soltar", None, tip="Solta o que foi apertado antes")
        self.add_up_button.clicked.connect(lambda: self._add_single(True))
        pause_host = QWidget()
        pause_host.setObjectName("clear")
        ph = QHBoxLayout(pause_host)
        ph.setContentsMargins(6, 0, 0, 0)
        ph.setSpacing(8)
        ph.addWidget(label("Esperar depois", "field"))
        self.pause = _pause_field(DEFAULT_PAUSE_MS, "Pausa depois do evento adicionado, em milissegundos")
        ph.addWidget(self.pause)
        ph.addWidget(label("ms", "field"))
        for w in (self.add_tap_button, self.add_down_button, self.add_up_button, pause_host):
            actions.addWidget(w)
        ed.addWidget(actions_host)

        # a sequência
        ed.addWidget(hline())
        seq_head = QHBoxLayout()
        seq_head.addWidget(label("Sequência", "field"))
        seq_head.addStretch()
        self.seq_count = label("", "small")
        seq_head.addWidget(self.seq_count)
        ed.addLayout(seq_head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        ed.addLayout(self.rows)
        self.no_steps = label("Ainda sem eventos. Escolha uma tecla acima e toque em Toque para começar.", "muted",
                              wrap=True)
        ed.addWidget(self.no_steps)

        self.meter = _Meter(on_theme=self._rebuild_steps)
        ed.addWidget(self.meter)
        self.usage = label("", "small", wrap=True)
        ed.addWidget(self.usage)
        root.addWidget(self.editor)
        root.addWidget(hline())

        # ---------------------------------------------------------------- 2. a tecla que dispara
        root.addLayout(_heading("2", "Escolha a tecla que dispara",
                                "O macro selecionado passa a rodar quando você aperta esta tecla, na camada escolhida "
                                "(Fn e Fn2 valem com a tecla Fn apertada)."))
        bind, bl = _card()
        bind_row = QHBoxLayout()
        bind_row.setSpacing(10)
        self.layer = _Segmented([(str(code), text) for text, code in LAYERS], "0")
        self.layer.changed.connect(lambda _k: self._refresh_bindings())
        bind_row.addWidget(self.layer)
        self.key_to_assign = QComboBox()
        self.key_to_assign.setAccessibleName("Tecla que dispara o macro")
        self.key_to_assign.setMaxVisibleItems(14)
        self.key_to_slot: dict[str, int] = {}
        self.slot_names: dict[int, str] = {}
        for key_name, slot in sorted(default_mapping().items(), key=lambda item: item[1]):
            self.key_to_slot[key_name] = slot
            shown = KEY_NAMES.get(key_name, key_name)
            self.slot_names[slot] = shown
            if key_name not in NOT_ASSIGNABLE:
                self.key_to_assign.addItem(shown, slot)
        self.key_to_assign.currentIndexChanged.connect(lambda _i: self._refresh_bindings())
        bind_row.addWidget(self.key_to_assign, 1)
        self.assign_button = button("Vincular", "primary", tip="Prepara o vínculo no rascunho; só vale no teclado depois de gravar")
        self.assign_button.clicked.connect(self._assign_macro)
        bind_row.addWidget(self.assign_button)
        bl.addLayout(bind_row)
        self.binding_status = label("Leia as camadas para ver os vínculos que já existem.", "muted", wrap=True)
        bl.addWidget(self.binding_status)
        root.addWidget(bind)
        root.addWidget(hline())

        # ---------------------------------------------------------------- 3. gravar
        root.addLayout(_heading("3", "Grave no teclado",
                                "O teclado não devolve os macros depois de gravados; o Syntra guarda uma cópia local "
                                "e um backup das camadas antes de gravar."))
        write_row = QHBoxLayout()
        write_row.setSpacing(10)
        self.write_button = button("Gravar macros e vínculos na memória", "primary")
        self.write_button.clicked.connect(self._write_device)
        write_row.addWidget(self.write_button)
        self.reload_button = button("Reler camadas", "quiet", tip="Lê de novo as camadas Base, Fn e Fn2 do teclado")
        self.reload_button.clicked.connect(lambda _=False: self._load_keymaps())
        write_row.addWidget(self.reload_button)
        write_row.addStretch()
        root.addLayout(write_row)
        self.dirty_label = label("", "warn", wrap=True)
        self.dirty_label.setVisible(False)
        root.addWidget(self.dirty_label)
        self.status = label("", "muted", wrap=True)
        root.addWidget(self.status)

        self._fill_choices("key")
        self._rebuild_chips()
        self._refresh_editor()
        if self.file_error:
            self._say(f"Arquivo local de macros não pôde ser lido; gravação bloqueada: {self.file_error}", "error")
        elif not getattr(device, "macro_supported", False):
            self._say(getattr(device, "macro_status", "Modelo não identificado para macros.")
                      + " Você pode preparar macros localmente; gravar e vincular ficam bloqueados até validar o teclado.",
                      "warn")
        else:
            self._say("Ucal Pro identificado. Lendo as camadas do teclado…")
            self._load_keymaps()
        self._sync()

    # ------------------------------------------------------------------ estado
    def _say(self, text: str, kind: str = "muted") -> None:
        self.status.setText(text)
        if self.status.objectName() != kind:
            self.status.setObjectName(kind)
            repolish(self.status)

    def _macro(self) -> MacroDefinition | None:
        if 0 <= self.selected_index < len(self.macros):
            return self.macros[self.selected_index]
        return None

    def _supported(self) -> bool:
        return bool(getattr(self.device, "macro_supported", False))

    def _can_write(self) -> bool:
        return (self.file_error is None and self._supported() and self.keymaps is not None
                and self.layout_verified and bool(self.macros))

    def _sync(self) -> None:
        """Liga e desliga os botões conforme o que já se pode fazer."""
        local = self.file_error is None
        has = self._macro() is not None
        self.add_macro_button.setEnabled(local and len(self.macros) < MAX_MACROS)
        self.add_macro_button.setToolTip("Cria um macro vazio" if len(self.macros) < MAX_MACROS
                                         else f"O teclado guarda no máximo {MAX_MACROS} macros")
        self.delete_button.setEnabled(local and has)
        for widget in (self.name, self.repeat, self.kind, self.choice, self.add_tap_button, self.add_down_button,
                       self.add_up_button, self.pause):
            widget.setEnabled(local and has)
        bindable = self._can_write() and has
        self.assign_button.setEnabled(bindable)
        self.first_button.setEnabled(local)
        self.layer.setEnabled(self._supported() and self.layout_verified and bool(self.macros))
        self.key_to_assign.setEnabled(self._supported() and self.layout_verified and bool(self.macros))
        self.write_button.setEnabled(self._can_write())
        why = ""
        if not self._supported():
            why = "O teclado não foi identificado para macros."
        elif self.keymaps is None:
            why = "Ainda não foi possível ler as camadas do teclado. Toque em Reler camadas."
        elif not self.layout_verified:
            why = self.layout_error or "A geometria das teclas não foi confirmada."
        elif not self.macros:
            why = "Crie ao menos um macro."
        self.write_button.setToolTip(why)
        self.assign_button.setToolTip(why or "Prepara o vínculo no rascunho; só vale no teclado depois de gravar")
        self.reload_button.setEnabled(self._supported())
        self.dirty_label.setText("Há alterações que ainda não foram gravadas no teclado." if self._dirty else "")
        self.dirty_label.setVisible(self._dirty)

    def _touch(self) -> None:
        """Marca uma alteração: guarda o rascunho local agora e avisa que o teclado ainda não a tem."""
        self._dirty = True
        self._save_timer.stop()
        self._save_local()

    def _save_local(self) -> None:
        if self.file_error:
            return
        try:
            self.store.save(self.macros)
            self._say("Rascunho salvo neste computador. O teclado só muda quando você gravar.")
        except Exception as exc:
            self.file_error = str(exc)
            self._say(f"Falha ao salvar o rascunho local: {exc}", "error")
        self._sync()

    # ------------------------------------------------------------------ lista de macros
    def _chip_text(self, index: int, macro: MacroDefinition) -> str:
        name = macro.name.strip() or "sem nome"
        return f"{index + 1} · {name if len(name) <= 22 else name[:21] + '…'}"

    def _rebuild_chips(self) -> None:
        clear_layout(self.chips_host)
        self.macro_chips = None
        if self.macros:
            self.macro_chips = ChipGroup(
                [(str(i), self._chip_text(i, m)) for i, m in enumerate(self.macros)],
                str(self.selected_index) if self.selected_index >= 0 else None,
            )
            for i, macro in enumerate(self.macros):
                self.macro_chips.buttons[str(i)].setToolTip(f"{macro.name} · {len(macro.steps)} evento(s)")
            self.macro_chips.changed.connect(self._select_macro)
            self.chips_host.addWidget(self.macro_chips)
        n = len(self.macros)
        self.count_label.setText(f"{n} de {MAX_MACROS}")
        self.top.setVisible(bool(self.macros))
        self.empty.setVisible(not self.macros)
        self.editor.setVisible(bool(self.macros))

    def _select_macro(self, key: str) -> None:
        self.selected_index = int(key)
        self._refresh_editor()

    def _new_macro(self) -> None:
        if len(self.macros) >= MAX_MACROS or self.file_error:
            return
        used = {m.name for m in self.macros}
        n = len(self.macros) + 1
        while f"Macro {n}" in used:
            n += 1
        self.macros.append(MacroDefinition(f"Macro {n}", "once", []))
        self.selected_index = len(self.macros) - 1
        self._touch()
        self._rebuild_chips()
        self._refresh_editor()
        self.name.setFocus()
        self.name.selectAll()

    def _delete_macro(self) -> None:
        macro = self._macro()
        if macro is None:
            return
        if self._supported() and self.keymaps is None:
            self._say("Leia as camadas do teclado antes de excluir: é preciso conferir se o macro está vinculado a "
                      "alguma tecla.", "warn")
            return
        renumber: dict[int, dict[int, tuple[int, str]]] = {}
        if self.keymaps is not None:
            repeat_name = {1: "once", 2: "until_other_key", 4: "while_held"}
            for layer, original in enumerate(self.keymaps):
                effective = bytearray(original)
                for slot, (macro_index, repeat) in self.pending_assignments.get(layer, {}).items():
                    effective = bytearray(set_keymap_macro(bytes(effective), slot, macro_index, repeat))
                bindings = keymap_macro_bindings(bytes(effective))
                if any(index == self.selected_index for index, _mode in bindings.values()):
                    self._say("Este macro está vinculado a uma tecla. Vincule outro macro a essa tecla antes de "
                              "excluí-lo.", "warn")
                    return
                for slot, (macro_index, repeat) in bindings.items():
                    if macro_index > self.selected_index:
                        mode = repeat_name.get(repeat)
                        if mode is None:
                            self._say("A camada tem um modo de repetição desconhecido; exclusão bloqueada.", "error")
                            return
                        renumber.setdefault(layer, {})[slot] = (macro_index - 1, mode)
        answer = dialogs.question(
            self.box, "Excluir macro",
            f"Excluir '{macro.name}' do rascunho local? O teclado só recebe a nova lista depois de gravar.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        for layer, slots in renumber.items():  # os macros seguintes mudam de número
            self.pending_assignments.setdefault(layer, {}).update(slots)
        self.macros.pop(self.selected_index)
        self.selected_index = min(self.selected_index, len(self.macros) - 1)
        self._touch()
        self._rebuild_chips()
        self._refresh_editor()

    def _rename_macro(self, text: str) -> None:
        macro = self._macro()
        if macro is None:
            return
        macro.name = text
        if self.macro_chips is not None and str(self.selected_index) in self.macro_chips.buttons:
            self.macro_chips.buttons[str(self.selected_index)].setText(self._chip_text(self.selected_index, macro))
        self._dirty = True
        self._save_timer.start()  # salva quando a pessoa para de digitar
        self._sync()

    def _name_done(self) -> None:
        macro = self._macro()
        if macro is None:
            return
        if not macro.name.strip():  # nome apagado: volta ao padrão
            macro.name = f"Macro {self.selected_index + 1}"
            self.name.blockSignals(True)
            self.name.setText(macro.name)
            self.name.blockSignals(False)
            if self.macro_chips is not None:
                self.macro_chips.buttons[str(self.selected_index)].setText(self._chip_text(self.selected_index, macro))
            self._dirty = True
            self._save_timer.start()
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_local()

    def _repeat_changed(self, key: str) -> None:
        macro = self._macro()
        if macro is not None and key in PROVEN_REPEATS:
            macro.repeat = key
            self._touch()

    # ------------------------------------------------------------------ sequência
    def _fill_choices(self, kind: str) -> None:
        self.choice.clear()
        if kind == "mouse":
            for title, code in MOUSE_CHOICES:
                self.choice.addItem(title, code)
            return
        previous = None
        for title, code in KEY_CHOICES:
            group = _key_group(code)
            if previous is not None and group != previous:
                self.choice.insertSeparator(self.choice.count())
            previous = group
            self.choice.addItem(title, code)

    def _refresh_editor(self) -> None:
        macro = self._macro()
        self.name.blockSignals(True)
        self.name.setText(macro.name if macro else "")
        self.name.blockSignals(False)
        self.repeat.set_value(macro.repeat if macro else "once")
        if self.macro_chips is not None:
            self.macro_chips.set_value(str(self.selected_index) if macro else None)
        self._rebuild_steps()
        self._refresh_bindings()
        self._sync()

    def _rebuild_steps(self) -> None:
        clear_layout(self.rows)
        macro = self._macro()
        steps = macro.steps if macro else []
        text = self.win.palette.text
        for i, step in enumerate(steps):
            self.rows.addWidget(self._step_row(i, step, text, last=i == len(steps) - 1))
        self.no_steps.setVisible(macro is not None and not steps)
        self.seq_count.setText(f"{len(steps)} evento{'s' if len(steps) != 1 else ''}" if steps else "")
        self._refresh_usage()

    def _step_row(self, i: int, step: MacroStep, color: str, last: bool) -> QFrame:
        row = QFrame()
        row.setObjectName("row")
        row.setProperty("first", i == 0)
        row.setFixedHeight(STEP_ROW_HEIGHT)
        h = QHBoxLayout(row)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(10)
        number = label(f"{i + 1:02d}", "channel")
        number.setFixedWidth(26)
        h.addWidget(number)
        pal = self.win.palette
        glyph, word, tint = ("▼", "Apertar", pal.accent) if not step.release else ("▲", "Soltar", pal.faint)
        action = label(f'<span style="color:{tint}">{glyph}</span>&nbsp;{word}', "field")
        action.setTextFormat(Qt.RichText)
        action.setFixedWidth(82)
        h.addWidget(action)
        kind = label("Mouse" if step.kind == "mouse" else "Tecla", "small")
        kind.setFixedWidth(40)
        h.addWidget(kind)
        h.addWidget(label(step.label or str(step.code), "rowTitle"), 1)
        h.addWidget(label("esperar", "small"))
        pause = _pause_field(int(step.delay_ms), f"Pausa depois do evento {i + 1}, em milissegundos")
        pause.textEdited.connect(lambda _t, i=i, edit=pause: self._set_pause(i, _pause_value(edit)))
        h.addWidget(pause)
        h.addWidget(label("ms", "small"))
        for glyph, tip, enabled, handler in (
            ("up", "Subir", i > 0, lambda _=False, i=i: self._move_step(i, -1)),
            ("down", "Descer", not last, lambda _=False, i=i: self._move_step(i, 1)),
            ("close", "Remover este evento", True, lambda _=False, i=i: self._remove_step(i)),
        ):
            b = button("", "icon", tip=tip, size=28, icon=make_icon(glyph, color, 16))
            b.setEnabled(enabled)
            b.clicked.connect(handler)
            h.addWidget(b)
        return row

    def _refresh_usage(self) -> None:
        used = estimate_blob_size(self.macros)
        self.meter.set_ratio(used / MAX_BLOB_BYTES)
        over = used > MAX_BLOB_BYTES
        text = (f"Memória de macros do teclado: {used} de {MAX_BLOB_BYTES} bytes "
                f"({len(self.macros)} macro{'s' if len(self.macros) != 1 else ''}, cada evento ocupa {EVENT_SIZE} bytes).")
        if over:
            text = (f"Passou do limite: {used} de {MAX_BLOB_BYTES} bytes. Remova eventos ou macros para poder gravar.")
        self.usage.setText(text)
        self.usage.setObjectName("error" if over else "small")
        repolish(self.usage)

    def _fits(self, extra_events: int) -> bool:
        if estimate_blob_size(self.macros) + EVENT_SIZE * extra_events <= MAX_BLOB_BYTES:
            return True
        self._say(f"Não cabe: o teclado guarda no máximo {MAX_BLOB_BYTES} bytes de macros no total. "
                  "Remova eventos ou macros antes de adicionar mais.", "warn")
        return False

    def _chosen(self) -> tuple[str, int, str]:
        kind = "mouse" if self.kind.value() == "mouse" else "key"
        return kind, int(self.choice.currentData()), self.choice.currentText()

    def _add_tap(self) -> None:
        macro = self._macro()
        if macro is None or not self._fits(2):
            return
        kind, code, title = self._chosen()
        macro.steps.extend([MacroStep(kind, code, False, 0, title),
                            MacroStep(kind, code, True, _pause_value(self.pause), title)])
        self._after_steps_changed(added=2)

    def _add_single(self, release: bool) -> None:
        macro = self._macro()
        if macro is None or not self._fits(1):
            return
        kind, code, title = self._chosen()
        macro.steps.append(MacroStep(kind, code, release, _pause_value(self.pause), title))
        self._after_steps_changed(added=1)

    def _after_steps_changed(self, added: int = 0) -> None:
        """``added``: eventos novos no fim da lista (só desenha as linhas novas); 0 = refaz todas as linhas."""
        macro = self._macro()
        self._touch()
        if macro is None:
            return
        if added:
            self._append_rows(macro, added)
        else:
            self._rebuild_steps()
        if self.macro_chips is not None:
            self.macro_chips.buttons[str(self.selected_index)].setToolTip(f"{macro.name} · {len(macro.steps)} evento(s)")

    def _append_rows(self, macro: MacroDefinition, added: int) -> None:
        total = len(macro.steps)
        start = total - added
        if start > 0:  # a antiga última linha agora pode descer
            for b in self.rows.itemAt(start - 1).widget().findChildren(QPushButton):
                if b.toolTip() == "Descer":
                    b.setEnabled(True)
        for i in range(start, total):
            self.rows.addWidget(self._step_row(i, macro.steps[i], self.win.palette.text, last=i == total - 1))
        self.no_steps.setVisible(False)
        self.seq_count.setText(f"{total} evento{'s' if total != 1 else ''}")
        self._refresh_usage()

    def _set_pause(self, i: int, value: int) -> None:
        macro = self._macro()
        if macro is None or not 0 <= i < len(macro.steps):
            return
        macro.steps[i].delay_ms = int(value)
        self._dirty = True
        self._save_timer.start()
        self._sync()

    def _remove_step(self, i: int) -> None:
        macro = self._macro()
        if macro is None or not 0 <= i < len(macro.steps):
            return
        macro.steps.pop(i)
        self._after_steps_changed()

    def _move_step(self, i: int, delta: int) -> None:
        macro = self._macro()
        j = i + delta
        if macro is None or not 0 <= i < len(macro.steps) or not 0 <= j < len(macro.steps):
            return
        macro.steps[i], macro.steps[j] = macro.steps[j], macro.steps[i]
        self._after_steps_changed()

    # ------------------------------------------------------------------ camadas do teclado
    def _load_keymaps(self, quiet: bool = False) -> None:
        """Lê as 3 camadas do teclado. ``quiet``: depois de gravar, mantém a mensagem do resultado da gravação."""
        if not self._supported():
            self._say(getattr(self.device, "macro_status", "Modelo não validado."), "warn")
            return
        self.reload_button.setEnabled(False)
        if not quiet:
            self._say("Lendo as camadas Base, Fn e Fn2 do teclado…")

        def done(result, exc):
            if exc is not None:
                self._say(f"Não foi possível ler as camadas do teclado: {exc}", "error")
                self.keymaps = None
            else:
                self.keymaps = list(result)
                self.pending_assignments.clear()
                try:
                    validate_ucal_keymap_layout(self.keymaps[0], self.key_to_slot)
                    self.layout_verified = True
                    self.layout_error = None
                    if not quiet:
                        self._say("Camadas lidas e posição das teclas confirmada.")
                except Exception as layout_exc:
                    self.layout_verified = False
                    self.layout_error = str(layout_exc)
                    self._say(f"Leitura concluída, mas vincular teclas ficou bloqueado: {layout_exc}", "warn")
            self._refresh_bindings()
            self._sync()

        self.win.worker.submit(self.device.read_all_keymaps, done)

    def _refresh_bindings(self) -> None:
        if self.keymaps is None:
            self.binding_status.setText("Leia as camadas para ver os vínculos que já existem.")
            return
        if not self.layout_verified:
            self.binding_status.setText(self.layout_error or "A posição das teclas não foi confirmada.")
            return
        layer = int(self.layer.value() or 0)
        payload = bytearray(self.keymaps[layer])
        for slot, (macro_index, repeat) in self.pending_assignments.get(layer, {}).items():
            payload = bytearray(set_keymap_macro(bytes(payload), slot, macro_index, repeat))
        rows = []
        for slot, (index, _repeat) in sorted(keymap_macro_bindings(bytes(payload)).items()):
            target = self.macros[index].name if index < len(self.macros) else f"macro {index + 1}"
            rows.append(f"{self.slot_names.get(slot, f'Slot {slot}')} → {index + 1} · {target}")
        names = {code: text for text, code in LAYERS}
        self.binding_status.setText(
            f"Na camada {names.get(layer, layer)}: " + ("  ·  ".join(rows) if rows else "nenhuma tecla dispara macro.")
        )

    def _assign_macro(self) -> None:
        macro = self._macro()
        if macro is None or self.key_to_assign.currentData() is None:
            return
        layer = int(self.layer.value() or 0)
        slot = int(self.key_to_assign.currentData())
        self.pending_assignments.setdefault(layer, {})[slot] = (self.selected_index, macro.repeat)
        self._dirty = True
        self._refresh_bindings()
        self._say(f"Vínculo preparado: {self.key_to_assign.currentText()} → {macro.name}. "
                  "Toque em Gravar macros e vínculos na memória para valer no teclado.")
        self._sync()

    # ------------------------------------------------------------------ gravação
    def _write_device(self) -> None:
        if self.file_error:
            self._say("Gravação bloqueada: recupere o arquivo local de macros primeiro.", "error")
            return
        if not self._supported():
            self._say(getattr(self.device, "macro_status", "Modelo não validado para macros."), "warn")
            return
        if self.pending_assignments and not self.layout_verified:
            self._say(self.layout_error or "Camadas não validadas; os vínculos não serão gravados.", "warn")
            return
        self._save_timer.stop()
        for i, macro in enumerate(self.macros):  # nome apagado e não confirmado
            macro.name = macro.name.strip() or f"Macro {i + 1}"
        try:
            snapshot = copy.deepcopy(self.macros)
            blob = build_macro_blob(snapshot)
        except Exception as exc:
            self._say(f"Revise os macros antes de gravar: {exc}", "error")
            return
        answer = dialogs.warning(
            self.box,
            "Gravar macros no Ucal Pro",
            "O teclado não permite ler os macros de volta. O Syntra guarda uma cópia local e um backup das "
            "camadas antes de gravar. A gravação substitui todos os macros que estão no teclado.\n\n"
            "Continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.store.save(snapshot)
        except Exception as exc:
            self._say(f"Gravação cancelada: o backup local falhou: {exc}", "error")
            return
        self.write_button.setEnabled(False)
        self._say("Fazendo o backup e gravando os macros no teclado…")
        assignments = copy.deepcopy(self.pending_assignments)
        store = self.store
        key_slots = dict(self.key_to_slot)

        def job():
            keymaps = self.device.read_all_keymaps()
            validate_ucal_keymap_layout(keymaps[0], key_slots)
            backup = store.backup_keymaps(self.device.signature, keymaps)
            pages = self.device.write_macro_blob(blob)
            written_layers = []
            for layer, layer_assignments in assignments.items():
                payload = keymaps[layer]
                for slot, (macro_index, repeat) in layer_assignments.items():
                    payload = set_keymap_macro(payload, slot, macro_index, repeat)
                self.device.write_keymap_layer(layer, payload)
                written_layers.append(layer)
            return pages, backup, written_layers

        def done(result, exc):
            if exc is not None:
                self._say(f"Falha na gravação: {exc}. O backup das camadas foi preservado quando possível.", "error")
                self.win.toast("Falha ao gravar macros no Ucal Pro.", "error")
                self._sync()
                return
            pages, backup, written_layers = result
            self.pending_assignments.clear()
            self._dirty = False
            names = {code: text for text, code in LAYERS}
            layers = ", ".join(str(names.get(x, x)) for x in written_layers) if written_layers else "nenhuma"
            self._say(f"Macros gravados no teclado. Camadas atualizadas: {layers}. Backup: {backup.name}. "
                      "O teclado não devolve os macros; a cópia fica neste computador.")
            self.win.toast("Macros gravados na memória do Ucal Pro.")
            self._load_keymaps(quiet=True)

        self.win.worker.submit(job, done)
