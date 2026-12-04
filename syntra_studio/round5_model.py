"""Modelo persistente do LCD ROUND5 (sem Qt): configuração, rotação, mídias por jogo e widgets de sensor.

Tudo aqui opera sobre o dicionário ``config.round5`` e pode ser testado sem interface. A página
``gui/round5_page.py`` e os componentes de ``gui/lcd/`` leem e gravam por estas funções, de modo que a
migração de chaves antigas e os valores padrão ficam num lugar só.

Esquema (``SCHEMA_VERSION = 2``)::

    round5 = {
        "schema": 2,
        "rotation_lcd": "auto" | 0 | 90 | 180 | 270,   # só o quadro enviado ao LCD do WC
        "rotation_preview": 0 | 90 | 180 | 270,        # só a prévia mostrada no app
        "rotation": <espelho de rotation_lcd para versões antigas do app>,
        "media": [caminho, ...],                       # biblioteca importada
        "last_media": caminho,                         # mídia padrão (sem jogo aberto)
        "game_media_enabled": bool,                    # integração com o RGB ON GAME
        "game_media": {id_do_jogo: {"items": [{"path": str, "duration": float}], "shuffle": bool}},
        "show_overlay": bool,
        "layout": {"items": [widget, ...]},            # ver normalize_widget()
        "temperature_sensor" | "gpu_temperature_sensor" | "pump_rpm_sensor" | "fan_rpm_sensor": id,
        "brightness": int, "render_mode": str,
    }
"""
from __future__ import annotations

import random
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 2

# ----------------------------------------------------------------- mídia
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".webp"})
GIF_EXTENSIONS = frozenset({".gif"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"})
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | GIF_EXTENSIONS | VIDEO_EXTENSIONS


def media_kind(path) -> str:
    """``image`` | ``gif`` | ``video`` | ``""`` (formato não suportado), pela extensão."""
    suffix = Path(str(path)).suffix.lower()
    if suffix in GIF_EXTENSIONS:
        return "gif"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    return ""


# --------------------------------------------------------------- rotação
ROTATION_ANGLES = (0, 90, 180, 270)


def _angle(value, allow_auto: bool):
    if allow_auto and str(value).casefold() == "auto":
        return "auto"
    try:
        angle = int(float(value)) % 360
    except (TypeError, ValueError):
        return "auto" if allow_auto else 0
    if angle in ROTATION_ANGLES:
        return angle
    return "auto" if allow_auto else 0


def lcd_rotation(cfg: dict):
    """Rotação pedida para o quadro do LCD: ``"auto"`` (segue o hardware) ou um ângulo manual."""
    return _angle(cfg.get("rotation_lcd", cfg.get("rotation", "auto")), allow_auto=True)


def preview_rotation(cfg: dict) -> int:
    """Rotação só da prévia no app (não muda o que vai para o LCD)."""
    return _angle(cfg.get("rotation_preview", 0), allow_auto=False)


def set_lcd_rotation(cfg: dict, value) -> None:
    cfg["rotation_lcd"] = _angle(value, allow_auto=True)
    cfg["rotation"] = cfg["rotation_lcd"]  # versões ≤ 0.8.8 leem esta chave


def set_preview_rotation(cfg: dict, value) -> None:
    cfg["rotation_preview"] = _angle(value, allow_auto=False)


def displayed_size(width: float, height: float, angle: int) -> tuple[float, float]:
    """Tamanho do quadro depois do giro da prévia (90°/270° trocam largura e altura)."""
    return (height, width) if int(angle) % 180 else (width, height)


def display_to_logical(x: float, y: float, angle: int, width: float, height: float) -> tuple[float, float]:
    """Ponto da prévia girada ``angle``° (horário) → ponto do quadro lógico ``width × height``.

    É o inverso de ``gui.lcd.frames.rotate_preview``: arrastar um widget sobre a prévia girada grava a
    posição certa no layout, que vive sempre na orientação lógica.
    """
    angle = int(angle) % 360
    if angle == 90:
        return y, height - x
    if angle == 180:
        return width - x, height - y
    if angle == 270:
        return width - y, x
    return x, y


def logical_to_display(x: float, y: float, angle: int, width: float, height: float) -> tuple[float, float]:
    """Ponto do quadro lógico → ponto da prévia girada ``angle``° (horário)."""
    angle = int(angle) % 360
    if angle == 90:
        return height - y, x
    if angle == 180:
        return width - x, height - y
    if angle == 270:
        return y, width - x
    return x, y


# -------------------------------------------------- widgets de sensor
@dataclass(frozen=True)
class SensorKind:
    id: str
    name: str          # nome na lista "Adicionar widget"
    label: str         # rótulo padrão desenhado no LCD
    unit: str          # unidade exibida após o valor
    decimals: int
    group: str         # CPU, GPU, Resfriamento, Sistema, Texto
    color: str = "#FFFFFF"
    font_size: int = 22


# A ordem define a lista do editor. Os quatro primeiros já existiam (valores salvos continuam válidos);
# os demais reaproveitam as mesmas leituras do overlay (overlay.readings sobre fans.Metric).
SENSOR_KINDS: dict[str, SensorKind] = {k.id: k for k in (
    SensorKind("cpu_temp", "Temperatura CPU", "CPU", "°C", 1, "CPU", font_size=24),
    SensorKind("gpu_temp", "Temperatura GPU", "GPU", "°C", 1, "GPU", font_size=24),
    SensorKind("pump_rpm", "RPM da bomba", "BOMBA", "RPM", 0, "Resfriamento", "#62D6FF", 20),
    SensorKind("fan_rpm", "RPM das ventoinhas", "FANS", "RPM", 0, "Resfriamento", "#62D6FF", 20),
    SensorKind("cpu_load", "Uso da CPU", "CPU", "%", 0, "CPU"),
    SensorKind("cpu_clock", "Clock da CPU", "CPU", "MHz", 0, "CPU"),
    SensorKind("cpu_power", "Consumo da CPU", "CPU", "W", 0, "CPU"),
    SensorKind("gpu_load", "Uso da GPU", "GPU", "%", 0, "GPU"),
    SensorKind("gpu_clock", "Clock da GPU", "GPU", "MHz", 0, "GPU"),
    SensorKind("gpu_power", "Consumo da GPU", "GPU", "W", 0, "GPU"),
    SensorKind("gpu_hotspot", "Hot spot da GPU", "HOT SPOT", "°C", 1, "GPU"),
    SensorKind("gpu_vram", "Memória de vídeo usada", "VRAM", "MB", 0, "GPU"),
    SensorKind("gpu_fan", "Fan da GPU", "GPU FAN", "%", 0, "GPU"),
    SensorKind("gpu_memclock", "Clock da memória da GPU", "MEM GPU", "MHz", 0, "GPU"),
    SensorKind("ram", "RAM usada", "RAM", "GB", 1, "Sistema"),
    SensorKind("ram_load", "Uso da RAM", "RAM", "%", 0, "Sistema"),
    SensorKind("ram_free", "RAM livre", "RAM LIVRE", "GB", 1, "Sistema"),
    SensorKind("clock", "Relógio", "", "", 0, "Sistema"),
    # FPS vem do mesmo medidor do Overlay (ETW); só há valor com o Overlay ligado e um jogo desenhando.
    SensorKind("fps", "FPS do jogo", "FPS", "", 0, "Jogo", "#FF9F1A", 28),
    SensorKind("frametime", "Tempo de quadro", "FRAME", "ms", 1, "Jogo", "#FF9F1A"),
    SensorKind("low1", "1% low", "1% LOW", "FPS", 0, "Jogo", "#FF9F1A"),
    SensorKind("text", "Texto personalizado", "NOVO TEXTO", "", 0, "Texto", font_size=20),
)}
WIDGET_TYPES = tuple(SENSOR_KINDS)
SENSOR_TYPES = tuple(k for k in SENSOR_KINDS if k != "text")

# Elementos do editor (barra de ferramentas, como no app da ROUND5). "text"/"data" viram texto; os outros, formas.
ELEMENTS = (("text", "Texto", "T"), ("data", "Dados", "∿"), ("progress", "Barra", "▬"),
            ("arc", "Arco", "◔"), ("media", "Mídia", "▣"), ("block", "Bloco de cor", "■"),
            ("chart", "Gráfico", "⌇"))
SHAPES = ("text", "progress", "arc", "image", "block", "chart")
SHAPE_SIZES = {"text": (0, 0), "progress": (220.0, 22.0), "arc": (180.0, 180.0), "image": (160.0, 160.0),
               "block": (200.0, 120.0), "chart": (260.0, 110.0)}
FILL_MODES = ("gradient", "segmented", "mono")
UNIT_RANGES = {"°C": (0.0, 100.0), "%": (0.0, 100.0), "RPM": (0.0, 3000.0), "MHz": (0.0, 6000.0),
               "W": (0.0, 400.0), "GB": (0.0, 64.0), "MB": (0.0, 24576.0), "ms": (0.0, 50.0), "FPS": (0.0, 300.0)}
FONT_SIZE_RANGE = (8, 72)
DEFAULT_FONT = "Segoe UI"
DEFAULT_COLORS = ("#FFFFFF", "#62D6FF", "#7CFF4F", "#FF9F1A", "#FF6FD8", "#FF3B3B")


def catalog() -> list[tuple[str, list[SensorKind]]]:
    """Tipos de widget agrupados na ordem do catálogo, para os menus do editor."""
    groups: dict[str, list[SensorKind]] = {}
    for kind in SENSOR_KINDS.values():
        groups.setdefault(kind.group, []).append(kind)
    return list(groups.items())


def _font_size(value, fallback: int) -> int:
    try:
        size = int(value)
    except (TypeError, ValueError):
        size = fallback
    return max(FONT_SIZE_RANGE[0], min(FONT_SIZE_RANGE[1], size))


def _number(value, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if number == number else fallback  # NaN


def normalize_widget(raw: dict) -> dict | None:
    """Completa um widget salvo. Tipos desconhecidos são descartados; chaves extras são preservadas."""
    if not isinstance(raw, dict):
        return None
    spec = dict(raw)
    shape = str(spec.get("shape") or "text")
    if shape not in SHAPES:
        return None
    spec["shape"] = shape
    if shape in ("block", "image"):
        spec.setdefault("type", "text")
    kind = SENSOR_KINDS.get(str(spec.get("type") or ""))
    if kind is None:
        return None
    spec["type"] = kind.id
    spec["id"] = str(spec.get("id") or uuid.uuid4().hex)
    spec["label"] = str(spec.get("label") if spec.get("label") is not None else kind.label)
    if kind.id == "text":
        spec["text"] = str(spec.get("text") or spec.get("label") or "TEXTO")
    else:
        spec.setdefault("text", "")
    spec["x"] = _number(spec.get("x"), 18.0)
    spec["y"] = _number(spec.get("y"), 18.0)
    spec["font_size"] = _font_size(spec.get("font_size"), kind.font_size)
    spec["color"] = str(spec.get("color") or kind.color)
    spec["bold"] = bool(spec.get("bold", True))
    spec["font"] = str(spec.get("font") or DEFAULT_FONT)
    spec["visible"] = bool(spec.get("visible", True))
    spec["show_label"] = bool(spec.get("show_label", True))
    spec["show_unit"] = bool(spec.get("show_unit", True))
    try:
        spec["decimals"] = max(0, min(3, int(spec.get("decimals", kind.decimals))))
    except (TypeError, ValueError):
        spec["decimals"] = kind.decimals
    spec["rotation"] = _number(spec.get("rotation"), 0.0) % 360
    if shape != "text":
        _normalize_shape(spec, kind)
    return spec


def default_range(kind_id: str) -> tuple[float, float]:
    """Faixa padrão (mínimo, máximo) das barras e gráficos de um sensor."""
    if kind_id in ("fps", "low1"):
        return 0.0, 300.0
    kind = SENSOR_KINDS.get(kind_id)
    return UNIT_RANGES.get(kind.unit if kind else "", (0.0, 100.0))


def _normalize_shape(spec: dict, kind: "SensorKind") -> None:
    shape = spec["shape"]
    w, h = SHAPE_SIZES[shape]
    spec["w"] = max(8.0, _number(spec.get("w"), w))
    spec["h"] = max(8.0, _number(spec.get("h"), h))
    spec["keep_ratio"] = bool(spec.get("keep_ratio", shape in ("arc", "image")))
    lo, hi = default_range(kind.id)
    spec["min"] = _number(spec.get("min"), lo)
    spec["max"] = _number(spec.get("max"), hi)
    if spec["max"] <= spec["min"]:
        spec["max"] = spec["min"] + 1
    spec["stroke"] = max(1.0, min(200.0, _number(spec.get("stroke"), 14.0 if shape == "arc" else 3.0)))
    spec["gap"] = max(0.0, min(300.0, _number(spec.get("gap"), 90.0)))   # abertura do arco (graus)
    spec["track"] = str(spec.get("track") or "#3A3F4B")
    spec["fill"] = str(spec.get("fill") or "#00D4FF")
    spec["fill2"] = str(spec.get("fill2") or "#FF2D95")
    mode = str(spec.get("fill_mode") or "gradient")
    spec["fill_mode"] = mode if mode in FILL_MODES else "gradient"
    spec["radius"] = max(0.0, min(200.0, _number(spec.get("radius"), 6.0 if shape in ("block", "progress") else 0)))
    spec["opacity"] = max(0.05, min(1.0, _number(spec.get("opacity"), 1.0)))
    spec["path"] = str(spec.get("path") or "")
    if shape == "block":
        spec["color"] = str(spec.get("color") or "#000000")


def new_element(element: str, index: int = 0, source: str = "cpu_temp", path: str = "") -> dict:
    """Elemento novo da barra do editor (``ELEMENTS``): texto, dados, barras, mídia, bloco ou gráfico."""
    x, y = 40 + (index % 6) * 12, 40 + (index % 6) * 12
    if element == "text":
        spec = new_widget("text", 0)
        spec.update(text="Digite o texto", label="Digite o texto", x=x, y=y)
        return spec
    if element == "data":
        spec = new_widget(source if source in SENSOR_KINDS and source != "text" else "cpu_temp", 0)
        spec.update(x=x, y=y)
        return spec
    shape = {"progress": "progress", "arc": "arc", "media": "image", "block": "block", "chart": "chart"}[element]
    raw = {"shape": shape, "type": "text" if shape in ("block", "image") else source, "x": x, "y": y,
           "path": path, "color": "#000000" if shape == "block" else "#FFFFFF"}
    if shape == "block":
        raw["opacity"] = 0.6
    return normalize_widget(raw)


def new_widget(widget_type: str, index: int = 0) -> dict:
    """Widget novo do tipo pedido, empilhado abaixo dos existentes."""
    kind = SENSOR_KINDS.get(widget_type) or SENSOR_KINDS["text"]
    return normalize_widget({
        "id": uuid.uuid4().hex, "type": kind.id, "label": kind.label,
        "text": kind.label if kind.id == "text" else "",
        "x": 18, "y": 18 + index * 34, "font_size": kind.font_size, "color": kind.color,
    })


def default_widgets() -> list[dict]:
    raw = [
        {"id": "cpu-temp", "type": "cpu_temp", "label": "CPU", "x": 18, "y": 18,
         "font_size": 25, "color": "#FFFFFF"},
        {"id": "gpu-temp", "type": "gpu_temp", "label": "GPU", "x": 18, "y": 58,
         "font_size": 25, "color": "#FFFFFF"},
        {"id": "pump-rpm", "type": "pump_rpm", "label": "BOMBA", "x": 18, "y": 98,
         "font_size": 20, "color": "#62D6FF"},
        {"id": "fan-rpm", "type": "fan_rpm", "label": "FANS", "x": 18, "y": 134,
         "font_size": 20, "color": "#62D6FF"},
        {"id": "custom-text", "type": "text", "text": "SYNTRA STUDIO", "label": "SYNTRA STUDIO",
         "x": 18, "y": 430, "font_size": 16, "color": "#FFFFFF"},
    ]
    return [normalize_widget(spec) for spec in raw]


def format_widget(spec: dict, values: dict, now: float | None = None) -> str:
    """Texto desenhado para um widget com as leituras atuais (``None`` vira ``--``)."""
    widget_type = str(spec.get("type") or "text")
    if widget_type == "text":
        return str(spec.get("text") or spec.get("label") or "TEXTO")
    if widget_type == "clock":
        return time.strftime("%H:%M", time.localtime(now))
    kind = SENSOR_KINDS.get(widget_type)
    unit = kind.unit if kind else ""
    decimals = int(spec.get("decimals", kind.decimals if kind else 0))
    label_text = str(spec.get("label") or widget_type.upper()) if spec.get("show_label", True) else ""
    value = values.get(widget_type)
    number = "--" if value is None else f"{float(value):.{decimals}f}"
    suffix = f" {unit}" if unit and spec.get("show_unit", True) else ""
    body = f"{number}{suffix}"
    return f"{label_text}  {body}" if label_text else body


# -------------------------------------------------------- leituras
GPU_TOKENS = ("gpu", "nvidia", "geforce", "graphics")


def sensor_values(snapshot, cfg: dict, readings=None, fps_stats: dict | None = None,
                  ram: tuple[float, float] | None = None) -> dict[str, float | None]:
    """Valores de todos os tipos de widget a partir do snapshot do FanService.

    CPU/bomba/fans respeitam os sensores escolhidos no Monitoramento (como antes); a GPU usa o sensor
    escolhido ou, sem escolha, o primeiro sensor de temperatura que pareça de GPU. Os demais tipos vêm de
    ``overlay.readings`` (mesmas leituras do overlay); ``readings`` pode ser passado pronto. ``ram`` é o
    ``(usada, total)`` em GB do Windows (``overlay.system_ram()``) e ``fps_stats`` o dicionário do medidor de FPS.
    """
    from .isengard import selected_values

    selected = selected_values(snapshot, cfg)
    temperatures = {sensor.id: sensor.value for sensor in snapshot.temps}
    gpu_id = str(cfg.get("gpu_temperature_sensor") or "")
    gpu_temp = temperatures.get(gpu_id)
    if gpu_temp is None and not gpu_id:
        candidates = [s for s in snapshot.temps
                      if any(t in f"{s.name} {s.hardware}".casefold() for t in GPU_TOKENS)]
        gpu_temp = candidates[0].value if candidates else None
    values: dict[str, float | None] = {
        "cpu_temp": selected.get("temperature"),
        "gpu_temp": gpu_temp,
        "pump_rpm": selected.get("pump_rpm"),
        "fan_rpm": selected.get("fan_rpm"),
    }
    if readings is None:
        metrics = getattr(snapshot, "metrics", None) or []
        if metrics:
            from .overlay import readings as overlay_readings
            readings = overlay_readings(metrics, ram)
    gpu = dict(getattr(readings, "gpu", {}) or {})
    cpu = dict(getattr(readings, "cpu", {}) or {})
    ram_used = getattr(readings, "ram", None)
    ram_total = getattr(readings, "ram_total", None)
    values.update({
        "cpu_load": cpu.get("load"), "cpu_clock": cpu.get("clock"), "cpu_power": cpu.get("power"),
        "gpu_load": gpu.get("load"), "gpu_clock": gpu.get("clock"), "gpu_power": gpu.get("power"),
        "gpu_hotspot": gpu.get("hotspot"), "gpu_vram": gpu.get("vram"), "gpu_fan": gpu.get("fan"),
        "gpu_memclock": gpu.get("memclock"),
        "ram": ram_used,
        "ram_load": (ram_used / ram_total * 100) if ram_used is not None and ram_total else None,
        "ram_free": (ram_total - ram_used) if ram_used is not None and ram_total else None,
    })
    stats = fps_stats or {}
    values.update({"fps": stats.get("fps"), "frametime": stats.get("frametime"), "low1": stats.get("low1")})
    return values


# ------------------------------------------------- mídias por jogo
DEFAULT_ITEM_DURATION = 10.0
ITEM_DURATION_RANGE = (1.0, 3600.0)


@dataclass(frozen=True)
class PlaylistItem:
    path: str
    duration: float = DEFAULT_ITEM_DURATION   # segundos na tela antes de passar ao próximo

    @property
    def kind(self) -> str:
        return media_kind(self.path)


def _normalize_game_media(raw) -> dict:
    result: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return result
    for game_id, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        items = []
        for item in entry.get("items") or []:
            if isinstance(item, str):
                item = {"path": item}
            if not isinstance(item, dict) or not str(item.get("path") or "").strip():
                continue
            path = str(item["path"])
            if not media_kind(path):
                continue
            duration = _number(item.get("duration"), DEFAULT_ITEM_DURATION)
            duration = max(ITEM_DURATION_RANGE[0], min(ITEM_DURATION_RANGE[1], duration))
            items.append({"path": path, "duration": duration})
        result[str(game_id)] = {"items": items, "shuffle": bool(entry.get("shuffle", False))}
    return result


def game_playlist(cfg: dict, game_id: str) -> list[PlaylistItem]:
    """Mídias configuradas para um jogo (lista vazia se não houver)."""
    entry = _normalize_game_media(cfg.get("game_media")).get(str(game_id or ""))
    if not entry:
        return []
    return [PlaylistItem(i["path"], i["duration"]) for i in entry["items"]]


def set_game_playlist(cfg: dict, game_id: str, items: list[PlaylistItem], shuffle: bool = False) -> None:
    media = _normalize_game_media(cfg.get("game_media"))
    if items:
        media[str(game_id)] = {"items": [{"path": i.path, "duration": i.duration} for i in items],
                               "shuffle": bool(shuffle)}
    else:
        media.pop(str(game_id), None)
    cfg["game_media"] = _normalize_game_media(media)


def game_shuffle(cfg: dict, game_id: str) -> bool:
    """``True`` se a playlist do jogo foi marcada para tocar em ordem aleatória."""
    entry = _normalize_game_media(cfg.get("game_media")).get(str(game_id or ""))
    return bool(entry and entry["shuffle"])


def default_playlist(cfg: dict) -> list[PlaylistItem]:
    last = str(cfg.get("last_media") or "")
    return [PlaylistItem(last, 0.0)] if last and media_kind(last) else []


def resolve_playlist(cfg: dict, game_id: str = "") -> tuple[str, list[PlaylistItem]]:
    """O que tocar agora: ``(id do jogo, itens)`` ou ``("", mídia padrão)`` sem jogo/sem playlist.

    Só usa a playlist do jogo com ``game_media_enabled`` ligado; ``game_id`` vem de
    ``GameService.current_game()`` (jogo vinculado e aberto, o mesmo que o RGB ON GAME usa).
    """
    if game_id and cfg.get("game_media_enabled", False):
        items = game_playlist(cfg, game_id)
        if items:
            return str(game_id), items
    return "", default_playlist(cfg)


@dataclass
class PlaylistCursor:
    """Avança pelas mídias de uma playlist conforme o tempo (sem Qt; o chamador troca a mídia).

    ``update(game_id, items, now)`` devolve o item a exibir quando ele muda, ou ``None`` se o atual continua.
    Item com ``duration <= 0`` (mídia padrão) fica até a playlist mudar.
    """

    game_id: str = ""
    items: list[PlaylistItem] = field(default_factory=list)
    index: int = -1
    started_at: float = 0.0
    shuffle: bool = False
    rng: random.Random = field(default_factory=random.Random, repr=False)

    @property
    def current(self) -> PlaylistItem | None:
        return self.items[self.index] if 0 <= self.index < len(self.items) else None

    def update(self, game_id: str, items: list[PlaylistItem], now: float | None = None) -> PlaylistItem | None:
        now = time.monotonic() if now is None else now
        if game_id != self.game_id or items != self.items:
            self.game_id, self.items = game_id, list(items)
            self.index = 0 if self.items else -1
            self.started_at = now
            return self.current
        item = self.current
        if item is None or len(self.items) < 2 or item.duration <= 0:
            return None
        if now - self.started_at < item.duration:
            return None
        if self.shuffle:
            choices = [i for i in range(len(self.items)) if i != self.index]
            self.index = self.rng.choice(choices)
        else:
            self.index = (self.index + 1) % len(self.items)
        self.started_at = now
        return self.current


# --------------------------------------------- perfis (temas) do WC
def _normalize_themes(raw) -> list[dict]:
    themes = []
    seen = set()
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("id") or uuid.uuid4().hex)
        if tid in seen:
            continue
        seen.add(tid)
        items = t.get("items") if isinstance(t.get("items"), list) else []
        backgrounds = normalize_backgrounds(t.get("backgrounds"))
        if not backgrounds and t.get("background"):
            backgrounds = normalize_backgrounds([t.get("background")])   # perfis da 0.9.0: um fundo só
        themes.append({
            "id": tid,
            "name": str(t.get("name") or "Perfil").strip() or "Perfil",
            "backgrounds": backgrounds,
            "background": backgrounds[0]["path"] if backgrounds else "",
            "bg_color": _color_text(t.get("bg_color")),
            "game": str(t.get("game") or ""),
            "items": [w for w in (normalize_widget(i) for i in items) if w is not None],
        })
    return themes


DEFAULT_BG_COLOR = "#101318"


def _color_text(value) -> str:
    text = str(value or "").strip()
    return text if len(text) in (4, 7) and text.startswith("#") else DEFAULT_BG_COLOR


def normalize_backgrounds(raw) -> list[dict]:
    """Fundos de um perfil, em rotação: ``[{"path", "duration"}]`` (imagem, GIF ou vídeo)."""
    result = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "")
        if not path or not media_kind(path):
            continue
        duration = _number(item.get("duration"), DEFAULT_ITEM_DURATION)
        result.append({"path": path, "duration": max(ITEM_DURATION_RANGE[0], min(ITEM_DURATION_RANGE[1], duration))})
    return result


def theme_playlist(theme: dict) -> list["PlaylistItem"]:
    return [PlaylistItem(b["path"], b["duration"]) for b in theme.get("backgrounds") or []]


def themes(cfg: dict) -> list[dict]:
    """Perfis salvos do editor do WC (fundo + elementos, com jogo opcional)."""
    cfg["themes"] = _normalize_themes(cfg.get("themes"))
    return cfg["themes"]


def get_theme(cfg: dict, theme_id: str) -> dict | None:
    return next((t for t in themes(cfg) if t["id"] == theme_id), None)


def save_theme(cfg: dict, name: str, items: list[dict], background="", game: str = "",
               theme_id: str = "", bg_color: str = "") -> dict:
    """Cria (sem ``theme_id``) ou atualiza um perfil. ``background`` é um caminho ou a lista de fundos em rotação.
    Um jogo só pode ter um perfil: o anterior perde o jogo."""
    lst = themes(cfg)
    theme = next((t for t in lst if theme_id and t["id"] == theme_id), None)
    if theme is None:
        theme = {"id": uuid.uuid4().hex}
        lst.append(theme)
    backgrounds = normalize_backgrounds(background if isinstance(background, list) else
                                        ([background] if background else []))
    theme.update(name=str(name or "Perfil").strip() or "Perfil", backgrounds=backgrounds, background="",
                 bg_color=_color_text(bg_color), game=str(game or ""), items=[dict(i) for i in items])
    if theme["game"]:
        for other in lst:
            if other is not theme and other.get("game") == theme["game"]:
                other["game"] = ""
    cfg["themes"] = _normalize_themes(lst)
    return get_theme(cfg, theme["id"])


def delete_theme(cfg: dict, theme_id: str) -> None:
    cfg["themes"] = [t for t in themes(cfg) if t["id"] != theme_id]
    if cfg.get("active_theme") == theme_id:
        cfg["active_theme"] = ""


def duplicate_theme(cfg: dict, theme_id: str) -> dict | None:
    src = get_theme(cfg, theme_id)
    if src is None:
        return None
    items = [{**i, "id": uuid.uuid4().hex} for i in src["items"]]
    return save_theme(cfg, f"{src['name']} (cópia)", items, src["backgrounds"], "", bg_color=src["bg_color"])


def set_theme_game(cfg: dict, theme_id: str, game_id: str) -> None:
    """Liga um perfil a um jogo (``theme_id`` vazio: o jogo fica sem perfil). Um perfil por jogo."""
    for t in themes(cfg):
        if t["game"] == game_id:
            t["game"] = ""
        if theme_id and t["id"] == theme_id:
            t["game"] = str(game_id)


def theme_for_game(cfg: dict, game_id: str) -> dict | None:
    """Perfil ligado a um jogo (o LCD troca para ele com o jogo aberto e "Funcionar com RGB ON GAME" ligado)."""
    if not game_id:
        return None
    return next((t for t in themes(cfg) if t["game"] == str(game_id)), None)


# ------------------------------------------------------- migração
def normalize_config(cfg: dict) -> bool:
    """Migra e completa ``config.round5`` no lugar. Devolve ``True`` se algo mudou (para salvar)."""
    before = repr(sorted(cfg.items(), key=lambda kv: kv[0]))

    if not cfg.get("rotation_auto_migrated"):
        # Versões anteriores à 0.8.7 gravavam 0° como padrão, sem consultar o ângulo do painel.
        cfg["rotation"] = "auto"
        cfg["rotation_auto_migrated"] = True
    if "rotation_lcd" not in cfg:
        cfg["rotation_lcd"] = _angle(cfg.get("rotation", "auto"), allow_auto=True)
    set_lcd_rotation(cfg, cfg.get("rotation_lcd"))
    set_preview_rotation(cfg, cfg.get("rotation_preview", 0))

    media = cfg.get("media")
    cfg["media"] = [str(p) for p in media if str(p).strip()] if isinstance(media, list) else []
    cfg["game_media_enabled"] = bool(cfg.get("game_media_enabled", False))
    cfg["game_media"] = _normalize_game_media(cfg.get("game_media"))
    cfg["themes"] = _normalize_themes(cfg.get("themes"))
    cfg["active_theme"] = str(cfg.get("active_theme") or "")

    layout = cfg.get("layout")
    if not isinstance(layout, dict):
        layout = {}
    items = layout.get("items")
    if isinstance(items, list):
        layout["items"] = [w for w in (normalize_widget(i) for i in items) if w is not None]
    else:
        layout["items"] = default_widgets()
    cfg["layout"] = layout
    cfg["schema"] = SCHEMA_VERSION
    return repr(sorted(cfg.items(), key=lambda kv: kv[0])) != before
