"""Operações de quadro do LCD ROUND5 sem widgets: recorte, rotação e compressão JPEG."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QTransform

# Qualidade JPEG inicial por modo de renderização (round5.RENDER_MODES).
PREFERRED_QUALITY = {"highPerformance": 74, "balanced": 84, "highQuality": 92}
RESET_QUALITY = {"highPerformance": 74, "balanced": 82, "highQuality": 90}


def cover_crop(image: QImage, width: int, height: int) -> QImage:
    """Escala preenchendo o painel (como ``object-fit: cover``) e recorta o centro."""
    if image.isNull() or width <= 0 or height <= 0:
        return image
    scaled = image.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.FastTransformation)
    left = max(0, (scaled.width() - width) // 2)
    top = max(0, (scaled.height() - height) // 2)
    return scaled.copy(left, top, width, height)


def rotate_frame(image: QImage, angle: int, width: int | None = None, height: int | None = None) -> QImage:
    """Gira o quadro inteiro e mantém o tamanho ``width × height`` (padrão: o da imagem)."""
    if image.isNull() or not angle:
        return image
    rotated = image.transformed(QTransform().rotate(angle), Qt.FastTransformation)
    width = width or image.width()
    height = height or image.height()
    if rotated.width() == width and rotated.height() == height:
        return rotated
    # Mantém o tamanho do framebuffer mesmo em painéis retangulares com rotação.
    return cover_crop(rotated, width, height)


def rotate_preview(image: QImage, angle: int) -> QImage:
    """Gira só a prévia mostrada no app: sem recorte, trocando largura/altura em 90°/270°."""
    if image.isNull() or not angle % 360:
        return image
    return image.transformed(QTransform().rotate(angle), Qt.FastTransformation)


def _save_jpeg(image: QImage, quality: int) -> bytes | None:
    array = QByteArray()
    buffer = QBuffer(array)
    if not buffer.open(QIODevice.WriteOnly):
        return None
    ok = image.save(buffer, "JPEG", quality)
    buffer.close()
    return bytes(array) if ok else None


class JpegEncoder:
    """Compressão adaptativa com poucas tentativas para não travar o decoder de vídeo.

    Guarda a última qualidade que coube no limite do firmware e sobe de volta aos poucos quando há folga.
    """

    def __init__(self, quality: int = 82) -> None:
        self.quality = quality

    def reset(self, mode: str) -> None:
        self.quality = RESET_QUALITY.get(mode, 82)

    def encode(self, image: QImage, max_bytes: int, mode: str) -> bytes | None:
        if image.isNull() or max_bytes <= 0:
            return None
        preferred = PREFERRED_QUALITY.get(mode, 84)
        start = min(preferred, max(48, self.quality))
        qualities: list[int] = []
        for quality in (start, start - 12, start - 24, start - 36):
            quality = max(42, quality)
            if quality not in qualities:
                qualities.append(quality)
        for quality in qualities:
            data = _save_jpeg(image, quality)
            if data is None:
                return None
            if len(data) <= max_bytes:
                # Sobe gradualmente de volta quando há folga, evitando oscilações bruscas.
                self.quality = min(preferred, quality + (3 if len(data) < max_bytes * 0.72 else 0))
                return data
        # Uma única redução de dimensão é melhor que dezenas de recompressões por quadro.
        reduced = image.scaled(
            max(1, int(image.width() * 0.88)),
            max(1, int(image.height() * 0.88)),
            Qt.IgnoreAspectRatio,
            Qt.FastTransformation,
        )
        data = _save_jpeg(reduced, 48)
        if data is not None and len(data) <= max_bytes:
            self.quality = 54
            return data
        self.quality = 50
        return None
