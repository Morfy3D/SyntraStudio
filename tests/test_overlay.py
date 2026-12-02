"""Overlay de desempenho: FPS por processo, escolha dos sensores e linhas no estilo Afterburner."""

from syntra_studio import fps, overlay
from syntra_studio.fans import Metric

M = [Metric("GPU Core", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Temperature", 64.0),
     Metric("GPU Core", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Load", 97.0),
     Metric("GPU Core", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Clock", 1935.0),
     Metric("GPU Memory Used", "NVIDIA GeForce RTX 3080", "GpuNvidia", "SmallData", 7372.8),
     Metric("GPU Package", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Power", 301.0),
     Metric("GPU Core", "Intel UHD", "GpuIntel", "Load", 3.0),
     Metric("CPU Total", "AMD Ryzen 7 5800X", "Cpu", "Load", 41.0),
     Metric("Core (Tctl/Tdie)", "AMD Ryzen 7 5800X", "Cpu", "Temperature", 71.0),
     Metric("Core #1", "AMD Ryzen 7 5800X", "Cpu", "Clock", 4500.0),
     Metric("Core #2", "AMD Ryzen 7 5800X", "Cpu", "Clock", 4300.0),
     Metric("Memory Used", "Generic Memory", "Memory", "Data", 12.4),
     Metric("Memory Available", "Generic Memory", "Memory", "Data", 19.6)]


def test_frame_counter_fps_frametime_and_low1():
    c = fps.FrameCounter()
    t = 100.0
    for i in range(145):  # ~144 FPS, com um engasgo de 50 ms
        t += 0.05 if i == 70 else 1 / 144
        c.add(42, t)
    st = c.stats(42, now=t)
    assert 120 < st["fps"] < 150 and 6 < st["frametime"] < 8.5
    assert st["low1"] < 30  # o engasgo aparece no 1% low
    assert c.stats(7, now=t) is None and c.busiest() == 42
    assert c.stats(42, now=t + 10) is None  # parou de desenhar


def test_readings_pick_dedicated_gpu_and_cpu_values():
    rd = overlay.readings(M)
    assert rd.gpu["name"].startswith("NVIDIA") and rd.gpu["load"] == 97 and rd.gpu["vram"] == 7372.8
    assert rd.cpu["temp"] == 71 and rd.cpu["clock"] == 4400 and rd.ram == 12.4 and rd.ram_total == 32


def test_rows_like_afterburner():
    rd = overlay.readings(M)
    st = {"fps": 143.6, "frametime": 6.96, "low1": 98.2, "times": [7.0] * 10}
    rows = overlay.rows(overlay.DEFAULT_ITEMS + ["gpu_vram", "low1"], rd, st)
    labels = [r[0] for r in rows]
    assert labels == ["FPS", "GPU", "CPU", "RAM"]
    assert rows[0][2] == [("144", "FPS", None), ("7.0", "ms", None), ("98", "1% low", None)]
    assert ("64", "°C", None) in rows[1][2] and ("7.2", "GB", None) in rows[1][2]
    assert rows[3][2] == [("12.4", "/ 32 GB", None)]
    assert overlay.rows(["fps"], overlay.Readings(), None)[0][2] == [("—", "FPS", None)]  # sem FPS: traço
    assert overlay.parse_hotkey("Ctrl+Shift+O") == ({"ctrl", "shift"}, "O")
    assert overlay.settings({})["items"] == overlay.DEFAULT_ITEMS


def test_customization_alarms_order_names_and_presets():
    rd = overlay.readings(M)
    cfg = overlay.settings({"order": ["cpu", "gpu"], "names": {"gpu": "RTX 3080"},
                            "alarms": {"gpu_temp": 60, "fps": 200}})
    rows = overlay.rows(["fps", "gpu_temp", "cpu_load"], rd, {"fps": 144, "frametime": 7, "low1": 90}, cfg=cfg)
    assert [r[0] for r in rows] == ["CPU", "RTX 3080", "FPS"]  # ordem escolhida, o resto depois
    alarm = cfg["colors"]["alarm"]
    assert rows[1][2][0][2] == alarm and rows[2][2][0][2] == alarm  # 64 °C >= 60 e 144 FPS < 200
    assert rows[0][2][0][2] is None
    cfg["alarms_on"] = False
    assert overlay.rows(["gpu_temp"], rd, None, cfg=cfg)[0][2][0][2] is None
    overlay.apply_preset(cfg, "neon")
    assert cfg["font"] == "Bahnschrift" and cfg["colors"]["gpu"] == "#00f0ff" and cfg["names"]["gpu"] == "RTX 3080"
    old = overlay.settings({"position": "br", "scale": 1.2, "items": ["fps"]})  # configuração da 0.8.0
    assert old["position"] == "br" and old["scale"] == 1.2 and old["font"] == "Consolas" and old["monitor"] == -1
    assert overlay.hotkey_vk("F10") == 0x79 and overlay.hotkey_vk("o") == ord("O")


def test_rtss_text_and_shared_memory_roundtrip():
    """Escreve no formato do RTSS numa memória compartilhada de mentira com o mesmo nome e lê de volta."""
    import ctypes
    import sys

    from syntra_studio import rtss

    rows = [("FPS", "#ff9f1a", [("144", "FPS", None)]), ("GPU", "#7cff4f", [("90", "°C", "#ff3b3b")])]
    tags = rtss.to_tags(rows, overlay.settings({}))
    assert tags.startswith("<S=100><C=FF9F1A>FPS<C> <C=FFFFFF>144<C>") and "<C=FF3B3B>90<C>" in tags
    if sys.platform != "win32" or rtss.running():
        return
    k32 = ctypes.WinDLL("kernel32")
    k32.CreateFileMappingW.restype = ctypes.c_void_p
    k32.CreateFileMappingW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                       ctypes.c_uint32, ctypes.c_wchar_p]
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
    entry, n, off = 512 + 4096, 4, 64
    size = off + entry * n
    h = k32.CreateFileMappingW(ctypes.c_void_p(-1), None, 0x04, 0, size, "RTSSSharedMemoryV2")
    addr = k32.MapViewOfFile(h, 0xF001F, 0, 0, 0)
    for o, v in ((0, rtss.SIGNATURE), (4, 0x0002000E), (20, entry), (24, off), (28, n)):
        ctypes.c_uint32.from_address(addr + o).value = v
    try:
        osd = rtss.RtssOsd()
        assert osd.update(tags) and osd.active
        slot = addr + off + entry  # a 1ª posição fica livre para o Afterburner
        assert ctypes.string_at(slot + 256, 12) == b"SyntraStudio"
        assert ctypes.string_at(slot + 512, len(tags)).decode("cp1252") == tags
        assert ctypes.c_uint32.from_address(addr + 32).value == 1 and ctypes.c_long.from_address(addr + 36).value == 0
        osd.release()
        assert ctypes.string_at(slot + 256, 12) == bytes(12)  # o texto sai do jogo
    finally:
        k32.UnmapViewOfFile(ctypes.c_void_p(addr))
        k32.CloseHandle(ctypes.c_void_p(h))
