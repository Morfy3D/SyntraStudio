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
