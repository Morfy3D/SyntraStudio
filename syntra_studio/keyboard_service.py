"""Macros e auto clique do teclado: o que roda quando uma combinação global é apertada (sem Qt).

``KeyboardService`` guarda a configuração (``config.keyboard``), registra as combinações no ``backend`` de atalhos e,
quando uma dispara, executa o macro ou liga/desliga o auto clique em threads próprias. O que fala com o Windows entra
por parâmetro (``sender``, ``backend``, ``opener``) e os testes trocam por objetos falsos.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time

from . import keyboard_model as km
from .hotkeys import default_backend
from .keyboard_win import Sender

log = logging.getLogger(__name__)

RELEASE_WAIT = 2.0  # espera soltar as teclas do atalho antes de digitar (senão sai Ctrl+Shift+letra)
RELEASE_STEP = 0.01
KEY_GAP = 0.01


class AutoClicker:
    """Clica a cada ``interval_ms`` até mandarem parar. Uma thread só."""

    def __init__(self, sender, on_change=None, clock=time.perf_counter) -> None:
        self.sender = sender
        self.on_change = on_change
        self.clock = clock
        self.clicks = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self, button: str, interval_ms: int) -> None:
        if self.running:
            return
        self._stop = threading.Event()
        self.clicks = 0
        stop = self._stop
        interval = max(km.INTERVAL_RANGE[0], int(interval_ms)) / 1000.0
        self._thread = threading.Thread(target=self._loop, args=(button, interval, stop), name="auto-clique", daemon=True)
        self._thread.start()
        self._changed()

    def stop(self) -> None:
        was = self.running
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(1)
        if was:
            self._changed()

    def toggle(self, button: str, interval_ms: int) -> bool:
        if self.running:
            self.stop()
        else:
            self.start(button, interval_ms)
        return self.running

    def _loop(self, button: str, interval: float, stop: threading.Event) -> None:
        nxt = self.clock()
        failed = False
        while not stop.is_set():
            try:
                self.sender.click(button)
                self.clicks += 1
            except Exception:  # noqa: BLE001
                log.exception("auto clique")
                failed = True
                break
            nxt += interval
            wait = nxt - self.clock()
            if wait < 0:  # atrasou: não tenta recuperar em rajada
                nxt = self.clock()
                wait = 0
            stop.wait(wait)
        if failed:  # parou sozinho: avisa (parada pedida por ``stop`` já avisa)
            stop.set()
            self._changed()

    def _changed(self) -> None:
        if self.on_change:
            try:
                self.on_change(self.running)
            except Exception:  # noqa: BLE001
                log.debug("auto clique: aviso falhou", exc_info=True)


def _open_default(target: str) -> bool:
    """Abre pelo Explorer: o Syntra roda como administrador e o que ele abrisse direto herdaria isso."""
    if sys.platform != "win32":
        return False
    try:
        subprocess.Popen(["explorer.exe", target], creationflags=0x08000000)  # noqa: S603, S607
    except OSError:
        os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
    return True


class KeyboardService:
    def __init__(self, config, backend=None, sender=None, opener=None, on_event=None, sleep=time.sleep) -> None:
        self.config = config
        self.cfg = km.KeyboardConfig.from_dict(getattr(config, "keyboard", {}))
        self.backend = backend if backend is not None else default_backend()
        self.sender = sender if sender is not None else Sender()
        self.opener = opener or _open_default
        self.on_event = on_event          # (tipo, dado): chamado de qualquer thread
        self.sleep = sleep
        self.errors: dict[str, str] = {}  # id do atalho -> por que não registrou
        self.clicker = AutoClicker(self.sender, lambda on: self._emit("autoclick", on))
        self._busy = threading.Lock()
        self._started = False

    # -- configuração -------------------------------------------------------------------------------------------
    def start(self) -> None:
        if not self._started:
            self._started = True
            self.backend.start(self._on_hotkey)
        self.apply()

    def stop(self) -> None:
        self.clicker.stop()
        self.backend.stop()
        self._started = False

    def pause(self) -> None:
        """Solta as combinações (ex.: enquanto a pessoa grava uma nova: registradas, elas nem chegariam à tela)."""
        if self._started:
            self.backend.apply({})

    def resume(self) -> None:
        self.apply()

    def changed(self) -> dict[str, str]:
        """A tela mexeu em ``cfg``: guarda em ``config.keyboard`` e registra de novo as combinações."""
        self.config.keyboard = self.cfg.to_dict()
        return self.apply()

    def apply(self) -> dict[str, str]:
        ok, bad = km.bindings(self.cfg)
        if not self.cfg.autoclick.enabled:
            self.clicker.stop()
        errors = dict(bad)
        if self._started:
            errors.update(self.backend.apply({k: (c.bits, c.vk) for k, c in ok.items()}))
        elif ok:
            errors.update({k: "Os atalhos ainda não iniciaram." for k in ok})
        self.errors = errors
        self._emit("bindings", dict(errors))
        return errors

    def _emit(self, kind: str, data) -> None:
        if self.on_event:
            try:
                self.on_event(kind, data)
            except Exception:  # noqa: BLE001
                log.debug("evento %s falhou", kind, exc_info=True)

    # -- o que acontece quando uma combinação é apertada ---------------------------------------------------------
    def _on_hotkey(self, hid: str) -> None:
        if hid == "autoclick":
            ac = self.cfg.autoclick
            if ac.enabled:
                self.clicker.toggle(ac.button, ac.interval_ms)
            return
        macro = next((m for m in self.cfg.macros if f"macro:{m.id}" == hid and m.enabled), None)
        if macro is not None:
            threading.Thread(target=self.run_macro, args=(macro,), name="macro", daemon=True).start()

    def run_macro(self, macro: km.Macro) -> bool:
        """Executa um macro (um de cada vez). ``False`` se já havia outro rodando ou se falhou."""
        if not self._busy.acquire(blocking=False):
            return False
        try:
            if macro.problem():
                return False
            if macro.kind == "open":
                ok = bool(self.opener(macro.value.strip()))
            else:
                self._wait_released(km.parse_combo(macro.combo))
                ok = self._type(macro.value) if macro.kind == "text" else self._press(macro)
            self._emit("macro", (macro.id, ok))
            return ok
        except Exception:  # noqa: BLE001
            log.exception("macro %s", macro.name or macro.id)
            self._emit("macro", (macro.id, False))
            return False
        finally:
            self._busy.release()

    def _wait_released(self, combo: km.Combo | None) -> None:
        """Espera soltarem as teclas do próprio atalho: com Ctrl/Shift ainda apertados, o texto sairia como atalho."""
        if combo is None:
            return
        held = [km.MOD_VKS[m] for m in combo.mods] + [combo.vk]
        waited = 0.0
        while waited < RELEASE_WAIT and any(self.sender.key_down(vk) for vk in held):
            self.sleep(RELEASE_STEP)
            waited += RELEASE_STEP

    def _type(self, text: str) -> bool:
        ok = True
        for ch in text[:km.TEXT_LIMIT]:
            if ch in "\r":
                continue
            if ch == "\n":
                ok &= self._tap(km.KEYS["Enter"])
            elif ch == "\t":
                ok &= self._tap(km.KEYS["Tab"])
            else:
                ok &= bool(self.sender.unicode(ch))
        return ok

    def _tap(self, vk: int) -> bool:
        return bool(self.sender.key(vk) and self.sender.key(vk, up=True))

    def _press(self, macro: km.Macro) -> bool:
        seq = km.parse_sequence(macro.value) or []
        ok = True
        for i, combo in enumerate(seq):
            if i:
                self.sleep(macro.delay_ms / 1000.0)
            mods = [km.MOD_VKS[m] for m in combo.mods]
            for vk in mods:
                ok &= bool(self.sender.key(vk))
            self.sleep(KEY_GAP)
            ok &= self._tap(combo.vk)
            self.sleep(KEY_GAP)
            for vk in reversed(mods):
                ok &= bool(self.sender.key(vk, up=True))
        return ok
