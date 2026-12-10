"""Configuração persistente (JSON na pasta de configuração do usuário)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    new, old = base / "syntra-studio", base / "prisma-rgb"
    if not new.exists() and old.is_dir():  # versões até a 0.5.4 usavam o nome antigo: leva tudo junto
        try:
            old.rename(new)
        except OSError:
            import shutil

            shutil.copytree(old, new, dirs_exist_ok=True, ignore_dangling_symlinks=True)
    return new


@dataclass
class DeviceSettings:
    mode: str = "static"           # id do efeito (software "sw:*" ou hardware "hw:*")
    colors: list[str] = field(default_factory=lambda: ["#00ffcc", "#ff00aa"])
    speed: float = 1.0
    brightness: float = 1.0
    direction: int = 1
    custom: list[str] = field(default_factory=list)  # cores por LED (modo "pintar")
    # Redragon Ucal: as 7 cores do efeito nativo (como no software do fabricante) e qual delas usar (7 = multicolor)
    palette: list[str] = field(default_factory=list)
    color_slot: int = 0
    # Saídas com efeito próprio: índice da zona -> {"mode", "colors", "speed", "brightness"}.
    # Zonas fora daqui seguem o efeito do dispositivo.
    zones: dict[str, dict] = field(default_factory=dict)
    # True: o Syntra Studio para de enviar cores; o dispositivo fica com o software do fabricante
    released: bool = False
    # Camadas por cima do efeito (teclado): [{"type": "reactive"|"ripple", "color": "#fff", "duration": 0.6}]
    layers: list[dict] = field(default_factory=list)


@dataclass
class Config:
    sync_all: bool = False
    check_updates: bool = True
    skipped_version: str = ""
    # LEDs por zona/porta de dispositivos configuráveis (portas da Nollie, headers ARGB)
    zone_sizes: dict[str, list[int]] = field(default_factory=dict)
    # OpenRGB embutido: reconhece os dispositivos que o OpenRGB suporta
    openrgb_enabled: bool = True
    devices: dict[str, DeviceSettings] = field(default_factory=dict)
    global_settings: DeviceSettings = field(default_factory=DeviceSettings)
    # Fans: {"failsafe_temp": 85, "controls": {id do controle: {"mode", "fixed", "curve", "source", "name", "floor"}}}
    fans: dict = field(default_factory=dict)
    # Fontes selecionadas para os indicadores físicos do display Isengard.
    isengard: dict = field(default_factory=dict)
    # ROUND5: configurações locais do display, biblioteca de mídia e sensores.
    round5: dict = field(default_factory=dict)
    # Canvas: {"source": "wave|plasma|spin|ripple|media|screen|game", "media": arquivo, "layout": {dispositivo: {zona: retângulo}}}
    canvas: dict = field(default_factory=dict)
    # Jogos: {"enabled": {id do jogo: bool}, "profiles": {id do jogo: id do perfil}}
    games: dict = field(default_factory=dict)
    # Overlay de desempenho: {"enabled", "position", "scale", "background", "opacity", "items", "hotkey"}
    overlay: dict = field(default_factory=dict)
    # Aparelhos Corsair pelo iCUE SDK (o iCUE fica aberto e é quem fala com eles)
    icue_enabled: bool = False
    # Ordem das saídas trocada pela pessoa (ex.: pentes de memória): {dispositivo: [índices originais]}
    zone_order: dict[str, list[int]] = field(default_factory=dict)
    # Redragon Ucal Pro direto por USB (experimental) e o mapa tecla -> slot HID calibrado pela pessoa
    ucal_enabled: bool = False
    ucal_map: dict[str, int] = field(default_factory=dict)
    # Calibração de cor de cada aparelho: {dispositivo: [vermelho, verde, azul]} de 0 a 1. É do hardware, não do
    # efeito: perfis, "Todos" e "Restaurar padrões" não mexem
    calibration: dict[str, list[float]] = field(default_factory=dict)
    # Teclado genérico: {"macros": [{"id", "name", "combo", "kind", "value", "delay_ms", "enabled"}],
    # "autoclick": {"enabled", "combo", "interval_ms", "button"}} (ver ``keyboard_model``)
    keyboard: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or config_dir() / "config.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = DeviceSettings.__dataclass_fields__
        def ds(d: dict) -> DeviceSettings:
            return DeviceSettings(**{k: v for k, v in d.items() if k in known})
        return cls(
            sync_all=bool(raw.get("sync_all", False)),
            check_updates=bool(raw.get("check_updates", True)),
            skipped_version=str(raw.get("skipped_version", "")),
            zone_sizes={k: [int(x) for x in v]
                        for k, v in {**raw.get("nollie_led_counts", {}), **raw.get("zone_sizes", {})}.items()},
            openrgb_enabled=bool(raw.get("openrgb_enabled", True)),
            devices={k: ds(v) for k, v in raw.get("devices", {}).items()},
            global_settings=ds(raw.get("global_settings", {})),
            fans=raw.get("fans") if isinstance(raw.get("fans"), dict) else {},
            isengard=raw.get("isengard") if isinstance(raw.get("isengard"), dict) else {},
            round5=raw.get("round5") if isinstance(raw.get("round5"), dict) else {},
            canvas=raw.get("canvas") if isinstance(raw.get("canvas"), dict) else {},
            games=raw.get("games") if isinstance(raw.get("games"), dict) else {},
            overlay=raw.get("overlay") if isinstance(raw.get("overlay"), dict) else {},
            keyboard=raw.get("keyboard") if isinstance(raw.get("keyboard"), dict) else {},
            icue_enabled=bool(raw.get("icue_enabled", False)),
            zone_order={k: [int(x) for x in v] for k, v in (raw.get("zone_order") or {}).items()
                        if isinstance(v, list)},
            ucal_enabled=bool(raw.get("ucal_enabled", False)),
            ucal_map={str(k): int(v) for k, v in (raw.get("ucal_map") or {}).items() if isinstance(v, int)},
            calibration={str(k): [max(0.0, min(1.0, float(x))) for x in v]
                         for k, v in (raw.get("calibration") or {}).items()
                         if isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v)},
        )

    def save(self, path: Path | None = None) -> None:
        path = path or config_dir() / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)

    def settings_for(self, device_id: str) -> DeviceSettings:
        if self.sync_all:
            return self.global_settings
        return self.devices.setdefault(device_id, DeviceSettings())
