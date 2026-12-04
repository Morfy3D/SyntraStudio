"""Tela RGB ON GAME: grade de jogos com capa; clicar num card abre as opções dele logo abaixo, animado."""

from __future__ import annotations

import unicodedata
import zlib
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (QColor, QFont, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from ..color import RGB
from ..games import GAMES, gsi_installed, install_gsi, key_id, key_selected, key_set, uninstall_gsi
from .covers import Covers
from .pages import page_base, section
from .widgets import ColorButton, KeyMap, ToggleSwitch, button, label

if TYPE_CHECKING:
    from .app import MainWindow

def _fold(text: str) -> str:
    """Minúsculas e sem acento, para a busca achar "pokemon" em "Pokémon"."""
    return "".join(ch for ch in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(ch)).strip()


PRESETS = [("WASD", ["W", "A", "S", "D"]),
           ("Setas", ["Up Arrow", "Down Arrow", "Left Arrow", "Right Arrow"]), ("Limpar", [])]
CARD_W, CARD_H, GAP = 168, 228, 14
MAX_H = 16777215
OVERSCAN = 1.08  # a capa guardada é um pouco maior que o card, para o zoom ao passar o mouse


def is_on(win: "MainWindow", info) -> bool:
    if not win.games.enabled(info.id):
        return False
    return gsi_installed(info.id) if info.kind == "gsi" else True


def keyboard_zone(win: "MainWindow"):
    for d in win.devices:
        for z in d.zones:
            if z.matrix and z.labels:
                return z
    return None


# ======================================================================= card
class GameCard(QAbstractButton):
    """Capa do jogo com o nome embaixo; cresce de leve ao passar o mouse."""

    def __init__(self, page: "GamesPage", info) -> None:
        super().__init__()
        self.page = page
        self.info = info
        self.setFixedSize(CARD_W, CARD_H + GAP)  # o espaço até a fileira de baixo fica dentro do card: nada salta
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.setAccessibleName(info.name)
        self.setToolTip(info.name)
        self._h = 0.0
        self._pix: QPixmap | None = None
        self._pix_key = None
        self._hover = QVariantAnimation(self, duration=160, easingCurve=QEasingCurve.OutCubic)
        self._hover.valueChanged.connect(self._set_h)

    def _cover_pix(self, r: QRectF) -> QPixmap | None:
        """Capa já reduzida ao tamanho do card (com folga para o zoom): reescalar a imagem grande a cada quadro travava."""
        img = self.page.covers.image(self.info.id)
        if img is None:
            return None
        dpr = self.devicePixelRatioF()
        w, h = round(r.width() * OVERSCAN * dpr), round(r.height() * OVERSCAN * dpr)
        key = (img.cacheKey(), w, h)
        if key != self._pix_key:
            scaled = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._pix = QPixmap.fromImage(scaled.copy((scaled.width() - w) // 2, (scaled.height() - h) // 2, w, h))
            self._pix_key = key
        return self._pix

    def _set_h(self, v) -> None:
        self._h = float(v)
        self.update()

    def _animate(self, to: float) -> None:
        self._hover.stop()
        self._hover.setStartValue(self._h)
        self._hover.setEndValue(to)
        self._hover.start()

    def enterEvent(self, ev) -> None:  # noqa: N802
        self._animate(1.0)
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self._animate(0.0)
        super().leaveEvent(ev)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.page.win.palette
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(0, 0, self.width(), CARD_H).adjusted(2, 2, -2, -2)
        clip = QPainterPath()
        clip.addRoundedRect(r, 14, 14)
        g.save()
        g.setClipPath(clip)
        pix = self._cover_pix(r)
        zoom = 1.0 + 0.06 * self._h
        if pix is not None:
            dpr = self.devicePixelRatioF()
            sw, sh = r.width() * OVERSCAN / zoom * dpr, r.height() * OVERSCAN / zoom * dpr
            g.drawPixmap(r, pix, QRectF((pix.width() - sw) / 2, (pix.height() - sh) / 2, sw, sh))
        else:  # sem capa: degradê com a inicial do jogo
            hue = (zlib.crc32(self.info.id.encode()) % 360) / 360
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            grad.setColorAt(0, QColor.fromHsvF(hue, .85, .85))
            grad.setColorAt(1, QColor.fromHsvF((hue + .18) % 1, .9, .35))
            g.fillRect(r, grad)
            f = QFont(self.font())
            f.setPixelSize(int(64 * zoom))
            f.setWeight(QFont.Black)
            g.setFont(f)
            g.setPen(QColor(255, 255, 255, 70))
            g.drawText(r.adjusted(0, -30, 0, -30), Qt.AlignCenter, self.info.name[:1])
        shade = QLinearGradient(r.left(), r.bottom() - 110, r.left(), r.bottom())
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 215))
        g.fillRect(r, shade)
        g.fillRect(r, QColor(255, 255, 255, int(18 * self._h)))
        g.restore()

        f = QFont(self.font())
        f.setPixelSize(14)
        f.setWeight(QFont.DemiBold)
        g.setFont(f)
        g.setPen(QColor(255, 255, 255))
        g.drawText(r.adjusted(12, 0, -12, -12), Qt.AlignBottom | Qt.AlignLeft | Qt.TextWordWrap, self.info.name)

        snap = self.page.snap
        live = snap.active == self.info.id or self.info.id in snap.running
        on = self.page.on.get(self.info.id, False)
        inst = self.info.id in snap.installed
        if live or on or inst:
            text = "RODANDO" if live else "ATIVO" if on else "INSTALADO"
            f.setPixelSize(10)
            f.setWeight(QFont.Bold)
            g.setFont(f)
            w = g.fontMetrics().horizontalAdvance(text) + 24
            pill = QRectF(r.left() + 10, r.top() + 10, w, 20)
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(0, 0, 0, 160))
            g.drawRoundedRect(pill, 10, 10)
            g.setBrush(QColor(p.ok if live else p.accent if on else "#9aa4b2"))
            g.drawEllipse(QRectF(pill.left() + 8, pill.center().y() - 3.5, 7, 7))
            g.setPen(QColor(255, 255, 255))
            g.drawText(pill.adjusted(18, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, text)

        if self.isChecked():
            edge = QLinearGradient(r.topLeft(), r.bottomRight())
            edge.setColorAt(0, QColor(p.accent))
            edge.setColorAt(1, QColor(p.amber))
            g.setPen(QPen(edge, 2.5))
        else:
            c = QColor(p.accent if self._h > 0 else p.line)
            c.setAlphaF(0.35 + 0.65 * self._h if self._h > 0 else 1)
            g.setPen(QPen(c, 1.2))
        g.setBrush(Qt.NoBrush)
        g.drawRoundedRect(r, 14, 14)
        g.end()


# ==================================================================== detalhe
class KeyPicker(KeyMap):
    """O teclado da pessoa: cada clique liga ou desliga a tecla."""

    def __init__(self, zone) -> None:
        super().__init__(zone)
        self.drag_paint = False
        self.paint_enabled = True


def _card(title: str | None = None, hint: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    """Card de uma parte do detalhe do jogo (mesmo visual das seções das páginas, mais compacto)."""
    f, lay = section(title, hint)
    lay.setContentsMargins(18, 14, 18, 16)
    lay.setSpacing(10)
    return f, lay


def _line() -> QWidget:
    sep = QWidget()
    sep.setFixedHeight(1)
    sep.setObjectName("line")
    return sep


class GameDetail(QWidget):
    """Opções de um jogo: estado, instalar/ativar, capa e as teclas destacadas no teclado da pessoa."""

    closed = Signal()

    def __init__(self, page: "GamesPage", info) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.page = page
        self.win = page.win
        self.info = info
        self._zone = None
        self.picker: KeyPicker | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 14, 6, 18)
        root.setSpacing(14)

        # cabeçalho: nome, estado e ações num card só
        top, tl = _card()
        head = QHBoxLayout()
        head.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(label(info.name, "h2"))
        col.addWidget(label(info.note, "muted", wrap=True))
        self.status = label("", "small", wrap=True)
        col.addWidget(self.status)
        head.addLayout(col, 1)
        self.action = button("", "primary")
        self.action.setMinimumWidth(130)
        self.action.clicked.connect(self._toggle)
        head.addWidget(self.action, 0, Qt.AlignVCenter)
        self.cover_btn = button("Trocar capa")
        self.cover_btn.clicked.connect(self._cover)
        head.addWidget(self.cover_btn, 0, Qt.AlignVCenter)
        close = button("✕", "square", tip="Fechar (Esc)")
        close.setFixedSize(34, 34)
        close.clicked.connect(self.closed.emit)
        head.addWidget(close, 0, Qt.AlignTop)
        tl.addLayout(head)
        root.addWidget(top)

        # cards de recursos lado a lado (2 por linha)
        cards: list[QFrame] = []

        self.dll_status = None
        if info.kind == "chroma" and info.processes:  # luz que o jogo manda ao Razer Chroma
            from ..chroma_wrapper import RISK

            card, cl = _card("Luz do próprio jogo", "A iluminação que o jogo manda ao Razer Chroma.")
            cl.addWidget(label("Razer Synapse · recomendado", "field"))
            self.razer_status = label("", "small", wrap=True)
            cl.addWidget(self.razer_status)
            cl.addWidget(_line())
            dll_head = QHBoxLayout()
            dll_head.addWidget(label("DLL na pasta do jogo · alternativa", "field"))
            info_dot = label("ⓘ", "muted")
            info_dot.setToolTip(RISK)
            dll_head.addWidget(info_dot)
            dll_head.addStretch()
            cl.addLayout(dll_head)
            self.dll_status = label("", "small", wrap=True)
            cl.addWidget(self.dll_status)
            drow = QHBoxLayout()
            self.dll_install = button("Instalar a DLL no jogo…")
            self.dll_install.setToolTip(RISK)
            self.dll_install.clicked.connect(self._dll_install)
            drow.addWidget(self.dll_install)
            self.dll_remove = button("Remover (desfazer)", "quiet")
            self.dll_remove.clicked.connect(self._dll_remove)
            drow.addWidget(self.dll_remove)
            drow.addStretch()
            cl.addLayout(drow)
            cl.addStretch()
            cards.append(card)

        self.ult_status = None
        if info.id == "overwatch":  # ultimate pronta e vida, lidas da tela
            ucfg = self.win.games.ult_config("overwatch")
            card, cl = _card("Luz que reage à partida", "Experimental: lê o HUD na tela, sem tocar no jogo.")
            self.screen_on = ToggleSwitch("Ler o HUD na tela", bool(ucfg.get("screen_on", False)))
            self.screen_on.setMaximumWidth(200)
            self.screen_on.toggled.connect(self._screen_toggle)
            self.win.theme_widget(self.screen_on)
            cl.addWidget(self.screen_on)
            self._screen_box = QWidget()
            self._screen_box.setObjectName("clear")
            sl = QVBoxLayout(self._screen_box)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(8)
            self.ult_on = ToggleSwitch("Ultimate pronta: LEDs piscam em laranja", bool(ucfg.get("on", True)))
            self.ult_on.toggled.connect(self._ult_toggle)
            self.win.theme_widget(self.ult_on)
            sl.addWidget(self.ult_on)
            self.hp_on = ToggleSwitch("Vida no teclado (dano, cura e morte)", bool(ucfg.get("hp_on", True)))
            self.hp_on.toggled.connect(self._hp_toggle)
            self.win.theme_widget(self.hp_on)
            sl.addWidget(self.hp_on)
            how = label("Como calibrar  ⓘ", "muted")
            how.setToolTip(
                "Calibre uma vez dentro da partida, em janela sem bordas:\n"
                "Ctrl+Shift+U com a ultimate PRONTA (botão branco)\n"
                "Ctrl+Shift+Y com ela CARREGANDO\n"
                "Ctrl+Shift+H com a vida CHEIA")
            sl.addWidget(how)
            self.ult_status = label("", "small", wrap=True)
            sl.addWidget(self.ult_status)
            urow = QHBoxLayout()
            test = button("Testar (3 s)")
            test.clicked.connect(self._ult_test)
            urow.addWidget(test)
            clear = button("Apagar calibração", "quiet")
            clear.clicked.connect(self._ult_clear)
            urow.addWidget(clear)
            urow.addStretch()
            sl.addLayout(urow)
            cl.addWidget(self._screen_box)
            self._screen_box.setVisible(bool(ucfg.get("screen_on", False)))
            cl.addStretch()
            cards.append(card)

        # Mídia do LCD ROUND5 enquanto este jogo está aberto (só aparece com o LCD conectado ou já configurado).
        self.media_card, ml = _card("WC ROUND5", "Com o jogo aberto, o WC mostra o perfil ligado a ele; ao fechar, "
                                                 "volta ao de antes.")
        self.lcd_status = label("", "small", wrap=True)
        ml.addWidget(self.lcd_status)
        lrow = QHBoxLayout()
        self.lcd_btn = button("Escolher perfil do WC…")
        self.lcd_btn.clicked.connect(self._pick_wc_profile)
        lrow.addWidget(self.lcd_btn)
        lrow.addStretch()
        ml.addLayout(lrow)
        ml.addStretch()
        cards.append(self.media_card)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        for i, card in enumerate(cards):
            grid.addWidget(card, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        keys, kl = _card("Teclas destacadas", "Clique nas teclas que ficam na cor escolhida enquanto o jogo está "
                                              "aberto.")
        bar = QHBoxLayout()
        bar.setSpacing(8)
        cfg = self.win.games.keys_for(info.id)
        self.color = ColorButton(cfg.get("color", "#ffffff"), "Cor das teclas destacadas",
                                 lambda: self.win.prefs.recent_colors, lambda: self.win.palette)
        self.color.committed.connect(self._color_changed)
        bar.addWidget(self.color)
        bar.addStretch()
        for name, keys_preset in PRESETS:
            b = button(name, "quiet")
            b.clicked.connect(lambda _=False, k=keys_preset: self._set(k))
            bar.addWidget(b)
        kl.addLayout(bar)
        self.picker_host = QVBoxLayout()
        kl.addLayout(self.picker_host)
        self.no_kb = label("Nenhum teclado encontrado. Conecte o teclado e procure os dispositivos de novo.", "muted",
                           wrap=True)
        kl.addWidget(self.no_kb)
        root.addWidget(keys)
        root.addStretch()
        self.refresh()

    # -- teclas ---------------------------------------------------------------
    def _raw_keys(self) -> list[str]:
        raw = self.win.games.keys_for(self.info.id).get("keys")
        return [str(k) for k in raw] if isinstance(raw, list) else sorted(key_set(raw))

    def _sync_picker(self) -> None:
        zone = keyboard_zone(self.win)
        if zone is not self._zone:
            self._zone = zone
            if self.picker is not None:
                self.picker.setParent(None)
                self.picker.deleteLater()
                self.picker = None
            if zone is not None:
                self.picker = KeyPicker(zone)
                self.picker.painted.connect(self._clicked)
                self.win.theme_widget(self.picker)
                self.picker_host.addWidget(self.picker)
        self.no_kb.setVisible(zone is None)
        if self.picker is not None:
            sel = {k.lower() for k in self._raw_keys()}
            try:
                c = RGB.from_hex(self.win.games.keys_for(self.info.id).get("color") or "#ffffff")
            except ValueError:
                c = RGB(255, 255, 255)
            self.picker.colors = [c if key_selected(zone, i, sel) else None for i in range(zone.led_count)]
            self.picker.update()

    def _clicked(self, i: int) -> None:
        if self._zone is None:
            return
        kid = key_id(self._zone, i)
        if not kid:
            return
        short = self._zone.labels[i].lower() if i < len(self._zone.labels) else ""
        keys = self._raw_keys()
        low = {k.lower() for k in keys}
        if kid.lower() in low or (short and short in low):
            # desliga só esta tecla; um rótulo antigo ("Ctrl") é trocado pelos nomes completos dos outros lados
            keys = [k for k in keys if k.lower() not in (kid.lower(), short)]
            if short and short in low:
                keys += [key_id(self._zone, j) for j in range(self._zone.led_count)
                         if j != i and j < len(self._zone.labels) and self._zone.labels[j].lower() == short]
        else:
            keys.append(kid)
        self._set(keys)

    def _set(self, keys: list[str]) -> None:
        self.win.games.set_keys(self.info.id, keys=keys)
        self.win._save_timer.start()
        self._sync_picker()

    def _color_changed(self, color: str) -> None:
        self.win.games.set_keys(self.info.id, color=color)
        self.win.remember_color(color)
        self.win._save_timer.start()
        self._sync_picker()

    def _pick_wc_profile(self) -> None:
        from .. import round5_model
        from .lcd.game_media import ProfilePickDialog

        page = self.win.round5_page
        dialog = ProfilePickDialog(self, page, self.info.id, self.info.name)
        self.win.theme_widget(dialog)
        if not dialog.exec():
            return
        cfg = page._round5_config()
        round5_model.set_theme_game(cfg, dialog.chosen(), self.info.id)
        self.win._save_timer.start()
        page._refresh_themes()
        page._update_theme_header()
        theme = round5_model.theme_for_game(cfg, self.info.id)
        self.win.toast(f"{self.info.name}: perfil do WC \"{theme['name']}\"" if theme else
                       f"{self.info.name}: sem perfil do WC")
        self.refresh()

    # -- capa -----------------------------------------------------------------
    def _cover(self) -> None:
        covers = self.page.covers
        if self.info.id in covers.custom:
            covers.set_custom(self.info.id, None)
        else:
            path, _ = QFileDialog.getOpenFileName(self, f"Capa de {self.info.name}", str(Path.home()),
                                                  "Imagens (*.png *.jpg *.jpeg *.webp *.bmp)")
            if not path:
                return
            covers.set_custom(self.info.id, path)
        self.win._save_timer.start()
        self.refresh()

    # -- estado ---------------------------------------------------------------
    def refresh(self) -> None:
        on = is_on(self.win, self.info)
        snap = self.page.snap
        self._sync_picker()
        show_media = self.page.media_available(self.info.id)
        self.media_card.setVisible(show_media)
        if show_media:
            from .. import round5_model

            cfg = self.win.manager.config.round5 or {}
            theme = round5_model.theme_for_game(cfg, self.info.id)
            if theme is None:
                text = "Nenhum perfil do WC ligado a este jogo."
            else:
                text = f"Perfil do WC: {theme['name']}."
                if not cfg.get("game_media_enabled", False):
                    text += " Ligue \"Funcionar com RGB ON GAME\" na página do ROUND5 para ele aparecer no jogo."
            self.lcd_status.setText(text)
        self.cover_btn.setText("Capa original" if self.info.id in self.page.covers.custom else "Trocar capa")
        self.action.setText(("Remover" if self.info.kind == "gsi" else "Desativar") if on
                            else ("Instalar" if self.info.kind == "gsi" else "Ativar"))
        if not on:
            self.status.setText(self.info.install_hint)
        elif snap.active == self.info.id:
            extra = f" ({snap.chroma_app})" if self.info.kind == "chroma" and snap.chroma_app else ""
            self.status.setText("Recebendo dados do jogo agora" + extra)
        elif self.info.id in snap.running:
            self.status.setText("Jogo aberto, esperando a partida começar." if self.info.kind in ("gsi", "riot")
                                else "Jogo aberto. As teclas destacadas já valem.")
        elif self.info.kind == "chroma" and not snap.chroma_ok:
            self.status.setText(snap.error or "A porta do Chroma está ocupada.")
        else:
            self.status.setText("Ativo. Abra o jogo para a luz reagir.")
        self._dll_refresh()
        if self.ult_status is not None:
            from .. import ow

            cfg = self.win.games.ult_config("overwatch")
            w = self.win.ult_watch
            if cfg.get("ult_box"):
                thr = ow.ult_threshold(cfg.get("ult_ready_ratio"), cfg.get("ult_charge_ratio"))
                ult = "Ultimate: calibrada ✓" + ("" if cfg.get("ult_charge_ratio") is not None else
                                                 " (falta CARREGANDO, Ctrl+Shift+Y, para ficar mais precisa)")
                if w.last_ratio is not None:
                    ult += f". Agora {w.last_ratio:.0%} branco, dispara com {thr:.0%}"
                    ult += " → PRONTA, piscando." if self.win.games.ult_ready else "."
            else:
                ult = "Ultimate: falta calibrar (Ctrl+Shift+U com ela PRONTA)."
            if cfg.get("hp_band"):
                hp = "Vida: calibrada ✓" + (f". Agora {w.last_health:.0%}." if w.last_health is not None else ".")
            else:
                hp = "Vida: falta calibrar (Ctrl+Shift+H com a vida CHEIA)."
            self.ult_status.setText(f"{ult}{chr(10)}{hp}")

    def _dll_refresh(self) -> None:
        if self.dll_status is None:
            return
        from .. import chroma_wrapper as cw

        from .. import razer_sdk

        rz = self.win.games._razer
        if rz.receiving:
            self.razer_status.setText("Synapse: recebendo a luz do jogo ✓")
        elif razer_sdk.service_running():
            self.razer_status.setText("Synapse: encontrado. Abra o jogo com o RGB ON GAME e este jogo ativos.")
        else:
            self.razer_status.setText("Synapse: não encontrado (instale o Razer Synapse com o módulo Chroma).")
        entry = self.win.games.dll_installs().get(self.info.id)
        where = entry.get("dir") if isinstance(entry, dict) else entry
        at = entry.get("at", 0.0) if isinstance(entry, dict) else 0.0
        ok = bool(where) and cw.installed_in(Path(where))
        if where and not ok:  # o jogo atualizou e apagou a DLL, ou alguém removeu
            self.win.games.dll_installs().pop(self.info.id, None)
            where = None
        reader = self.win.games._dll
        if ok and reader.app:
            live = f" Recebendo luz de {reader.app} ✓"
        elif ok and at and not cw.loaded_since(at):
            live = (" O jogo ainda não carregou a DLL (abra ou reinicie o jogo). Se continuar assim, o jogo só aceita "
                    "a DLL oficial da Razer: remova esta e use o Synapse.")
        elif ok:
            live = " O jogo carregou a DLL, esperando ele mandar luz."
        else:
            live = ""
        self.dll_status.setText((f"DLL instalada em {where}.{live}" if ok else "DLL não instalada.") +
                                ("" if cw.bundled_dll() else " (Este build não tem a DLL.)"))
        self.dll_install.setVisible(not ok)
        self.dll_remove.setVisible(ok)

    def _dll_install(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        from .. import chroma_wrapper as cw

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Luz do próprio jogo")
        box.setText(f"Instalar no {self.info.name}?")
        box.setInformativeText(cw.RISK)
        ok_btn = box.addButton("Instalar", QMessageBox.AcceptRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not ok_btn:
            return
        folder = cw.process_dir(self.info.processes)
        if folder is None:
            exe, _ = QFileDialog.getOpenFileName(self, f"Onde está o executável do {self.info.name}?",
                                                 str(Path.home()), f"Jogo ({' '.join(self.info.processes)});;*.exe")
            if not exe:
                return
            folder = Path(exe).parent
        try:
            msg = cw.install(folder)
        except OSError as exc:
            self.win.toast(f"Não foi possível instalar: {exc}", "error")
            return
        import time as _time

        self.win.games.dll_installs()[self.info.id] = {"dir": str(folder), "at": _time.time()}
        self.win.games.sync()
        self.win._save_timer.start()
        self.win.toast(msg + ". Reinicie o jogo para valer.")
        self._dll_refresh()

    def _dll_remove(self) -> None:
        from .. import chroma_wrapper as cw

        entry = self.win.games.dll_installs().pop(self.info.id, None)
        where = entry.get("dir") if isinstance(entry, dict) else entry
        if where:
            try:
                self.win.toast(cw.uninstall(Path(where)) + ". Reinicie o jogo para valer.")
            except OSError as exc:
                self.win.toast(f"Não foi possível remover (feche o jogo e tente de novo): {exc}", "error")
                self.win.games.dll_installs()[self.info.id] = entry
        self.win.games.sync()
        self.win._save_timer.start()
        self._dll_refresh()

    def _ult_toggle(self, on: bool) -> None:
        self.win.games.ult_config("overwatch")["on"] = on
        self.win._save_timer.start()

    def _screen_toggle(self, on: bool) -> None:
        self.win.games.ult_config("overwatch")["screen_on"] = on
        self._screen_box.setVisible(on)
        if not on:
            self.win.games.ult_ready = False
        self.win._save_timer.start()

    def _hp_toggle(self, on: bool) -> None:
        self.win.games.ult_config("overwatch")["hp_on"] = on
        self.win._save_timer.start()

    def _ult_test(self) -> None:
        import time

        self.win.games.ult_test_until = time.monotonic() + 3.0
        self.win.toast("Testando: todos os LEDs piscando em laranja por 3 segundos")

    def _ult_clear(self) -> None:
        cfg = self.win.games.ult_config("overwatch")
        for k in ("ready", "charging", "ult_box", "ult_ready_ratio", "ult_charge_ratio", "hp_band"):
            cfg.pop(k, None)
        self.win._save_timer.start()
        self.refresh()

    def _toggle(self) -> None:
        svc = self.win.games
        gid = self.info.id
        on = is_on(self.win, self.info)
        if self.info.kind != "gsi":
            svc.set_enabled(gid, not on)
            self.win.toast(f"{self.info.name}: {'desativado' if on else 'ativado'}")
        elif on:
            ok, msg = uninstall_gsi(gid)
            svc.set_enabled(gid, False)
            self.win.toast(msg if ok else f"Não deu para remover: {msg}")
        else:
            ok, msg = install_gsi(gid)
            svc.set_enabled(gid, ok)
            self.win.toast(f"{self.info.name}: {msg}")
        self.win._save_timer.start()
        self.page.refresh()


# ================================================================== expansão
class Expander(QWidget):
    """Caixa abaixo da fileira do card que abre e fecha animando só a altura.

    Sem efeito de transparência (forçava redesenhar tudo fora da tela a cada quadro) e com a altura final
    calculada pela largura real, para a animação não dar um pulo no fim.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setAlignment(Qt.AlignTop)
        self.content: QWidget | None = None
        self.setMaximumHeight(0)
        self.h = QPropertyAnimation(self, b"maximumHeight", self)
        self.h.setDuration(300)
        self.h.setEasingCurve(QEasingCurve.OutCubic)
        self._after = None
        self._lock = None  # (área de rolagem, página, altura mínima original) enquanto fecha
        self._scroll = None  # (barra, valor inicial, valor final, altura inicial) enquanto fecha
        self.h.valueChanged.connect(self._follow)
        self.h.finished.connect(self._done)

    def set_content(self, w: QWidget | None) -> None:
        if self.content is not None:
            self.content.setParent(None)
            self.content.deleteLater()
        self.content = w
        if w is not None:
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # cabe na largura da grade
            self.lay.addWidget(w)

    def _target(self) -> int:
        if self.content is None:
            return 0
        w = self.width() or (self.parentWidget().width() if self.parentWidget() else 900)
        lay = self.content.layout()
        if lay is not None and lay.hasHeightForWidth():
            h = lay.totalHeightForWidth(w)
            if h > 0:
                return h
        return max(self.content.sizeHint().height(), self.content.minimumSizeHint().height())

    # a grade perguntava a altura pela largura e recebia 0; a altura vem direto do conteúdo
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return False

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, min(self.maximumHeight(), self._target()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, min(self.maximumHeight(), self._target()))

    def _freeze(self) -> int:
        """Durante a animação o conteúdo fica no tamanho cheio e a caixa só corta a parte de baixo.

        Sem isso o Qt reorganiza o conteúdo a cada quadro num espaço menor e os itens pulam (glitch ao fechar).
        """
        h = self._target()
        if self.content is not None:
            self.content.setFixedHeight(h)
        return h

    def _unfreeze(self) -> None:
        if self.content is not None:
            self.content.setMinimumHeight(0)
            self.content.setMaximumHeight(MAX_H)

    def open(self) -> None:
        self.h.stop()
        start = self.maximumHeight() if self.maximumHeight() < MAX_H else self.height()
        end = self._freeze()
        sa = self._scroll_area()
        if sa is not None and sa.widget() is not None and self._lock is None and end > start:
            c = sa.widget()  # a página já cresce até o tamanho final: a área de rolagem não muda a cada quadro
            self._lock = (sa, c, c.minimumHeight())
            c.setMinimumHeight(max(c.height(), c.sizeHint().height()) + end - start)
        self.h.setStartValue(start)
        self.h.setEndValue(end)
        self._after = "open"
        self._scroll = None
        self.h.start()

    def _scroll_area(self) -> QScrollArea | None:
        w = self.parentWidget()
        while w is not None and not isinstance(w, QScrollArea):
            w = w.parentWidget()
        return w

    def close(self, after=None) -> None:
        self.h.stop()
        start = self.height()
        self._freeze()
        # a página não encolhe durante a animação: senão a rolagem é corrigida a cada quadro e tudo treme
        sa = self._scroll_area()
        if sa is not None and sa.widget() is not None and self._lock is None:
            c = sa.widget()
            self._lock = (sa, c, c.minimumHeight())
            c.setMinimumHeight(c.height())
            # rolagem que vai sobrar quando o painel sumir: ela acompanha o painel no mesmo movimento
            vp = sa.viewport().height()
            natural_after = max(vp, c.sizeHint().height() - start)
            bar = sa.verticalScrollBar()
            follow = (bar, bar.value(), min(bar.value(), max(0, natural_after - vp)), start)
        else:
            follow = None
        self.setMaximumHeight(start)
        self.h.setStartValue(start)
        self.h.setEndValue(0)
        self._after = after or "closed"
        self._scroll = None  # o start() emite um valor antigo: só segue a partir do primeiro quadro de verdade
        self.h.start()
        self._scroll = follow

    def _follow(self, v) -> None:
        """Fechando perto do fim da página: a rolagem anda junto com o painel (um movimento só, sem pulo)."""
        # aplica a altura nova em todos os níveis (grade -> seção -> página) no mesmo quadro: sem um nível
        # atrasado em relação ao outro (era isso que fazia os cards tremerem ao abrir e fechar)
        sa = self._scroll_area()
        top = sa.widget() if sa is not None else None
        w = self.parentWidget()
        while w is not None:
            if w.layout() is not None:
                w.layout().activate()
            if w is top:
                break
            w = w.parentWidget()
        if self._scroll is None:
            return
        bar, s0, s1, h0 = self._scroll
        if s0 != s1 and h0 > 0:
            k = 1 - max(0, min(h0, int(v))) / h0
            bar.setValue(round(s0 + (s1 - s0) * k))

    def _release(self) -> None:
        self._scroll = None
        """Solta a altura da página; se a rolagem passaria do fim, desliza até lá em vez de pular."""
        if self._lock is None:
            return
        sa, c, old = self._lock
        self._lock = None
        if c.layout() is not None:
            c.layout().activate()
        natural = max(sa.viewport().height(), c.sizeHint().height())
        bar = sa.verticalScrollBar()
        target = max(0, natural - sa.viewport().height())
        if bar.value() <= target:
            c.setMinimumHeight(old)
            return
        self._scroll_anim = QPropertyAnimation(bar, b"value", self)
        self._scroll_anim.setDuration(220)
        self._scroll_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._scroll_anim.setStartValue(bar.value())
        self._scroll_anim.setEndValue(target)
        self._scroll_anim.finished.connect(lambda: c.setMinimumHeight(old))
        self._scroll_anim.start()

    def _done(self) -> None:
        if self._after == "open":
            self._unfreeze()
            self.setMaximumHeight(MAX_H)  # depois de aberto, acompanha o tamanho do conteúdo
            if self._lock is not None:
                self._lock[1].setMinimumHeight(self._lock[2])
                self._lock = None
        elif callable(self._after):
            self._after()
            self._release()


# ====================================================================== página
class GridHost(QWidget):
    resized = Signal()

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self.resized.emit()


class GamesPage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.covers = Covers(win.manager.config.games.setdefault("covers", {}),
                             (round(CARD_W * OVERSCAN * 2), round(CARD_H * OVERSCAN * 2)))
        # só o card daquela capa redesenha (antes eram todos, a cada capa que chegava)
        self.covers.loaded.connect(lambda gid: [c.update() for c in self.cards if c.info.id == gid])
        self.snap = win.games.snapshot()
        self.on: dict[str, bool] = {}
        self.selected: str | None = None
        self._cols = 0

        self.master = ToggleSwitch("Ativar RGB ON GAME", win.games.rgb_on_game)
        self.master.toggled.connect(self._master)
        page, lay = page_base(label("RGB ON GAME", "h1"),
                              "Com o modo ativado, a luz só muda enquanto um jogo vinculado está aberto. "
                              "Fora do jogo, cada dispositivo volta ao efeito de sempre.", [self.master])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.state = label("", "small", wrap=True)
        lay.addWidget(self.state)
        gsec, gl = section("Jogos", "Clique num jogo para ver as opções dele. Nada aqui lê a memória do jogo nem "
                                    "injeta código: só APIs oficiais.")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar jogo…")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(360)
        self.search.textChanged.connect(lambda _t: self._relayout(force=True))
        gl.addWidget(self.search)
        self.empty = label("Nenhum jogo com esse nome.", "muted")
        self.empty.setVisible(False)
        gl.addWidget(self.empty)
        self._order_key = None
        self.host = GridHost()
        self.host.setObjectName("clear")
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setHorizontalSpacing(GAP)
        self.grid.setVerticalSpacing(0)
        self.cards = [GameCard(self, info) for info in GAMES]
        for c in self.cards:
            c.clicked.connect(lambda _=False, c=c: self.select(c.info.id))
        self.expander = Expander()
        self.host.resized.connect(self._relayout)
        gl.addWidget(self.host)
        lay.addWidget(gsec)

        how_text = (label("• Todos os dispositivos: cor do seu time (azul CT, laranja TR); pulsa em vermelho com a "
                           "vida baixa.\n"
                           "• Bomba plantada: vermelho no ritmo do bipe; a partir de 10 s alterna com rosa, nos "
                           "últimos 5 s com amarelo.\n"
                           "• Fim de round: verde se você ganhou, vermelho se perdeu, até o próximo round começar.\n"
                           "• Flashbang: tudo fica branco e volta junto com a sua visão no jogo.\n"
                           "• Fogo e fumaça aparecem por cima (na fumaça a bomba continua piscando).\n"
                           "• As teclas destacadas de cada jogo ficam sempre na cor escolhida.", "muted", wrap=True))
        # fica ANTES da grade e recolhido: um bloco de texto embaixo do painel deixava a animação da última
        # linha de jogos engasgando (o texto era recalculado e redesenhado a cada quadro)
        how_btn = button("Como a luz reage no jogo  ▸", "quiet")
        how_text.setVisible(False)
        how_btn.clicked.connect(lambda: (how_text.setVisible(not how_text.isVisible()), how_btn.setText(
            "Como a luz reage no jogo  ▾" if how_text.isVisible() else "Como a luz reage no jogo  ▸")))
        i = lay.indexOf(gsec)
        lay.insertWidget(i, how_btn, 0, Qt.AlignLeft)
        lay.insertWidget(i + 1, how_text)
        lay.addStretch()
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.close_detail)
        self._relayout(force=True)
        self.refresh()

    # -- grade ----------------------------------------------------------------
    def shown(self) -> list:
        """Cards na ordem da grade: abertos, instalados e o resto (cada grupo na ordem de sempre), com a busca."""
        q = _fold(self.search.text())
        snap = self.snap
        rank = {c.info.id: (0 if (c.info.id in snap.running or snap.active == c.info.id) else
                            1 if c.info.id in snap.installed else 2, i) for i, c in enumerate(self.cards)}
        return sorted((c for c in self.cards if not q or q in _fold(c.info.name) or q in c.info.id),
                      key=lambda c: rank[c.info.id])

    def _row_of(self, gid: str | None) -> int | None:
        if gid is None or not self._cols:
            return None
        i = next((n for n, c in enumerate(self.shown()) if c.info.id == gid), None)
        return None if i is None else i // self._cols

    def _relayout(self, force: bool = False) -> None:
        cols = max(1, (self.host.width() + GAP) // (CARD_W + GAP)) if self.host.width() > 0 else 5
        if cols == self._cols and not force:
            return
        self._cols = cols
        shown = self.shown()
        if self.selected and self.expander.content is not None and all(c.info.id != self.selected for c in shown):
            self.close_detail()  # a busca escondeu o jogo aberto
        sel_row = self._row_of(self.selected if self.expander.content is not None else None)
        while self.grid.count():
            self.grid.takeAt(0)
        for card in self.cards:
            card.setVisible(card in shown)
        self.empty.setVisible(not shown)
        for i, card in enumerate(shown):
            r = i // cols
            grid_row = r + (1 if sel_row is not None and r > sel_row else 0)  # abre espaço abaixo da fileira
            self.grid.addWidget(card, grid_row, i % cols, Qt.AlignLeft | Qt.AlignTop)
        for c in range(cols + 1):  # sobra de largura vai para uma coluna vazia no fim
            self.grid.setColumnStretch(c, 1 if c == cols else 0)
        last = max(0, len(shown) - 1) // cols
        exp_row = sel_row + 1 if sel_row is not None else last + 1 + (1 if sel_row is not None else 0)
        self.grid.addWidget(self.expander, exp_row, 0, 1, cols + 1)
        self.expander.setVisible(sel_row is not None)

    def select(self, gid: str) -> None:
        if gid == self.selected and self.expander.content is not None:  # clicar de novo fecha
            self.close_detail()
            return
        same_row = self.expander.content is not None and self._row_of(gid) == self._row_of(self.selected)
        if self.expander.content is not None and not same_row:  # outra fileira: fecha rápido e abre lá
            self.expander.h.setDuration(170)
            self.expander.close(after=lambda: self._open(gid))
            return
        self._open(gid, keep_height=same_row)

    def _open(self, gid: str, keep_height: bool = False) -> None:
        self.expander.h.setDuration(300)
        self.selected = gid
        for c in self.cards:
            c.setChecked(c.info.id == gid)
        info = next(g for g in GAMES if g.id == gid)
        detail = GameDetail(self, info)
        self.win.theme_widget(detail)
        detail.closed.connect(self.close_detail)
        start = self.expander.height() if keep_height else 0
        self.expander.setMaximumHeight(start)
        self.expander.set_content(detail)
        self._relayout(force=True)
        self.expander.open()

    def close_detail(self) -> None:
        if self.expander.content is None:
            return
        for c in self.cards:
            c.setChecked(False)
        self.expander.h.setDuration(240)
        self.expander.close(after=self._closed)

    def _closed(self) -> None:
        self.expander.set_content(None)
        self.selected = None
        self._relayout(force=True)

    # -- estado ---------------------------------------------------------------
    def tick(self) -> None:
        pass  # nada animado por quadro aqui; o estado atualiza em refresh()

    def media_available(self, game_id: str) -> bool:
        """A mídia do LCD só é oferecida com a ROUND5 conectada ou quando já há playlist configurada."""
        from .. import round5_model

        cfg = self.win.manager.config.round5 or {}
        return self.win.round5.status().detected or round5_model.theme_for_game(cfg, game_id) is not None

    def _master(self, on: bool) -> None:
        self.win.games.set_rgb_on_game(on)
        self.win._save_timer.start()
        self.win.toast("RGB ON GAME " + ("ativado" if on else "desativado"))
        self.refresh()

    def refresh(self, source=None) -> None:
        svc = self.win.games
        self.snap = svc.snapshot()
        key = (frozenset(self.snap.running), frozenset(self.snap.installed), self.snap.active)
        if key != self._order_key:
            self._order_key = key
            if self.expander.h.state() != QAbstractAnimation.Running:
                self._relayout(force=True)
        self.on = {g.id: is_on(self.win, g) for g in GAMES}
        for c in self.cards:
            c.update()
        if isinstance(self.expander.content, GameDetail):
            self.expander.content.refresh()
        gid = svc.current_game()
        name = next((g.name for g in GAMES if g.id == gid), "")
        if not svc.rgb_on_game:
            self.state.setText("Desativado: os jogos não mudam a luz.")
        elif name:
            self.state.setText(f"{name} aberto: a luz está seguindo o jogo.")
        else:
            self.state.setText("Ativado. Esperando um jogo vinculado abrir.")
