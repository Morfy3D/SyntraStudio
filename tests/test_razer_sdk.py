"""Luz pelo serviço da Razer (formato do RazerSdkReader): decodificação do teclado e o registro da DLL."""

import time

from syntra_studio import chroma_wrapper as cw
from syntra_studio import razer_sdk as rz
from syntra_studio.color import RGB


def keyboard(kind, colors, static=(0x11, 0x22, 0x33, 0x00), keys=None, write_index=3):
    buf = bytearray(rz.KB_SIZE)
    buf[0:4] = write_index.to_bytes(4, "little")
    idx = 9 if write_index == 0 else write_index - 1
    base = rz.DATA_OFF + idx * rz.DATA_SIZE
    buf[base + rz.EFFECT_TYPE:base + rz.EFFECT_TYPE + 4] = kind.to_bytes(4, "little")
    buf[base + rz.STATIC_COLOR:base + rz.STATIC_COLOR + 4] = bytes(static)
    xor = lambda c: bytes((c[0] ^ static[0], c[1] ^ static[1], c[2] ^ static[2], static[3]))  # noqa: E731
    area = rz.CUSTOM2_COLOR if kind == rz.T_CUSTOM_KEY else rz.CUSTOM
    for i, c in enumerate(colors):
        buf[base + area + i * 4:base + area + i * 4 + 4] = xor(c)
    for i in range(132):  # teclas sem destaque guardam a própria cor estática
        o = base + rz.CUSTOM2_KEY + i * 4
        buf[o:o + 4] = xor(keys[i]) if keys and keys.get(i) else bytes(static)
    return bytes(buf)


def test_custom_keyboard_is_unscrambled():
    colors = [(255, 0, 0)] * 132
    colors[23] = (0, 255, 0)
    grid = rz.decode_keyboard(keyboard(rz.T_CUSTOM, colors))
    assert grid[0][0] == RGB(255, 0, 0) and grid[1][1] == RGB(0, 255, 0) and len(grid) == 6 and len(grid[0]) == 22


def test_custom_key_uses_highlighted_keys_over_base():
    grid = rz.decode_keyboard(keyboard(rz.T_CUSTOM_KEY, [(0, 0, 255)] * 132, keys={5: (255, 255, 255)},
                                       write_index=0))  # índice 0 = o último dos 10
    assert grid[0][5] == RGB(255, 255, 255) and grid[0][4] == RGB(0, 0, 255)


def test_non_color_effects_are_skipped():
    assert rz.decode_keyboard(keyboard(1, [(1, 2, 3)] * 132)) is None  # onda
    assert rz.decode_keyboard(b"curto") is None


def test_reader_waits_quietly_without_razer_service(monkeypatch):
    monkeypatch.setattr(rz, "service_running", lambda: False)
    r = rz.RazerReader(lambda *_a: None)
    r.start()
    time.sleep(0.1)
    r.stop()
    assert not r.receiving and "RzSDKService" in r.error


def test_dll_log_tells_if_game_loaded_it(tmp_path, monkeypatch):
    log = tmp_path / "SyntraStudioChroma.log"
    monkeypatch.setattr(cw, "log_path", lambda: log)
    t = time.time()
    assert not cw.loaded_since(t)
    log.write_text("2026-12-02 03:40:00 carregada Overwatch.exe", encoding="utf-8")
    assert cw.loaded_since(t)
