"""Página nativa ROUND5: biblioteca, prévia, monitoramento e transmissão de mídia."""
from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QImage, QMovie, QPainter, QPixmap, QTransform
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem,
    QMessageBox, QSizePolicy, QSlider, QTabWidget, QVBoxLayout, QWidget,
)

from .. import config as config_module
from ..isengard import fan_rpm_options, pump_rpm_options, selected_values, temperature_options
from ..round5 import Round5Status
from .pages import page_base, section
from .widgets import button, label

if TYPE_CHECKING:
    from .app import MainWindow

MEDIA_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif",
                    ".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}


class Round5Page(QWidget):
    """Editor de conteúdo do LCD ROUND5, sem abrir ou depender do R5ync."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self._last_tick = 0.0
        self._last_sensor_sync = 0.0
        self._sending = False
        self._paused = False
        self._movie: QMovie | None = None
        self._source_image = QImage()
        self._preview_frame = QImage()
        self._selected_path: Path | None = None

        page, lay = page_base(
            label("ROUND5 Zephyro", "h1"),
            "Painel LCD · mídia, monitoramento e personalização",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        connection, connection_layout = section("Controlador identificado")
        self.connection = label("Aguardando identificação do LCD…", "muted", wrap=True)
        connection_layout.addWidget(self.connection)
        self.device_details = label("", "small", wrap=True)
        connection_layout.addWidget(self.device_details)
        scan = button("Procurar novamente")
        scan.clicked.connect(self._scan)
        connection_layout.addWidget(scan, 0, Qt.AlignLeft)
        lay.addWidget(connection)

        self.tabs = QTabWidget()
        self.display_tab = QWidget()
        self.library_tab = QWidget()
        self.monitor_tab = QWidget()
        self._build_display_tab()
        self._build_library_tab()
        self._build_monitor_tab()
        self.tabs.addTab(self.display_tab, "Tela")
        self.tabs.addTab(self.library_tab, "Biblioteca")
        self.tabs.addTab(self.monitor_tab, "Monitoramento")
        lay.addWidget(self.tabs, 1)
        lay.addStretch(0)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.0)
        self.player.setAudioOutput(self.audio)
        self.video_sink = QVideoSink(self)
        self.player.setVideoSink(self.video_sink)
        self.video_sink.videoFrameChanged.connect(self._video_frame)
        self.player.errorOccurred.connect(self._player_error)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.refresh()

    def _build_display_tab(self) -> None:
        layout = QVBoxLayout(self.display_tab)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(12)

        preview_box, preview_layout = section(
            "Pré-visualização",
            "O conteúdo é redimensionado para a resolução informada pelo próprio LCD.",
        )
        self.preview = label("Nenhuma mídia selecionada", "muted")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(340, 300)
        # QLabel inclui o tamanho do pixmap no sizeHint por padrão. Ignorá-lo
        # impede que a prévia aumente a cada atualização de frame.
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.preview.setScaledContents(False)
        self.preview.setObjectName("zoneEditor")
        preview_layout.addWidget(self.preview)
        layout.addWidget(preview_box, 1)

        controls, controls_layout = section("Reprodução e envio")
        media_row = QHBoxLayout()
        self.send_btn = button("Enviar para o LCD", "primary")
        self.send_btn.clicked.connect(self._send_selected)
        self.pause_btn = button("Pausar")
        self.pause_btn.clicked.connect(self._pause)
        self.stop_btn = button("Parar")
        self.stop_btn.clicked.connect(self._stop)
        media_row.addWidget(self.send_btn)
        media_row.addWidget(self.pause_btn)
        media_row.addWidget(self.stop_btn)
        media_row.addStretch()
        controls_layout.addLayout(media_row)

        settings_row = QHBoxLayout()
        settings_row.addWidget(label("Brilho", "field"))
        self.brightness = QSlider(Qt.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.setValue(int((self.win.manager.config.round5 or {}).get("brightness", 100)))
        self.brightness.setMaximumWidth(220)
        self.brightness.setAccessibleName("Brilho do LCD ROUND5")
        self.brightness.valueChanged.connect(lambda value: self.brightness_value.setText(f"{value}%"))
        self.brightness.sliderReleased.connect(self._brightness_changed)
        settings_row.addWidget(self.brightness)
        self.brightness_value = label(f"{self.brightness.value()}%", "value")
        settings_row.addWidget(self.brightness_value)
        settings_row.addSpacing(20)
        settings_row.addWidget(label("Rotação", "field"))
        self.rotation = QComboBox()
        for angle in (0, 90, 180, 270):
            self.rotation.addItem(f"{angle}°", angle)
        saved_rotation = int((self.win.manager.config.round5 or {}).get("rotation", 0)) % 360
        self.rotation.setCurrentIndex(max(0, self.rotation.findData(saved_rotation)))
        self.rotation.currentIndexChanged.connect(self._rotation_changed)
        settings_row.addWidget(self.rotation)
        settings_row.addStretch()
        controls_layout.addLayout(settings_row)
        layout.addWidget(controls)

    def _build_library_tab(self) -> None:
        layout = QVBoxLayout(self.library_tab)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(10)
        library, library_layout = section(
            "Sua biblioteca de mídia",
            "Imagens, GIFs e vídeos importados ficam salvos localmente para reutilização.",
        )
        self.media_list = QListWidget()
        self.media_list.setMinimumHeight(260)
        self.media_list.currentRowChanged.connect(self._media_selected)
        library_layout.addWidget(self.media_list)
        actions = QHBoxLayout()
        add = button("Adicionar arquivos", "primary")
        add.clicked.connect(self._add_media)
        remove = button("Remover da biblioteca")
        remove.clicked.connect(self._remove_media)
        actions.addWidget(add)
        actions.addWidget(remove)
        actions.addStretch()
        library_layout.addLayout(actions)
        layout.addWidget(library, 1)
        note = label(
            "Vídeo usa o mecanismo multimídia do Windows. A reprodução depende dos codecs disponíveis no sistema; "
            "MP4/H.264 é o formato mais compatível.",
            "muted", wrap=True,
        )
        layout.addWidget(note)

    def _build_monitor_tab(self) -> None:
        layout = QVBoxLayout(self.monitor_tab)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(12)
        sensors, sensors_layout = section(
            "Fontes de hardware",
            "As leituras vêm do FanService existente no Syntra. Não é iniciado outro leitor de sensores.",
        )
        self.temperature = self._sensor_row(sensors_layout, "Temperatura")
        self.pump_rpm = self._sensor_row(sensors_layout, "RPM da bomba")
        self.fan_rpm = self._sensor_row(sensors_layout, "RPM das fans")
        self.temperature.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.temperature, "temperature_sensor"))
        self.pump_rpm.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.pump_rpm, "pump_rpm_sensor"))
        self.fan_rpm.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.fan_rpm, "fan_rpm_sensor"))
        self.show_overlay = QCheckBox("Exibir dados selecionados sobre a mídia")
        self.show_overlay.setChecked(bool((self.win.manager.config.round5 or {}).get("show_overlay", False)))
        self.show_overlay.toggled.connect(self._overlay_changed)
        sensors_layout.addWidget(self.show_overlay)
        layout.addWidget(sensors)

        current, current_layout = section("Leituras atuais")
        self.temperature_value = label("— °C", "value")
        self.pump_value = label("— RPM", "value")
        self.fan_value = label("— RPM", "value")
        self._metric_row(current_layout, "Temperatura", self.temperature_value)
        self._metric_row(current_layout, "Bomba", self.pump_value)
        self._metric_row(current_layout, "Fans", self.fan_value)
        layout.addWidget(current)
        layout.addStretch()

    @staticmethod
    def _sensor_row(parent_layout, title: str) -> QComboBox:
        row = QHBoxLayout()
        row.addWidget(label(title, "field"))
        combo = QComboBox()
        combo.setMinimumWidth(280)
        combo.setAccessibleName(title)
        row.addWidget(combo, 1)
        parent_layout.addLayout(row)
        return combo

    @staticmethod
    def _metric_row(parent_layout, title: str, value_widget) -> None:
        row = QHBoxLayout()
        row.addWidget(label(title, "field"))
        row.addStretch()
        row.addWidget(value_widget)
        parent_layout.addLayout(row)

    def _round5_config(self) -> dict:
        cfg = self.win.manager.config.round5
        if not isinstance(cfg, dict):
            cfg = {}
            self.win.manager.config.round5 = cfg
        return cfg

    def _media_root(self) -> Path:
        path = config_module.config_dir() / "round5" / "media"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _library(self) -> list[str]:
        cfg = self._round5_config()
        entries = cfg.get("media")
        if not isinstance(entries, list):
            entries = []
            cfg["media"] = entries
        return [str(item) for item in entries if str(item).strip()]

    def _library_refresh(self, select_path: str | None = None) -> None:
        # Não reinicie GIF/vídeo só porque outra página pediu refresh().
        current_item = self.media_list.currentItem()
        current_path = str(current_item.data(Qt.UserRole)) if current_item else None
        preferred = select_path or current_path or (
            str(self._selected_path) if self._selected_path else self._round5_config().get("last_media")
        )
        self.media_list.blockSignals(True)
        self.media_list.clear()
        selected_row = -1
        for path_text in self._library():
            path = Path(path_text)
            item = QListWidgetItem(f"{path.stem}  ·  {path.suffix.lstrip('.').upper()}")
            item.setData(Qt.UserRole, str(path))
            if preferred and str(path) == str(preferred):
                selected_row = self.media_list.count()
            if not path.is_file():
                item.setText(f"{path.name}  ·  arquivo indisponível")
                item.setToolTip("O arquivo foi removido ou movido.")
            self.media_list.addItem(item)
        if selected_row < 0 and self.media_list.count() and self._selected_path is None:
            selected_row = 0
        self.media_list.setCurrentRow(selected_row)
        self.media_list.blockSignals(False)

        if selected_row >= 0:
            selected_text = str(self.media_list.item(selected_row).data(Qt.UserRole))
            if selected_text != str(self._selected_path or ""):
                self._media_selected(selected_row)
        elif self._selected_path is not None:
            self._stop()
            self._selected_path = None
            self._source_image = QImage()
            self._preview_frame = QImage()
            self.preview.setText("Nenhuma mídia selecionada")
    def _add_media(self) -> None:
        filters = (
            "Mídias suportadas (*.png *.jpg *.jpeg *.bmp *.webp *.gif "
            "*.mp4 *.mkv *.mov *.m2v *.avi *.webm);;Todos os arquivos (*)"
        )
        files, _ = QFileDialog.getOpenFileNames(self, "Adicionar mídia ao ROUND5", "", filters)
        if not files:
            return
        library = self._library()
        imported = None
        root = self._media_root()
        for source_text in files:
            source = Path(source_text)
            if source.suffix.lower() not in MEDIA_EXTENSIONS or not source.is_file():
                continue
            target = root / f"{uuid.uuid4().hex[:10]}_{source.name}"
            try:
                shutil.copy2(source, target)
            except OSError as exc:
                QMessageBox.warning(self, "Importação de mídia", f"Não foi possível copiar {source.name}:\n{exc}")
                continue
            library.append(str(target))
            imported = str(target)
        self._round5_config()["media"] = library
        self.win.manager.save()
        self._library_refresh(imported)

    def _remove_media(self) -> None:
        row = self.media_list.currentRow()
        if row < 0:
            return
        path_text = self.media_list.currentItem().data(Qt.UserRole)
        library = self._library()
        library = [entry for entry in library if entry != path_text]
        self._round5_config()["media"] = library
        try:
            path = Path(path_text).resolve()
            root = self._media_root().resolve()
            if path.is_relative_to(root) and path.is_file():
                path.unlink()
        except (OSError, ValueError):
            pass
        if self._selected_path and str(self._selected_path) == str(path_text):
            self._stop()
            self._selected_path = None
            self._source_image = QImage()
            self._preview_frame = QImage()
            self.preview.setText("Nenhuma mídia selecionada")
        self.win.manager.save()
        self._library_refresh()

    def _media_selected(self, row: int) -> None:
        if row < 0 or row >= self.media_list.count():
            return
        item = self.media_list.item(row)
        path = Path(item.data(Qt.UserRole))
        if not path.is_file():
            self.preview.setText("Arquivo indisponível")
            return

        self._stop()
        self._selected_path = path
        self._source_image = QImage()
        self._preview_frame = QImage()
        suffix = path.suffix.lower()

        if suffix == ".gif":
            self._movie = QMovie(str(path), parent=self)
            self._movie.setCacheMode(QMovie.CacheAll)
            if not self._movie.isValid():
                self._movie.deleteLater()
                self._movie = None
                self.preview.setText("Não foi possível decodificar este GIF.")
                return
            self._movie.frameChanged.connect(self._gif_frame)
            self._movie.finished.connect(self._gif_finished)
            self._movie.jumpToFrame(0)
            self._gif_frame(self._movie.currentFrameNumber())
        elif suffix in {".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}:
            self.preview.setText("Vídeo carregado. Clique em Enviar para reproduzir em loop.")
            self.player.setSource(QUrl.fromLocalFile(str(path)))
        else:
            image = QImage(str(path))
            if image.isNull():
                self.preview.setText("Não foi possível abrir esta imagem.")
                return
            self._source_image = image.copy()
            self._display_image(image, send=False)

        self._round5_config()["last_media"] = str(path)
        self.win.manager.save()

    def _send_selected(self) -> None:
        if not self._selected_path or not self._selected_path.is_file():
            QMessageBox.information(self, "ROUND5", "Selecione uma imagem, GIF ou vídeo na Biblioteca.")
            return
        status = self.win.round5.status()
        if not status.detected:
            QMessageBox.warning(self, "ROUND5", "O controlador ainda não foi identificado.")
            return

        if self._sending:
            if self._paused:
                self._pause()
            return

        self._sending = True
        self._paused = False
        self.pause_btn.setText("Pausar")
        self.win.round5.set_streaming(True)
        suffix = self._selected_path.suffix.lower()

        if suffix == ".gif":
            if self._movie is None:
                self._media_selected(self.media_list.currentRow())
            if self._movie is not None:
                self._movie.start()
        elif suffix in {".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}:
            self.player.setLoops(QMediaPlayer.Loops.Infinite)
            if self.player.source().toLocalFile() != str(self._selected_path):
                self.player.setSource(QUrl.fromLocalFile(str(self._selected_path)))
            self.player.setPosition(0)
            self.player.play()
        elif not self._source_image.isNull():
            self._display_image(self._source_image, send=True)

    def _pause(self) -> None:
        if not self._sending:
            return
        self._paused = not self._paused
        if self._paused:
            if self._movie is not None:
                self._movie.setPaused(True)
            if self.player.playbackState() == QMediaPlayer.PlayingState:
                self.player.pause()
            # Mantém o último quadro no LCD; não envia marcador de parada.
            self.pause_btn.setText("Retomar")
        else:
            if self._movie is not None:
                self._movie.setPaused(False)
                if self._movie.state() != QMovie.Running:
                    self._movie.start()
            if self._selected_path and self._selected_path.suffix.lower() in {
                ".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"
            }:
                self.player.play()
            self.pause_btn.setText("Pausar")

    def _stop(self) -> None:
        self._sending = False
        self._paused = False
        if self._movie is not None:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        self.player.stop()
        self.pause_btn.setText("Pausar")
        self.win.round5.set_streaming(False)

    def _gif_frame(self, _frame_number: int) -> None:
        if self._movie is None:
            return
        image = self._movie.currentImage()
        if not image.isNull():
            self._display_image(image, send=self._sending and not self._paused)

    def _gif_finished(self) -> None:
        # Alguns GIFs têm loopCount finito ou nenhum metadado de repetição.
        if self._sending and not self._paused and self._movie is not None:
            QTimer.singleShot(0, self._restart_gif)

    def _restart_gif(self) -> None:
        if self._sending and not self._paused and self._movie is not None:
            self._movie.jumpToFrame(0)
            self._movie.start()

    def _video_frame(self, frame) -> None:
        if not frame.isValid():
            return
        image = frame.toImage()
        if not image.isNull():
            # QVideoFrame pode reutilizar seu buffer assim que o slot retorna.
            self._display_image(image.copy(), send=self._sending and not self._paused)

    def _player_error(self, *_args) -> None:
        detail = self.player.errorString().strip()
        if detail:
            self.connection.setText(f"Falha ao reproduzir vídeo: {detail}")

    def _display_image(self, source: QImage, send: bool) -> None:
        status = self.win.round5.status()
        if not status.detected or source.isNull():
            return

        # Guarda o quadro original, antes de rotação/crop/overlay. Isso evita
        # que transformações sejam acumuladas sobre o frame anterior.
        raw = source.copy()
        self._source_image = raw.copy()
        image = raw
        angle = int(self.rotation.currentData() or 0)
        if angle:
            image = image.transformed(QTransform().rotate(angle), Qt.SmoothTransformation)

        target_w, target_h = status.width, status.height
        if target_w <= 0 or target_h <= 0:
            return
        scaled = image.scaled(
            target_w, target_h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        left = max(0, (scaled.width() - target_w) // 2)
        top = max(0, (scaled.height() - target_h) // 2)
        image = scaled.copy(left, top, target_w, target_h)

        if self.show_overlay.isChecked():
            self._paint_overlay(image)

        self._preview_frame = image.copy()
        self._render_preview()
        if send:
            jpeg = self._encode_jpeg(image, status.max_frame_kb * 1024)
            if jpeg is None:
                self.connection.setText(
                    f"Quadro maior que o limite de {status.max_frame_kb} KiB; "
                    "não foi enviado."
                )
            else:
                self.win.round5.set_frame(jpeg)

    def _render_preview(self) -> None:
        if self._preview_frame.isNull():
            return
        bounds = self.preview.contentsRect().size()
        if bounds.width() <= 0 or bounds.height() <= 0:
            return
        pixmap = QPixmap.fromImage(self._preview_frame).scaled(
            bounds, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.preview.setPixmap(pixmap)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._render_preview()

    def _paint_overlay(self, image: QImage) -> None:
        values = selected_values(self.win.fans.snapshot(), self._round5_config())
        parts = []
        if values.get("temperature") is not None:
            parts.append(f"CPU {values['temperature']:.1f} °C")
        if values.get("pump_rpm") is not None:
            parts.append(f"BOMBA {values['pump_rpm']:.0f} RPM")
        if values.get("fan_rpm") is not None:
            parts.append(f"FANS {values['fan_rpm']:.0f} RPM")
        if not parts:
            return
        painter = QPainter(image)
        painter.fillRect(0, image.height() - 38, image.width(), 38, QColor(0, 0, 0, 165))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(12, image.height() - 14, "   ·   ".join(parts))
        painter.end()

    @staticmethod
    def _encode_jpeg(image: QImage, max_bytes: int) -> bytes | None:
        # Mesma estratégia do R5ync: reduz qualidade em passos de 2 até
        # caber no tamanho máximo aceito pelo controlador.
        for quality in range(100, 0, -2):
            array = QByteArray()
            buffer = QBuffer(array)
            if not buffer.open(QIODevice.WriteOnly):
                return None
            ok = image.save(buffer, "JPEG", quality)
            buffer.close()
            if not ok:
                return None
            data = bytes(array)
            if len(data) <= max_bytes:
                return data
        return None

    def _brightness_changed(self) -> None:
        value = self.brightness.value()
        self._round5_config()["brightness"] = value
        self.win.round5.set_brightness(value)
        self.win.manager.save()

    def _rotation_changed(self, *_args) -> None:
        self._round5_config()["rotation"] = int(self.rotation.currentData() or 0)
        self.win.manager.save()
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending)

    def _overlay_changed(self, enabled: bool) -> None:
        self._round5_config()["show_overlay"] = bool(enabled)
        self.win.manager.save()
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending and not self._paused)

    def _save_sensor(self, combo: QComboBox, key: str) -> None:
        self._round5_config()[key] = str(combo.currentData() or "")
        self.win.manager.save()
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending and not self._paused)

    def _sync_combo(self, combo: QComboBox, options: list[tuple[str, str]], key: str, placeholder: str) -> None:
        selected = str(self._round5_config().get(key) or "")
        signature = (tuple(options), selected)
        attr = f"_signature_{key}"
        if getattr(self, attr, None) == signature:
            return
        setattr(self, attr, signature)
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(placeholder, "")
        ids = {sensor_id for sensor_id, _name in options}
        if selected and selected not in ids:
            combo.addItem("Sensor salvo indisponível", selected)
        for sensor_id, name in options:
            combo.addItem(name, sensor_id)
        index = combo.findData(selected)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _scan(self) -> None:
        self.connection.setText("Procurando o controlador e validando o modelo do LCD…")
        self.win.round5.request_scan()

    def refresh(self, source=None) -> None:
        status: Round5Status = self.win.round5.status()
        if status.detected:
            self.connection.setText(
                f"Conectado em {status.port} · identidade confirmada pelo comando 0x06."
            )
            self.device_details.setText(
                f"{status.model} · {status.width} × {status.height} · firmware {status.firmware} · "
                f"limite {status.max_frame_kb} KiB / {status.live_rate} FPS"
            )
        else:
            self.connection.setText(status.state)
            self.device_details.setText(status.error)
        snap = self.win.fans.snapshot()
        cfg = self.win.manager.config.fans
        self._sync_combo(self.temperature, temperature_options(snap, cfg),
                         "temperature_sensor", "Selecione uma temperatura…")
        self._sync_combo(self.pump_rpm, pump_rpm_options(snap, cfg),
                         "pump_rpm_sensor", "Selecione o RPM da bomba…")
        self._sync_combo(self.fan_rpm, fan_rpm_options(snap, cfg),
                         "fan_rpm_sensor", "Selecione o RPM das fans…")
        self._library_refresh(self._round5_config().get("last_media"))

    def _update_metrics(self) -> None:
        values = selected_values(self.win.fans.snapshot(), self._round5_config())
        temp, pump, fan = values.get("temperature"), values.get("pump_rpm"), values.get("fan_rpm")
        self.temperature_value.setText("— °C" if temp is None else f"{temp:.1f} °C")
        self.pump_value.setText("— RPM" if pump is None else f"{pump:.0f} RPM")
        self.fan_value.setText("— RPM" if fan is None else f"{fan:.0f} RPM")

    def tick(self) -> None:
        now = time.monotonic()
        if now - self._last_tick < 1.0:
            return
        self._last_tick = now
        status = self.win.round5.status()
        if status.detected:
            self.connection.setText(f"{status.state} · {status.port}")
        elif self.win.current == "round5":
            self.connection.setText(status.state)
            self.device_details.setText(status.error)
        self._update_metrics()
