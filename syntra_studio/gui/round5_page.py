"""Página nativa ROUND5: biblioteca, prévia, monitoramento e transmissão de mídia."""
from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QImage, QMovie, QPainter, QPixmap, QTransform
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem,
    QMessageBox, QSizePolicy, QSlider, QSpinBox, QTabWidget, QLineEdit, QColorDialog,
    QGraphicsItem, QGraphicsPixmapItem, QGraphicsScene, QGraphicsTextItem, QGraphicsView,
    QVBoxLayout, QWidget,
)

from .. import config as config_module
from ..isengard import fan_rpm_options, pump_rpm_options, selected_values, temperature_options
from ..round5 import Round5Status, normalize_render_mode, resolve_display_rotation
from .pages import page_base, section
from .widgets import button, label

if TYPE_CHECKING:
    from .app import MainWindow


class DraggableLayoutTextItem(QGraphicsTextItem):
    """Texto do layout ROUND5 que pode ser arrastado livremente no canvas."""

    def __init__(self, spec: dict, on_moved=None):
        super().__init__()
        self.spec = spec
        self.on_moved = on_moved
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.setZValue(10)
        self.apply_style()

    def apply_style(self) -> None:
        size = max(8, min(72, int(self.spec.get("font_size", 22))))
        color = QColor(str(self.spec.get("color") or "#FFFFFF"))
        self.setDefaultTextColor(color if color.isValid() else QColor("#FFFFFF"))
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setBold(bool(self.spec.get("bold", True)))
        self.setFont(font)

    def itemChange(self, change, value):
        result = super().itemChange(change, value)
        if change == QGraphicsItem.ItemPositionHasChanged:
            if self.on_moved:
                self.on_moved(self)
        return result


MEDIA_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif",
                    ".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}


class Round5Page(QWidget):
    """Editor de conteúdo do LCD ROUND5, sem abrir ou depender do R5ync."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self._last_tick = 0.0
        self._last_sensor_sync = 0.0
        self._last_layout_values_at = 0.0
        self._last_video_frame_at = 0.0
        self._jpeg_quality = 82
        self._sending = False
        self._layout_only = False
        self._media_background = QImage()
        self._layout_text_items: list[DraggableLayoutTextItem] = []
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
        self.layout_tab = QWidget()
        self._build_display_tab()
        self._build_library_tab()
        self._build_monitor_tab()
        self._build_layout_tab()
        self.tabs.addTab(self.display_tab, "Tela")
        self.tabs.addTab(self.layout_tab, "Personalizar")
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
        self._layout_save_timer = QTimer(self)
        self._layout_save_timer.setSingleShot(True)
        self._layout_save_timer.setInterval(350)
        self._layout_save_timer.timeout.connect(self._persist_layout)
        self._layout_refresh_timer = QTimer(self)
        self._layout_refresh_timer.setInterval(500)
        self._layout_refresh_timer.timeout.connect(self._layout_timer_tick)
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
        self.rotation.addItem("Automática (hardware)", "auto")
        for angle in (0, 90, 180, 270):
            self.rotation.addItem(f"{angle}° manual", angle)
        round5_cfg = self._round5_config()
        if not round5_cfg.get("rotation_auto_migrated"):
            # Versões anteriores gravavam 0° como padrão, sem consultar o ângulo do painel.
            round5_cfg["rotation"] = "auto"
            round5_cfg["rotation_auto_migrated"] = True
            self.win.manager.save()
        saved_rotation = round5_cfg.get("rotation", "auto")
        rotation_index = self.rotation.findData(saved_rotation)
        self.rotation.setCurrentIndex(rotation_index if rotation_index >= 0 else 0)
        self.rotation.currentIndexChanged.connect(self._rotation_changed)
        settings_row.addWidget(self.rotation)

        settings_row.addSpacing(20)
        settings_row.addWidget(label("FPS / qualidade", "field"))
        self.render_mode_combo = QComboBox()
        self.render_mode_combo.addItem("Desempenho · 25 FPS", "highPerformance")
        self.render_mode_combo.addItem("Equilibrado · 30 FPS", "balanced")
        self.render_mode_combo.addItem("Qualidade · até 60 FPS", "highQuality")
        mode_index = self.render_mode_combo.findData(self.win.round5.render_mode())
        self.render_mode_combo.setCurrentIndex(mode_index if mode_index >= 0 else 1)
        self.render_mode_combo.currentIndexChanged.connect(self._render_mode_changed)
        settings_row.addWidget(self.render_mode_combo)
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
        self.temperature = self._sensor_row(sensors_layout, "Temperatura CPU")
        self.gpu_temperature = self._sensor_row(sensors_layout, "Temperatura GPU")
        self.pump_rpm = self._sensor_row(sensors_layout, "RPM da bomba")
        self.fan_rpm = self._sensor_row(sensors_layout, "RPM das fans")
        self.temperature.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.temperature, "temperature_sensor"))
        self.gpu_temperature.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.gpu_temperature, "gpu_temperature_sensor"))
        self.pump_rpm.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.pump_rpm, "pump_rpm_sensor"))
        self.fan_rpm.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.fan_rpm, "fan_rpm_sensor"))
        self.show_overlay = QCheckBox("Exibir layout personalizado sobre a mídia")
        self.show_overlay.setChecked(bool((self.win.manager.config.round5 or {}).get("show_overlay", False)))
        self.show_overlay.toggled.connect(self._overlay_changed)
        sensors_layout.addWidget(self.show_overlay)
        layout.addWidget(sensors)

        current, current_layout = section("Leituras atuais")
        self.temperature_value = label("— °C", "value")
        self.gpu_temperature_value = label("— °C", "value")
        self.pump_value = label("— RPM", "value")
        self.fan_value = label("— RPM", "value")
        self._metric_row(current_layout, "CPU", self.temperature_value)
        self._metric_row(current_layout, "GPU", self.gpu_temperature_value)
        self._metric_row(current_layout, "Bomba", self.pump_value)
        self._metric_row(current_layout, "Fans", self.fan_value)
        layout.addWidget(current)
        layout.addStretch()

    def _build_layout_tab(self) -> None:
        layout = QVBoxLayout(self.layout_tab)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(10)

        editor, editor_layout = section(
            "Editor visual do LCD",
            "Arraste os elementos diretamente na tela. O layout é salvo localmente e pode ser enviado sem imagem de fundo.",
        )
        self.layout_scene = QGraphicsScene(self)
        self.layout_scene.setBackgroundBrush(QColor("#101318"))
        self.layout_bg_item = QGraphicsPixmapItem()
        self.layout_bg_item.setZValue(-100)
        self.layout_bg_item.setFlag(QGraphicsItem.ItemIsSelectable, False)
        self.layout_scene.addItem(self.layout_bg_item)

        self.layout_view = QGraphicsView(self.layout_scene)
        self.layout_view.setMinimumHeight(310)
        self.layout_view.setRenderHints(
            QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
        )
        self.layout_view.setDragMode(QGraphicsView.RubberBandDrag)
        self.layout_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.layout_view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.layout_view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.layout_view.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.layout_view.setBackgroundBrush(QColor("#101318"))
        editor_layout.addWidget(self.layout_view, 1)

        add_row = QHBoxLayout()
        self.layout_type_combo = QComboBox()
        self.layout_type_combo.addItem("Temperatura CPU", "cpu_temp")
        self.layout_type_combo.addItem("Temperatura GPU", "gpu_temp")
        self.layout_type_combo.addItem("RPM da bomba", "pump_rpm")
        self.layout_type_combo.addItem("RPM das ventoinhas", "fan_rpm")
        self.layout_type_combo.addItem("Texto personalizado", "text")
        add_row.addWidget(self.layout_type_combo, 1)
        self.layout_add_btn = button("Adicionar widget", "primary")
        self.layout_add_btn.clicked.connect(self._add_layout_widget)
        add_row.addWidget(self.layout_add_btn)
        self.layout_remove_btn = button("Remover selecionado")
        self.layout_remove_btn.clicked.connect(self._remove_layout_widget)
        add_row.addWidget(self.layout_remove_btn)
        editor_layout.addLayout(add_row)

        property_row = QHBoxLayout()
        self.layout_label_edit = QLineEdit()
        self.layout_label_edit.setPlaceholderText("Rótulo ou texto do widget selecionado")
        property_row.addWidget(self.layout_label_edit, 1)
        self.layout_font_size = QSpinBox()
        self.layout_font_size.setRange(8, 72)
        self.layout_font_size.setValue(22)
        self.layout_font_size.setSuffix(" px")
        property_row.addWidget(self.layout_font_size)
        self.layout_color_btn = button("Cor do texto")
        self.layout_color_btn.clicked.connect(self._choose_layout_color)
        property_row.addWidget(self.layout_color_btn)
        self.layout_apply_btn = button("Aplicar")
        self.layout_apply_btn.clicked.connect(self._apply_layout_properties)
        property_row.addWidget(self.layout_apply_btn)
        editor_layout.addLayout(property_row)

        action_row = QHBoxLayout()
        self.layout_save_btn = button("Salvar layout")
        self.layout_save_btn.clicked.connect(self._persist_layout)
        self.layout_send_btn = button("Enviar layout personalizado", "primary")
        self.layout_send_btn.clicked.connect(self._send_layout_only)
        action_row.addWidget(self.layout_save_btn)
        action_row.addWidget(self.layout_send_btn)
        action_row.addStretch()
        editor_layout.addLayout(action_row)
        layout.addWidget(editor, 1)

        self.layout_hint = label(
            "Dica: selecione um item para editar o texto, tamanho e cor; arraste-o para posicionar. "
            "CPU/GPU usam sensores de temperatura; bomba e fans usam leituras RPM configuradas no Monitoramento.",
            "muted", wrap=True,
        )
        layout.addWidget(self.layout_hint)
        self.layout_scene.selectionChanged.connect(self._layout_selection_changed)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._load_layout_items()
        self._set_layout_background(QImage())

    def _layout_defaults(self) -> list[dict]:
        return [
            {"id": "cpu-temp", "type": "cpu_temp", "label": "CPU", "x": 18, "y": 18,
             "font_size": 25, "color": "#FFFFFF", "bold": True},
            {"id": "gpu-temp", "type": "gpu_temp", "label": "GPU", "x": 18, "y": 58,
             "font_size": 25, "color": "#FFFFFF", "bold": True},
            {"id": "pump-rpm", "type": "pump_rpm", "label": "BOMBA", "x": 18, "y": 98,
             "font_size": 20, "color": "#62D6FF", "bold": True},
            {"id": "fan-rpm", "type": "fan_rpm", "label": "FANS", "x": 18, "y": 134,
             "font_size": 20, "color": "#62D6FF", "bold": True},
            {"id": "custom-text", "type": "text", "text": "SYNTRA STUDIO", "label": "SYNTRA STUDIO",
             "x": 18, "y": 430, "font_size": 16, "color": "#FFFFFF", "bold": True},
        ]

    def _layout_config(self) -> dict:
        cfg = self._round5_config().get("layout")
        if not isinstance(cfg, dict):
            cfg = {}
            self._round5_config()["layout"] = cfg
        if "items" not in cfg or not isinstance(cfg.get("items"), list):
            cfg["items"] = self._layout_defaults()
        return cfg

    def _load_layout_items(self) -> None:
        self.layout_scene.blockSignals(True)
        for item in list(self._layout_text_items):
            self.layout_scene.removeItem(item)
        self._layout_text_items.clear()
        for source in self._layout_config()["items"]:
            if not isinstance(source, dict):
                continue
            spec = dict(source)
            item = DraggableLayoutTextItem(spec, self._layout_item_moved)
            item.setPos(float(spec.get("x", 18)), float(spec.get("y", 18)))
            self.layout_scene.addItem(item)
            self._layout_text_items.append(item)
        self.layout_scene.blockSignals(False)
        self._update_layout_values(force=True)
        self._layout_view_fit()

    def _layout_item_moved(self, item: DraggableLayoutTextItem) -> None:
        item.spec["x"] = round(item.pos().x(), 1)
        item.spec["y"] = round(item.pos().y(), 1)
        if hasattr(self, "_layout_save_timer"):
            self._layout_save_timer.start()

    def _persist_layout(self) -> None:
        cfg = self._layout_config()
        cfg["items"] = []
        for item in self._layout_text_items:
            spec = dict(item.spec)
            spec["x"] = round(item.pos().x(), 1)
            spec["y"] = round(item.pos().y(), 1)
            cfg["items"].append(spec)
        self.win.manager.save()

    def _add_layout_widget(self) -> None:
        widget_type = str(self.layout_type_combo.currentData() or "text")
        defaults = {
            "cpu_temp": ("CPU", "#FFFFFF", 24),
            "gpu_temp": ("GPU", "#FFFFFF", 24),
            "pump_rpm": ("BOMBA", "#62D6FF", 20),
            "fan_rpm": ("FANS", "#62D6FF", 20),
            "text": ("NOVO TEXTO", "#FFFFFF", 20),
        }
        title, color, size = defaults[widget_type]
        spec = {
            "id": uuid.uuid4().hex,
            "type": widget_type,
            "label": title,
            "text": title if widget_type == "text" else "",
            "x": 18,
            "y": 18 + len(self._layout_text_items) * 34,
            "font_size": size,
            "color": color,
            "bold": True,
        }
        item = DraggableLayoutTextItem(spec, self._layout_item_moved)
        item.setPos(float(spec["x"]), float(spec["y"]))
        self.layout_scene.addItem(item)
        self._layout_text_items.append(item)
        item.setSelected(True)
        self._layout_selection_changed()
        self._update_layout_values(force=True)
        self._persist_layout()

    def _remove_layout_widget(self) -> None:
        selected = [item for item in self._layout_text_items if item.isSelected()]
        for item in selected:
            self.layout_scene.removeItem(item)
            self._layout_text_items.remove(item)
        self._persist_layout()
        self._layout_selection_changed()

    def _layout_selection_changed(self) -> None:
        selected = next((item for item in self._layout_text_items if item.isSelected()), None)
        if selected is None:
            self.layout_label_edit.clear()
            return
        spec = selected.spec
        text_value = spec.get("text") if spec.get("type") == "text" else spec.get("label", "")
        self.layout_label_edit.setText(str(text_value or ""))
        self.layout_font_size.setValue(max(8, min(72, int(spec.get("font_size", 22)))))

    def _apply_layout_properties(self) -> None:
        selected = next((item for item in self._layout_text_items if item.isSelected()), None)
        if selected is None:
            return
        text_value = self.layout_label_edit.text().strip()
        if selected.spec.get("type") == "text":
            selected.spec["text"] = text_value or "TEXTO"
        else:
            selected.spec["label"] = text_value or str(selected.spec.get("label") or "SENSOR")
        selected.spec["font_size"] = int(self.layout_font_size.value())
        selected.apply_style()
        self._update_layout_values(force=True)
        self._persist_layout()

    def _choose_layout_color(self) -> None:
        selected = next((item for item in self._layout_text_items if item.isSelected()), None)
        if selected is None:
            return
        current = QColor(str(selected.spec.get("color") or "#FFFFFF"))
        color = QColorDialog.getColor(current, self, "Cor do widget ROUND5")
        if not color.isValid():
            return
        selected.spec["color"] = color.name()
        selected.apply_style()
        self._persist_layout()

    def _layout_value_text(self, item: DraggableLayoutTextItem, values: dict) -> str:
        spec = item.spec
        widget_type = str(spec.get("type") or "text")
        if widget_type == "text":
            return str(spec.get("text") or spec.get("label") or "TEXTO")
        label_text = str(spec.get("label") or widget_type.upper())
        value = values.get(widget_type)
        if value is None:
            suffix = " °C" if widget_type.endswith("_temp") else " RPM"
            return f"{label_text}  --{suffix}"
        if widget_type.endswith("_temp"):
            return f"{label_text}  {float(value):.1f} °C"
        return f"{label_text}  {float(value):.0f} RPM"

    def _update_layout_values(self, force: bool = False) -> None:
        if not hasattr(self, "layout_scene"):
            return
        now = time.monotonic()
        if not force and now - self._last_layout_values_at < 0.5:
            return
        self._last_layout_values_at = now
        snapshot = self.win.fans.snapshot()
        cfg = self._round5_config()
        selected = selected_values(snapshot, cfg)
        temperatures = {sensor.id: sensor.value for sensor in snapshot.temps}
        gpu_id = str(cfg.get("gpu_temperature_sensor") or "")
        gpu_temp = temperatures.get(gpu_id)
        if gpu_temp is None and not gpu_id:
            gpu_candidates = [
                sensor for sensor in snapshot.temps
                if any(token in f"{sensor.name} {sensor.hardware}".casefold()
                       for token in ("gpu", "nvidia", "geforce", "graphics"))
            ]
            gpu_temp = gpu_candidates[0].value if gpu_candidates else None
        values = {
            "cpu_temp": selected.get("temperature"),
            "gpu_temp": gpu_temp,
            "pump_rpm": selected.get("pump_rpm"),
            "fan_rpm": selected.get("fan_rpm"),
        }
        for item in self._layout_text_items:
            item.setPlainText(self._layout_value_text(item, values))

    def _set_layout_background(self, image: QImage) -> None:
        status = self.win.round5.status()
        width = status.width or 480
        height = status.height or 480
        desired_rect = QRectF(0, 0, width, height)
        if self.layout_scene.sceneRect() != desired_rect:
            self.layout_scene.setSceneRect(desired_rect)
            self._layout_view_fit()
        if image.isNull():
            background = QImage(width, height, QImage.Format.Format_RGB32)
            background.fill(QColor("#101318"))
        elif image.size().width() != width or image.size().height() != height:
            background = image.scaled(width, height, Qt.IgnoreAspectRatio, Qt.FastTransformation)
        else:
            background = image
        self.layout_bg_item.setPixmap(QPixmap.fromImage(background))

    def _layout_view_fit(self) -> None:
        if hasattr(self, "layout_view"):
            self.layout_view.fitInView(self.layout_scene.sceneRect(), Qt.KeepAspectRatio)

    def _render_layout_image(self) -> QImage:
        status = self.win.round5.status()
        width = status.width or 480
        height = status.height or 480
        self._set_layout_background(self._media_background)
        self._update_layout_values()
        output = QImage(width, height, QImage.Format.Format_ARGB32)
        output.fill(QColor("#101318"))
        painter = QPainter(output)
        self.layout_scene.render(
            painter,
            QRectF(0, 0, width, height),
            self.layout_scene.sceneRect(),
            Qt.IgnoreAspectRatio,
        )
        painter.end()
        return output

    def _apply_display_rotation(self, image: QImage) -> QImage:
        status = self.win.round5.status()
        if image.isNull():
            return image
        default_rotate = (status.region_profile or {}).get("defaultRotate")
        angle = resolve_display_rotation(status.angle, self.rotation.currentData(), default_rotate)
        if not angle:
            return image
        rotated = image.transformed(QTransform().rotate(angle), Qt.FastTransformation)
        width, height = status.width or image.width(), status.height or image.height()
        if rotated.width() == width and rotated.height() == height:
            return rotated
        # Mantém o tamanho do framebuffer mesmo em painéis retangulares com rotação.
        scaled = rotated.scaled(
            width, height, Qt.KeepAspectRatioByExpanding, Qt.FastTransformation
        )
        left = max(0, (scaled.width() - width) // 2)
        top = max(0, (scaled.height() - height) // 2)
        return scaled.copy(left, top, width, height)

    def _layout_timer_tick(self) -> None:
        if not self._sending or self._paused:
            return
        if self._layout_only:
            self._render_and_send_layout()
            return
        if not self.show_overlay.isChecked() or self._source_image.isNull():
            return
        suffix = self._selected_path.suffix.lower() if self._selected_path else ""
        if suffix not in {".gif", ".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}:
            # Imagem estática com sensores sobrepostos: redesenha os valores
            # sem depender de um frame novo do decoder.
            self._display_image(self._source_image, send=True)

    def _render_and_send_layout(self) -> None:
        status = self.win.round5.status()
        if not status.detected:
            return
        composed = self._render_layout_image()
        self._preview_frame = composed
        self._render_preview()
        wire_image = self._apply_display_rotation(composed)
        jpeg = self._encode_jpeg(wire_image, status.max_frame_kb * 1024)
        if jpeg:
            self.win.round5.set_frame(jpeg)

    def _send_layout_only(self) -> None:
        if not self.win.round5.status().detected:
            self.connection.setText("O controlador ROUND5 não está conectado.")
            return
        self._stop()
        self._media_background = QImage()
        self._set_layout_background(QImage())
        self._layout_only = True
        self._sending = True
        self._paused = False
        self.pause_btn.setText("Pausar")
        self.win.round5.set_streaming(True)
        self._layout_refresh_timer.start()
        self._render_and_send_layout()

    def _tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.layout_tab:
            self._set_layout_background(self._media_background)
            self._update_layout_values(force=True)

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
        self._media_background = QImage()
        self._set_layout_background(QImage())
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

        self._layout_only = False
        self._layout_refresh_timer.stop()
        self._sending = True
        self._paused = False
        self._last_video_frame_at = 0.0
        self.pause_btn.setText("Pausar")
        self.win.round5.set_streaming(True)
        suffix = self._selected_path.suffix.lower()

        if suffix == ".gif":
            if self._movie is None:
                self._media_selected(self.media_list.currentRow())
                # _media_selected chama _stop() ao reconstruir o decoder.
                self._sending = True
                self._paused = False
                self.win.round5.set_streaming(True)
            self._last_video_frame_at = 0.0
            if self._movie is not None:
                self._movie.jumpToFrame(0)
                self._movie.start()
        elif suffix in {".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}:
            self.player.setLoops(QMediaPlayer.Loops.Infinite)
            if self.player.source().toLocalFile() != str(self._selected_path):
                self.player.setSource(QUrl.fromLocalFile(str(self._selected_path)))
            self.player.setPosition(0)
            self.player.play()
        elif not self._source_image.isNull():
            self._display_image(self._source_image, send=True)
            if self.show_overlay.isChecked():
                self._layout_refresh_timer.start()

    def _pause(self) -> None:
        if not self._sending:
            return
        self._paused = not self._paused
        if self._paused:
            if self._movie is not None:
                self._movie.setPaused(True)
            if self.player.playbackState() == QMediaPlayer.PlayingState:
                self.player.pause()
            self._layout_refresh_timer.stop()
            # A tela do LCD mantém o último quadro; não manda comando para apagar.
            self.pause_btn.setText("Retomar")
        else:
            if self._movie is not None:
                self._movie.setPaused(False)
                if self._movie.state() != QMovie.Running:
                    self._movie.start()
            if self._layout_only:
                self._layout_refresh_timer.start()
                self._render_and_send_layout()
            elif self._selected_path and self._selected_path.suffix.lower() in {
                ".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"
            }:
                self.player.play()
            self.pause_btn.setText("Pausar")

    def _stop(self) -> None:
        self._sending = False
        self._paused = False
        self._layout_only = False
        self._layout_refresh_timer.stop()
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
        now = time.monotonic()
        status = self.win.round5.status()
        if self._sending and now - self._last_video_frame_at < 1.0 / max(1, status.live_rate):
            return
        if self._sending:
            self._last_video_frame_at = now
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
        now = time.monotonic()
        status = self.win.round5.status()
        if self._sending and now - self._last_video_frame_at < 1.0 / max(1, status.live_rate):
            return
        if self._sending:
            self._last_video_frame_at = now
        image = frame.toImage()
        if not image.isNull():
            # QVideoFrame pode reciclar o buffer ao sair do callback.
            self._display_image(image.copy(), send=self._sending and not self._paused)

    def _player_error(self, *_args) -> None:
        detail = self.player.errorString().strip()
        if detail:
            self.connection.setText(f"Falha ao reproduzir vídeo: {detail}")

    def _display_image(self, source: QImage, send: bool) -> None:
        status = self.win.round5.status()
        if not status.detected or source.isNull():
            return

        # O canvas e a prévia permanecem na orientação lógica de edição.
        # A rotação é aplicada depois de compor fundo + widgets, somente no quadro enviado.
        raw = source.copy()
        self._source_image = raw
        image = raw

        target_w, target_h = status.width, status.height
        if target_w <= 0 or target_h <= 0:
            return
        scaled = image.scaled(
            target_w, target_h, Qt.KeepAspectRatioByExpanding, Qt.FastTransformation
        )
        left = max(0, (scaled.width() - target_w) // 2)
        top = max(0, (scaled.height() - target_h) // 2)
        image = scaled.copy(left, top, target_w, target_h)
        self._media_background = image
        if self.show_overlay.isChecked() or self.tabs.currentWidget() is self.layout_tab:
            self._set_layout_background(image)

        output = self._render_layout_image() if self.show_overlay.isChecked() else image
        if self._layout_only:
            output = self._render_layout_image()
        # A prévia permanece legível/normal; só o framebuffer transmitido recebe a rotação física.
        self._preview_frame = output
        self._render_preview()

        if send:
            wire_image = self._apply_display_rotation(output)
            jpeg = self._encode_jpeg(wire_image, status.max_frame_kb * 1024)
            if jpeg is None:
                self.connection.setText(
                    f"Não foi possível comprimir o quadro para {status.max_frame_kb} KiB."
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
            bounds, Qt.KeepAspectRatio, Qt.FastTransformation
        )
        self.preview.setPixmap(pixmap)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._render_preview()

    def _paint_overlay(self, image: QImage) -> None:
        # Compatibilidade com configurações antigas: os widgets agora são renderizados
        # pelo canvas editável, não por uma faixa fixa desenhada sobre a imagem.
        self._set_layout_background(image)
        self._update_layout_values()
        return

    def _encode_jpeg(self, image: QImage, max_bytes: int) -> bytes | None:
        """Compressão adaptativa com poucas tentativas para não travar o decoder de vídeo."""
        if image.isNull() or max_bytes <= 0:
            return None
        mode = self.win.round5.render_mode()
        preferred = {
            "highPerformance": 74,
            "balanced": 84,
            "highQuality": 92,
        }.get(mode, 84)
        start = min(preferred, max(48, self._jpeg_quality))
        qualities = []
        for quality in (start, start - 12, start - 24, start - 36):
            quality = max(42, quality)
            if quality not in qualities:
                qualities.append(quality)
        for quality in qualities:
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
                # Sobe gradualmente de volta quando há folga, evitando oscilações bruscas.
                self._jpeg_quality = min(preferred, quality + (3 if len(data) < max_bytes * 0.72 else 0))
                return data
        # Uma única redução de dimensão é melhor que dezenas de recompressões por quadro.
        reduced = image.scaled(
            max(1, int(image.width() * 0.88)),
            max(1, int(image.height() * 0.88)),
            Qt.IgnoreAspectRatio,
            Qt.FastTransformation,
        )
        array = QByteArray()
        buffer = QBuffer(array)
        if not buffer.open(QIODevice.WriteOnly):
            return None
        ok = reduced.save(buffer, "JPEG", 48)
        buffer.close()
        if ok:
            data = bytes(array)
            if len(data) <= max_bytes:
                self._jpeg_quality = 54
                return data
        self._jpeg_quality = 50
        return None


    def _brightness_changed(self) -> None:
        value = self.brightness.value()
        self._round5_config()["brightness"] = value
        self.win.round5.set_brightness(value)
        self.win.manager.save()

    def _rotation_changed(self, *_args) -> None:
        self._round5_config()["rotation"] = self.rotation.currentData()
        self.win.manager.save()
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending and not self._paused)

    def _render_mode_changed(self, *_args) -> None:
        mode = normalize_render_mode(self.render_mode_combo.currentData())
        self.win.round5.set_render_mode(mode)
        self._round5_config()["render_mode"] = mode
        self._jpeg_quality = {
            "highPerformance": 74, "balanced": 82, "highQuality": 90,
        }.get(mode, 82)
        self.win.manager.save()
        status = self.win.round5.status()
        if status.detected:
            self.device_details.setText(
                f"{status.model} · {status.width} × {status.height} · firmware {status.firmware} · "
                f"{status.max_frame_kb} KiB / {status.live_rate} FPS · {mode}"
            )
        if not self._source_image.isNull() and self._sending and not self._paused:
            self._display_image(self._source_image, send=True)
        elif self._layout_only and self._sending and not self._paused:
            self._render_and_send_layout()

    def _overlay_changed(self, enabled: bool) -> None:
        self._round5_config()["show_overlay"] = bool(enabled)
        self.win.manager.save()
        self._update_layout_values(force=True)
        if self._layout_only:
            return
        if enabled and self._sending and self._source_image is not None and not self._source_image.isNull():
            suffix = self._selected_path.suffix.lower() if self._selected_path else ""
            if suffix not in {".gif", ".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"}:
                self._layout_refresh_timer.start()
        else:
            self._layout_refresh_timer.stop()
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending and not self._paused)

    def _save_sensor(self, combo: QComboBox, key: str) -> None:
        self._round5_config()[key] = str(combo.currentData() or "")
        self.win.manager.save()
        self._update_layout_values(force=True)
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending and not self._paused)
        elif self._layout_only and not self._paused:
            self._render_and_send_layout()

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
            default_rotate = (status.region_profile or {}).get("defaultRotate")
            rotation = resolve_display_rotation(status.angle, self.rotation.currentData(), default_rotate)
            self.connection.setText(
                f"Conectado em {status.port} · identidade confirmada pelo comando 0x06."
            )
            self.device_details.setText(
                f"{status.model} · {status.width} × {status.height} · firmware {status.firmware} · "
                f"{status.max_frame_kb} KiB / {status.live_rate} FPS · ângulo {status.angle}° · "
                f"rotação aplicada {rotation}°"
            )
        else:
            self.connection.setText(status.state)
            self.device_details.setText(status.error)
        snap = self.win.fans.snapshot()
        cfg = self.win.manager.config.fans
        self._sync_combo(self.temperature, temperature_options(snap, cfg),
                         "temperature_sensor", "Selecione temperatura da CPU…")
        self._sync_combo(self.gpu_temperature, temperature_options(snap, cfg),
                         "gpu_temperature_sensor", "Selecione temperatura da GPU…")
        self._sync_combo(self.pump_rpm, pump_rpm_options(snap, cfg),
                         "pump_rpm_sensor", "Selecione o RPM da bomba…")
        self._sync_combo(self.fan_rpm, fan_rpm_options(snap, cfg),
                         "fan_rpm_sensor", "Selecione o RPM das fans…")
        self._library_refresh(self._round5_config().get("last_media"))

    def _update_metrics(self) -> None:
        snapshot = self.win.fans.snapshot()
        values = selected_values(snapshot, self._round5_config())
        temp, pump, fan = values.get("temperature"), values.get("pump_rpm"), values.get("fan_rpm")
        self.temperature_value.setText("— °C" if temp is None else f"{temp:.1f} °C")
        gpu_id = str(self._round5_config().get("gpu_temperature_sensor") or "")
        temp_map = {sensor.id: sensor.value for sensor in snapshot.temps}
        gpu_temp = temp_map.get(gpu_id)
        if gpu_temp is None and not gpu_id:
            gpu_candidates = [
                sensor for sensor in snapshot.temps
                if any(token in f"{sensor.name} {sensor.hardware}".casefold()
                       for token in ("gpu", "nvidia", "geforce", "graphics"))
            ]
            gpu_temp = gpu_candidates[0].value if gpu_candidates else None
        self.gpu_temperature_value.setText("— °C" if gpu_temp is None else f"{gpu_temp:.1f} °C")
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
            default_rotate = (status.region_profile or {}).get("defaultRotate")
            rotation = resolve_display_rotation(
                status.angle, self.rotation.currentData(), default_rotate
            )
            self.device_details.setText(
                f"{status.model} · {status.width} × {status.height} · FW {status.firmware} · "
                f"{status.max_frame_kb} KiB / {status.live_rate} FPS · rotação {rotation}°"
            )
        elif self.win.current == "round5":
            self.connection.setText(status.state)
            self.device_details.setText(status.error)
        self._update_metrics()
        self._update_layout_values()
