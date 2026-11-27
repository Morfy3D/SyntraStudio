"""Configurações do OpenRGB embutido."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QPushButton, QVBoxLayout

from .. import elevation

HELP = (
    "<p>O Prisma RGB traz o <b>núcleo do OpenRGB embutido</b>: ele reconhece placa-mãe, memórias, "
    "placa de vídeo, mouse, headset, fans e centenas de outros dispositivos, sem instalar nem abrir o OpenRGB.</p>"
    "<p><b>Memória RAM e placa-mãe</b> no Windows precisam do driver <b>PawnIO</b> (opção no instalador) "
    "e de o Prisma RGB rodar como administrador.</p>"
)


class OpenRGBDialog(QDialog):
    def __init__(self, parent, config, backend=None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("OpenRGB embutido")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)

        help_label = QLabel(HELP)
        help_label.setWordWrap(True)
        lay.addWidget(help_label)
        version = getattr(backend, "version", None)
        if version:
            v = QLabel(f"Núcleo do OpenRGB {version} (GPL-2.0)")
            v.setObjectName("subtitle")
            lay.addWidget(v)

        self.enabled = QCheckBox("Reconhecer dispositivos pelo OpenRGB")
        self.enabled.setChecked(config.openrgb_enabled)
        lay.addWidget(self.enabled)
        self.prefer = QCheckBox("Para o Razer e a Nollie, usar o OpenRGB em vez do driver próprio")
        self.prefer.setChecked(config.prefer_openrgb)
        self.prefer.setToolTip(
            "Por padrão o Prisma RGB usa o driver próprio para esses aparelhos. "
            "Marque se o driver próprio não funcionar bem com o seu. Requer reiniciar o app."
        )
        lay.addWidget(self.prefer)

        self.relaunch_requested = False
        if elevation.supported() and not elevation.is_admin():
            admin = QLabel("O Prisma RGB está rodando sem permissão de administrador: memória RAM e "
                           "alguns componentes da placa-mãe não aparecem.")
            admin.setObjectName("subtitle")
            admin.setWordWrap(True)
            lay.addWidget(admin)
            btn = QPushButton("Reabrir como administrador")
            btn.clicked.connect(self._relaunch)
            lay.addWidget(btn)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _relaunch(self) -> None:
        self.relaunch_requested = True
        self._save()

    def _save(self) -> None:
        self.config.openrgb_enabled = self.enabled.isChecked()
        self.config.prefer_openrgb = self.prefer.isChecked()
        self.accept()
