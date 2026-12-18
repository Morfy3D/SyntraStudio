"""A interface nunca pode esperar pelo Windows: lista de processos em cache e vigia de travadas."""
import logging
import time

from syntra_studio import games, perf


def _reset_cache():
    games._proc_cache.update(procs=set(), at=0.0, busy=False, waited=False)
    games._proc_first.clear()


def test_running_processes_never_blocks_caller(monkeypatch):
    """A lista do Windows chegou a levar 17 s neste PC; quem chama (interface) não pode esperar isso."""
    monkeypatch.setattr(games.sys, "platform", "win32")
    monkeypatch.setattr(games, "scan_processes", lambda: (time.sleep(2.0), {"jogo.exe"})[1])
    _reset_cache()
    t0 = time.monotonic()
    assert games.running_processes() == set()  # primeira vez: ainda sem leitura
    assert games.running_processes() == set()
    assert time.monotonic() - t0 < 1.0
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and "jogo.exe" not in games.running_processes():
        time.sleep(0.1)
    assert "jogo.exe" in games.running_processes()
    _reset_cache()


def test_running_processes_reads_real_list_on_windows():
    _reset_cache()
    assert "python.exe" in games.scan_processes() or "pytest.exe" in games.scan_processes() or games.sys.platform != "win32"


def test_stall_watch_logs_where_the_main_thread_is_stuck(caplog):
    caplog.set_level(logging.WARNING, logger="syntra_studio.perf")
    w = perf.StallWatch(limit=0.1)
    w.start()
    time.sleep(0.8)  # ninguém chama beat(): a "interface" está parada
    w.beat()
    w.stop()
    texts = [r.getMessage() for r in caplog.records]
    assert any("interface parada" in t for t in texts) and any("interface voltou" in t for t in texts)


def test_autostart_task_is_admin_unlimited_and_delayed():
    import xml.etree.ElementTree as ET

    from syntra_studio import autostart

    xml = autostart.task_xml()
    ET.fromstring(xml.replace('encoding="UTF-16"', ""))  # é um XML válido
    for part in ("HighestAvailable", "PT0S", "PT10S", "--minimized", "<DisallowStartIfOnBatteries>false"):
        assert part in xml


def test_power_off_pad_rules(monkeypatch):
    """USB não desliga; Bluetooth casa pelo nome do aparelho; sem par, cai para o XInput."""
    from syntra_studio import gamepad_win as gw
    from syntra_studio.gamepads import GamepadService, Pad

    svc = GamepadService.__new__(GamepadService)
    svc._pads = {"a": Pad("a", "Controle DualSense", "ps5", "USB"), "b": Pad("b", "Controle DualSense", "ps5", "Bluetooth"),
                 "x": Pad("x", "Controle Xbox", "xbox", "XInput")}
    svc._xslots = {1: "x"}
    svc.pad = lambda pid: svc._pads.get(pid)
    assert svc.power_off("a")[0] is False and "cabo" in svc.power_off("a")[1]
    off = []
    monkeypatch.setattr(gw, "bluetooth_gamepads", lambda: [(0xAA, "Xbox Wireless Controller"), (0xBB, "Wireless Controller")])
    monkeypatch.setattr(gw, "bluetooth_disconnect", lambda a: off.append(a) or True)
    assert svc.power_off("b")[0] is True and off == [0xBB]
    monkeypatch.setattr(gw, "bluetooth_gamepads", lambda: [])
    monkeypatch.setattr(gw, "xinput_power_off", lambda slot: slot == 1)
    assert svc.power_off("x")[0] is True
    assert svc.power_off("nao-existe")[0] is False


def test_wheel_only_scrolls_the_page():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication, QComboBox, QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget

    from syntra_studio.gui.wheel_guard import install

    app = QApplication.instance() or QApplication([])
    guard = install(app)
    inner = QWidget()
    lay = QVBoxLayout(inner)
    slider, spin, combo = QSlider(Qt.Horizontal), QSpinBox(), QComboBox()
    slider.setRange(0, 100), slider.setValue(50), spin.setRange(0, 100), spin.setValue(50)
    combo.addItems(["a", "b", "c"])
    for w in (slider, spin, combo):
        lay.addWidget(w)
    lay.addSpacing(3000)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(inner)
    area.resize(300, 200)
    area.show()
    app.processEvents()

    def wheel(w, dy):
        pos = QPointF(w.width() / 2, w.height() / 2)
        ev = QWheelEvent(pos, w.mapToGlobal(pos), QPoint(), QPoint(0, dy), Qt.NoButton, Qt.NoModifier,
                         Qt.NoScrollPhase, False)
        app.sendEvent(w, ev)
        app.processEvents()

    for w in (slider, spin, spin.lineEdit(), combo):
        wheel(w, -120)
    assert (slider.value(), spin.value(), combo.currentIndex()) == (50, 50, 0)  # nada mudou
    assert area.verticalScrollBar().value() > 0  # mas a página rolou
    app.removeEventFilter(guard)
    guard.deleteLater()


def test_trigger_game_mode_clears_previous_effect():
    """Voltar para "O jogo controla" manda um "sem resistência" antes de largar o gatilho (o efeito ficava gravado)."""
    from syntra_studio import gamepad as gp
    from syntra_studio.gamepads import GamepadService

    svc = GamepadService.__new__(GamepadService)
    svc._trig_reset = {}
    svc._mic = {}
    svc._sync = {}
    svc._spk_test_until = 0.0
    cfg = {"tl": {"preset": "vibrate"}}
    svc.cfg_for = lambda pid: cfg
    svc.mic_muted = lambda pid: False
    assert svc.output_for("p").left_trigger[0] == 0x26
    cfg["tl"] = {"preset": "game"}
    assert svc.output_for("p").left_trigger == gp.TRIGGER_OFF
    for _ in range(3):
        svc.output_for("p")
    assert svc.output_for("p").left_trigger is None  # depois disso o jogo manda


def test_new_trigger_effects_layout():
    from syntra_studio import gamepad as gp

    bow = gp.trigger_effect("bow", 5, 3)
    assert bow[0] == 0x22 and len(bow) == 11
    assert gp.trigger_effect("gallop", 5, 3, 40)[0] == 0x23
    m = gp.trigger_effect("machine", 6, 2, 30)
    assert m[0] == 0x27 and m[4] == 30
    assert set(gp.TRIGGER_PRESETS) >= {"game", "off", "resist", "weapon", "vibrate", "bow", "gallop", "machine"}


def test_gamepad_page_builds_for_each_family(tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from PySide6.QtWidgets import QApplication

    from syntra_studio.config import Config
    from syntra_studio.devices.openrgb_fake import FakeBackend
    from syntra_studio.gamepads import Pad
    from syntra_studio.gui import app as gui
    from syntra_studio.gui.gamepad_page import GamepadPage
    from syntra_studio.manager import Manager

    QApplication.instance() or QApplication([])
    win = gui.MainWindow(Manager(Config(), config_path=tmp_path / "config.json", openrgb_backend=FakeBackend()))
    win.tray = None
    for pid, family, conn in (("hid:ps", "ps5", "Bluetooth"), ("xinput:0", "xbox", "XInput"), ("hid:g", "generic", "USB")):
        win.gamepads._pads[pid] = Pad(pid, "Controle", family, conn)
        page = GamepadPage(win, pid)
        assert hasattr(page, "off_btn") == (conn != "USB")
    win._quitting = True
    win.close()


def test_ble_power_scripts():
    from syntra_studio import ble_power as bp

    rx = bp.name_regex(["Xbox", "GameSir-G7 Pro"])
    assert rx.startswith("(?i)(") and "Xbox" in rx
    assert r"BTHLE\DEV_*" in bp.find_script(rx)
    ids = [r"BTHLE\DEV_686CE66EAD34\8&B333B1A&0&686CE66EAD34"]
    assert "Disable-PnpDevice" in bp.disable_script(ids) and "'BTHLE" in bp.disable_script(ids)
    en = bp.enable_script(ids, 25, r"C:\x\m.json")
    assert en.startswith("Start-Sleep -Seconds 25") and "Remove-Item" in en
    assert "''" in bp._quote("a'b")


def test_ui_scale_for_large_screens():
    from syntra_studio.gui.app import ui_scale_for

    assert ui_scale_for(1080) == 1.0 and ui_scale_for(1152) == 1.0   # 1440p a 125% do Windows já fica certo
    assert ui_scale_for(1440) == 1.35                                 # QHD sem ampliação
    assert ui_scale_for(2160) == 1.5                                  # 4K sem ampliação (limite)


def test_native_render_matches_python():
    """O módulo Rust tem de dar os mesmos bytes que o cálculo em Python (ou não existir)."""
    import random

    import pytest

    from syntra_studio import effects as fx
    from syntra_studio.color import RGB
    from syntra_studio.devices.base import Zone

    native = pytest.importorskip("syntra_native")
    rnd = random.Random(7)
    for _ in range(600):
        eff = rnd.choice(["off", "static", "gradient", "breathing", "rainbow", "spectrum", "color_wave"])
        n, cols = rnd.choice([1, 7, 16, 120]), rnd.choice([0, 5, 21])
        z = Zone("z", n, matrix=((n + cols - 1) // cols, cols) if cols else None)
        t, sp, br = rnd.uniform(-5, 4000), rnd.choice([0.01, 1.0, 2.7]), rnd.choice([1.0, 0.3, 0.0])
        c1, c2 = (RGB(*[rnd.randrange(256) for _ in range(3)]) for _ in range(2))
        ref = fx._native
        fx._native = None
        try:
            expected = fx.render(eff, 0, z, t, [c1, c2], sp, br)
        finally:
            fx._native = ref
        got = native.render(eff, n, cols, t, (c1.r, c1.g, c1.b), (c2.r, c2.g, c2.b), sp, br)
        assert got == bytes(v for c in expected for v in (c.r, c.g, c.b)), (eff, n, cols, t)
    assert native.render("starlight", 3, 0, 0.0, (0, 0, 0), (0, 0, 0), 1.0, 1.0) is None  # fica em Python
