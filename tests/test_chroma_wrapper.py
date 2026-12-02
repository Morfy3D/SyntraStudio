"""Método avançado: DLL do Chroma na pasta do jogo (instalar/desfazer com backup) e a luz que ela repassa."""

import ctypes
import sys
import time

import pytest

from syntra_studio import chroma_wrapper as cw
from syntra_studio.color import RGB


@pytest.fixture
def fake_dll(tmp_path, monkeypatch):
    src = tmp_path / "build" / cw.DLL_NAME
    src.parent.mkdir()
    src.write_bytes(b"MZ..." + cw.MARKER + b"...")
    monkeypatch.setattr(cw, "bundled_dll", lambda: src)
    return src


def test_install_keeps_backup_and_uninstall_restores(tmp_path, fake_dll):
    game = tmp_path / "Overwatch"
    game.mkdir()
    (game / cw.DLL_NAME).write_bytes(b"DLL ORIGINAL DA RAZER")
    msg = cw.install(game)
    assert "backup" in msg and cw.installed_in(game)
    assert (game / (cw.DLL_NAME + cw.BACKUP_SUFFIX)).read_bytes() == b"DLL ORIGINAL DA RAZER"
    cw.install(game)  # instalar de novo não sobrescreve o backup com a nossa
    assert (game / (cw.DLL_NAME + cw.BACKUP_SUFFIX)).read_bytes() == b"DLL ORIGINAL DA RAZER"
    cw.uninstall(game)
    assert (game / cw.DLL_NAME).read_bytes() == b"DLL ORIGINAL DA RAZER" and not cw.installed_in(game)
    assert not (game / (cw.DLL_NAME + cw.BACKUP_SUFFIX)).exists()


def test_install_without_original_and_uninstall(tmp_path, fake_dll):
    game = tmp_path / "Jogo"
    game.mkdir()
    cw.install(game)
    assert cw.installed_in(game)
    cw.uninstall(game)
    assert not (game / cw.DLL_NAME).exists()


def test_grid_from_razer_colors():
    g = cw.to_grid([0x0000FF, 0x00FF00, 0xFF0000], 1, 3)  # RZCOLOR = 0x00BBGGRR
    assert g == [[RGB(255, 0, 0), RGB(0, 255, 0), RGB(0, 0, 255)]]


@pytest.mark.skipif(sys.platform != "win32" or cw.bundled_dll() is None, reason="DLL ainda não compilada")
def test_real_dll_passes_game_light_to_syntra():
    dll = ctypes.WinDLL(str(cw.bundled_dll()))
    assert dll.Init() == 0
    colors = (ctypes.c_uint32 * 132)(*([0x0000FF] * 132))  # tudo vermelho
    colors[0] = 0x00FF00
    got = []
    reader = cw.WrapperReader(lambda dev, grid: got.append((dev, grid)))
    reader.start()
    try:
        assert dll.CreateKeyboardEffect(2, colors, None) == 0  # CHROMA_CUSTOM, aplicado na hora
        effect = (ctypes.c_byte * 16)()
        statics = (ctypes.c_uint32 * 1)(0xFF0000)  # azul
        assert dll.CreateKeyboardEffect(4, statics, effect) == 0  # guardado: só vale no SetEffect
        deadline = time.monotonic() + 3
        while not got and time.monotonic() < deadline:
            time.sleep(0.05)
        dev, grid = got[-1]
        assert dev == "keyboard" and grid[0][0] == RGB(0, 255, 0) and grid[5][21] == RGB(255, 0, 0)
        assert dll.SetEffect(effect) == 0
        deadline = time.monotonic() + 3
        while got[-1][1][0][0] != RGB(0, 0, 255) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert got[-1][1][0][0] == RGB(0, 0, 255) and reader.app.lower().startswith("python")
    finally:
        reader.stop()
