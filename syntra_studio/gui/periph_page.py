"""Página de um mouse ou fone identificado pelo Windows (``inventory``): nome, ID USB, foto e o que falta para a luz."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .device_photos import photo_menu
from .pages import page_base, section
from .widgets import ThemedWidget, button, label, paint_device_card

KIND_ICON = {"mouse": "mouse", "headset": "headset"}
KIND_NAME = {"mouse": "Mouse", "headset": "Fone"}


class _Card(QWidget, ThemedWidget):
    """O mesmo card do Início, em tamanho fixo, com a foto (ou o desenho) do aparelho."""

    def __init__(self, name: str, icon: str, photo) -> None:
        super().__init__()
        self.name, self.icon, self.photo = name, icon, photo
        self.setFixedSize(230, 168)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        paint_device_card(self, g, QRectF(self.rect()).adjusted(3, 3, -3, -3), self.palette_, self.name, self.icon,
                          self.photo(), [], False, "")


class PeriphPage(QWidget):
    def __init__(self, win, periph) -> None:
        super().__init__()
        self.win = win
        self.periph = periph
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        name = win.prefs.device_name(self.dev_id, periph.name)
        page, lay = page_base(label(name, "h1"), f"{KIND_NAME.get(periph.kind, 'Aparelho')} identificado pelo Windows")
        outer.addWidget(page)

        info, il = section("Identificação")
        self.card = _Card(name, KIND_ICON.get(periph.kind, "generic"), lambda: win.photos.image(self.dev_id))
        il.addWidget(self.card, 0, Qt.AlignLeft)
        rows = [("Nome", periph.name), ("ID USB (VID:PID)", periph.ids or "não aparece como USB (conexão sem fio ou Bluetooth)"),
                ("Como foi reconhecido", periph.note or "pelo ID")]
        for k, v in rows:
            il.addWidget(label(f"<b>{k}:</b> {v}", None, wrap=True))
        photo = button("Foto…", "quiet")
        photo.clicked.connect(lambda: photo_menu(win, self.dev_id, photo, photo.mapToGlobal(photo.rect().bottomLeft())))
        il.addWidget(photo, 0, Qt.AlignLeft)
        lay.addWidget(info)

        light, ll = section("Iluminação")
        ll.addWidget(label("O Syntra Studio ainda não controla a luz deste aparelho: o protocolo dele está em estudo e "
                           "nada é enviado a ele. Por enquanto ele só é identificado aqui e no Início.", "small", wrap=True))
        lay.addWidget(light)
        lay.addStretch()

    @property
    def dev_id(self) -> str:
        return self.periph.key

    def refresh(self, source=None) -> None:
        self.card.update()

    def tick(self) -> None:
        pass
