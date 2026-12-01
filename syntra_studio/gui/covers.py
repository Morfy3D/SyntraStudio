"""Capas dos jogos: a arte vertical da Steam (baixada uma vez e guardada) ou uma imagem escolhida pela pessoa."""

from __future__ import annotations

import logging
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from ..config import config_dir

log = logging.getLogger(__name__)

# id do jogo no Syntra -> id do app na Steam (LoL e Fortnite não estão na Steam: capa gerada)
STEAM_APPS = {"cs2": 730, "dota2": 570, "apex": 1172470, "r6": 359550, "cyberpunk": 1091500,
              "diablo4": 2344520, "overwatch": 2357570, "cod": 1938090, "tlou1": 1888930, "tlou2": 2531310}
URLS = ("https://cdn.cloudflare.steamstatic.com/steam/apps/{id}/library_600x900.jpg",
        "https://cdn.cloudflare.steamstatic.com/steam/apps/{id}/header.jpg")


def cache_dir() -> Path:
    d = config_dir() / "covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Covers(QObject):
    """Entrega a capa de cada jogo; avisa por ``loaded`` quando uma termina de baixar."""

    loaded = Signal(str)

    def __init__(self, custom: dict) -> None:
        super().__init__()
        self.custom = custom  # {id do jogo: caminho de uma imagem escolhida}
        self._images: dict[str, QImage] = {}
        self._busy: set[str] = set()

    def image(self, gid: str) -> QImage | None:
        path = self.custom.get(gid)
        if path and Path(path).exists():
            key = f"custom:{path}"
            if key not in self._images:
                self._images[key] = QImage(path)
            img = self._images[key]
            if not img.isNull():
                return img
        img = self._images.get(gid)
        if img is not None:
            return img
        f = cache_dir() / f"{gid}.jpg"
        if f.exists():
            img = QImage(str(f))
            if not img.isNull():
                self._images[gid] = img
                return img
        self._fetch(gid)
        return None

    def set_custom(self, gid: str, path: str | None) -> None:
        if path:
            self.custom[gid] = path
        else:
            self.custom.pop(gid, None)
        self.loaded.emit(gid)

    def _fetch(self, gid: str) -> None:
        app = STEAM_APPS.get(gid)
        if not app or gid in self._busy:
            return
        self._busy.add(gid)
        threading.Thread(target=self._download, args=(gid, app), name=f"capa-{gid}", daemon=True).start()

    def _download(self, gid: str, app: int) -> None:
        target = cache_dir() / f"{gid}.jpg"
        for url in URLS:
            try:
                req = urllib.request.Request(url.format(id=app), headers={"User-Agent": "SyntraStudio"})
                with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - endereço fixo da Steam
                    data = r.read()
                if len(data) > 1000 and not QImage.fromData(data).isNull():
                    target.write_bytes(data)
                    self.loaded.emit(gid)
                    return
            except Exception as exc:
                log.debug("capa de %s em %s: %s", gid, url, exc)
        log.info("capa de %s indisponível; usando a gerada", gid)
