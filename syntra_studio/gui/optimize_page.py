"""Aba Otimização (estilo Razer Cortex): modo jogo, memória RAM, limpeza de arquivos e teclas de aderência."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import optimizer
from .boost_notice import summary
from .home_page import Bar
from .pages import _buttons, confirm, page_base, section
from .widgets import ToggleSwitch, button, label

if TYPE_CHECKING:
    from .app import MainWindow


class _Jobs(QObject):
    """Resultados das tarefas em segundo plano, devolvidos para a thread da interface."""

    scanned = Signal(object)
    cleaned = Signal(object)
    ram = Signal(object)


class OptimizePage(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.setObjectName("optimizePage")
        self._jobs = _Jobs(self)
        self._jobs.scanned.connect(self._scanned)
        self._jobs.cleaned.connect(self._cleaned)
        self._jobs.ram.connect(self._ram_done)
        self._busy = False

        self.now = button("Otimizar agora", "primary")
        self.now.setToolTip("Faz o mesmo que o modo jogo: limpa os temporários e libera a memória RAM.")
        self.now.clicked.connect(self._optimize_now)
        page, lay = page_base(label("Otimização", "h1"),
                              "Limpe arquivos, libere memória RAM e deixe o PC pronto para jogar.", [self.now],
                              icon="bolt", tone="accent")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        # ------------------------------------------------------------ modo jogo
        cfg = self.cfg()
        gsec, gl = section("Modo jogo", "Quando um jogo da lista do RGB ON GAME abre, o Syntra otimiza o PC sozinho "
                                        "e mostra no canto da tela o que foi limpo.", icon="pad", tone="accent")
        self.game_mode = self._toggle("Otimizar sozinho quando um jogo abrir", "game_mode", cfg, gl)
        self.game_ram = self._toggle("Liberar a memória RAM", "game_ram", cfg, gl)
        self.game_files = self._toggle("Limpar temporários e relatórios de erro", "game_files", cfg, gl)
        self.game_hotkeys = self._toggle("Desativar o atalho das Teclas de Aderência durante o jogo", "game_hotkeys", cfg,
                                         gl)
        self.game_overlay = self._toggle("Mostrar o aviso no canto inferior direito", "game_overlay", cfg, gl)
        self.last = label("", "small", wrap=True)
        gl.addWidget(self.last)
        lay.addWidget(gsec)

        # ------------------------------------------------------------ memória RAM
        self.ram_btn = button("Liberar RAM agora", "primary")
        self.ram_btn.clicked.connect(self._free_ram)
        rsec, rl = section("Memória RAM", "Devolve ao Windows a memória parada dos programas abertos (eles continuam "
                                          "funcionando) e esvazia o cache de arquivos.", icon="monitor", tone="accent")
        self.ram_text = label("", "rowTitle")
        self.ram_bar = Bar()
        self.ram_result = label("", "small", wrap=True)
        rl.addWidget(self.ram_text)
        rl.addWidget(self.ram_bar)
        rl.addLayout(_buttons(self.ram_btn))
        rl.addWidget(self.ram_result)
        lay.addWidget(rsec)

        # ------------------------------------------------------------ limpeza de arquivos
        csec, cl = section("Limpeza de arquivos", "Escolha o que limpar. \"Analisar\" só mede o espaço, não apaga nada. "
                                                  "Arquivos usados agora ou de menos de 10 minutos são mantidos.",
                           icon="brush", tone="accent")
        self.cats: dict[str, ToggleSwitch] = {}
        self.sizes: dict[str, QLabel] = {}
        chosen = set(cfg["clean"])
        for cat in optimizer.CATEGORIES:
            row = QHBoxLayout()
            row.setSpacing(16)
            sw = ToggleSwitch("", cat.id in chosen)
            sw.setAccessibleName(cat.title)
            sw.setToolTip(cat.hint)
            sw.toggled.connect(self._save_clean)
            self.cats[cat.id] = sw
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(label(cat.title, "rowTitle"))
            col.addWidget(label(cat.hint, "small", wrap=True))
            row.addLayout(col, 1)
            size = label("", "rowTitle")
            size.setMinimumWidth(110)
            size.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.sizes[cat.id] = size
            row.addWidget(size)
            row.addWidget(sw, 0, Qt.AlignVCenter)
            cl.addLayout(row)
        self.total = label("", "small", wrap=True)
        cl.addWidget(self.total)
        self.scan_btn = button("Analisar")
        self.scan_btn.clicked.connect(self._scan)
        self.clean_btn = button("Limpar selecionados", "primary")
        self.clean_btn.clicked.connect(self._clean)
        cl.addLayout(_buttons(self.scan_btn, self.clean_btn))
        lay.addWidget(csec)

        # ------------------------------------------------------------ teclas de aderência
        ksec, kl = section("Teclas de aderência e afins", "Apertar Shift 5 vezes seguidas num jogo abre um aviso do "
                                                          "Windows e minimiza o jogo. Desative só o atalho: os recursos "
                                                          "continuam disponíveis em Configurações > Acessibilidade.",
                           icon="keyboard", tone="accent")
        self.hotkeys: dict[str, ToggleSwitch] = {}
        for kind, (title, hint, _g, _s) in optimizer.ACCESS_KINDS.items():
            sw = ToggleSwitch(f"Desativar o atalho de {title}", False)
            sw.setToolTip(hint)
            sw.toggled.connect(lambda on, k=kind: self._hotkey(k, on))
            self.hotkeys[kind] = sw
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(sw)
            col.addWidget(label(hint, "small", wrap=True))
            kl.addLayout(col)
        self.hotkey_note = label("", "small", wrap=True)
        kl.addWidget(self.hotkey_note)
        lay.addWidget(ksec)
        lay.addStretch()

        win.theme_widget(self)
        self._ram_timer = QTimer(self, interval=2000)
        self._ram_timer.timeout.connect(self._update_ram)
        self._sync_hotkeys()
        self._update_ram()
        self._sync_enabled()
        self._show_last(win.boost.booster.last)

    # -- preferências ----------------------------------------------------------
    def cfg(self) -> dict:
        return optimizer.settings(self.win.prefs.optimizer)

    def _set(self, key: str, value) -> None:
        self.win.prefs.optimizer = {**self.win.prefs.optimizer, key: value}
        self.win.save_prefs()

    def _toggle(self, text: str, key: str, cfg: dict, lay) -> ToggleSwitch:
        sw = ToggleSwitch(text, bool(cfg[key]))
        sw.toggled.connect(lambda on, k=key: (self._set(k, on), self._sync_enabled()))
        lay.addWidget(sw)
        return sw

    def _save_clean(self, _on=None) -> None:
        self._set("clean", [cid for cid, sw in self.cats.items() if sw.isChecked()])

    def _sync_enabled(self) -> None:
        on = self.game_mode.isChecked()
        for sw in (self.game_ram, self.game_files, self.game_hotkeys):
            sw.setEnabled(on)

    # -- janela ----------------------------------------------------------------
    def tick(self) -> None:  # chamado a cada quadro da prévia: nada animado aqui
        pass

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self._ram_timer.start()
        self._update_ram()
        self._sync_hotkeys()

    def hideEvent(self, ev) -> None:  # noqa: N802
        super().hideEvent(ev)
        self._ram_timer.stop()

    def _update_ram(self) -> None:
        total, free = optimizer.memory_status()
        if not total:
            self.ram_text.setText("Memória indisponível")
            return
        used = total - free
        gb = 1024 ** 3
        self.ram_text.setText(f"Em uso: {used / gb:.1f} GB de {total / gb:.1f} GB".replace(".", ","))
        self.ram_bar.set_share(used / total)

    def refresh(self, rep: "optimizer.BoostReport | None" = None) -> None:
        """Chamado quando uma otimização termina."""
        self._show_last(rep)
        self._update_ram()
        self._sync_hotkeys()
        self._busy = False
        self._busy_ui(False)

    def _show_last(self, rep) -> None:
        if rep is None:
            self.last.setText("Nenhuma otimização feita ainda nesta sessão.")
        else:
            self.last.setText(f"Última otimização ({rep.game or 'manual'}, {rep.seconds:.1f} s): {summary(rep)}")

    # -- ações -----------------------------------------------------------------
    def _busy_ui(self, busy: bool) -> None:
        for b in (self.now, self.ram_btn, self.scan_btn, self.clean_btn):
            b.setEnabled(not busy)

    def _optimize_now(self) -> None:
        if self._busy:
            return
        if self.win.boost.run_now():
            self._busy = True
            self._busy_ui(True)

    def _run(self, work, signal) -> None:
        self._busy = True
        self._busy_ui(True)
        threading.Thread(target=lambda: signal.emit(work()), name="otimizacao", daemon=True).start()

    def _free_ram(self) -> None:
        if self._busy:
            return
        self.ram_result.setText("Liberando…")
        self._run(lambda: optimizer.free_ram(self.win.boost.playing()), self._jobs.ram)

    def _ram_done(self, rep) -> None:
        self._busy = False
        self._busy_ui(False)
        extra = " e o cache de arquivos foi esvaziado" if rep.purged_cache else ""
        self.ram_result.setText(f"{optimizer.format_bytes(rep.freed)} liberados de {rep.processes} programas{extra}."
                                if rep.freed or rep.processes else "Não foi possível liberar memória agora.")
        self._update_ram()
        self.win.toast(f"RAM liberada: {optimizer.format_bytes(rep.freed)}")

    def _selected(self) -> list[str]:
        return [cid for cid, sw in self.cats.items() if sw.isChecked()]

    def _scan(self) -> None:
        if self._busy:
            return
        chosen = list(optimizer.CATEGORY_IDS)
        for lbl in self.sizes.values():
            lbl.setText("…")
        self.total.setText("Analisando…")
        self._run(lambda: optimizer.scan(chosen), self._jobs.scanned)

    def _scanned(self, rep) -> None:
        self._busy = False
        self._busy_ui(False)
        for cid, lbl in self.sizes.items():
            item = rep.items.get(cid)
            lbl.setText(optimizer.format_bytes(item.bytes) if item else "")
        picked = sum(rep.items[c].bytes for c in self._selected() if c in rep.items)
        self.total.setText(f"Dá para liberar {optimizer.format_bytes(picked)} com o que está marcado "
                           f"({optimizer.format_bytes(rep.bytes)} no total).")

    def _clean(self) -> None:
        if self._busy:
            return
        chosen = self._selected()
        if not chosen:
            self.total.setText("Marque pelo menos um item para limpar.")
            return
        names = ", ".join(c.title.lower() for c in optimizer.CATEGORIES if c.id in chosen)
        if not confirm(self.win, "Limpar arquivos",
                       f"Vai apagar: {names}.\n\nIsso não pode ser desfeito. Arquivos em uso são ignorados.", "Limpar"):
            return
        self.total.setText("Limpando…")
        self._run(lambda: optimizer.clean(chosen), self._jobs.cleaned)

    def _cleaned(self, rep) -> None:
        self._busy = False
        self._busy_ui(False)
        skipped = sum(i.errors for i in rep.items.values())
        text = f"{optimizer.format_bytes(rep.bytes)} liberados ({rep.files} arquivos)."
        if skipped:
            text += f" {skipped} estavam em uso e foram mantidos."
        self.total.setText(text)
        for cid in rep.items:
            self.sizes[cid].setText("0 B")
        self.win.toast(f"Limpeza concluída: {optimizer.format_bytes(rep.bytes)}")

    # -- teclas de aderência --------------------------------------------------------
    def _sync_hotkeys(self) -> None:
        unknown = False
        for kind, sw in self.hotkeys.items():
            now = optimizer.hotkey_enabled(kind)
            unknown = unknown or now is None
            sw.blockSignals(True)
            sw.setChecked(now is False)
            sw.blockSignals(False)
        self.hotkey_note.setText("Não foi possível ler as configurações de acessibilidade do Windows." if unknown else "")

    def _hotkey(self, kind: str, off: bool) -> None:
        if not optimizer.set_hotkey(kind, not off):
            self.win.toast("O Windows não aceitou a mudança", "error")
        self._sync_hotkeys()

