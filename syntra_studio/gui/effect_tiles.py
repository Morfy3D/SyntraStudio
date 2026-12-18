"""Blocos de efeito (ícone + nome), o resumo animado de "Todos" e a barra de cores da tela de Iluminação."""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QGridLayout, QSizePolicy, QWidget

from . import art, effect_thumbs, glass
from .widgets import FlowLayout, ThemedWidget, icon_pixmap, paint_light

# efeito -> (ícone, cor do ícone)
CYAN, VIOLET = "#38C8FF", "#B46BFF"
ICONS = {
    "off": ("power_off", VIOLET), "static": ("ring", CYAN), "breathing": ("wave", VIOLET),
    "gradient": ("gradient", VIOLET), "rainbow": ("rainbow", CYAN), "spectrum": ("cycle", CYAN),
    "color_wave": ("wave", CYAN), "starlight": ("sparkles", VIOLET), "canvas": ("image", CYAN),
    "custom": ("brush", VIOLET), "fx:screen": ("monitor", CYAN), "fx:media": ("play", VIOLET),
    "fx:cyber_rain": ("rain", CYAN), "fx:hyperspace": ("meteor", VIOLET), "fx:matrix": ("matrix", CYAN),
    "fx:fireplace": ("flame", VIOLET), "fx:arctic": ("snow", CYAN), "fx:aurora": ("sparkles", CYAN),
    # efeitos nativos do mouse (rascunho em ``mouse_model``)
    "m:steady": ("ring", CYAN), "m:breathing": ("wave", VIOLET), "m:neon": ("rainbow", CYAN),
    "m:streaming": ("color_wave", CYAN), "m:off": ("power_off", VIOLET),
}


class EffectTile(QAbstractButton, ThemedWidget):
    def __init__(self, key: str, text: str, width: int = 0) -> None:
        super().__init__()
        self.key = key
        self.icon_name, self.tone = ICONS.get(key, ("sparkles", VIOLET))
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(text)
        self.setToolTip(text)
        self._w = width or 104
        self._thumb: QImage | None = None  # miniatura do efeito (feita só quando o bloco aparece)
        self._has_thumb = effect_thumbs.has_thumb(key)
        self._clock = QTimer(self)
        self._clock.setInterval(90)
        self._clock.timeout.connect(self._advance)
        self._t0 = time.monotonic()
        h = 96 if self._has_thumb else 80
        if width:
            self.setFixedSize(width, h - 6 if not self._has_thumb else h)
        else:
            self.setFixedHeight(h)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._w, self.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(78, self.height())

    # a miniatura só anima com o mouse em cima ou quando o efeito está escolhido (economiza CPU)
    def _animated(self) -> bool:
        return self._has_thumb and self.isVisible() and (self.isChecked() or self.underMouse())

    def _sync_clock(self) -> None:
        if self._animated():
            if not self._clock.isActive():
                self._clock.start()
        else:
            self._clock.stop()

    def _advance(self) -> None:
        if not self._animated():
            self._clock.stop()
            return
        self._thumb = effect_thumbs.render(self.key, 3.7 + (time.monotonic() - self._t0))
        self.update()

    def nextCheckState(self) -> None:  # noqa: N802
        super().nextCheckState()
        self._sync_clock()

    def setChecked(self, on: bool) -> None:  # noqa: N802
        super().setChecked(on)
        self._sync_clock()

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self._sync_clock()

    def hideEvent(self, ev) -> None:  # noqa: N802
        self._clock.stop()
        super().hideEvent(ev)

    def enterEvent(self, ev) -> None:  # noqa: N802
        self._sync_clock()
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:  # noqa: N802
        if not self.isChecked():
            self._thumb = None
        self._sync_clock()
        self.update()
        super().leaveEvent(ev)

    def _paint_thumb(self, g: QPainter, r: QRectF) -> None:
        if self._thumb is None:
            self._thumb = effect_thumbs.render(self.key)
        if self._thumb is None:
            return
        box = QRectF(r.left() + 5, r.top() + 5, r.width() - 10, r.height() - 33)
        clip = QPainterPath()
        clip.addRoundedRect(box, 8, 8)
        g.save()
        g.setClipPath(clip)
        g.setRenderHint(QPainter.SmoothPixmapTransform)
        g.drawImage(box, self._thumb)
        shade = QLinearGradient(box.topLeft(), box.bottomLeft())  # brilho de vidro por cima
        shade.setColorAt(0, QColor(255, 255, 255, 46))
        shade.setColorAt(.5, QColor(255, 255, 255, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 40))
        g.fillRect(box, shade)
        g.restore()
        g.setBrush(Qt.NoBrush)
        g.setPen(QPen(QColor(255, 255, 255, 40), 1))
        g.drawRoundedRect(box, 8, 8)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            g.setOpacity(.45)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        on = self.isChecked()
        glass.panel(g, r, p, 11, selected=on or self.underMouse() or self.hasFocus())
        color = (p.accent if self.tone == CYAN else p.amber) if p.flat else self.tone
        if self._has_thumb:
            self._paint_thumb(g, r)
        else:
            g.drawPixmap(QPointF(r.center().x() - 13, r.top() + r.height() * .16),
                         icon_pixmap(self.icon_name, color, 26))
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        g.setFont(f)
        g.setPen(QColor(p.text))
        room = int(r.width() - 8)
        g.drawText(QRectF(r.left() + 4, r.bottom() - 26, room, 20), Qt.AlignCenter,
                   g.fontMetrics().elidedText(self.text(), Qt.ElideRight, room))
        g.end()


class EffectTiles(QWidget):
    """Mesma interface do ``ChipGroup`` (``changed``/``set_value``), desenhada como blocos.

    ``columns`` > 0 monta uma grade que ocupa a largura; 0 quebra linha conforme o espaço.
    """

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], columns: int = 0) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, EffectTile] = {}
        if columns:
            lay = QGridLayout(self)
            lay.setSpacing(4)
        else:
            lay = FlowLayout(2)
            self.setLayout(lay)
        lay.setContentsMargins(0, 0, 0, 0)
        for i, (key, text) in enumerate(options):
            tile = EffectTile(key, text, 0 if columns else 104)
            tile.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(tile)
            self.buttons[key] = tile
            if columns:
                lay.addWidget(tile, i // columns, i % columns)
            else:
                lay.addWidget(tile)
        if columns:
            for c in range(columns):
                lay.setColumnStretch(c, 1)
        else:
            policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
            policy.setHeightForWidth(True)
            self.setSizePolicy(policy)

    def set_value(self, value: str | None) -> None:
        self.group.setExclusive(False)
        for key, tile in self.buttons.items():
            tile.setChecked(key == value)
        self.group.setExclusive(True)


class SyncPreview(QWidget, ThemedWidget):
    """Resumo animado de "Todos": o anel com as cores ao vivo, o efeito e quantos aparelhos o seguem."""

    def __init__(self, moving) -> None:
        super().__init__()
        self.moving = moving  # função: False com "reduzir animações"
        self.colors: list = []
        self.title = ""
        self.count = 0
        self.setFixedHeight(132)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self._step)

    def set_info(self, title: str, count: int) -> None:
        if (title, count) != (self.title, self.count):
            self.title, self.count = title, count
            self.setAccessibleName(f"{title}: {self._note()}")
            self.update()

    def set_colors(self, colors: list) -> None:
        if colors != self.colors:
            self.colors = colors
            self.update()

    def _note(self) -> str:
        if not self.count:
            return "Nenhum aparelho está seguindo este efeito"
        return "1 aparelho seguindo" if self.count == 1 else f"{self.count} aparelhos seguindo"

    def _step(self) -> None:
        win = self.window()
        if win.isMinimized():
            return
        interval = 40 if win.isActiveWindow() else 125  # fora de foco, anima mais devagar
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        self.update()

    def showEvent(self, ev) -> None:  # noqa: N802
        if self.moving():
            self.timer.start()
        super().showEvent(ev)

    def hideEvent(self, ev) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(ev)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        glass.panel(g, r, p, 14)
        ring = QRectF(r.left() + 20, r.center().y() - 48, 96, 96)
        art.draw_ring(g, ring, self.colors, (time.monotonic() * .35) % 1.0 if self.moving() else None)
        g.drawPixmap(QPointF(ring.center().x() - 14, ring.center().y() - 14), icon_pixmap("syntra", p.accent, 28))
        x = ring.right() + 26
        room = r.right() - x - 22
        f = QFont(self.font())
        f.setPixelSize(21)
        f.setWeight(QFont.Bold)
        g.setFont(f)
        g.setPen(QColor(p.text))
        g.drawText(QRectF(x, r.center().y() - 40, room, 28), Qt.AlignVCenter | Qt.AlignLeft,
                   g.fontMetrics().elidedText(self.title, Qt.ElideRight, int(room)))
        f.setPixelSize(13)
        f.setWeight(QFont.Normal)
        g.setFont(f)
        g.setPen(QColor(p.muted))
        g.drawText(QRectF(x, r.center().y() - 10, room, 20), Qt.AlignVCenter | Qt.AlignLeft, self._note())
        paint_light(g, QRectF(x, r.center().y() + 22, room, 12), self.colors, p)
        g.end()


class HueStrip(QWidget, ThemedWidget):
    """Barra de matiz: clicar ou arrastar escolhe a cor principal."""

    picking = Signal(str)
    picked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.color = QColor("#00ffcc")
        self.setFixedHeight(30)
        self.setMinimumWidth(180)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Matiz da cor principal (setas mudam)")

    def set_color(self, color: str) -> None:
        self.color = QColor(color)
        self.update()

    def _at(self, x: float) -> str:
        hue = max(0.0, min(.999, (x - 12) / max(1, self.width() - 24)))
        return QColor.fromHsvF(hue, 1.0, 1.0).name()

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.set_color(self._at(ev.position().x()))
            self.picking.emit(self.color.name())

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if ev.buttons() & Qt.LeftButton:
            self.set_color(self._at(ev.position().x()))
            self.picking.emit(self.color.name())

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.picked.emit(self.color.name())

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        step = {Qt.Key_Left: -8, Qt.Key_Right: 8}.get(ev.key())
        if step is None:
            super().keyPressEvent(ev)
            return
        hue = (max(0, self.color.hsvHue()) + step) % 360
        self.set_color(QColor.fromHsv(hue, 255, 255).name())
        self.picked.emit(self.color.name())

    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 3, -2, -3)
        grad = QLinearGradient(r.left() + 10, 0, r.right() - 10, 0)
        for i in range(13):
            grad.setColorAt(i / 12, QColor.fromHsvF((i / 12) % 1.0, 1.0, 1.0))
        g.setPen(Qt.NoPen)
        g.setBrush(grad)
        g.drawRoundedRect(r, 9, 9)
        x = 12 + max(0.0, self.color.hsvHueF()) * (self.width() - 24)
        g.setBrush(Qt.NoBrush)
        g.setPen(QPen(QColor("#FFFFFF"), 2.4))
        g.drawEllipse(QPointF(x, r.center().y()), 10, 10)
        g.end()


SWATCHES = ("#ff1744", "#ff8a00", "#ffe600", "#00e63c", "#00e5ff", "#1e5bff", "#9c1bff", "#ffffff")


class Swatch(QAbstractButton, ThemedWidget):
    def __init__(self, color: str) -> None:
        super().__init__()
        self.color = color
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(f"Cor {color}")
        self.setToolTip(color.upper())

    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        hot = self.underMouse() or self.hasFocus()
        g.setPen(QPen(QColor("#FFFFFF") if hot else glass.alpha("#8C9BFF", .35), 1.6 if hot else 1))
        g.setBrush(QColor(self.color))
        g.drawRoundedRect(r, 7, 7)
        g.end()
