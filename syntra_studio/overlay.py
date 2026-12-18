"""Overlay de desempenho (estilo MSI Afterburner/RivaTuner): o que mostrar e como montar as linhas.

Os números vêm dos sensores da LibreHardwareMonitor (``fans.Metric``) e do FPS medido por ETW (``fps.py``).
A janela em si fica em ``gui/overlay_window.py``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

ITEMS = [  # (id, nome na tela de ajustes, grupo)
    ("fps", "FPS", "Jogo"), ("frametime", "Tempo de quadro (ms, não é ping)", "Jogo"), ("low1", "1% low", "Jogo"),
    ("graph", "Gráfico do tempo de quadro", "Jogo"),
    ("gpu_temp", "Temperatura", "GPU"), ("gpu_load", "Uso", "GPU"), ("gpu_clock", "Clock", "GPU"),
    ("gpu_vram", "Memória de vídeo", "GPU"), ("gpu_power", "Consumo (W)", "GPU"),
    ("gpu_hotspot", "Hot spot (°C)", "GPU"), ("gpu_memclock", "Clock da memória", "GPU"), ("gpu_fan", "Fan (%)", "GPU"),
    ("cpu_temp", "Temperatura", "CPU"), ("cpu_load", "Uso", "CPU"), ("cpu_clock", "Clock", "CPU"),
    ("cpu_power", "Consumo (W)", "CPU"),
    ("ram", "RAM usada / total", "Sistema"), ("ram_load", "Uso da RAM (%)", "Sistema"),
    ("ram_free", "RAM livre", "Sistema"), ("clock", "Relógio", "Sistema"),
]
DEFAULT_ITEMS = ["fps", "frametime", "graph", "gpu_temp", "gpu_load", "gpu_clock", "cpu_temp", "cpu_load", "ram"]
POSITIONS = [("tl", "Superior esquerdo"), ("tc", "Topo, no meio"), ("tr", "Superior direito"),
             ("bl", "Inferior esquerdo"), ("bc", "Embaixo, no meio"), ("br", "Inferior direito")]
HOTKEY = "Ctrl+Shift+O"


ROWS = [("fps", "FPS"), ("gpu", "GPU"), ("cpu", "CPU"), ("ram", "RAM"), ("clock", "HORA")]
FONTS = ["Consolas", "Bahnschrift", "Segoe UI", "Cascadia Mono", "Arial Black", "Verdana", "Tahoma"]
DEFAULT_COLORS = {"fps": "#ff9f1a", "gpu": "#7cff4f", "cpu": "#4fc3ff", "ram": "#ff6fd8", "clock": "#e6e6e6",
                  "value": "#ffffff", "unit": "#c8cdd7", "bg": "#080a0e", "graph": "#ff9f1a", "alarm": "#ff3b3b"}
DEFAULT_ALARMS = {"fps": 50, "gpu_temp": 85, "cpu_temp": 90, "gpu_load": 101, "cpu_load": 101}
STYLE_KEYS = ("font", "colors", "background", "opacity", "outline", "units", "layout", "radius", "scale",
              "graph_height")
PRESETS = {  # temas prontos: só mexem na aparência (o que aparece e onde continuam como estão)
    "afterburner": {"font": "Consolas", "colors": dict(DEFAULT_COLORS), "background": True, "opacity": 0.85,
                    "outline": True, "units": True, "layout": "vertical", "radius": 8, "scale": 1.0,
                    "graph_height": 34},
    "minimal": {"font": "Segoe UI", "colors": {**DEFAULT_COLORS, "fps": "#ffffff", "gpu": "#ffffff",
                                               "cpu": "#ffffff", "ram": "#ffffff", "unit": "#9aa4b2"},
                "background": False, "opacity": 0.6, "outline": True, "units": False, "layout": "horizontal",
                "radius": 6, "scale": 0.9, "graph_height": 24},
    "neon": {"font": "Bahnschrift", "colors": {**DEFAULT_COLORS, "fps": "#ff2bd6", "gpu": "#00f0ff",
                                               "cpu": "#b18cff", "ram": "#ffe600", "clock": "#ff2bd6",
                                               "value": "#ffffff", "unit": "#00f0ff", "bg": "#14001f",
                                               "graph": "#00f0ff", "alarm": "#ff2b55"},
             "background": True, "opacity": 0.75, "outline": False, "units": True, "layout": "vertical",
             "radius": 14, "scale": 1.05, "graph_height": 40},
    "compact": {"font": "Cascadia Mono", "colors": dict(DEFAULT_COLORS), "background": True, "opacity": 0.9,
                "outline": False, "units": True, "layout": "horizontal", "radius": 4, "scale": 0.85,
                "graph_height": 22},
    "cyber": {"font": "Bahnschrift", "colors": {**DEFAULT_COLORS, "fps": "#fcee0a", "gpu": "#00f0ff",
                                                "cpu": "#fcee0a", "ram": "#00f0ff", "clock": "#ff003c",
                                                "value": "#ffffff", "unit": "#fcee0a", "bg": "#0b0b12",
                                                "graph": "#fcee0a", "alarm": "#ff003c"},
              "background": True, "opacity": 0.8, "outline": False, "units": True, "layout": "vertical",
              "radius": 0, "scale": 1.0, "graph_height": 34},
    "esports": {"font": "Arial Black", "colors": {**DEFAULT_COLORS, "fps": "#ff2d2d", "gpu": "#ffffff",
                                                  "cpu": "#ffffff", "ram": "#ffffff", "clock": "#ff2d2d",
                                                  "value": "#ffffff", "unit": "#ff8a8a", "bg": "#111111",
                                                  "graph": "#ff2d2d", "alarm": "#ffd400"},
                "background": True, "opacity": 0.9, "outline": True, "units": True, "layout": "horizontal",
                "radius": 3, "scale": 0.95, "graph_height": 26},
    "matrix": {"font": "Cascadia Mono", "colors": {**DEFAULT_COLORS, "fps": "#00ff66", "gpu": "#00ff66",
                                                   "cpu": "#00ff66", "ram": "#00ff66", "clock": "#00ff66",
                                                   "value": "#b8ffcf", "unit": "#00a844", "bg": "#000a03",
                                                   "graph": "#00ff66", "alarm": "#ff3b3b"},
               "background": True, "opacity": 0.85, "outline": False, "units": True, "layout": "vertical",
               "radius": 2, "scale": 1.0, "graph_height": 34},
    "synthwave": {"font": "Bahnschrift", "colors": {**DEFAULT_COLORS, "fps": "#ff7edb", "gpu": "#ffb86b",
                                                    "cpu": "#7ee8ff", "ram": "#c792ff", "clock": "#ff7edb",
                                                    "value": "#fff5fd", "unit": "#ff7edb", "bg": "#241037",
                                                    "graph": "#ff7edb", "alarm": "#ff3860"},
                  "background": True, "opacity": 0.8, "outline": False, "units": True, "layout": "vertical",
                  "radius": 16, "scale": 1.05, "graph_height": 40},
    "ice": {"font": "Segoe UI", "colors": {**DEFAULT_COLORS, "fps": "#9fe8ff", "gpu": "#d6f6ff", "cpu": "#9fe8ff",
                                           "ram": "#d6f6ff", "clock": "#9fe8ff", "value": "#ffffff",
                                           "unit": "#7fc8e8", "bg": "#06202e", "graph": "#9fe8ff",
                                           "alarm": "#ff5a7a"},
            "background": True, "opacity": 0.6, "outline": True, "units": True, "layout": "vertical",
            "radius": 12, "scale": 1.0, "graph_height": 30},
    "retro": {"font": "Consolas", "colors": {**DEFAULT_COLORS, "fps": "#ffb000", "gpu": "#ffb000",
                                             "cpu": "#ffb000", "ram": "#ffb000", "clock": "#ffb000",
                                             "value": "#ffd27a", "unit": "#b37a00", "bg": "#140c00",
                                             "graph": "#ffb000", "alarm": "#ff4a1a"},
              "background": True, "opacity": 0.9, "outline": False, "units": True, "layout": "vertical",
              "radius": 0, "scale": 1.0, "graph_height": 30},
    "fire": {"font": "Arial Black", "colors": {**DEFAULT_COLORS, "fps": "#ffd000", "gpu": "#ff7a00",
                                               "cpu": "#ff3d00", "ram": "#ffb000", "clock": "#ffd000",
                                               "value": "#fff3d6", "unit": "#ff9a3d", "bg": "#1a0500",
                                               "graph": "#ff7a00", "alarm": "#ffffff"},
             "background": True, "opacity": 0.8, "outline": True, "units": True, "layout": "vertical",
             "radius": 10, "scale": 1.0, "graph_height": 34},
    "stealth": {"font": "Segoe UI", "colors": {**DEFAULT_COLORS, "fps": "#9aa4b2", "gpu": "#9aa4b2",
                                               "cpu": "#9aa4b2", "ram": "#9aa4b2", "clock": "#9aa4b2",
                                               "value": "#e6e9ee", "unit": "#6b7480", "bg": "#000000",
                                               "graph": "#9aa4b2", "alarm": "#ff5a5a"},
                "background": False, "opacity": 0.4, "outline": True, "units": False, "layout": "horizontal",
                "radius": 4, "scale": 0.8, "graph_height": 18},
}
PRESET_NAMES = [("afterburner", "Clássico"), ("minimal", "Minimalista"), ("neon", "Neon"), ("compact", "Compacto"),
                ("cyber", "Cyber"), ("esports", "E-sports"), ("matrix", "Matrix"), ("synthwave", "Synthwave"),
                ("ice", "Gelo"), ("retro", "Retrô"), ("fire", "Fogo"), ("stealth", "Discreto")]


def settings(cfg: dict) -> dict:
    """Configuração do overlay com os valores padrão preenchidos (versões antigas ganham os campos novos)."""
    cfg.setdefault("enabled", False)
    cfg.setdefault("position", "tl")
    cfg.setdefault("only_games", True)  # como o Afterburner: só aparece dentro do jogo
    for k, v in PRESETS["afterburner"].items():
        cfg.setdefault(k, dict(v) if isinstance(v, dict) else v)
    cfg["colors"] = {**DEFAULT_COLORS, **(cfg.get("colors") or {})}
    cfg.setdefault("offset_x", 12)
    cfg.setdefault("offset_y", 12)
    cfg.setdefault("monitor", -1)  # -1 = o monitor onde está o jogo
    cfg.setdefault("interval", 250)  # ms entre atualizações
    cfg.setdefault("hotkey", HOTKEY)
    cfg.setdefault("alarms_on", True)
    cfg["alarms"] = {**DEFAULT_ALARMS, **(cfg.get("alarms") or {})}
    names = cfg.get("names") if isinstance(cfg.get("names"), dict) else {}
    cfg["names"] = {rid: str(names.get(rid) or default) for rid, default in ROWS}
    order = [r for r in (cfg.get("order") or []) if r in dict(ROWS)]
    cfg["order"] = order + [r for r, _n in ROWS if r not in order]
    items = cfg.get("items")
    if not isinstance(items, list):
        cfg["items"] = list(DEFAULT_ITEMS)
    return cfg


def apply_preset(cfg: dict, preset: str) -> None:
    for k, v in PRESETS.get(preset, {}).items():
        cfg[k] = dict(v) if isinstance(v, dict) else v


@dataclass
class Readings:
    gpu: dict = field(default_factory=dict)   # temp, load, clock, vram (MB), power (W), name
    cpu: dict = field(default_factory=dict)   # temp, load, clock (MHz), name
    ram: float | None = None                 # GB usados
    ram_total: float | None = None


def _first(ms, names) -> float | None:
    for n in names:
        for m in ms:
            if m.name == n and m.value is not None:
                return m.value
    return None


def system_ram() -> tuple[float, float] | None:
    """(GB usados, GB no total) da memória física, igual ao Gerenciador de Tarefas (GlobalMemoryStatusEx).

    A biblioteca de sensores tem também a memória virtual com os mesmos nomes de sensor ("Memory Used"), e pegar a
    errada mostrava valores muito maiores do que a RAM de verdade."""
    import sys

    if sys.platform != "win32":
        return None
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return None
    gb = 1024 ** 3
    return (st.ullTotalPhys - st.ullAvailPhys) / gb, st.ullTotalPhys / gb


def readings(metrics, ram: tuple[float, float] | None = None) -> Readings:
    """Escolhe, entre todos os sensores, os que o overlay mostra (GPU dedicada antes da integrada)."""
    r = Readings()
    gpus = [m for m in metrics if m.hw_type.startswith("Gpu")]
    if gpus:
        order = {"GpuNvidia": 0, "GpuAmd": 1, "GpuIntel": 2}
        name = min({m.hardware: order.get(m.hw_type, 3) for m in gpus}.items(), key=lambda kv: kv[1])[0]
        g = [m for m in gpus if m.hardware == name]
        by = lambda kind: [m for m in g if m.kind == kind]  # noqa: E731
        r.gpu = {"name": name,
                 "temp": _first(by("Temperature"), ("GPU Core", "GPU Hot Spot")),
                 "load": _first(by("Load"), ("GPU Core", "D3D 3D")),
                 "clock": _first(by("Clock"), ("GPU Core",)),
                 "vram": _first(by("SmallData"), ("GPU Memory Used", "D3D Dedicated Memory Used")),
                 "power": _first(by("Power"), ("GPU Package", "GPU Power", "GPU Board Power")),
                 "hotspot": _first(by("Temperature"), ("GPU Hot Spot",)),
                 "memclock": _first(by("Clock"), ("GPU Memory",)),
                 "fan": _first(by("Control"), ("GPU Fan", "GPU Fan 1"))}
    cpus = [m for m in metrics if m.hw_type == "Cpu"]
    if cpus:
        clocks = [m.value for m in cpus if m.kind == "Clock" and m.name.startswith("Core #") and m.value]
        temps = [m for m in cpus if m.kind == "Temperature"]
        r.cpu = {"name": cpus[0].hardware,
                 "temp": _first(temps, ("CPU Package", "Core (Tctl/Tdie)", "Core Average", "Core Max")) or
                 max((m.value for m in temps if m.value is not None), default=None),
                 "load": _first([m for m in cpus if m.kind == "Load"], ("CPU Total",)),
                 "clock": sum(clocks) / len(clocks) if clocks else None,
                 "power": _first([m for m in cpus if m.kind == "Power"], ("CPU Package", "Package"))}
    if ram is not None:
        r.ram, r.ram_total = ram
        return r
    # sem a leitura do Windows: só a memória física da biblioteca (nunca a "Virtual Memory")
    mem = [m for m in metrics if m.hw_type == "Memory" and m.kind == "Data" and "virtual" not in m.hardware.lower()
           and not m.name.lower().startswith("virtual")]
    used, free = _first(mem, ("Memory Used",)), _first(mem, ("Memory Available",))
    r.ram = used
    r.ram_total = used + free if used is not None and free is not None else None
    return r


def _n(v, fmt: str = "{:.0f}") -> str:
    return "—" if v is None else fmt.format(v)


def rows(items: list[str], rd: Readings, fps_stats: dict | None, now: float | None = None,
         cfg: dict | None = None) -> list[tuple]:
    """Linhas do overlay: (rótulo, cor do rótulo, [(valor, unidade, cor ou None), ...]), na ordem escolhida.

    Com ``alarms_on``, o valor que passa do limite sai na cor de alerta (FPS abaixo, temperatura/uso acima).
    """
    cfg = settings(dict(cfg or {}))
    on = set(items)
    colors, alarms, names = cfg["colors"], cfg["alarms"], cfg["names"]
    alarm = colors["alarm"] if cfg["alarms_on"] else None

    def hot(v, key, below=False):
        if alarm is None or v is None or key not in alarms:
            return None
        return alarm if (v < alarms[key] if below else v >= alarms[key]) else None

    built: dict[str, list] = {}
    if on & {"fps", "frametime", "low1"}:
        f = fps_stats or {}
        vals = []
        if "fps" in on:
            vals.append((_n(f.get("fps")) if fps_stats else "—", "FPS", hot(f.get("fps"), "fps", True)))
        if "frametime" in on:
            vals.append((_n(f.get("frametime"), "{:.1f}") if fps_stats else "—", "ms", None))
        if "low1" in on:
            vals.append((_n(f.get("low1")) if fps_stats else "—", "1% low", hot(f.get("low1"), "fps", True)))
        built["fps"] = vals
    g = rd.gpu
    gv = [(_n(g.get("temp")), "°C", hot(g.get("temp"), "gpu_temp")) if "gpu_temp" in on else None,
          (_n(g.get("load")), "%", hot(g.get("load"), "gpu_load")) if "gpu_load" in on else None,
          (_n(g.get("clock")), "MHz", None) if "gpu_clock" in on else None,
          (_n((g.get("vram") or 0) / 1024 if g.get("vram") is not None else None, "{:.1f}"), "GB", None)
          if "gpu_vram" in on else None,
          (_n(g.get("power")), "W", None) if "gpu_power" in on else None,
          (_n(g.get("hotspot")), "°C hot", hot(g.get("hotspot"), "gpu_temp")) if "gpu_hotspot" in on else None,
          (_n(g.get("memclock")), "MHz mem", None) if "gpu_memclock" in on else None,
          (_n(g.get("fan")), "% fan", None) if "gpu_fan" in on else None]
    if any(gv):
        built["gpu"] = [v for v in gv if v]
    c = rd.cpu
    cv = [(_n(c.get("temp")), "°C", hot(c.get("temp"), "cpu_temp")) if "cpu_temp" in on else None,
          (_n(c.get("load")), "%", hot(c.get("load"), "cpu_load")) if "cpu_load" in on else None,
          (_n(c.get("clock")), "MHz", None) if "cpu_clock" in on else None,
          (_n(c.get("power")), "W", None) if "cpu_power" in on else None]
    if any(cv):
        built["cpu"] = [v for v in cv if v]
    rv = []
    if "ram" in on:
        rv.append((_n(rd.ram, "{:.1f}"), f"/ {rd.ram_total:.0f} GB" if rd.ram_total else "GB", None))
    if "ram_load" in on:
        pct = rd.ram / rd.ram_total * 100 if rd.ram is not None and rd.ram_total else None
        rv.append((_n(pct), "%", None))
    if "ram_free" in on:
        free = rd.ram_total - rd.ram if rd.ram is not None and rd.ram_total else None
        rv.append((_n(free, "{:.1f}"), "GB livre", None))
    if rv:
        built["ram"] = rv
    if "clock" in on:
        built["clock"] = [(time.strftime("%H:%M", time.localtime(now)), "", None)]
    return [(names[r], colors[r], built[r]) for r in cfg["order"] if r in built]


VK_NAMED = {f"F{i}": 0x6F + i for i in range(1, 13)}
VK_NAMED.update({"HOME": 0x24, "END": 0x23, "INSERT": 0x2D, "DELETE": 0x2E, "PGUP": 0x21, "PGDOWN": 0x22,
                 "PAGEUP": 0x21, "PAGEDOWN": 0x22})


def hotkey_vk(key: str) -> int:
    """Código da tecla principal do atalho (letra, número, F1-F12, Home...)."""
    k = key.upper()
    if k in VK_NAMED:
        return VK_NAMED[k]
    return ord(k[0]) if k else 0x4F


def parse_hotkey(text: str) -> tuple[set[str], str]:
    """"Ctrl+Shift+O" -> ({"ctrl", "shift"}, "O")."""
    parts = [p.strip() for p in (text or HOTKEY).split("+") if p.strip()]
    mods = {p.lower() for p in parts[:-1]}
    return mods, parts[-1].upper() if parts else "O"
