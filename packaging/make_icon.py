"""Gera syntra_studio/assets/icon.png e packaging/windows/icon.ico (rodar uma vez)."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

ROOT = Path(__file__).resolve().parent.parent
app = QGuiApplication(sys.argv)
S = 512
img = QImage(S, S, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing)

# fundo
bg = QPainterPath()
bg.addRoundedRect(QRectF(16, 16, S - 32, S - 32), 110, 110)
p.fillPath(bg, QColor("#1a1a26"))

# gema hexagonal com gradiente cônico RGB
import math
from PySide6.QtGui import QConicalGradient

cx, cy, r = S / 2, S / 2, 170
hexagon = QPainterPath()
for i in range(6):
    a = math.radians(60 * i - 90)
    pt = QPointF(cx + r * math.cos(a), cy + r * math.sin(a))
    hexagon.moveTo(pt) if i == 0 else hexagon.lineTo(pt)
hexagon.closeSubpath()
cone = QConicalGradient(cx, cy, 90)
for i, c in enumerate(["#ff3b5c", "#ff9f1c", "#ffe14d", "#3ddc84", "#2ec5ff", "#7c5cff", "#ff3b5c"]):
    cone.setColorAt(i / 6, QColor(c))
p.fillPath(hexagon, cone)

# faceta central escura (dá a ideia de lapidação)
inner = QPainterPath()
ri = 88
for i in range(6):
    a = math.radians(60 * i - 90)
    pt = QPointF(cx + ri * math.cos(a), cy + ri * math.sin(a))
    inner.moveTo(pt) if i == 0 else inner.lineTo(pt)
inner.closeSubpath()
p.fillPath(inner, QColor(20, 20, 30, 200))
pen = QPen(QColor(255, 255, 255, 70), 6)
p.setPen(pen)
for i in range(6):
    a = math.radians(60 * i - 90)
    p.drawLine(QPointF(cx + ri * math.cos(a), cy + ri * math.sin(a)), QPointF(cx + r * math.cos(a), cy + r * math.sin(a)))
p.setPen(QPen(QColor(255, 255, 255, 120), 6))
p.setBrush(Qt.NoBrush)
p.drawPath(inner)
# brilho
p.setPen(Qt.NoPen)
p.setBrush(QColor(255, 255, 255, 230))
p.drawEllipse(QPointF(cx - 22, cy - 26), 16, 16)
p.end()

png = ROOT / "syntra_studio" / "assets" / "icon.png"
img.scaled(256, 256, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(str(png))

from PIL import Image  # noqa: E402

big = ROOT / "packaging" / "windows" / "icon-512.png"
img.save(str(big))
Image.open(big).save(ROOT / "packaging" / "windows" / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
big.unlink()
print("ok")
