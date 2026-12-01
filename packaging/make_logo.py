"""Gera a logo "Núcleo" (hexágono com o S vazado) em todos os tamanhos que o app usa.

Rodar uma vez: .venv\\Scripts\\python packaging\\make_logo.py
Saídas: syntra_studio/assets/{icon,emblem,logo}.png e packaging/windows/icon.ico
"""

import os
import sys
from pathlib import Path

if sys.platform != "win32":  # no Windows usa a plataforma normal: a "offscreen" não acha a Bahnschrift
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GRAD = ('<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5FE1FF"/>'
        '<stop offset="1" stop-color="#B14DFF"/></linearGradient>')
MARK = ('<path d="M32 4 L56 18 V46 L32 60 L8 46 V18 Z" fill="url(#g)"/>'
        '<path d="M41 21 H28 a6 6 0 0 0 0 12 h8 a6 6 0 0 1 0 12 H23" fill="none" stroke="#05080D" '
        'stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>')
# recorte justo no hexágono: na bandeja e na barra de tarefas o ícone tem o mesmo tamanho dos outros
ICON = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="3 3 58 58"><defs>{GRAD}</defs>{MARK}</svg>'
# "SYNTRA STUDIO" numa linha só: SYNTRA forte e claro, STUDIO mais leve no roxo da marca
WORDMARK = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 80"><defs>{GRAD}</defs>'
            f'<g transform="translate(0 8)">{MARK}</g>'
            '<text x="78" y="51" fill="#E3EEF5" font-family="Bahnschrift" font-weight="700" font-size="30" '
            'letter-spacing="2">SYNTRA</text>'
            '<text x="198" y="51" fill="#B98CFF" font-family="Bahnschrift" font-weight="400" font-size="30" '
            'letter-spacing="2">STUDIO</text></svg>')  # o QtSvg ignora dx em tspan: posição fixa


def render(svg: str, w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(p, QRectF(0, 0, w, h))
    p.end()
    return img


def main() -> None:
    QGuiApplication(sys.argv)
    assets = ROOT / "syntra_studio" / "assets"
    render(ICON, 256, 256).save(str(assets / "icon.png"))
    render(ICON, 128, 128).save(str(assets / "emblem.png"))
    render(WORDMARK, 468, 104).save(str(assets / "logo.png"))
    ico = ROOT / "packaging" / "windows" / "icon.ico"
    big = ROOT / "build" / "icon-256.png"
    big.parent.mkdir(exist_ok=True)
    render(ICON, 256, 256).save(str(big))
    try:
        from PIL import Image

        Image.open(big).save(ico, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    except ImportError:
        render(ICON, 256, 256).save(str(ico))
    print("logo gerada")


if __name__ == "__main__":
    main()
