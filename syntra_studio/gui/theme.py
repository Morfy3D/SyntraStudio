"""Temas do Syntra Studio ("mesa de luz"): superfícies calmas, foco nas faixas de luz.

Escuro: grafite azulado, sem preto puro. Claro: cinza-papel frio com
superfícies brancas. Um único destaque (lilás/roxo) para seleção e ações.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

DISPLAY_FONT = "Bahnschrift"
TEXT_FONT = "Bahnschrift"


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str        # fundo da janela e da lateral
    surface: str   # seções
    raised: str    # controles, linhas selecionadas
    line: str
    text: str
    muted: str
    faint: str
    accent: str
    on_accent: str
    ok: str
    warn: str
    error: str
    amber: str = "#ffb020"

    @property
    def dark(self) -> bool:
        return self.name == "dark"

    def tint(self, alpha: float, color: str | None = None) -> str:
        c = QColor(color or self.accent)
        return f"rgba({c.red()},{c.green()},{c.blue()},{round(alpha * 255)})"


DARK = Palette("dark", bg="#05080D", surface="#0A1018", raised="#0F1823", line="#1E2C38", text="#E3EEF5",
               muted="#8AA3B3", faint="#55697A", accent="#5FE1FF", on_accent="#04121A",
               ok="#4DFFA6", warn="#FFB020", error="#FF5D5D", amber="#B14DFF")
LIGHT = Palette("light", bg="#E9EEF2", surface="#FAFCFD", raised="#F1F5F8", line="#CBD7DF", text="#0C1A24",
                muted="#4C6474", faint="#8EA2AE", accent="#00839E", on_accent="#FFFFFF",
                ok="#0A8A55", warn="#C97A00", error="#C62828", amber="#7B2FD0")


def system_is_light() -> bool:
    app = QApplication.instance()
    try:
        return app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Light
    except AttributeError:
        return False


def resolve(choice: str) -> Palette:
    if choice == "light":
        return LIGHT
    if choice == "dark":
        return DARK
    return LIGHT if system_is_light() else DARK


def system_reduce_motion() -> bool:
    """True quando o Windows está com "Efeitos de animação" desligado."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        enabled = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return not enabled.value
    except Exception:
        pass
    return False


def display_font(px: int, weight: QFont.Weight = QFont.DemiBold) -> QFont:
    f = QFont(DISPLAY_FONT)
    f.setFamilies([DISPLAY_FONT, "Segoe UI"])
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def qpalette(p: Palette) -> QPalette:
    pal = QPalette()
    for role, value in (
        (QPalette.Window, p.bg), (QPalette.WindowText, p.text), (QPalette.Base, p.raised),
        (QPalette.AlternateBase, p.surface), (QPalette.Text, p.text), (QPalette.Button, p.raised),
        (QPalette.ButtonText, p.text), (QPalette.Highlight, p.accent), (QPalette.HighlightedText, p.on_accent),
        (QPalette.ToolTipBase, p.raised), (QPalette.ToolTipText, p.text), (QPalette.PlaceholderText, p.faint),
        (QPalette.Link, p.accent),
    ):
        pal.setColor(role, QColor(value))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(p.faint))
    return pal


def stylesheet(p: Palette) -> str:
    t = p.tint
    return f"""
* {{ font-family: '{TEXT_FONT}', 'Segoe UI'; font-size: 14px; color: {p.text}; }}
QMainWindow, QDialog, QMessageBox, QInputDialog {{ background: {p.bg}; }}
QWidget#clear, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollArea {{ border: none; }}
QWidget#root {{ background: {p.bg}; }}
QWidget#titleBar {{ background: #05080D; border-bottom: 1px solid #142130; }}
QWidget#titleBar QLabel#brand {{ color: #E3EEF5; }}
QWidget#titleBar QLabel#brandSub {{ color: #B14DFF; font-size: 10px; letter-spacing: 5px; }}
QFrame#sidebar {{ background: {p.bg}; border: none; }}
QFrame#sidebar QPushButton#nav, QFrame#sidebar QPushButton#navHero {{ font-size: 15px; padding: 10px 14px; }}
QLabel#diamond {{ color: {p.amber}; font-size: 11px; }}
QFrame#section {{ background: {p.surface}; border: 1px solid {p.tint(.65, p.line)}; border-radius: 16px; }}
QFrame#row {{ background: transparent; border: none; border-top: 1px solid {p.line}; }}
QFrame#row[first="true"] {{ border-top: none; }}
QFrame#zoneEditor {{ background: {p.raised}; border: 1px solid {p.tint(.65, p.line)}; border-radius: 14px; }}
QFrame#popup {{ background: {p.surface}; border: 1px solid {p.line}; border-radius: 14px; }}
QFrame#line {{ background: {p.line}; min-height: 1px; max-height: 1px; border: none; }}

QLabel {{ background: transparent; }}
QLabel#brand {{ font-family: '{DISPLAY_FONT}', 'Segoe UI'; font-size: 16px; font-weight: 600; letter-spacing: 7px; }}
QLabel#h1 {{ font-family: '{DISPLAY_FONT}', 'Segoe UI'; font-size: 24px; font-weight: 600; }}
QLabel#h2 {{ font-family: '{DISPLAY_FONT}', 'Segoe UI'; font-size: 16px; font-weight: 600; }}
QLabel#field {{ color: {p.muted}; font-size: 13px; }}
QLabel#muted {{ color: {p.muted}; font-size: 13px; }}
QLabel#small {{ color: {p.muted}; font-size: 12px; }}
QLabel#tempValue {{ color: {p.accent}; font-size: 26px; font-weight: 600; font-family: '{DISPLAY_FONT}', 'Segoe UI'; }}
QLabel#value {{ color: {p.accent}; font-size: 13px; font-family: Consolas; }}
QLabel#channel {{ color: {p.accent}; font-size: 14px; font-weight: 600; font-family: Consolas; }}
QLabel#warn {{ color: {p.warn}; font-size: 12px; }}
QLabel#error {{ color: {p.error}; font-size: 12px; }}
QLabel#toast {{ background: {p.text}; color: {p.bg}; border-radius: 10px; padding: 10px 18px; font-size: 13px; }}
QLabel#toast[kind="error"] {{ background: {p.error}; color: {"#1B0B0D" if p.dark else "#FFFFFF"}; }}

QPushButton {{ background: transparent; border: 1px solid transparent; color: {p.text}; border-radius: 17px; padding: 7px 18px; min-height: 18px; font-size: 13px; font-weight: 600; }}
QPushButton:hover {{ border: 1px solid transparent; background: transparent; }}
QPushButton:pressed {{ background: transparent; }}
QPushButton:focus {{ border: 2px solid transparent; padding: 6px 17px; }}
QPushButton:disabled {{ color: {p.faint}; border: 1px solid transparent; background: transparent; }}
QPushButton#primary {{ background: transparent;
    color: #FFFFFF; border: 1px solid transparent; font-weight: 600; padding: 9px 19px; }}
QPushButton#primary:hover {{ background: transparent; }}
QPushButton#primary:pressed {{ background: transparent; }}
QPushButton#primary:disabled {{ background: transparent; color: {p.faint}; }}
QPushButton#primary:focus {{ border: 2px solid transparent; padding: 6px 17px; }}
QPushButton#quiet {{ background: transparent; border: 1px solid transparent; color: {p.text}; font-weight: 600; }}
QPushButton#quiet:hover {{ color: {p.text}; border: 1px solid transparent; background: transparent; }}
QPushButton#quiet:focus {{ border: 2px solid transparent; padding: 6px 13px; }}
QPushButton#icon {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 0; }}
QPushButton#icon:hover {{ background: {p.raised}; border: 1px solid {p.line}; }}
QPushButton#icon:focus {{ border: 2px solid {p.accent}; }}
QPushButton#titleBtn {{ background: transparent; border: none; border-radius: 0; padding: 0; }}
QPushButton#titleBtn:hover {{ background: #0F1823; }}
QPushButton#closeBtn {{ background: transparent; border: none; border-radius: 0; padding: 0; }}
QPushButton#closeBtn:hover {{ background: #C42B1C; }}
QPushButton#chip {{ background: transparent; border: 1px solid transparent; border-radius: 14px; padding: 5px 12px; min-height: 16px; font-size: 13px; font-weight: 600; }}
QPushButton#chip:hover {{ border: 1px solid transparent; }}
QPushButton#chip:checked {{ background: transparent; border: 1px solid transparent; color: #FFFFFF; }}
QPushButton#chip:focus {{ border: 2px solid transparent; padding: 4px 11px; }}
QPushButton#square {{ background: {p.surface}; border: 1px solid {p.tint(.65, p.line)}; border-radius: 10px; padding: 0; font-size: 18px; color: {p.text}; }}
QPushButton#square:hover {{ border: 1px solid {p.accent}; }}
QPushButton#square:disabled {{ color: {p.faint}; }}
QLabel#navGroup {{ color: {p.faint}; font-size: 11px; font-weight: 700; letter-spacing: 2px; }}
QFrame#conflict {{ background: {p.tint(.16, p.warn)}; border-bottom: 1px solid {p.tint(.5, p.warn)}; }}
QPushButton#nav, QPushButton#navHero {{ border-radius: 12px; padding: 0; text-align: left; }}
QPushButton#nav {{ background: {p.surface}; border: 1px solid {p.line}; }}
QPushButton#nav:hover {{ background: {p.raised}; border: 1px solid {p.tint(.6)}; }}
QPushButton#nav:checked {{ background: {p.tint(.14)}; border: 1px solid {p.accent}; }}
QPushButton#navHero {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.tint(.24)}, stop:1 {p.tint(.24, p.amber)});
    border: 1px solid {p.tint(.7)}; }}
QPushButton#navHero:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.tint(.36)}, stop:1 {p.tint(.36, p.amber)});
    border: 1px solid {p.accent}; }}
QPushButton#navHero:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.tint(.5)}, stop:1 {p.tint(.5, p.amber)});
    border: 2px solid {p.accent}; }}
QPushButton#nav:focus, QPushButton#navHero:focus {{ border: 2px solid {p.accent}; }}

QComboBox, QLineEdit, QSpinBox {{ background: {p.raised}; border: 1px solid {p.tint(.65, p.line)}; border-radius: 10px; padding: 6px 10px; font-size: 13px; min-height: 18px; }}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{ border: 1px solid {t(.55)}; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{ border: 2px solid {p.accent}; padding: 5px 9px; }}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {{ color: {p.faint}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.line}; border-radius: 8px; padding: 4px; outline: 0;
    selection-background-color: {t(.16)}; selection-color: {p.text}; }}
QLineEdit#title {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 2px 6px;
    font-family: '{DISPLAY_FONT}', 'Segoe UI'; font-size: 24px; font-weight: 600; }}
QLineEdit#title:hover {{ border: 1px solid {p.line}; }}
QLineEdit#title:focus {{ border: 2px solid {p.accent}; padding: 1px 5px; }}
QLineEdit#inline {{ background: transparent; border: 1px solid transparent; padding: 4px 6px; font-size: 14px; }}
QLineEdit#inline:hover {{ border: 1px solid {p.line}; }}
QLineEdit#inline:focus {{ border: 2px solid {p.accent}; padding: 3px 5px; background: {p.raised}; }}

QSlider {{ min-height: 22px; }}
QSlider::groove:horizontal {{ height: 4px; background: {p.line}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.accent}, stop:1 {p.amber}); border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #FFFFFF; border: 2px solid {p.amber}; width: 12px; height: 12px; margin: -6px 0; border-radius: 8px; }}
QSlider::handle:horizontal:focus {{ background: {p.accent}; }}
QSlider::groove:horizontal {{ border-radius: 8px; }}
QSlider::sub-page:horizontal:disabled {{ background: {p.faint}; }}
QSlider::handle:horizontal:disabled {{ border: 2px solid {p.faint}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.line}; border-radius: 3px; min-height: 32px; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.line}; border-radius: 8px; padding: 5px 8px; font-size: 12px; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.line}; border-radius: 12px; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; font-size: 13px; }}
QMenu::item:selected {{ background: {t(.14)}; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu::separator {{ height: 1px; background: {p.line}; margin: 4px 6px; }}
{_round5_rules(p)}
"""


def _round5_rules(p: Palette) -> str:
    """Estilo da página ROUND5 (``Round5Page``, ``objectName="round5Page"``). Os seletores genéricos (abas, lista,
    caixa de marcação) ficam presos a ela para não mudar as demais telas."""
    t = p.tint
    screen_bg = "#05080D"
    return f"""
QFrame#r5Header {{ background: {p.surface}; border: 1px solid {t(.65, p.line)}; border-radius: 16px; }}
QLabel#r5Dot {{ background: {p.warn}; border-radius: 6px; }}
QLabel#r5Dot[state="ok"] {{ background: {p.ok}; }}
QLabel#r5Dot[state="error"] {{ background: {p.error}; }}
QLabel#r5Chip {{ background: {p.raised}; border: 1px solid {t(.65, p.line)}; border-radius: 10px; padding: 3px 10px;
    color: {p.muted}; font-size: 12px; }}
QLabel#r5Pill {{ background: {p.raised}; border: 1px solid {p.line}; border-radius: 11px; padding: 3px 12px;
    color: {p.muted}; font-size: 12px; font-weight: 600; }}
QLabel#r5Pill[state="live"] {{ background: {t(.16, p.ok)}; border: 1px solid {t(.6, p.ok)}; color: {p.ok}; }}
QLabel#r5Pill[state="paused"] {{ background: {t(.16, p.warn)}; border: 1px solid {t(.6, p.warn)}; color: {p.warn}; }}
QLabel#r5Screen {{ background: {screen_bg}; border: 1px solid {t(.45)}; border-radius: 14px; padding: 6px;
    color: {p.muted}; font-size: 14px; }}
QLabel#r5Field {{ color: {p.text}; font-size: 13px; font-weight: 600; }}
QLabel#r5Badge {{ background: {t(.2)}; border: 1px solid {t(.6)}; border-radius: 8px; padding: 1px 8px;
    color: {p.accent}; font-size: 10px; font-weight: 700; letter-spacing: 1px; }}
QLabel#r5Badge[kind="gif"], QLabel#r5Badge[kind="lcd"] {{ background: {t(.2, p.amber)}; border: 1px solid {t(.6, p.amber)};
    color: {p.amber}; }}
QLabel#r5Badge[kind="video"] {{ background: {t(.2, p.warn)}; border: 1px solid {t(.6, p.warn)}; color: {p.warn}; }}
QFrame#r5Tile {{ background: {p.raised}; border: 1px solid {t(.65, p.line)}; border-radius: 14px; }}
QFrame#r5Empty {{ background: {p.raised}; border: 1px dashed {t(.8, p.line)}; border-radius: 14px; }}
QWidget#round5Page QLabel#tempValue {{ font-size: 22px; }}

QWidget#round5Page QTabWidget::pane {{ border: none; background: transparent; }}
QWidget#round5Page QTabWidget::tab-bar {{ alignment: left; }}
QWidget#round5Page QTabBar {{ background: transparent; }}
QWidget#round5Page QTabBar::tab {{ background: {p.surface}; border: 1px solid {t(.65, p.line)}; border-radius: 10px;
    padding: 8px 20px; margin: 0 8px 12px 0; color: {p.muted}; font-size: 14px; }}
QWidget#round5Page QTabBar::tab:hover {{ border: 1px solid {t(.55)}; color: {p.text}; }}
QWidget#round5Page QTabBar::tab:selected {{ background: {t(.14)}; border: 1px solid {p.accent}; color: {p.text};
    font-weight: 600; }}

QWidget#round5Page QCheckBox {{ spacing: 10px; font-size: 13px; }}
QWidget#round5Page QCheckBox::indicator, QWidget#round5Page QListView::indicator {{ width: 16px; height: 16px;
    border-radius: 5px; border: 1px solid {p.faint}; background: {p.raised}; }}
QWidget#round5Page QCheckBox::indicator:hover {{ border: 1px solid {p.accent}; }}
QWidget#round5Page QCheckBox::indicator:checked, QWidget#round5Page QListView::indicator:checked {{
    background: {p.accent}; border: 1px solid {p.accent}; }}
QWidget#round5Page QCheckBox::indicator:disabled {{ border: 1px solid {p.line}; background: {p.surface}; }}

QWidget#round5Page QListWidget {{ background: {p.raised}; border: 1px solid {t(.65, p.line)}; border-radius: 12px;
    padding: 4px; outline: 0; }}
QWidget#round5Page QListWidget::item {{ padding: 6px 8px; border-radius: 8px; }}
QWidget#round5Page QListWidget::item:hover {{ background: {t(.08)}; }}
QWidget#round5Page QListWidget::item:selected {{ background: {t(.18)}; color: {p.text}; }}
QWidget#round5Page QListWidget#r5Library {{ background: transparent; border: none; padding: 0; }}
QWidget#round5Page QListWidget#r5Themes {{ background: transparent; border: none; padding: 0; }}
QWidget#round5Page QListWidget#r5Themes::item {{ background: {p.raised}; border: 1px solid {t(.65, p.line)};
    border-radius: 14px; padding: 6px; color: {p.text}; }}
QWidget#round5Page QListWidget#r5Themes::item:hover {{ border: 1px solid {t(.55)}; }}
QWidget#round5Page QListWidget#r5Themes::item:selected {{ background: {t(.14)}; border: 1px solid {p.accent}; }}
QToolButton#r5Tool {{ background: transparent; border: 1px solid transparent; border-radius: 17px; font-weight: 600;
    padding: 6px 4px; color: {p.text}; font-size: 12px; }}
QToolButton#r5Tool:hover {{ border: 1px solid transparent; background: transparent; }}
QPushButton#r5BgThumb {{ background: {screen_bg}; border: 1px dashed {t(.8, p.line)}; border-radius: 10px;
    color: {p.muted}; font-size: 22px; }}
QPushButton#r5BgThumb:hover {{ border: 1px solid {p.accent}; }}
"""
