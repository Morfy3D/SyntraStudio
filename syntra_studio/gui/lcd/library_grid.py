"""Grade de miniaturas da biblioteca de mídia do ROUND5.

- ``media_kind``/``display_name``: tipo (imagem, GIF, vídeo) e nome sem o prefixo ``<10 hex>_`` que o Syntra
  acrescenta ao copiar o arquivo para a biblioteca.
- ``ThumbnailLoader``: decodifica as miniaturas fora da thread da interface (imagem grande não trava a
  animação da página) e guarda o resultado em cache.
- ``MediaTileDelegate``: desenha cada cartão (miniatura, selo do tipo e nome) com as cores da paleta do tema.
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QImage, QImageReader, QPainter, QPainterPath, QPalette, QPen, QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate

VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"})
THUMB_PX = 256                      # lado da miniatura guardada (nítida em telas de alta densidade)
TILE_SIZE = QSize(176, 208)         # cartão completo na grade
KIND_ROLE = Qt.UserRole + 1         # "image" | "gif" | "video"
MISSING_ROLE = Qt.UserRole + 2      # True quando o arquivo sumiu

KIND_LABEL = {"image": "IMAGEM", "gif": "GIF", "video": "VÍDEO"}
_KIND_COLOR = {"gif": "#B14DFF", "video": "#FFB020"}   # imagem usa o destaque do tema
_MISSING_COLOR = "#FF5D5D"
_PREFIX = re.compile(r"^[0-9a-f]{10}_")


def media_kind(path) -> str:
    suffix = Path(str(path)).suffix.lower()
    if suffix == ".gif":
        return "gif"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    return "image"


def display_name(path) -> str:
    stem = Path(str(path)).stem
    return _PREFIX.sub("", stem) or stem


def load_thumbnail(path: str) -> QImage:
    """Primeiro quadro, recortado em quadrado ``THUMB_PX``; imagem nula se o arquivo não abre."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and size.width() > 0 and size.height() > 0:
        target = size.scaled(THUMB_PX, THUMB_PX, Qt.KeepAspectRatioByExpanding)
        if target.width() < size.width():   # só reduz; nunca amplia miniatura pequena
            reader.setScaledSize(target)
    image = reader.read()
    if image.isNull():
        return QImage()
    side = min(image.width(), image.height())
    cropped = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
    return cropped.convertToFormat(QImage.Format_ARGB32_Premultiplied)


class _ThumbSignals(QObject):
    ready = Signal(str, QImage)


class _ThumbJob(QRunnable):
    def __init__(self, path: str, signals: _ThumbSignals) -> None:
        super().__init__()
        self.path = path
        self.signals = signals

    def run(self) -> None:
        try:
            image = load_thumbnail(self.path)
        except Exception:   # arquivo corrompido nunca derruba a biblioteca
            image = QImage()
        try:
            self.signals.ready.emit(self.path, image)
        except RuntimeError:   # a página foi fechada enquanto decodificava
            pass


class ThumbnailLoader(QObject):
    """Cache de miniaturas decodificadas em segundo plano (duas threads no máximo)."""

    loaded = Signal(str, QPixmap)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._signals = _ThumbSignals(self)
        self._signals.ready.connect(self._on_ready)
        self._cache: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._failed: set[str] = set()

    def get(self, path: str) -> QPixmap | None:
        return self._cache.get(path)

    def request(self, path: str) -> None:
        if path in self._cache or path in self._pending or path in self._failed:
            return
        self._pending.add(path)
        self._pool.start(_ThumbJob(path, self._signals))

    def forget(self, path: str) -> None:
        self._cache.pop(path, None)
        self._failed.discard(path)

    def wait(self, msecs: int = 3000) -> None:
        self._pool.waitForDone(msecs)

    def _on_ready(self, path: str, image: QImage) -> None:
        self._pending.discard(path)
        if image.isNull():
            self._failed.add(path)
            return
        pixmap = QPixmap.fromImage(image)
        self._cache[path] = pixmap
        self.loaded.emit(path, pixmap)


class MediaTileDelegate(QStyledItemDelegate):
    """Cartão de mídia: miniatura quadrada, selo do tipo no canto e nome embaixo."""

    PAD = 8

    def sizeHint(self, option, index) -> QSize:
        return TILE_SIZE

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        pal = QApplication.palette()   # a lista é transparente via QSS: option.palette perderia as cores do tema
        accent, base, text = pal.color(QPalette.Highlight), pal.color(QPalette.Base), pal.color(QPalette.Text)
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        missing = bool(index.data(MISSING_ROLE))
        kind = str(index.data(KIND_ROLE) or "image")

        card = QRectF(option.rect).adjusted(3, 3, -3, -3)
        path = QPainterPath()
        path.addRoundedRect(card, 12, 12)
        painter.fillPath(path, base)
        if selected:
            tint = QColor(accent)
            tint.setAlpha(40)
            painter.fillPath(path, tint)
            pen = QPen(accent, 2)
        elif hover:
            hov = QColor(accent)
            hov.setAlpha(150)
            pen = QPen(hov, 1.2)
        else:
            edge = QColor(text)
            edge.setAlpha(38)
            pen = QPen(edge, 1)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        if missing:
            painter.setOpacity(0.6)
        side = card.width() - 2 * self.PAD
        thumb = QRectF(card.left() + self.PAD, card.top() + self.PAD, side, side)
        clip = QPainterPath()
        clip.addRoundedRect(thumb, 8, 8)
        painter.save()
        painter.setClipPath(clip)
        pixmap = index.data(Qt.DecorationRole)
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            painter.drawPixmap(thumb.toRect(), pixmap)
        else:
            shade = QColor(base)
            shade = shade.darker(135) if base.lightness() > 60 else shade.lighter(125)
            painter.fillRect(thumb, shade)
        painter.restore()

        if kind == "video" and not missing:
            self._play_glyph(painter, thumb)
        if missing:
            painter.setPen(pal.color(QPalette.PlaceholderText))
            font = QFont(option.font)
            font.setPixelSize(12)
            painter.setFont(font)
            painter.drawText(thumb, Qt.AlignCenter, "Arquivo\nindisponível")
        painter.setOpacity(1.0)

        label, color = (KIND_LABEL.get(kind, "MÍDIA"), QColor(_KIND_COLOR.get(kind, accent.name())))
        if missing:
            label, color = "AUSENTE", QColor(_MISSING_COLOR)
        self._badge(painter, option, QPointF(thumb.left() + 6, thumb.top() + 6), label, color)

        name_rect = QRectF(card.left() + self.PAD, thumb.bottom() + 8, side, card.bottom() - thumb.bottom() - 12)
        font = QFont(option.font)
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(pal.color(QPalette.Text) if not missing else pal.color(QPalette.PlaceholderText))
        name = str(index.data(Qt.DisplayRole) or "")
        painter.drawText(name_rect, Qt.AlignLeft | Qt.AlignVCenter,
                         QFontMetrics(font).elidedText(name, Qt.ElideMiddle, int(name_rect.width())))
        painter.restore()

    @staticmethod
    def _badge(painter: QPainter, option, origin: QPointF, label: str, color: QColor) -> None:
        font = QFont(option.font)
        font.setPixelSize(10)
        font.setBold(True)
        font.setLetterSpacing(QFont.AbsoluteSpacing, 0.6)
        painter.setFont(font)
        width = QFontMetrics(font).horizontalAdvance(label) + 14
        pill = QRectF(origin.x(), origin.y(), width, 18)
        painter.setPen(Qt.NoPen)
        fill = QColor(color)
        fill.setAlpha(235)
        painter.setBrush(fill)
        painter.drawRoundedRect(pill, 9, 9)
        painter.setPen(QColor("#05080D") if color.lightness() > 120 else QColor("#FFFFFF"))
        painter.drawText(pill, Qt.AlignCenter, label)

    @staticmethod
    def _play_glyph(painter: QPainter, area: QRectF) -> None:
        radius = min(area.width(), area.height()) * 0.17
        center = area.center()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 140))
        painter.drawEllipse(center, radius, radius)
        painter.setBrush(QColor(255, 255, 255, 235))
        r = radius * 0.5
        painter.drawPolygon(QPolygonF([
            QPointF(center.x() - r * 0.6, center.y() - r),
            QPointF(center.x() - r * 0.6, center.y() + r),
            QPointF(center.x() + r, center.y()),
        ]))
