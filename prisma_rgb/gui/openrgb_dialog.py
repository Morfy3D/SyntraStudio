"""Configurações da integração com o OpenRGB."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

HELP = (
    "<p>Com o <b>OpenRGB</b> aberto, o Prisma RGB controla todos os dispositivos que ele reconhece "
    "(placa-mãe, memórias, placa de vídeo, mouse, headset…).</p>"
    "<p><b>Como ligar:</b> no OpenRGB, abra a aba <i>SDK Server</i> e clique em <i>Start Server</i>. "
    "Para ficar automático, em <i>Settings → General</i> marque <i>Start at login</i>, "
    "<i>Start minimized</i> e <i>Start server</i>.</p>"
    "<p>Baixe o OpenRGB em <a href='https://openrgb.org'>openrgb.org</a>.</p>"
)


class OpenRGBDialog(QDialog):
    def __init__(self, parent, config) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("OpenRGB")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)

        help_label = QLabel(HELP)
        help_label.setWordWrap(True)
        help_label.setOpenExternalLinks(True)
        lay.addWidget(help_label)

        form = QFormLayout()
        self.enabled = QCheckBox("Usar dispositivos do OpenRGB")
        self.enabled.setChecked(config.openrgb_enabled)
        form.addRow(self.enabled)
        self.host = QLineEdit(config.openrgb_host)
        form.addRow("Endereço", self.host)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(config.openrgb_port)
        form.addRow("Porta", self.port)
        self.prefer = QCheckBox("Para o Razer e a Nollie, usar o OpenRGB em vez do driver próprio")
        self.prefer.setChecked(config.prefer_openrgb)
        self.prefer.setToolTip(
            "Quando um dispositivo aparece nos dois, o Prisma RGB usa o driver próprio por padrão. "
            "Marque se o driver próprio não funcionar bem com o seu aparelho."
        )
        form.addRow(self.prefer)
        lay.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _save(self) -> None:
        self.config.openrgb_enabled = self.enabled.isChecked()
        self.config.openrgb_host = self.host.text().strip() or "127.0.0.1"
        self.config.openrgb_port = self.port.value()
        self.config.prefer_openrgb = self.prefer.isChecked()
        self.accept()
