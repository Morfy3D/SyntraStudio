"""Página nativa ROUND5: biblioteca, prévia, monitoramento e transmissão de mídia.

Mapa dos componentes (0.8.9):

- ``syntra_studio/round5_model.py`` (sem Qt): migração de ``config.round5``, rotação só na tela
  (``rotation_preview``) e só no WC (``rotation_lcd``), playlists de mídia por jogo (RGB ON GAME), catálogo e
  formatação dos widgets de sensor.
- ``gui/lcd/frames.py``: recorte para o painel, rotação do quadro e JPEG adaptativo.
- ``gui/lcd/layout_canvas.py``: editor arrastável dos widgets e renderização do layout.
- ``gui/lcd/game_media.py``: mídia por jogo (RGB ON GAME): controlador que troca a mídia do LCD com o jogo
  aberto, reaproveitando ``_media_selected``/``_send_selected`` desta página, e o editor da playlist de cada jogo.
- ``gui/lcd/library_grid.py``: grade de miniaturas da biblioteca (cartões com selo do tipo, decodificação em
  segundo plano). ``gui/lcd/stage.py``: palco da prévia na proporção do painel e ``FlowLayout`` dos chips.
- Esta página: cabeçalho do controlador, abas, biblioteca e o caminho de reprodução/envio
  (GIF/vídeo/imagem → quadro → LCD). O estilo dela fica em ``theme._round5_rules`` (``objectName="round5Page"``).
"""
from __future__ import annotations

import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QMovie, QPixmap
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QCheckBox, QComboBox, QFileDialog, QFontComboBox, QFrame, QGridLayout,
    QHBoxLayout, QListView, QListWidget, QListWidgetItem, QMessageBox, QSizePolicy, QSlider, QSpinBox,
    QStackedWidget, QTabWidget, QLineEdit, QColorDialog, QVBoxLayout, QWidget,
)

from .. import config as config_module
from .. import overlay as overlay_module
from .. import round5_model as model
from ..isengard import fan_rpm_options, pump_rpm_options, temperature_options
from ..round5 import Round5Status, normalize_render_mode, resolve_display_rotation
from ..round5_model import MEDIA_EXTENSIONS
from .lcd.frames import JpegEncoder, rotate_frame, rotate_preview
from .lcd.game_media import GameMediaController
from .lcd.layout_canvas import DraggableLayoutTextItem, LayoutCanvas
from .lcd.library_grid import (
    KIND_LABEL, KIND_ROLE, MISSING_ROLE, TILE_SIZE, MediaTileDelegate, ThumbnailLoader, display_name, media_kind,
)
from .lcd.stage import AspectStage, FlowLayout
from .pages import page_base, section
from .widgets import button, label, repolish

if TYPE_CHECKING:
    from .app import MainWindow

log = logging.getLogger(__name__)

__all__ = ["Round5Page", "DraggableLayoutTextItem", "MEDIA_EXTENSIONS"]


class Round5Page(QWidget):
    """Editor de conteúdo do LCD ROUND5, sem abrir ou depender do R5ync."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        if model.normalize_config(self._round5_config()):
            # Migra a rotação única antiga para rotation_lcd/rotation_preview e completa o layout.
            self.win.manager.save()
        self._last_tick = 0.0
        self._last_sensor_sync = 0.0
        self._last_video_frame_at = 0.0
        self._encoder = JpegEncoder(82)
        self._sending = False
        self._layout_only = False
        self._media_background = QImage()
        self._paused = False
        self._movie: QMovie | None = None
        self._source_image = QImage()
        self._preview_frame = QImage()
        self._selected_path: Path | None = None
        self._video_problem = ""

        page, lay = page_base(
            label("ROUND5 Zephyro", "h1"),
            "Painel LCD · mídia, monitoramento e personalização",
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        self.setObjectName("round5Page")   # escopo do estilo desta página (theme.py)
        self._thumbs = ThumbnailLoader(self)
        self._thumbs.loaded.connect(self._thumb_loaded)

        lay.addWidget(self._build_header())

        self.tabs = QTabWidget()
        self.tabs.setObjectName("r5Tabs")
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.tabBar().setCursor(Qt.PointingHandCursor)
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

        # Sem QAudioOutput: o LCD não tem som. A saída com volume 0 ainda
        # decodificava o áudio e abria o dispositivo de som do Windows à toa,
        # mais um ponto que depende de driver no caminho do vídeo.
        self.player = QMediaPlayer(self)
        self.video_sink = QVideoSink(self)
        self.player.setVideoSink(self.video_sink)
        self.video_sink.videoFrameChanged.connect(self._video_frame)
        self.player.errorOccurred.connect(self._player_error)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self._layout_refresh_timer = QTimer(self)
        self._layout_refresh_timer.setInterval(500)
        self._layout_refresh_timer.timeout.connect(self._layout_timer_tick)
        # RGB ON GAME: troca a mídia do LCD enquanto um jogo vinculado está aberto (gui/lcd/game_media.py).
        self.game_media = GameMediaController(self)
        self.refresh()

    def _build_header(self) -> QFrame:
        """Cartão de estado do controlador: ponto de status, modelo, mensagem e dados do LCD em chips."""
        card = QFrame()
        card.setObjectName("r5Header")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(20, 14, 20, 14)
        outer.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(14)
        self.status_dot = label("", "r5Dot")
        self.status_dot.setFixedSize(12, 12)
        self.status_dot.setProperty("state", "warn")
        self._dot_state = "warn"
        top.addWidget(self.status_dot, 0, Qt.AlignVCenter)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.device_model = label("ROUND5 Zephyro", "h2")
        titles.addWidget(self.device_model)
        self.connection = label("Aguardando identificação do LCD…", "muted", wrap=True)
        titles.addWidget(self.connection)
        top.addLayout(titles, 1)
        self.scan_btn = button("Procurar novamente")
        self.scan_btn.clicked.connect(self._scan)
        top.addWidget(self.scan_btn, 0, Qt.AlignVCenter)
        outer.addLayout(top)

        chips = FlowLayout(spacing=8)
        self._device_chips = [label("", "r5Chip") for _ in range(5)]
        for chip in self._device_chips:
            chip.hide()
            chips.addWidget(chip)
        outer.addLayout(chips)

        # Só aparece com texto: motivo da falha quando o controlador não é encontrado.
        self.device_details = label("", "small", wrap=True)
        self.device_details.hide()
        outer.addWidget(self.device_details)
        return card

    def _update_device_header(self, status: Round5Status) -> None:
        """Atualiza ponto de status, modelo, chips e motivo da falha a partir do estado do controlador."""
        detected = bool(status.detected)
        state = "ok" if detected else ("error" if status.error else "warn")
        if state != self._dot_state:
            self._dot_state = state
            self.status_dot.setProperty("state", state)
            repolish(self.status_dot)
        self.device_model.setText(status.model if detected and status.model else "ROUND5 Zephyro")
        if detected:
            texts = [
                f"Porta {status.port}",
                f"{status.width} × {status.height}",
                f"Firmware {status.firmware}",
                f"{status.max_frame_kb} KiB · {status.live_rate} FPS",
                f"Giro no WC {self._lcd_rotation_angle()}°",
            ]
            detail = ""
        else:
            texts = []
            detail = status.error or ""
        for index, chip in enumerate(self._device_chips):
            text = texts[index] if index < len(texts) else ""
            if chip.text() != text:
                chip.setText(text)
            chip.setVisible(bool(text))
        if self.device_details.text() != detail:
            self.device_details.setText(detail)
        self.device_details.setVisible(bool(detail))
        self.stage.relayout()   # o formato do painel pode ter mudado

    def _build_display_tab(self) -> None:
        self._display_box = QBoxLayout(QBoxLayout.LeftToRight, self.display_tab)
        self._display_box.setContentsMargins(0, 4, 0, 4)
        self._display_box.setSpacing(18)

        # -- esquerda: palco com a pré-visualização na proporção real do LCD --------------
        self.stream_pill = label("Parado", "r5Pill")
        self.stream_pill.setProperty("state", "idle")
        preview_box, preview_layout = section(
            "Pré-visualização",
            "O conteúdo é redimensionado para a resolução informada pelo próprio LCD.",
            action=self.stream_pill,
        )
        self.preview = label("Nenhuma mídia selecionada", "r5Screen", wrap=True)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(160, 160)
        # QLabel inclui o tamanho do pixmap no sizeHint por padrão. Ignorá-lo
        # impede que a prévia aumente a cada atualização de frame.
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.preview.setScaledContents(False)
        self.stage = AspectStage(self.preview, self._preview_aspect)
        preview_layout.addWidget(self.stage, 1)

        info = QHBoxLayout()
        info.setSpacing(10)
        self.media_badge = label("", "r5Badge")
        self.media_badge.hide()
        info.addWidget(self.media_badge)
        self.now_playing = label("Nenhuma mídia selecionada", "muted")
        self.now_playing.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # nome longo não alarga o palco
        info.addWidget(self.now_playing, 1)
        preview_layout.addLayout(info)
        self._display_box.addWidget(preview_box, 5)

        # -- direita: reprodução, imagem e rotações em blocos separados ------------------
        self.side_panel = QWidget()
        self.side_panel.setObjectName("clear")
        self.side_panel.setMinimumWidth(330)
        self.side_panel.setMaximumWidth(440)
        side = QVBoxLayout(self.side_panel)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(14)

        controls, controls_layout = section("Reprodução")
        controls_layout.setContentsMargins(20, 14, 20, 16)
        controls_layout.setSpacing(10)
        self.send_btn = button("Enviar para o LCD", "primary")
        self.send_btn.setMinimumHeight(40)
        self.send_btn.clicked.connect(self._send_selected)
        controls_layout.addWidget(self.send_btn)
        media_row = QHBoxLayout()
        media_row.setSpacing(8)
        self.pause_btn = button("Pausar")
        self.pause_btn.clicked.connect(self._pause)
        self.stop_btn = button("Parar")
        self.stop_btn.clicked.connect(self._stop)
        media_row.addWidget(self.pause_btn, 1)
        media_row.addWidget(self.stop_btn, 1)
        controls_layout.addLayout(media_row)
        side.addWidget(controls)

        image, image_layout = section("Imagem")
        image_layout.setContentsMargins(20, 14, 20, 16)
        image_layout.setSpacing(8)
        brightness_head = QHBoxLayout()
        brightness_head.addWidget(label("Brilho", "r5Field"))
        brightness_head.addStretch()
        self.brightness = QSlider(Qt.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.setValue(int((self.win.manager.config.round5 or {}).get("brightness", 100)))
        self.brightness.setAccessibleName("Brilho do LCD ROUND5")
        self.brightness_value = label(f"{self.brightness.value()}%", "value")
        brightness_head.addWidget(self.brightness_value)
        self.brightness.valueChanged.connect(lambda value: self.brightness_value.setText(f"{value}%"))
        self.brightness.sliderReleased.connect(self._brightness_changed)
        image_layout.addLayout(brightness_head)
        image_layout.addWidget(self.brightness)
        image_layout.addSpacing(4)
        image_layout.addWidget(label("FPS / qualidade", "r5Field"))
        self.render_mode_combo = QComboBox()
        self.render_mode_combo.addItem("Desempenho · 25 FPS", "highPerformance")
        self.render_mode_combo.addItem("Equilibrado · 30 FPS", "balanced")
        self.render_mode_combo.addItem("Qualidade · até 60 FPS", "highQuality")
        mode_index = self.render_mode_combo.findData(self.win.round5.render_mode())
        self.render_mode_combo.setCurrentIndex(mode_index if mode_index >= 0 else 1)
        self.render_mode_combo.currentIndexChanged.connect(self._render_mode_changed)
        image_layout.addWidget(self.render_mode_combo)
        side.addWidget(image)

        # Dois giros independentes: um só para a prévia do app, outro só para o LCD do WC.
        rotation, rotation_layout = section("Rotação")
        rotation_layout.setContentsMargins(20, 14, 20, 16)
        rotation_layout.setSpacing(8)
        self.preview_rotation = QComboBox()
        self.preview_rotation.setAccessibleName("Girar só a pré-visualização na tela do app")
        self.preview_rotation.setToolTip(
            "Gira apenas a pré-visualização mostrada aqui no app. Não muda o que é enviado ao LCD do WC."
        )
        for angle in model.ROTATION_ANGLES:
            self.preview_rotation.addItem("Sem giro" if angle == 0 else f"{angle}°", angle)
        index = self.preview_rotation.findData(model.preview_rotation(self._round5_config()))
        self.preview_rotation.setCurrentIndex(index if index >= 0 else 0)
        self.preview_rotation.currentIndexChanged.connect(self._preview_rotation_changed)
        self._rotation_block(
            rotation_layout, "APP", "app", "Girar só na tela", self.preview_rotation,
            "Só a pré-visualização aqui no app.",
        )
        rotation_layout.addWidget(self._divider())

        self.rotation = QComboBox()
        self.rotation.setAccessibleName("Girar só o quadro enviado ao LCD do WC")
        self.rotation.setToolTip(
            "Gira apenas o quadro enviado ao LCD do WC. A pré-visualização do app não é afetada."
        )
        self.rotation.addItem("Automática (hardware)", "auto")
        for angle in model.ROTATION_ANGLES:
            self.rotation.addItem(f"{angle}° manual", angle)
        saved_rotation = model.lcd_rotation(self._round5_config())
        rotation_index = self.rotation.findData(saved_rotation)
        self.rotation.setCurrentIndex(rotation_index if rotation_index >= 0 else 0)
        self.rotation.currentIndexChanged.connect(self._rotation_changed)
        self._rotation_block(
            rotation_layout, "LCD", "lcd", "Girar só no WC", self.rotation,
            "Só o quadro enviado ao LCD do WC.",
        )
        side.addWidget(rotation)
        side.addStretch(1)
        self._display_box.addWidget(self.side_panel, 2)

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setObjectName("line")
        return line

    @staticmethod
    def _rotation_block(parent_layout, badge: str, kind: str, title: str, combo: QComboBox, caption: str) -> None:
        head = QHBoxLayout()
        head.setSpacing(8)
        tag = label(badge, "r5Badge")
        tag.setProperty("kind", kind)
        head.addWidget(tag)
        head.addWidget(label(title, "r5Field"), 1)
        parent_layout.addLayout(head)
        parent_layout.addWidget(combo)
        parent_layout.addWidget(label(caption, "small", wrap=True))

    def _preview_aspect(self) -> tuple[int, int]:
        """Proporção do painel; com giro de 90°/270° na prévia a largura e a altura trocam."""
        width, height = self._panel_size()
        angle = self._preview_rotation_angle() if hasattr(self, "preview_rotation") else 0
        return (height, width) if angle in (90, 270) else (width, height)

    def _reflow_display(self) -> None:
        """Duas colunas em janela larga; empilha o palco sobre os controles quando estreita."""
        if not hasattr(self, "_layout_body"):   # a página ainda está sendo montada
            return
        narrow = self.width() < 900
        direction = QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight
        if self._display_box.direction() != direction:
            self._display_box.setDirection(direction)
            self.side_panel.setMaximumWidth(16777215 if narrow else 440)
        # Editor de widgets: a lista passa para cima das propriedades quando falta largura.
        body_narrow = self.width() < 820
        body_direction = QBoxLayout.TopToBottom if body_narrow else QBoxLayout.LeftToRight
        if self._layout_body.direction() != body_direction:
            self._layout_body.setDirection(body_direction)
            self.layout_list.setMaximumWidth(16777215 if body_narrow else 240)

    def _build_library_tab(self) -> None:
        layout = QVBoxLayout(self.library_tab)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)

        actions = QWidget()
        actions.setObjectName("clear")
        actions_row = QHBoxLayout(actions)
        actions_row.setContentsMargins(0, 0, 0, 0)
        actions_row.setSpacing(8)
        self.add_media_btn = button("Adicionar arquivos", "primary")
        self.add_media_btn.clicked.connect(self._add_media)
        self.remove_media_btn = button("Remover da biblioteca")
        self.remove_media_btn.clicked.connect(self._remove_media)
        actions_row.addWidget(self.add_media_btn)
        actions_row.addWidget(self.remove_media_btn)
        library, library_layout = section(
            "Sua biblioteca de mídia",
            "Imagens, GIFs e vídeos importados ficam salvos localmente para reutilização.",
            action=actions,
        )

        self.media_list = QListWidget()
        self.media_list.setObjectName("r5Library")
        self.media_list.setAccessibleName("Biblioteca de mídia do ROUND5")
        self.media_list.setViewMode(QListView.IconMode)
        self.media_list.setResizeMode(QListView.Adjust)
        self.media_list.setMovement(QListView.Static)
        self.media_list.setWrapping(True)
        self.media_list.setUniformItemSizes(True)
        self.media_list.setSpacing(0)
        self.media_list.setGridSize(TILE_SIZE)
        self.media_list.setItemDelegate(MediaTileDelegate(self.media_list))
        self.media_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.media_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.media_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.media_list.setFrameShape(QFrame.NoFrame)
        self.media_list.setMouseTracking(True)
        self.media_list.setMinimumHeight(300)
        self.media_list.currentRowChanged.connect(self._media_selected)
        self.media_list.currentRowChanged.connect(lambda *_: self._update_library_selection())

        empty = QFrame()
        empty.setObjectName("r5Empty")
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(24, 40, 24, 40)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(1)
        for widget in (
            label("Nenhuma mídia na biblioteca", "h2"),
            label("Adicione imagens, GIFs ou vídeos para exibir no LCD do WC.", "muted"),
        ):
            widget.setAlignment(Qt.AlignCenter)
            empty_layout.addWidget(widget)
        empty_add = button("Adicionar arquivos", "primary")
        empty_add.clicked.connect(self._add_media)
        empty_layout.addSpacing(6)
        empty_layout.addWidget(empty_add, 0, Qt.AlignCenter)
        empty_layout.addStretch(1)

        self.library_stack = QStackedWidget()
        self.library_stack.addWidget(self.media_list)
        self.library_stack.addWidget(empty)
        self.library_stack.setCurrentIndex(1)
        library_layout.addWidget(self.library_stack, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.library_selection = label("", "muted")
        self.library_selection.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        footer.addWidget(self.library_selection, 1)
        self.open_display_btn = button("Abrir na aba Tela")
        self.open_display_btn.clicked.connect(lambda: self.tabs.setCurrentWidget(self.display_tab))
        footer.addWidget(self.open_display_btn)
        library_layout.addLayout(footer)
        layout.addWidget(library, 1)

        note = label(
            "Vídeo usa o mecanismo multimídia do Windows. A reprodução depende dos codecs disponíveis no sistema; "
            "MP4/H.264 é o formato mais compatível.",
            "small", wrap=True,
        )
        layout.addWidget(note)

    def _build_monitor_tab(self) -> None:
        layout = QVBoxLayout(self.monitor_tab)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(14)
        sensors, sensors_layout = section(
            "Fontes de hardware",
            "As leituras vêm do FanService existente no Syntra. Não é iniciado outro leitor de sensores.",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 130)
        grid.setColumnStretch(1, 1)
        sensors_layout.addLayout(grid)
        self.temperature = self._sensor_row(grid, "Temperatura CPU")
        self.gpu_temperature = self._sensor_row(grid, "Temperatura GPU")
        self.pump_rpm = self._sensor_row(grid, "RPM da bomba")
        self.fan_rpm = self._sensor_row(grid, "RPM das fans")
        self.temperature.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.temperature, "temperature_sensor"))
        self.gpu_temperature.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.gpu_temperature, "gpu_temperature_sensor"))
        self.pump_rpm.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.pump_rpm, "pump_rpm_sensor"))
        self.fan_rpm.currentIndexChanged.connect(
            lambda *_: self._save_sensor(self.fan_rpm, "fan_rpm_sensor"))
        sensors_layout.addWidget(self._divider())
        self.show_overlay = QCheckBox("Exibir layout personalizado sobre a mídia")
        self.show_overlay.setChecked(bool((self.win.manager.config.round5 or {}).get("show_overlay", False)))
        self.show_overlay.toggled.connect(self._overlay_changed)
        sensors_layout.addWidget(self.show_overlay)
        layout.addWidget(sensors)

        current, current_layout = section("Leituras atuais", "Atualizadas a cada segundo com os sensores escolhidos acima.")
        self.temperature_value = label("— °C", "tempValue")
        self.gpu_temperature_value = label("— °C", "tempValue")
        self.pump_value = label("— RPM", "tempValue")
        self.fan_value = label("— RPM", "tempValue")
        tiles = QGridLayout()
        tiles.setHorizontalSpacing(12)
        for column, (caption, value) in enumerate((
            ("CPU", self.temperature_value), ("GPU", self.gpu_temperature_value),
            ("Bomba", self.pump_value), ("Fans", self.fan_value),
        )):
            tiles.addWidget(self._metric_tile(caption, value), 0, column)
            tiles.setColumnStretch(column, 1)
        current_layout.addLayout(tiles)
        layout.addWidget(current)
        layout.addStretch()

    # O editor oferece todo o catálogo de round5_model.SENSOR_KINDS (mesmas leituras do Overlay).
    EDITOR_WIDGET_TYPES = tuple(model.WIDGET_TYPES)

    def _build_layout_tab(self) -> None:
        layout = QVBoxLayout(self.layout_tab)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)

        editor, editor_layout = section(
            "Editor visual do LCD",
            "Arraste cada sensor para onde quiser na tela do LCD. A vista segue o \"Girar só na tela\"; "
            "o layout é salvo localmente e vale para qualquer mídia.",
        )
        self.canvas = LayoutCanvas(
            self, self._panel_size, self._sensor_values, self._save_layout_specs,
        )
        self.canvas.set_view_rotation(model.preview_rotation(self._round5_config()))
        editor_layout.addWidget(self.canvas.view, 1)

        add_row = QHBoxLayout()
        self.layout_type_combo = QComboBox()
        self.layout_type_combo.setAccessibleName("Tipo de widget a adicionar")
        self.layout_type_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.layout_type_combo.setMinimumContentsLength(8)
        for group, kinds in model.catalog():
            for kind in kinds:
                self.layout_type_combo.addItem(f"{group} · {kind.name}", kind.id)
        add_row.addWidget(self.layout_type_combo, 1)
        self.layout_add_btn = button("Adicionar widget", "primary")
        self.layout_add_btn.clicked.connect(self._add_layout_widget)
        add_row.addWidget(self.layout_add_btn)
        self.layout_duplicate_btn = button("Duplicar")
        self.layout_duplicate_btn.clicked.connect(self._duplicate_layout_widget)
        add_row.addWidget(self.layout_duplicate_btn)
        self.layout_remove_btn = button("Remover selecionado")
        self.layout_remove_btn.clicked.connect(self._remove_layout_widget)
        add_row.addWidget(self.layout_remove_btn)
        editor_layout.addLayout(add_row)

        self._layout_body = QBoxLayout(QBoxLayout.LeftToRight)   # lista ao lado das propriedades (empilha se estreito)
        body = self._layout_body
        body.setSpacing(12)
        self.layout_list = QListWidget()
        self.layout_list.setMaximumWidth(240)
        self.layout_list.setMinimumHeight(120)
        self.layout_list.setAccessibleName("Widgets do LCD (marque para exibir)")
        self.layout_list.setToolTip("Marque para exibir ou ocultar. Clique para editar o widget.")
        self.layout_list.currentRowChanged.connect(self._layout_row_changed)
        self.layout_list.itemChanged.connect(self._layout_list_item_changed)
        body.addWidget(self.layout_list)

        props = QVBoxLayout()
        first = QHBoxLayout()
        self.layout_label_edit = QLineEdit()
        self.layout_label_edit.setPlaceholderText("Rótulo ou texto do widget selecionado")
        self.layout_label_edit.editingFinished.connect(self._apply_layout_properties)
        first.addWidget(self.layout_label_edit, 1)
        self.layout_font_combo = QFontComboBox()
        self.layout_font_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.layout_font_combo.setMinimumContentsLength(8)
        self.layout_label_edit.setMinimumWidth(120)
        self.layout_font_combo.setAccessibleName("Fonte do widget")
        self.layout_font_combo.currentFontChanged.connect(self._layout_prop_changed)
        first.addWidget(self.layout_font_combo, 1)
        self.layout_font_size = QSpinBox()
        self.layout_font_size.setRange(*model.FONT_SIZE_RANGE)
        self.layout_font_size.setValue(22)
        self.layout_font_size.setSuffix(" px")
        self.layout_font_size.setAccessibleName("Tamanho da fonte")
        self.layout_font_size.valueChanged.connect(self._layout_prop_changed)
        first.addWidget(self.layout_font_size)
        self.layout_color_btn = button("Cor do texto")
        self.layout_color_btn.clicked.connect(self._choose_layout_color)
        first.addWidget(self.layout_color_btn)
        props.addLayout(first)

        second = QHBoxLayout()
        self.layout_bold = QCheckBox("Negrito")
        self.layout_show_label = QCheckBox("Rótulo")
        self.layout_show_unit = QCheckBox("Unidade")
        for box in (self.layout_bold, self.layout_show_label, self.layout_show_unit):
            box.toggled.connect(self._layout_prop_changed)
            second.addWidget(box)
        self.layout_decimals = QSpinBox()
        self.layout_decimals.setRange(0, 3)
        self.layout_decimals.setPrefix("casas: ")
        self.layout_decimals.setAccessibleName("Casas decimais")
        self.layout_decimals.valueChanged.connect(self._layout_prop_changed)
        second.addWidget(self.layout_decimals)
        second.addStretch()
        props.addLayout(second)

        third = QHBoxLayout()
        third.addStretch()
        third.addWidget(label("X", "field"))
        self.layout_x = QSpinBox()
        self.layout_y = QSpinBox()
        for spin, name in ((self.layout_x, "Posição X"), (self.layout_y, "Posição Y")):
            spin.setRange(-2000, 4000)
            spin.setAccessibleName(name)
            spin.valueChanged.connect(self._layout_position_changed)
        third.addWidget(self.layout_x)
        third.addWidget(label("Y", "field"))
        third.addWidget(self.layout_y)
        self.layout_apply_btn = button("Aplicar")
        self.layout_apply_btn.clicked.connect(self._apply_layout_properties)
        third.addWidget(self.layout_apply_btn)
        props.addLayout(third)
        props.addStretch()
        body.addLayout(props, 1)
        editor_layout.addLayout(body)

        self.layout_overlay_check = QCheckBox("Exibir sobre a mídia (imagem, GIF, vídeo e jogos)")
        self.layout_overlay_check.setChecked(self.show_overlay.isChecked())
        self.layout_overlay_check.toggled.connect(self.show_overlay.setChecked)
        self.show_overlay.toggled.connect(self._sync_overlay_check)
        editor_layout.addWidget(self._divider())
        editor_layout.addWidget(self.layout_overlay_check)
        action_row = QHBoxLayout()
        action_row.addStretch()
        self.layout_save_btn = button("Salvar layout")
        self.layout_save_btn.clicked.connect(self._persist_layout)
        self.layout_send_btn = button("Enviar layout personalizado", "primary")
        self.layout_send_btn.clicked.connect(self._send_layout_only)
        action_row.addWidget(self.layout_save_btn)
        action_row.addWidget(self.layout_send_btn)
        editor_layout.addLayout(action_row)
        layout.addWidget(editor, 1)

        self.layout_hint = label(
            "Dica: arraste o sensor sobre a tela ou digite X/Y. Ele usa as mesmas leituras do Overlay; "
            "CPU/GPU/bomba/fans seguem os sensores escolhidos em Monitoramento e o FPS só tem valor com o "
            "Overlay ligado.",
            "muted", wrap=True,
        )
        layout.addWidget(self.layout_hint)
        self._updating_props = False
        self.canvas.structureChanged.connect(self._refresh_layout_list)
        self.canvas.itemMoved.connect(self._layout_item_moved)
        self.layout_scene.selectionChanged.connect(self._layout_selection_changed)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._load_layout_items()
        self._set_layout_background(QImage())
        self._load_layout_props(None)

    # -- acesso ao canvas (nomes mantidos para o caminho de envio e os testes) --------------
    @property
    def layout_scene(self):
        return self.canvas.scene

    @property
    def layout_view(self):
        return self.canvas.view

    @property
    def layout_bg_item(self):
        return self.canvas.bg_item

    @property
    def _layout_text_items(self) -> list[DraggableLayoutTextItem]:
        return self.canvas.items

    def _panel_size(self) -> tuple[int, int]:
        status = self.win.round5.status()
        return status.width or 480, status.height or 480

    def _sensor_values(self) -> dict:
        # Mesmas fontes do Overlay: leituras do FanService, RAM do Windows e o medidor de FPS dele.
        fps_stats = None
        monitor = getattr(getattr(self.win, "overlay", None), "fps", None)
        if monitor is not None and getattr(monitor, "running", False):
            try:
                fps_stats = monitor.current()[1]
            except Exception:  # medidor de FPS nunca derruba o desenho dos sensores
                fps_stats = None
        return model.sensor_values(
            self.win.fans.snapshot(), self._round5_config(), fps_stats=fps_stats, ram=overlay_module.system_ram(),
        )

    def _layout_config(self) -> dict:
        cfg = self._round5_config()
        if not isinstance(cfg.get("layout"), dict) or not isinstance(cfg["layout"].get("items"), list):
            model.normalize_config(cfg)
        return cfg["layout"]

    def _save_layout_specs(self, specs: list[dict]) -> None:
        self._layout_config()["items"] = specs
        self.win.manager.save()

    def _load_layout_items(self) -> None:
        self.canvas.load(self._layout_config()["items"])

    def _persist_layout(self) -> None:
        self.canvas.persist()

    def _add_layout_widget(self) -> None:
        self.canvas.add(str(self.layout_type_combo.currentData() or "text"))
        self._layout_selection_changed()

    def _duplicate_layout_widget(self) -> None:
        item = self._editing_item()
        if item is not None:
            self.canvas.duplicate(item)
            self._layout_selection_changed()

    def _remove_layout_widget(self) -> None:
        item = self._editing_item()
        if item is not None:
            self.canvas.remove([item])   # também remove widget oculto (o Qt não seleciona oculto na cena)
        self._layout_selection_changed()

    def _sync_overlay_check(self, enabled: bool) -> None:
        self.layout_overlay_check.blockSignals(True)
        self.layout_overlay_check.setChecked(bool(enabled))
        self.layout_overlay_check.blockSignals(False)

    # -- lista de widgets e painel de propriedades -----------------------------------------
    @staticmethod
    def _layout_item_title(spec: dict) -> str:
        kind = model.SENSOR_KINDS.get(str(spec.get("type")))
        name = kind.name if kind else str(spec.get("type"))
        detail = spec.get("text") if spec.get("type") == "text" else spec.get("label")
        return f"{name} · {detail}" if detail and detail != name else name

    def _editing_item(self) -> DraggableLayoutTextItem | None:
        """Widget em edição: o da lista (inclui os ocultos) ou, sem lista, o selecionado na cena."""
        row = self.layout_list.currentRow() if hasattr(self, "layout_list") else -1
        if 0 <= row < len(self.canvas.items):
            return self.canvas.items[row]
        return self.canvas.selected()

    def _refresh_layout_list(self) -> None:
        keep = self._editing_item()
        self.layout_list.blockSignals(True)
        self.layout_list.clear()
        for item in self.canvas.items:
            row = QListWidgetItem(self._layout_item_title(item.spec))
            row.setFlags(row.flags() | Qt.ItemIsUserCheckable)
            row.setCheckState(Qt.Checked if item.spec.get("visible", True) else Qt.Unchecked)
            self.layout_list.addItem(row)
        selected = self.canvas.selected() or keep
        index = self.canvas.items.index(selected) if selected in self.canvas.items else -1
        self.layout_list.setCurrentRow(index)
        self.layout_list.blockSignals(False)
        self._load_layout_props(self._editing_item())

    def _layout_row_changed(self, row: int) -> None:
        item = self.canvas.items[row] if 0 <= row < len(self.canvas.items) else None
        self.canvas.select(item)
        self._load_layout_props(item)

    def _layout_list_item_changed(self, row_item: QListWidgetItem) -> None:
        row = self.layout_list.row(row_item)
        if not 0 <= row < len(self.canvas.items):
            return
        item = self.canvas.items[row]
        item.spec["visible"] = row_item.checkState() == Qt.Checked
        self.canvas.restyle(item, defer=True)
        if item is self._editing_item():
            self._load_layout_props(item)

    def _layout_selection_changed(self) -> None:
        selected = self.canvas.selected()
        if selected is not None:
            index = self.canvas.items.index(selected)
            if self.layout_list.currentRow() != index:
                self.layout_list.blockSignals(True)
                self.layout_list.setCurrentRow(index)
                self.layout_list.blockSignals(False)
        else:
            current = self._editing_item()
            if current is None or current.spec.get("visible", True):
                self.layout_list.blockSignals(True)
                self.layout_list.setCurrentRow(-1)   # clicou no fundo: nada em edição (oculto continua)
                self.layout_list.blockSignals(False)
        self._load_layout_props(self._editing_item())

    def _load_layout_props(self, item: DraggableLayoutTextItem | None) -> None:
        self._updating_props = True
        try:
            controls = (
                self.layout_label_edit, self.layout_font_combo, self.layout_font_size, self.layout_color_btn,
                self.layout_bold, self.layout_show_label, self.layout_show_unit, self.layout_decimals,
                self.layout_x, self.layout_y, self.layout_apply_btn, self.layout_duplicate_btn,
                self.layout_remove_btn,
            )
            for control in controls:
                control.setEnabled(item is not None)
            if item is None:
                self.layout_label_edit.clear()
                self._set_color_swatch("")
                return
            spec = item.spec
            is_text = spec.get("type") == "text"
            has_value = spec.get("type") not in ("text", "clock")
            text_value = spec.get("text") if is_text else spec.get("label", "")
            self.layout_label_edit.setText(str(text_value or ""))
            self.layout_label_edit.setPlaceholderText("Texto exibido" if is_text else "Rótulo do sensor")
            self.layout_font_combo.setCurrentFont(QFont(str(spec.get("font") or model.DEFAULT_FONT)))
            self.layout_font_size.setValue(max(8, min(72, int(spec.get("font_size", 22)))))
            self.layout_bold.setChecked(bool(spec.get("bold", True)))
            self.layout_show_label.setChecked(bool(spec.get("show_label", True)))
            self.layout_show_unit.setChecked(bool(spec.get("show_unit", True)))
            self.layout_decimals.setValue(int(spec.get("decimals", 0)))
            self.layout_show_label.setEnabled(has_value)
            self.layout_show_unit.setEnabled(has_value)
            self.layout_decimals.setEnabled(has_value)
            self.layout_x.setValue(int(round(item.pos().x())))
            self.layout_y.setValue(int(round(item.pos().y())))
            self._set_color_swatch(str(spec.get("color") or "#FFFFFF"))
        finally:
            self._updating_props = False

    def _set_color_swatch(self, color_text: str) -> None:
        pixmap = QPixmap(14, 14)
        color = QColor(color_text)
        pixmap.fill(color if color.isValid() else Qt.transparent)
        self.layout_color_btn.setIcon(QIcon(pixmap))

    def _layout_item_moved(self, item) -> None:
        if item is self._editing_item() and not self._updating_props:
            self._updating_props = True
            self.layout_x.setValue(int(round(item.pos().x())))
            self.layout_y.setValue(int(round(item.pos().y())))
            self._updating_props = False

    def _layout_position_changed(self, *_args) -> None:
        item = self._editing_item()
        if item is None or self._updating_props:
            return
        self.canvas.move_item(item, self.layout_x.value(), self.layout_y.value())

    def _layout_prop_changed(self, *_args) -> None:
        if not self._updating_props:
            self._apply_layout_properties(live=True)

    def _apply_layout_properties(self, *_args, live: bool = False) -> None:
        selected = self._editing_item()
        if selected is None or self._updating_props:
            return
        spec = selected.spec
        text_value = self.layout_label_edit.text().strip()
        if spec.get("type") == "text":
            spec["text"] = text_value or "TEXTO"
        else:
            kind = model.SENSOR_KINDS.get(str(spec.get("type")))
            spec["label"] = text_value or (kind.label if kind else "SENSOR")   # sem rótulo: use "Rótulo" desmarcado
        spec["font"] = self.layout_font_combo.currentFont().family() or model.DEFAULT_FONT
        spec["font_size"] = int(self.layout_font_size.value())
        spec["bold"] = self.layout_bold.isChecked()
        if spec.get("type") not in ("text", "clock"):
            spec["show_label"] = self.layout_show_label.isChecked()
            spec["show_unit"] = self.layout_show_unit.isChecked()
            spec["decimals"] = int(self.layout_decimals.value())
        self.canvas.restyle(selected, defer=live)
        row = self.canvas.items.index(selected)
        if 0 <= row < self.layout_list.count():
            self.layout_list.blockSignals(True)
            self.layout_list.item(row).setText(self._layout_item_title(spec))
            self.layout_list.blockSignals(False)

    def _choose_layout_color(self) -> None:
        selected = self._editing_item()
        if selected is None:
            return
        current = QColor(str(selected.spec.get("color") or "#FFFFFF"))
        color = QColorDialog.getColor(current, self, "Cor do widget ROUND5")
        if not color.isValid():
            return
        selected.spec["color"] = color.name()
        self._set_color_swatch(color.name())
        self.canvas.restyle(selected)

    def _update_layout_values(self, force: bool = False) -> None:
        if hasattr(self, "canvas"):
            self.canvas.update_values(force)

    def _set_layout_background(self, image: QImage) -> None:
        self.canvas.set_background(image)

    def _layout_view_fit(self) -> None:
        if hasattr(self, "canvas"):
            self.canvas.fit()

    def _render_layout_image(self) -> QImage:
        return self.canvas.render(self._media_background)

    def _lcd_rotation_angle(self) -> int:
        """Ângulo efetivo do quadro enviado ao LCD (manual ou compensação automática do hardware)."""
        status = self.win.round5.status()
        default_rotate = (status.region_profile or {}).get("defaultRotate")
        return resolve_display_rotation(status.angle, self.rotation.currentData(), default_rotate)

    def _apply_display_rotation(self, image: QImage) -> QImage:
        if image.isNull():
            return image
        status = self.win.round5.status()
        return rotate_frame(image, self._lcd_rotation_angle(), status.width or None, status.height or None)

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
        self._update_stream_state()
        self._render_and_send_layout()

    def _tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.layout_tab:
            self._set_layout_background(self._media_background)
            self._update_layout_values(force=True)

    @staticmethod
    def _sensor_row(grid: QGridLayout, title: str) -> QComboBox:
        row = grid.rowCount()
        grid.addWidget(label(title, "r5Field"), row, 0, Qt.AlignVCenter)
        combo = QComboBox()
        combo.setMinimumWidth(240)
        combo.setAccessibleName(title)
        grid.addWidget(combo, row, 1)
        return combo

    @staticmethod
    def _metric_tile(caption: str, value_widget: QWidget) -> QFrame:
        """Cartão com o nome da leitura (CPU, GPU…) em cima e o valor atual em destaque."""
        tile = QFrame()
        tile.setObjectName("r5Tile")
        box = QVBoxLayout(tile)
        box.setContentsMargins(16, 12, 16, 14)
        box.setSpacing(4)
        box.addWidget(label(caption.upper(), "navGroup"))
        box.addWidget(value_widget)
        return tile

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
            kind = media_kind(path)
            item = QListWidgetItem(display_name(path))
            item.setData(Qt.UserRole, str(path))
            item.setData(KIND_ROLE, kind)
            item.setToolTip(f"{path.name}\n{KIND_LABEL[kind].capitalize()}")
            if preferred and str(path) == str(preferred):
                selected_row = self.media_list.count()
            if not path.is_file():
                item.setData(MISSING_ROLE, True)
                item.setToolTip(f"{path.name}\nO arquivo foi removido ou movido.")
            elif kind != "video":   # vídeo não tem miniatura: o cartão mostra o ícone de reprodução
                cached = self._thumbs.get(str(path))
                if cached is not None:
                    item.setData(Qt.DecorationRole, cached)
                else:
                    self._thumbs.request(str(path))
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
        self._update_library_selection()
        self._update_stream_state()

    def _thumb_loaded(self, path: str, pixmap: QPixmap) -> None:
        for row in range(self.media_list.count()):
            item = self.media_list.item(row)
            if str(item.data(Qt.UserRole)) == path:
                item.setData(Qt.DecorationRole, pixmap)

    def _update_library_selection(self) -> None:
        """Contador, rodapé "selecionado" e botões da biblioteca (e o estado vazio, sem nenhum arquivo)."""
        count = self.media_list.count()
        self.library_stack.setCurrentIndex(0 if count else 1)
        item = self.media_list.currentItem()
        self.remove_media_btn.setEnabled(item is not None)
        self.open_display_btn.setEnabled(item is not None)
        total = f"{count} arquivo" + ("" if count == 1 else "s")
        if item is None:
            self.library_selection.setText(f"{total} · nenhum selecionado" if count else "")
        else:
            self.library_selection.setText(f"{total} · selecionado: {item.text()}")

    def _update_stream_state(self) -> None:
        """Etiqueta de estado (parado, transmitindo, pausado) e legenda da mídia sob a pré-visualização."""
        if not hasattr(self, "stream_pill"):
            return
        if self._sending and self._paused:
            state, text = "paused", "Pausado"
        elif self._sending:
            state, text = "live", "Layout no LCD" if self._layout_only else "Transmitindo"
        else:
            state, text = "idle", "Parado"
        if self.stream_pill.property("state") != state:
            self.stream_pill.setProperty("state", state)
            repolish(self.stream_pill)
        self.stream_pill.setText(text)
        self.pause_btn.setEnabled(self._sending)
        self.stop_btn.setEnabled(self._sending)

        kind = ""
        if self._layout_only:
            name = "Layout personalizado dos sensores"
        elif self._selected_path is not None:
            name, kind = display_name(self._selected_path), media_kind(self._selected_path)
        else:
            name = "Nenhuma mídia selecionada"
        self.now_playing.setText(name)
        self.now_playing.setToolTip(name)
        if self.media_badge.property("kind") != kind:
            self.media_badge.setProperty("kind", kind)
            repolish(self.media_badge)
        self.media_badge.setText(KIND_LABEL.get(kind, ""))
        self.media_badge.setVisible(bool(kind))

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
        self._thumbs.forget(str(path_text))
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
        self._video_problem = ""
        self._update_stream_state()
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
        self._update_stream_state()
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
        self._update_stream_state()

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
        self._update_stream_state()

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
        try:
            if not frame.isValid():
                return
            now = time.monotonic()
            status = self.win.round5.status()
            if self._sending and now - self._last_video_frame_at < 1.0 / max(1, status.live_rate):
                return
            if self._sending:
                self._last_video_frame_at = now
            image = frame.toImage()
            if image.isNull():
                # O conversor de CPU do Qt 6.12 não converte vídeo de 10 bits
                # (HEVC/HDR de celular) e devolvia imagem nula em silêncio.
                self._report_video_problem(
                    "Este vídeo usa um formato de cor que o Qt não consegue converter "
                    f"({self._frame_format_name(frame)}). Converta para H.264 de 8 bits."
                )
                return
            # QVideoFrame pode reciclar o buffer ao sair do callback.
            self._display_image(image.copy(), send=self._sending and not self._paused)
        except Exception:
            # Um erro por quadro não pode derrubar a reprodução nem passar em branco.
            log.exception("ROUND5: falha ao processar quadro de vídeo de %s", self._selected_path)
            self._report_video_problem("Falha ao processar o vídeo. Detalhes no log do Syntra.")

    @staticmethod
    def _frame_format_name(frame) -> str:
        try:
            return str(frame.pixelFormat()).rsplit(".", 1)[-1]
        except Exception:
            return "formato desconhecido"

    def _report_video_problem(self, message: str) -> None:
        if self._video_problem == message:
            return
        self._video_problem = message
        log.warning("ROUND5: %s (%s)", message, self._selected_path)
        self.connection.setText(message)
        if self._preview_frame.isNull():
            self.preview.setText(message)

    def _player_error(self, *_args) -> None:
        detail = self.player.errorString().strip()
        if detail:
            log.warning("ROUND5: QMediaPlayer falhou com %s: %s", self._selected_path, detail)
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
        self.stage.relayout()   # acompanha a proporção do painel e o giro só da prévia
        if self._preview_frame.isNull():
            return
        bounds = self.preview.contentsRect().size()
        if bounds.width() <= 0 or bounds.height() <= 0:
            return
        # Giro só da prévia (rotation_preview): o quadro enviado ao LCD usa _apply_display_rotation.
        shown = rotate_preview(self._preview_frame, self._preview_rotation_angle())
        pixmap = QPixmap.fromImage(shown).scaled(
            bounds, Qt.KeepAspectRatio, Qt.FastTransformation
        )
        self.preview.setPixmap(pixmap)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_display()
        self._render_preview()

    def _encode_jpeg(self, image: QImage, max_bytes: int) -> bytes | None:
        """Compressão adaptativa (ver ``lcd.frames.JpegEncoder``) no modo de renderização atual."""
        return self._encoder.encode(image, max_bytes, self.win.round5.render_mode())

    def _brightness_changed(self) -> None:
        value = self.brightness.value()
        self._round5_config()["brightness"] = value
        self.win.round5.set_brightness(value)
        self.win.manager.save()

    def _preview_rotation_angle(self) -> int:
        """Ângulo atual do controle "Girar só na tela" (não afeta o que vai ao LCD)."""
        return model.preview_rotation({"rotation_preview": self.preview_rotation.currentData()})

    def _preview_rotation_changed(self, *_args) -> None:
        # Só redesenha a prévia: nada é reenviado ao LCD e a reprodução em curso não é tocada.
        model.set_preview_rotation(self._round5_config(), self.preview_rotation.currentData())
        self.win.manager.save()
        self.canvas.set_view_rotation(self._preview_rotation_angle())   # o editor acompanha a prévia
        self._render_preview()

    def _rotation_changed(self, *_args) -> None:
        # Só o quadro do LCD do WC (rotation_lcd); a prévia continua como está.
        model.set_lcd_rotation(self._round5_config(), self.rotation.currentData())
        self.win.manager.save()
        if not self._source_image.isNull():
            self._display_image(self._source_image, send=self._sending and not self._paused)
        elif self._layout_only and self._sending and not self._paused:
            self._render_and_send_layout()

    def _render_mode_changed(self, *_args) -> None:
        mode = normalize_render_mode(self.render_mode_combo.currentData())
        self.win.round5.set_render_mode(mode)
        self._round5_config()["render_mode"] = mode
        self._encoder.reset(mode)
        self.win.manager.save()
        self._update_device_header(self.win.round5.status())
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
            self.connection.setText(
                f"Conectado em {status.port} · identidade confirmada pelo comando 0x06."
            )
        else:
            self.connection.setText(status.state)
        self._update_device_header(status)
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
        values = self._sensor_values()
        temp, gpu_temp = values.get("cpu_temp"), values.get("gpu_temp")
        pump, fan = values.get("pump_rpm"), values.get("fan_rpm")
        self.temperature_value.setText("— °C" if temp is None else f"{temp:.1f} °C")
        self.gpu_temperature_value.setText("— °C" if gpu_temp is None else f"{gpu_temp:.1f} °C")
        self.pump_value.setText("— RPM" if pump is None else f"{pump:.0f} RPM")
        self.fan_value.setText("— RPM" if fan is None else f"{fan:.0f} RPM")

    def shutdown(self) -> None:
        """Encerra a reprodução antes de a janela fechar.

        Sem isso o ``QMediaPlayer`` (threads do FFmpeg) era destruído junto com a janela, durante o
        encerramento do Qt, que é um dos pontos onde o vídeo derrubava o app ao sair.
        """
        self._layout_refresh_timer.stop()
        self.game_media.timer.stop()
        try:
            self._stop()
            self.player.setSource(QUrl())
        except Exception:
            log.exception("ROUND5: falha ao encerrar a reprodução")
        self._thumbs.wait(1500)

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
        self._update_device_header(status)
        self._update_metrics()
        self._update_layout_values()
