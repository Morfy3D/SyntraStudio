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


def test_fps_uses_frame_time_not_arrival_time():
    """O ETW entrega em lotes (até 1 por segundo): o FPS vem da hora de cada quadro, medido até o último quadro."""
    c = fps.FrameCounter()
    frames = [10.0 + i / 60 for i in range(120)]  # 60 FPS de verdade por 2 s
    for t in frames:
        c.add(5, t)
    st = c.stats(5, now=frames[-1] + 0.9)  # o lote chegou 0,9 s depois
    assert 59 < st["fps"] < 61


def test_fps_counts_the_main_swapchain_only():
    c = fps.FrameCounter()
    for i in range(120):
        c.add(9, 20.0 + i / 120, chain=1)   # jogo a 120 FPS
        if i % 4 == 0:
            c.add(9, 20.0 + i / 120, chain=2)  # HUD/segunda cadeia a 30 FPS
    assert 118 < c.stats(9, now=21.0)["fps"] < 122


def test_etw_callback_skips_test_presents_and_reads_chain():
    import ctypes

    mon = fps.FpsMonitor()
    g = fps.GUID.parse(fps.DXGI)
    mon._ids[bytes(g)] = 42
    mon._freq = 1000.0

    def event(ts, chain, flags):
        rec = fps.EVENT_RECORD()
        rec.EventHeader.ProviderId = g
        rec.EventHeader.EventDescriptor.Id = 42
        rec.EventHeader.ProcessId = 77
        rec.EventHeader.TimeStamp = ts
        data = (ctypes.c_ubyte * 16)()
        ctypes.c_uint64.from_buffer(data).value = chain
        ctypes.c_uint32.from_buffer(data, 8).value = flags
        rec.UserData = ctypes.addressof(data)
        rec.UserDataLength = 16
        mon._on_event(ctypes.pointer(rec))
        return data

    keep = [event(1000 + i * 10, 0xABC, 0) for i in range(30)]  # 100 FPS
    keep += [event(1005 + i * 10, 0xABC, 1) for i in range(30)]  # DXGI_PRESENT_TEST: não conta
    st = mon.counter.stats(77, now=1.3)
    assert st is not None and 99 < st["fps"] < 101 and list(mon.counter.frames) == [(77, 0xABC)]


def test_ram_comes_from_windows_and_never_from_virtual_memory():
    virt = [Metric("Memory Used", "Virtual Memory", "Memory", "Data", 25.0),
            Metric("Memory Available", "Virtual Memory", "Memory", "Data", 15.0)]
    rd = overlay.readings(virt + M)
    assert rd.ram == 12.4 and rd.ram_total == 32  # ignora a "Virtual Memory" da biblioteca
    assert overlay.readings(M, (10.5, 15.9)).ram == 10.5  # leitura do Windows tem prioridade
    real = overlay.system_ram()
    assert real is None or (0 < real[0] < real[1])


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


def test_more_metrics_cpu_power_ram_and_gpu_extras():
    extra = M + [Metric("CPU Package", "AMD Ryzen 7 5800X", "Cpu", "Power", 88.0),
                 Metric("GPU Hot Spot", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Temperature", 77.0),
                 Metric("GPU Memory", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Clock", 9501.0),
                 Metric("GPU Fan", "NVIDIA GeForce RTX 3080", "GpuNvidia", "Control", 55.0)]
    rd = overlay.readings(extra, (8.0, 16.0))
    rows = dict((r[0], r[2]) for r in overlay.rows(
        ["cpu_power", "gpu_hotspot", "gpu_memclock", "gpu_fan", "ram", "ram_load", "ram_free"], rd, None))
    assert ("88", "W", None) in rows["CPU"]
    assert [v[1] for v in rows["GPU"]] == ["°C hot", "MHz mem", "% fan"]
    assert rows["RAM"] == [("8.0", "/ 16 GB", None), ("50", "%", None), ("8.0", "GB livre", None)]


def test_overlay_design_survives_restart(tmp_path):
    from syntra_studio.config import Config

    c = Config()
    c.overlay.update({"font": "Bahnschrift", "position": "br", "colors": {"fps": "#123456"}})
    c.save(tmp_path / "c.json")
    back = Config.load(tmp_path / "c.json").overlay
    assert back["font"] == "Bahnschrift" and back["position"] == "br" and back["colors"]["fps"] == "#123456"


def test_rtss_is_configured_to_show_osd(tmp_path, monkeypatch):
    from syntra_studio import rtss

    prof = tmp_path / "Profiles"
    prof.mkdir()
    (prof / "Global").write_text("[OSD]\r\nEnableOSD=0\r\n[Hooking]\r\nEnableHooking=0\r\n", encoding="latin-1")
    (prof / "Config").write_text("[Settings]\r\nFirstRun=0\r\n[Shared]\r\nFlags=00000000\r\n", encoding="latin-1")
    monkeypatch.setattr(rtss, "exe_path", lambda: tmp_path / "RTSS.exe")
    monkeypatch.setattr(rtss, "running", lambda: False)
    rtss.configure()
    g = (prof / "Global").read_text(encoding="latin-1")
    c = (prof / "Config").read_text(encoding="latin-1")
    assert "EnableOSD=1" in g and "EnableHooking=1" in g and "Flags=00000001" in c and "FirstRun=0" in c
