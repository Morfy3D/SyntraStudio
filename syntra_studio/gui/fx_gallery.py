"""Galeria de efeitos do Canvas: miniaturas animadas, separadas por tema."""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QVBoxLayout, QWidget

from .. import canvas_fx
from ..color import RGB
from .widgets import FlowLayout, label

TW, TH = 40, 22  # resolução da miniatura (ampliada com suavização)


def render_thumb(fx: canvas_fx.Fx, t: float, c1: RGB, c2: RGB, speed: float = 1.0) -> QImage:
    fn = fx.make(t, max(0.05, speed), c1, c2)
    img = QImage(TW, TH, QImage.Format_RGB32)
    for y in range(TH):
        for x in range(TW):
            c = fn((x + .5) / TW, (y + .5) / TH)
            img.setPixel(x, y, (255 << 24) | (c.r << 16) | (c.g << 8) | c.b)
    return img


class FxTile(QAbstractButton):
    """Miniatura de um efeito. Só anima quando está escolhida ou com o mouse em cima (economiza CPU)."""

    def __init__(self, gallery: "FxGallery", fx: canvas_fx.Fx) -> None:
        super().__init__()
        self.gallery, self.fx = gallery, fx
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(150, 104)
        self.setToolTip(fx.name + (" (usa as cores escolhidas)" if fx.colors else ""))
        self.setAccessibleName(f"Efeito {fx.name}")
        self._img: QImage | None = None
        self._hover = False

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(150, 104)

    @property
    def animated(self) -> bool:
        return self._hover or self.isChecked()

    def refresh(self, t: float | None = None) -> None:
        g = self.gallery
        self._img = render_thumb(self.fx, 3.7 if t is None else t, g.c1, g.c2, g.speed)
        self.update()

    def enterEvent(self, ev) -> None:  # noqa: N802
        self._hover = True
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self._hover = False
        self.refresh()
        super().leaveEvent(ev)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        if self._img is None:
            self.refresh()
        p = self.gallery.palette_()
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(1, 1, self.width() - 2, 78)
        clip = QPainterPath()
        clip.addRoundedRect(r, 10, 10)
        g.save()
        g.setClipPath(clip)
        g.drawImage(r, self._img)
        g.restore()
        if self.isChecked():
            edge = QLinearGradient(r.topLeft(), r.bottomRight())
            edge.setColorAt(0, QColor(p.accent))
            edge.setColorAt(1, QColor(p.amber))
            g.setPen(QPen(edge, 2.5))
        else:
            g.setPen(QPen(QColor(p.accent if self._hover else p.line), 1.2))
        g.setBrush(Qt.NoBrush)
        g.drawRoundedRect(r, 10, 10)
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold if self.isChecked() else QFont.Normal)
        g.setFont(f)
        g.setPen(QColor(p.text if self.isChecked() else p.muted))
        g.drawText(QRectF(2, 82, self.width() - 4, 20), Qt.AlignLeft | Qt.AlignVCenter, self.fx.name)
        g.end()


class FxGallery(QWidget):
    """Todos os efeitos por tema; ``chosen`` avisa o id escolhido."""

    chosen = Signal(str)

    def __init__(self, palette_provider, current: str, c1: RGB, c2: RGB, speed: float = 1.0) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.palette_ = palette_provider
        self.c1, self.c2, self.speed = c1, c2, speed
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.tiles: dict[str, FxTile] = {}
        for group in canvas_fx.GROUPS:
            fxs = [e for e in canvas_fx.EFFECTS if e.group == group]
            if not fxs:
                continue
            lay.addWidget(label(group, "field"))
            flow = FlowLayout(10)
            box = QWidget()
            box.setObjectName("clear")
            box.setLayout(flow)
            for fx in fxs:
                tile = FxTile(self, fx)
                tile.clicked.connect(lambda _=False, i=fx.id: self.select(i, emit=True))
                flow.addWidget(tile)
                self.tiles[fx.id] = tile
            lay.addWidget(box)
        self.select(current)
        self._t0 = time.monotonic()

    def select(self, fx_id: str, emit: bool = False) -> None:
        for i, tile in self.tiles.items():
            tile.setChecked(i == fx_id)
        if emit:
            self.chosen.emit(fx_id)

    def set_colors(self, c1: RGB, c2: RGB, speed: float) -> None:
        self.c1, self.c2, self.speed = c1, c2, speed
        for tile in self.tiles.values():
            if tile.fx.colors:
                tile.refresh()

    def tick(self) -> None:
        """Anima só a escolhida e a que está com o mouse em cima."""
        if not self.isVisible():
            return
        t = time.monotonic() - self._t0
        for tile in self.tiles.values():
            if tile.animated:
                tile.refresh(t)
