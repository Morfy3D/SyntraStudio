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
    return base / "prisma-rgb"


@dataclass
class DeviceSettings:
    mode: str = "static"           # id do efeito (software "sw:*" ou hardware "hw:*")
    colors: list[str] = field(default_factory=lambda: ["#00ffcc", "#ff00aa"])
    speed: float = 1.0
    brightness: float = 1.0
    direction: int = 1
    custom: list[str] = field(default_factory=list)  # cores por LED (modo "pintar")


@dataclass
class Config:
    sync_all: bool = False
    check_updates: bool = True
    skipped_version: str = ""
    nollie_led_counts: dict[str, list[int]] = field(default_factory=dict)
    devices: dict[str, DeviceSettings] = field(default_factory=dict)
    global_settings: DeviceSettings = field(default_factory=DeviceSettings)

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
            nollie_led_counts={k: [int(x) for x in v] for k, v in raw.get("nollie_led_counts", {}).items()},
            devices={k: ds(v) for k, v in raw.get("devices", {}).items()},
            global_settings=ds(raw.get("global_settings", {})),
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
