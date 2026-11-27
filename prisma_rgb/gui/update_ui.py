"""Verificação e instalação de atualizações na interface."""

from __future__ import annotations

import logging
import threading
import webbrowser

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QProgressDialog, QWidget

from .. import __version__, updater

log = logging.getLogger(__name__)


class UpdateController(QObject):
    _found = Signal(object, bool)      # Release | None, silencioso
    _failed = Signal(str, bool)        # mensagem, silencioso
    _progress = Signal(int, int)
    _downloaded = Signal(object)       # Path
    _download_failed = Signal(str)

    def __init__(self, parent: QWidget, config, save_config, quit_app) -> None:
        super().__init__(parent)
        self.parent_widget = parent
        self.config = config
        self.save_config = save_config
        self.quit_app = quit_app
        self._busy = False
        self._dialog: QProgressDialog | None = None
        self._found.connect(self._on_found)
        self._failed.connect(self._on_failed)
        self._progress.connect(self._on_progress)
        self._downloaded.connect(self._on_downloaded)
        self._download_failed.connect(self._on_download_failed)

    # -- verificação -------------------------------------------------------
    def check(self, silent: bool) -> None:
        """silent=True: checagem automática, só incomoda se houver novidade."""
        if self._busy:
            return
        self._busy = True

        def work() -> None:
            try:
                rel = updater.check_for_update()
                log.info("verificação de atualização: %s", f"nova versão {rel.version}" if rel else "nenhuma")
                self._found.emit(rel, silent)
            except Exception as exc:
                log.info("falha ao verificar atualizações: %s", exc)
                self._failed.emit(str(exc), silent)

        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _on_failed(self, msg: str, silent: bool) -> None:
        self._busy = False
        if not silent:
            QMessageBox.warning(self.parent_widget, "Atualizações", f"Não foi possível verificar atualizações.\n\n{msg}")

    def _on_found(self, release, silent: bool) -> None:
        self._busy = False
        if release is None:
            if not silent:
                QMessageBox.information(self.parent_widget, "Atualizações", f"Você já está na versão mais recente ({__version__}).")
            return
        if silent and self.config.skipped_version == release.version:
            return

        box = QMessageBox(self.parent_widget)
        box.setWindowTitle("Atualização disponível")
        box.setIcon(QMessageBox.Information)
        box.setText(f"<b>Prisma RGB {release.version}</b> está disponível (você tem a {__version__}).")
        notes = release.notes.strip()
        box.setInformativeText("Deseja atualizar agora?" + ("\n\nNovidades:\n" + notes[:1200] if notes else ""))
        can_install = updater.can_self_update() and release.asset_url
        update_btn = box.addButton("Atualizar agora" if can_install else "Abrir página de download", QMessageBox.AcceptRole)
        skip_btn = box.addButton("Pular esta versão", QMessageBox.RejectRole)
        box.addButton("Depois", QMessageBox.RejectRole)
        box.exec()

        clicked = box.clickedButton()
        if clicked is skip_btn:
            self.config.skipped_version = release.version
            self.save_config()
        elif clicked is update_btn:
            if can_install:
                self._start_download(release)
            else:
                webbrowser.open(release.page_url)

    # -- download e instalação ----------------------------------------------
    def _start_download(self, release) -> None:
        self._busy = True
        dlg = QProgressDialog("Baixando atualização…", "Cancelar", 0, 100, self.parent_widget)
        dlg.setWindowTitle("Prisma RGB")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setAutoClose(False)
        dlg.setCancelButton(None)  # o download é curto; cancelar no meio deixaria lixo
        dlg.show()
        self._dialog = dlg

        def work() -> None:
            try:
                path = updater.download(release, lambda d, t: self._progress.emit(d, t))
                self._downloaded.emit(path)
            except Exception as exc:
                log.warning("falha no download: %s", exc)
                self._download_failed.emit(str(exc))

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _on_progress(self, done: int, total: int) -> None:
        if self._dialog and total:
            self._dialog.setValue(min(100, done * 100 // total))

    def _on_download_failed(self, msg: str) -> None:
        self._busy = False
        if self._dialog:
            self._dialog.close()
        QMessageBox.warning(self.parent_widget, "Atualização", f"Falha ao baixar a atualização.\n\n{msg}")

    def _on_downloaded(self, path) -> None:
        if self._dialog:
            self._dialog.setLabelText("Instalando… o Prisma RGB vai reabrir sozinho.")
            self._dialog.setValue(100)
        try:
            updater.launch_installer(path)
        except Exception as exc:
            self._busy = False
            if self._dialog:
                self._dialog.close()
            QMessageBox.warning(self.parent_widget, "Atualização", f"Não foi possível iniciar o instalador.\n\n{exc}")
            return
        self.quit_app()
