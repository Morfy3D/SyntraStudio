"""Teclado genérico: combinações, macros, auto clique, Tecla de Aderência e Num/Scroll Lock (sem Windows nem Qt)."""
import sys
import threading
import time

import pytest

from syntra_studio import keyboard_model as km
from syntra_studio.config import Config
from syntra_studio.keyboard_service import AutoClicker, KeyboardService
from syntra_studio.keyboard_win import Keyboard


# ----------------------------------------------------------------------------------------------- combinações
def test_parse_combo_names_aliases_and_numpad_plus():
    c = km.parse_combo("ctrl+shift+f5")
    assert (c.mods, c.key, c.vk, c.bits, c.label) == (("Ctrl", "Shift"), "F5", 0x74, 0x2 | 0x4, "Ctrl+Shift+F5")
    assert km.parse_combo("Shift+a").label == "Shift+A"
    assert km.parse_combo("Alt+PageUp").key == "PgUp" and km.parse_combo("Win+Del").key == "Delete"
    assert km.parse_combo("Ctrl+Num+").key == "Num+" and km.parse_combo("Num+").mods == ()
    assert km.parse_combo("Ctrl+-").key == "-"
    for bad in ("", "Ctrl+", "Ctrl+Foo", "Hyper+A", "+", "Ctrl+Shift"):
        assert km.parse_combo(bad) is None, bad


def test_modifiers_come_out_in_canonical_order_and_capture_uses_vk():
    assert km.parse_combo("win+alt+shift+ctrl+k").label == "Ctrl+Shift+Alt+Win+K"
    c = km.combo_from_capture(["shift", "ctrl"], 0x74)
    assert c.label == "Ctrl+Shift+F5"
    assert km.combo_from_capture([], 0x07) is None          # VK sem nome: não aceita


def test_alone_rule_letters_need_a_modifier_function_keys_do_not():
    assert km.validate_combo(km.parse_combo("F6")) == ""
    assert km.validate_combo(km.parse_combo("Insert")) == ""
    assert km.validate_combo(km.parse_combo("Shift+A")) == ""
    assert "Ctrl" in km.validate_combo(km.parse_combo("A"))
    assert km.validate_combo(km.parse_combo("Space")) and km.validate_combo(None)


def test_sequence_for_keys_macro():
    seq = km.parse_sequence("Ctrl+C Ctrl+V")
    assert [c.label for c in seq] == ["Ctrl+C", "Ctrl+V"]
    assert km.parse_sequence("Ctrl+C Foo") is None and km.parse_sequence("  ") is None


# ----------------------------------------------------------------------------------------------- configuração
def test_config_round_trip_and_cleanup_of_bad_values():
    raw = {"macros": [
        {"id": "m1", "name": "Assinatura", "combo": "ctrl+shift+s", "kind": "text", "value": "Att,\nFulano", "delay_ms": 99999},
        {"id": "m1", "name": "Duplicado", "combo": "F9", "kind": "nada", "value": "x"},
        "lixo"],
        "autoclick": {"enabled": True, "combo": "f6", "interval_ms": 1, "button": "foot"}}
    cfg = km.KeyboardConfig.from_dict(raw)
    assert [m.id for m in cfg.macros] == ["m1", "m2"]                        # id repetido ganha outro
    assert cfg.macros[0].combo == "Ctrl+Shift+S" and cfg.macros[0].delay_ms == km.DELAY_RANGE[1]
    assert cfg.macros[1].kind == "text"                                      # tipo inválido volta ao padrão
    assert (cfg.autoclick.interval_ms, cfg.autoclick.button, cfg.autoclick.combo) == (10, "left", "F6")
    assert km.KeyboardConfig.from_dict(cfg.to_dict()).to_dict() == cfg.to_dict()
    assert km.KeyboardConfig.from_dict(None).macros == [] and km.KeyboardConfig.from_dict("x").autoclick.enabled is False


def test_config_file_keeps_keyboard_section(tmp_path):
    c = Config()
    c.keyboard = km.KeyboardConfig([km.Macro("m1", "Oi", "Ctrl+Alt+O", "text", "oi")], km.AutoClick(True, "F7", 250, "right")).to_dict()
    path = tmp_path / "config.json"
    c.save(path)
    again = km.KeyboardConfig.from_dict(Config.load(path).keyboard)
    assert again.macros[0].value == "oi" and again.autoclick == km.AutoClick(True, "F7", 250, "right")


def test_bindings_skip_disabled_report_bad_and_duplicate_combos():
    cfg = km.KeyboardConfig([
        km.Macro("m1", "A", "Ctrl+Shift+A", "text", "a"),
        km.Macro("m2", "B", "ctrl+shift+a", "text", "b"),            # mesma combinação
        km.Macro("m3", "C", "Q", "text", "c"),                       # letra sozinha
        km.Macro("m4", "D", "Ctrl+D", "keys", "Ctrl+Foo"),           # teclas inválidas
        km.Macro("m5", "E", "Ctrl+E", "text", ""),                   # vazio
        km.Macro("m6", "F", "Ctrl+F", "text", "f", enabled=False),
    ], km.AutoClick(True, "Ctrl+Shift+A", 100, "left"))
    ok, bad = km.bindings(cfg)
    assert list(ok) == ["macro:m1"]
    assert set(bad) == {"macro:m2", "macro:m3", "macro:m4", "macro:m5", "autoclick"}
    assert "A" in bad["macro:m2"] and "autoclick" in bad and "Já usada" in bad["autoclick"]
    assert km.bindings(km.KeyboardConfig(autoclick=km.AutoClick(False)))[0] == {}   # auto clique desligado não registra


# ----------------------------------------------------------------------------------------------- serviço
class FakeSender:
    def __init__(self):
        self.log = []
        self.held = set()

    def key(self, vk, up=False):
        self.log.append(("up" if up else "down", vk))
        return True

    def unicode(self, ch):
        self.log.append(("char", ch))
        return True

    def click(self, button="left"):
        self.log.append(("click", button))
        return True

    def key_down(self, vk):
        return vk in self.held


class FakeBackend:
    def __init__(self, fail=None):
        self.fail = fail or {}
        self.calls = []
        self.started = False

    def start(self, on_hotkey):
        self.started, self.on_hotkey = True, on_hotkey

    def apply(self, wanted):
        self.calls.append(dict(wanted))
        return {k: v for k, v in self.fail.items() if k in wanted}

    def stop(self):
        self.started = False


def service(cfg_dict=None, **kw):
    conf = Config()
    conf.keyboard = cfg_dict or {}
    opened = []
    svc = KeyboardService(conf, backend=kw.pop("backend", FakeBackend()), sender=kw.pop("sender", FakeSender()),
                          opener=lambda t: opened.append(t) or True, sleep=lambda s: None, **kw)
    svc.opened = opened
    return svc


def test_service_registers_enabled_bindings_and_saves_into_config():
    svc = service()
    svc.start()
    svc.cfg.macros.append(km.Macro("m1", "Oi", "Ctrl+Shift+O", "text", "oi"))
    svc.cfg.autoclick = km.AutoClick(True, "F6", 50, "middle")
    errors = svc.changed()
    assert errors == {}
    assert svc.backend.calls[-1] == {"macro:m1": (0x2 | 0x4, ord("O")), "autoclick": (0, 0x75)}
    assert svc.config.keyboard["autoclick"]["button"] == "middle" and svc.config.keyboard["macros"][0]["combo"] == "Ctrl+Shift+O"


def test_service_reports_combos_other_programs_already_own():
    svc = service({"macros": [{"id": "m1", "combo": "Ctrl+Alt+K", "kind": "text", "value": "x"}]},
                  backend=FakeBackend(fail={"macro:m1": "Esta combinação já é usada por outro programa."}))
    seen = []
    svc.on_event = lambda kind, data: seen.append((kind, data))
    svc.start()
    assert "outro programa" in svc.errors["macro:m1"]
    assert ("bindings", svc.errors) in seen


def test_text_macro_types_each_character_after_the_hotkey_is_released():
    sender = FakeSender()
    svc = service({"macros": [{"id": "m1", "combo": "Ctrl+Shift+O", "kind": "text", "value": "Oi\nTchau"}]}, sender=sender)
    svc.start()
    sender.held = {0x11, 0x10, ord("O")}                         # ainda segurando o atalho
    waits = []
    svc.sleep = lambda s: (waits.append(s), sender.held.clear())  # soltou durante a espera
    assert svc.run_macro(svc.cfg.macros[0]) is True
    assert waits                                                  # esperou soltar
    chars = [x[1] for x in sender.log if x[0] == "char"]
    assert chars == ["O", "i", "T", "c", "h", "a", "u"]
    assert ("down", 0x0D) in sender.log and ("up", 0x0D) in sender.log   # "\n" vira Enter


def test_keys_macro_presses_modifiers_around_the_key_in_order():
    sender = FakeSender()
    svc = service({"macros": [{"id": "m1", "combo": "F9", "kind": "keys", "value": "Ctrl+Shift+Esc", "delay_ms": 5}]}, sender=sender)
    assert svc.run_macro(svc.cfg.macros[0])
    assert sender.log == [("down", 0x11), ("down", 0x10), ("down", 0x1B), ("up", 0x1B), ("up", 0x10), ("up", 0x11)]


def test_open_macro_uses_the_opener_and_invalid_macros_do_nothing():
    svc = service({"macros": [{"id": "m1", "combo": "F8", "kind": "open", "value": " https://example.com "},
                              {"id": "m2", "combo": "F7", "kind": "keys", "value": "Ctrl+Nada"}]})
    assert svc.run_macro(svc.cfg.macros[0]) and svc.opened == ["https://example.com"]
    assert svc.run_macro(svc.cfg.macros[1]) is False and svc.sender.log == []


def test_one_macro_at_a_time():
    svc = service({"macros": [{"id": "m1", "combo": "F8", "kind": "text", "value": "a"}]})
    svc._busy.acquire()
    assert svc.run_macro(svc.cfg.macros[0]) is False
    svc._busy.release()
    assert svc.run_macro(svc.cfg.macros[0]) is True


def test_hotkey_event_runs_macro_in_a_thread_and_toggles_autoclick():
    sender = FakeSender()
    svc = service({"macros": [{"id": "m1", "combo": "F8", "kind": "text", "value": "z"}],
                   "autoclick": {"enabled": True, "combo": "F6", "interval_ms": 10, "button": "right"}}, sender=sender)
    svc.start()
    svc.backend.on_hotkey("macro:m1")
    deadline = time.time() + 2
    while time.time() < deadline and ("char", "z") not in sender.log:
        time.sleep(0.01)
    assert ("char", "z") in sender.log
    seen = []
    svc.on_event = lambda kind, data: seen.append((kind, data))
    svc.backend.on_hotkey("autoclick")
    deadline = time.time() + 2
    while time.time() < deadline and not any(x == ("click", "right") for x in sender.log):
        time.sleep(0.01)
    assert svc.clicker.running and ("click", "right") in sender.log
    svc.backend.on_hotkey("autoclick")                           # a mesma combinação desliga
    assert not svc.clicker.running and ("autoclick", True) in seen and ("autoclick", False) in seen
    svc.stop()


def test_autoclick_hotkey_does_nothing_while_the_feature_is_off():
    svc = service({"autoclick": {"enabled": False, "combo": "F6"}})
    svc.start()
    svc.backend.on_hotkey("autoclick")
    assert not svc.clicker.running


def test_turning_autoclick_off_in_the_settings_stops_a_running_one():
    svc = service({"autoclick": {"enabled": True, "combo": "F6", "interval_ms": 10}})
    svc.start()
    svc.clicker.start("left", 10)
    assert svc.clicker.running
    svc.cfg.autoclick.enabled = False
    svc.changed()
    assert not svc.clicker.running


def test_clicker_keeps_the_interval_without_bursting_after_a_delay():
    ticks = iter([0.0, 0.0, 5.0, 5.0])          # 1º clique em 0 s; o 2º só acontece em 5 s (o PC travou)
    clicker = AutoClicker(FakeSender(), clock=lambda: next(ticks, 99.0))
    stop = threading.Event()
    waits = []

    def fake_wait(w):
        waits.append(w)
        if len(waits) >= 2:
            stop.set()

    stop.wait = fake_wait
    clicker._loop("left", 0.1, stop)
    assert clicker.clicks == 2 and waits == [0.1, 0]    # atrasou: não tenta recuperar com uma rajada de cliques


def test_clicker_never_goes_below_ten_ms():
    sender = FakeSender()
    c = AutoClicker(sender)
    c.start("left", 1)
    time.sleep(0.2)
    c.stop()
    assert 1 <= c.clicks <= 25                                            # ~10 ms por clique, não 1 ms


# ----------------------------------------------------------------------------------------------- Windows (falso)
class FakeApi:
    def __init__(self):
        self.flags = 0x4 | 0x8                                             # atalho e confirmação ligados, recurso desligado
        self.locks = {0x90: True, 0x91: False, 0x14: False}
        self.keys = []

    def sticky_flags(self):
        return self.flags

    def set_sticky_flags(self, flags):
        self.flags = flags
        return True

    def toggled(self, vk):
        return self.locks[vk]

    def key(self, vk, up=False):
        self.keys.append((vk, up))
        if not up:
            self.locks[vk] = not self.locks[vk]
        return True


def test_sticky_keys_toggle_only_the_feature_bit():
    api = FakeApi()
    kb = Keyboard(api)
    assert kb.sticky() is False
    assert kb.set_sticky(True) and kb.sticky() is True and api.flags == 0x4 | 0x8 | 0x1   # atalho preservado
    assert kb.set_sticky(False) and api.flags == 0x4 | 0x8


def test_lock_keys_press_only_when_the_state_differs():
    api = FakeApi()
    kb = Keyboard(api)
    assert (kb.lock("num"), kb.lock("scroll"), kb.lock("caps")) == (True, False, False)
    assert kb.set_lock("num", True) and api.keys == []                      # já estava ligado: não aperta
    assert kb.set_lock("scroll", True) and api.keys == [(0x91, False), (0x91, True)] and kb.lock("scroll") is True
    assert kb.set_lock("nada", True) is False and kb.lock("nada") is None


def test_keyboard_api_errors_never_escape():
    class Broken:
        def sticky_flags(self):
            raise OSError("x")

        def toggled(self, vk):
            raise OSError("x")

    kb = Keyboard(Broken())
    assert kb.sticky() is None and kb.set_sticky(True) is False and kb.lock("num") is None and kb.set_lock("num", True) is False


# ----------------------------------------------------------------------------------------------- só no Windows (CI)
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="ctypes do user32")


@windows_only
def test_win32_structures_have_the_sizes_sendinput_expects():
    import ctypes

    from syntra_studio import keyboard_win as kw

    assert ctypes.sizeof(kw._Input) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
    assert ctypes.sizeof(kw._KeyIn) == (24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 16)
    assert ctypes.sizeof(kw._Sticky) == 8


@windows_only
def test_win32_reads_do_not_raise_and_have_the_right_types():
    from syntra_studio.keyboard_win import Keyboard, Sender

    sender = Sender()
    assert sender._u() is not None
    kb = Keyboard(sender)
    assert kb.sticky() in (True, False, None)
    for name in ("num", "scroll", "caps"):
        assert kb.lock(name) in (True, False, None)
    assert sender.key_down(0x7B) in (True, False)                       # F12 (só lê)


@windows_only
def test_win32_hotkey_thread_starts_applies_and_stops_without_hanging():
    from syntra_studio.hotkeys import Win32Hotkeys

    hk = Win32Hotkeys()
    hk.start(lambda hid: None)
    bits = km.parse_combo("Ctrl+Alt+Shift+F24")
    result = hk.apply({"x": (bits.bits, bits.vk)})                       # a sessão do CI pode recusar: só não pode travar
    assert isinstance(result, dict)
    assert hk.apply({}) == {}
    hk.stop()
    assert hk._thread is None


def test_open_macro_goes_through_explorer_not_straight_from_the_elevated_app(monkeypatch):
    from syntra_studio import keyboard_service as ks

    calls = []
    monkeypatch.setattr(ks.sys, "platform", "win32")
    monkeypatch.setattr(ks.subprocess, "Popen", lambda args, **kw: calls.append(args))
    assert ks._open_default(r"C:\Program Files\App\app.exe") is True
    assert calls == [["explorer.exe", r"C:\Program Files\App\app.exe"]]
    monkeypatch.setattr(ks.sys, "platform", "linux")
    assert ks._open_default("x") is False
