"""Capas dos jogos: a arte vertical da Steam (baixada uma vez e guardada) ou uma imagem escolhida pela pessoa."""

from __future__ import annotations

import json
import logging
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen

from ..config import config_dir
from ..games import STEAM_APPS

log = logging.getLogger(__name__)

# id do jogo no Syntra -> id do app na Steam (LoL e Fortnite não estão na Steam: capa gerada)
# Fora da Steam: id do produto no catálogo público da Microsoft Store (arte vertical oficial)
MS_APPS = {"fortnite": "BT5P2X999VH2", "minecraft": "9NBLGGH2JHXJ", "roblox": "BQ1TN1T79V9K",
           "valorant": "9N1NLJK9SKRN", "lol": "9PB301R051CQ", "genshin": "9N7TFFRRZCC9"}
MS_CATALOG = "https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds={id}&market=BR&languages=pt-br"
GENERATED = {"chroma"}  # não é um jogo: arte própria
URLS = ("https://cdn.cloudflare.steamstatic.com/steam/apps/{id}/library_600x900.jpg",
        "https://cdn.cloudflare.steamstatic.com/steam/apps/{id}/header.jpg")
WIDE_URLS = ("https://cdn.cloudflare.steamstatic.com/steam/apps/{id}/capsule_616x353.jpg",
             "https://cdn.cloudflare.steamstatic.com/steam/apps/{id}/header.jpg")


def cache_dir() -> Path:
    d = config_dir() / "covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Covers(QObject):
    """Entrega a capa de cada jogo já reduzida; avisa por ``loaded`` quando uma fica pronta.

    Ler o arquivo, decodificar o JPG e reduzir a imagem acontecem fora da thread da interface: feito na hora
    de desenhar, uma capa chegando no meio da animação dos cards congelava a tela por ~200 ms.
    """

    loaded = Signal(str)

    def __init__(self, custom: dict, size: tuple[int, int] = (0, 0), wide: bool = False) -> None:
        super().__init__()
        self.wide = wide      # arte deitada (cards e destaque); sem ela, vale a vertical recortada
        self.custom = custom  # {id do jogo: caminho de uma imagem escolhida}
        self.size = size      # tamanho máximo útil (px); 0 = original
        self._images: dict[str, QImage] = {}
        self._busy: set[str] = set()
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="capa")

    def _file(self, gid: str) -> Path:
        return cache_dir() / (f"{gid}_wide.jpg" if self.wide else f"{gid}.jpg")

    def _key(self, gid: str) -> str:
        path = self.custom.get(gid)
        return f"custom:{path}" if path else gid

    def image(self, gid: str) -> QImage | None:
        """A capa pronta, ou ``None`` enquanto ela carrega em segundo plano (o card mostra a gerada)."""
        key = self._key(gid)
        with self._lock:
            img = self._images.get(key)
            if img is not None or key in self._busy:
                return None if img is None or img.isNull() else img
            self._busy.add(key)
        self._pool.submit(self._load, gid, key, self.custom.get(gid))
        return None

    def _shrink(self, img: QImage) -> QImage:
        w, h = self.size
        if img.isNull() or not w or (img.width() <= w and img.height() <= h):
            return img
        return img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)

    def _load(self, gid: str, key: str, path: str | None) -> None:
        try:
            img = QImage()
            if path and Path(path).exists():
                img = QImage(path)
            if img.isNull():
                f = self._file(gid)
                if not f.exists():
                    app = STEAM_APPS.get(gid) or MS_APPS.get(gid)
                    if app:
                        self._download(gid, app)
                if self.wide and not f.exists():
                    f = cache_dir() / f"{gid}.jpg"
                if f.exists():
                    img = QImage(str(f))
                elif gid in GENERATED:
                    img = generated_art(gid, self.size)
            img = self._shrink(img)
            with self._lock:
                self._images[key] = img  # nula = sem capa: não tenta de novo nesta sessão
        except Exception as exc:  # pragma: no cover - disco/rede
            log.debug("capa de %s: %s", gid, exc)
        finally:
            with self._lock:
                self._busy.discard(key)
        self.loaded.emit(gid)

    def release(self) -> None:
        """Solta as capas carregadas; a próxima vez que forem desenhadas voltam do disco."""
        with self._lock:
            self._images.clear()

    def set_custom(self, gid: str, path: str | None) -> None:
        if path:
            self.custom[gid] = path
        else:
            self.custom.pop(gid, None)
        self.loaded.emit(gid)

    def _download(self, gid: str, app) -> None:
        target = self._file(gid)
        for url in self._urls(gid, app):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "SyntraStudio"})
                with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - Steam / Microsoft Store
                    data = r.read()
                if len(data) > 1000 and not QImage.fromData(data).isNull():
                    target.write_bytes(data)
                    return
            except Exception as exc:
                log.debug("capa de %s em %s: %s", gid, url, exc)
        log.info("capa de %s indisponível; usando a gerada", gid)

    def _urls(self, gid: str, app):
        """Steam ou, para quem não está na Steam, a arte oficial da Microsoft Store."""
        if isinstance(app, int):
            for url in (WIDE_URLS if self.wide else URLS):
                yield url.format(id=app)
            return
        req = urllib.request.Request(MS_CATALOG.format(id=app), headers={"User-Agent": "SyntraStudio"})
        with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - catálogo público da Microsoft Store
            data = json.loads(r.read().decode("utf-8"))
        images = data["Products"][0]["LocalizedProperties"][0]["Images"]
        purposes = (("SuperHeroArt", "TitledHeroArt", "BrandedKeyArt") if self.wide
                    else ("Poster", "BrandedKeyArt", "BoxArt", "SuperHeroArt"))
        for purpose in purposes:
            for im in images:
                if im.get("ImagePurpose") == purpose and im.get("Uri"):
                    uri = im["Uri"]
                    yield ("https:" + uri if uri.startswith("//") else uri) + ("?w=920" if self.wide else "?w=600")


def generated_art(gid: str, size: tuple[int, int]) -> QImage:
    """Arte própria para o card que não é um jogo (ex.: "Outros jogos com Razer Chroma"): espectro de luz."""
    w, h = size if size[0] else (600, 900)
    img = QImage(w, h, QImage.Format_RGB32)
    g = QPainter(img)
    g.setRenderHint(QPainter.Antialiasing)
    grad = QLinearGradient(0, 0, w, h)
    for i, hue in enumerate((0.0, 0.16, 0.33, 0.5, 0.66, 0.83, 1.0)):
        grad.setColorAt(i / 6, QColor.fromHsvF(hue % 1.0, 0.9, 0.95))
    g.fillRect(0, 0, w, h, grad)
    g.fillRect(0, 0, w, h, QColor(0, 0, 0, 110))
    pen = QPen(QColor(255, 255, 255, 210), w * 0.035)
    g.setPen(pen)
    g.setBrush(Qt.NoBrush)
    for k in (0.34, 0.24, 0.14):  # anéis de luz
        r = w * k
        g.drawEllipse(QRectF(w / 2 - r, h * 0.42 - r, 2 * r, 2 * r))
    g.end()
    return img
