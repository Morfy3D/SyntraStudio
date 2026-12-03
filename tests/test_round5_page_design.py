"""Visual da página ROUND5: palco quadrado, biblioteca em grade, etiqueta de estado e cabeçalho do controlador."""

import os
import time

import pytest

from syntra_studio.config import Config
from syntra_studio.devices.openrgb_fake import FakeBackend
from syntra_studio.manager import Manager


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def _wait(qapp, cond, ms=3000):
    from PySide6.QtCore import QEventLoop

    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < ms / 1000:
        qapp.processEvents(QEventLoop.AllEvents, 20)
    return cond()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from syntra_studio.gui import app as gui

    m = Manager(Config(), config_path=tmp_path / "config.json", openrgb_backend=FakeBackend())
    win = gui.MainWindow(m)
    win.tray = None
    win.show()
    win.scan()
    assert _wait(qapp, lambda: not win.scanning and len(win.devices) == 3)
    yield win
    win._quitting = True
    win.close()


def _detected(win, **extra):
    from syntra_studio.round5 import Round5Status

    base = dict(detected=True, port="COM3", model="TXW818-ST7701S-4.0inch", firmware="3.1", width=480,
                height=480, max_frame_kb=30, live_rate=25, state="Conectado")
    base.update(extra)
    win.round5._set_status(Round5Status(**base))


def _png(path, color=0xFF3366AA, size=(300, 200)):
    from PySide6.QtGui import QImage

    image = QImage(size[0], size[1], QImage.Format.Format_RGB32)
    image.fill(color)
    assert image.save(str(path))
    return path


# ------------------------------------------------------------- helpers da biblioteca
def test_media_kind_and_display_name_strip_the_import_prefix():
    from syntra_studio.gui.lcd.library_grid import display_name, media_kind

    assert media_kind("a.PNG") == "image" and media_kind("x.gif") == "gif"
    assert all(media_kind(f"v{ext}") == "video" for ext in (".mp4", ".mkv", ".mov", ".m2v", ".avi", ".webm"))
    assert display_name("0e19384f0d_WhatsApp Image.jpg") == "WhatsApp Image"
    assert display_name("sem_prefixo.png") == "sem_prefixo"   # só o prefixo de 10 hexadecimais sai


def test_load_thumbnail_is_a_centered_square_and_null_for_bad_files(qapp, tmp_path):
    from syntra_studio.gui.lcd.library_grid import THUMB_PX, load_thumbnail

    wide = _png(tmp_path / "wide.png", size=(1200, 400))
    thumb = load_thumbnail(str(wide))
    assert thumb.width() == thumb.height() and 0 < thumb.width() <= THUMB_PX
    small = load_thumbnail(str(_png(tmp_path / "small.png", size=(40, 30))))
    assert (small.width(), small.height()) == (30, 30)   # miniatura pequena não é ampliada
    (tmp_path / "quebrado.png").write_bytes(b"isto nao e uma imagem")
    assert load_thumbnail(str(tmp_path / "quebrado.png")).isNull()
    assert load_thumbnail(str(tmp_path / "nao-existe.png")).isNull()


def test_thumbnail_loader_decodes_in_background_and_caches(qapp, tmp_path):
    from syntra_studio.gui.lcd.library_grid import ThumbnailLoader

    loader = ThumbnailLoader()
    seen = []
    loader.loaded.connect(lambda path, pixmap: seen.append((path, pixmap.width())))
    good = str(_png(tmp_path / "a.png"))
    loader.request(good)
    loader.request(good)   # pedido repetido não decodifica de novo
    loader.request(str(tmp_path / "ausente.png"))
    assert _wait(qapp, lambda: loader.get(good) is not None)
    assert [p for p, _w in seen] == [good]
    assert loader.get(str(tmp_path / "ausente.png")) is None
    loader.forget(good)
    assert loader.get(good) is None
    loader.wait()


# --------------------------------------------------------------------- palco quadrado
def test_aspect_stage_keeps_the_panel_aspect_and_follows_rotation(qapp):
    from PySide6.QtWidgets import QLabel

    from syntra_studio.gui.lcd.stage import AspectStage

    child = QLabel()
    ratio = [(480, 480)]
    stage = AspectStage(child, lambda: ratio[0])
    stage.resize(800, 500)
    stage.relayout()
    assert (child.width(), child.height()) == (500, 500)
    assert child.x() == 150 and child.y() == 0   # centralizado

    ratio[0] = (480, 272)
    stage.relayout()
    assert child.width() == 800 and abs(child.width() / child.height() - 480 / 272) < 0.02
    ratio[0] = (272, 480)   # painel girado 90°
    stage.relayout()
    assert child.height() == 500 and abs(child.width() / child.height() - 272 / 480) < 0.02

    ratio[0] = (0, 0)   # sem dado do painel: cai para o quadrado
    stage.relayout()
    assert child.width() == child.height()


def test_round5_preview_is_square_for_a_square_lcd_and_swaps_with_rotation(qapp, window):
    page = window.round5_page
    _detected(window, width=480, height=272)
    page.resize(1300, 900)
    qapp.processEvents()
    page.preview_rotation.setCurrentIndex(page.preview_rotation.findData(0))
    page.stage.relayout()
    assert page.preview.width() > page.preview.height()
    page.preview_rotation.setCurrentIndex(page.preview_rotation.findData(90))
    qapp.processEvents()
    assert page.preview.height() > page.preview.width()
    _detected(window, width=480, height=480)
    page.stage.relayout()
    assert page.preview.width() == page.preview.height()


# ---------------------------------------------------------------- biblioteca em grade
def test_library_grid_shows_tiles_with_kind_and_missing_state(qapp, window, tmp_path):
    from PySide6.QtCore import Qt

    from syntra_studio.gui.lcd.library_grid import KIND_ROLE, MISSING_ROLE

    page = window.round5_page
    _detected(window)
    page.refresh()
    assert page.library_stack.currentIndex() == 1   # nenhuma mídia: estado vazio com chamada para adicionar
    assert not page.remove_media_btn.isEnabled() and not page.open_display_btn.isEnabled()
    assert page.library_selection.text() == ""

    image = _png(tmp_path / "0123456789_foto.png")
    video = tmp_path / "abcdef0123_clipe.mp4"
    video.write_bytes(b"")
    cfg = window.manager.config.round5
    cfg["media"] = [str(image), str(video), str(tmp_path / "sumiu.gif")]
    cfg["last_media"] = str(image)
    page.refresh()

    assert page.library_stack.currentIndex() == 0
    assert page.media_list.count() == 3
    items = [page.media_list.item(i) for i in range(3)]
    assert [i.data(KIND_ROLE) for i in items] == ["image", "video", "gif"]
    assert [bool(i.data(MISSING_ROLE)) for i in items] == [False, False, True]
    assert items[0].text() == "foto"   # sem o prefixo do arquivo importado
    assert "removido ou movido" in items[2].toolTip()
    assert page.remove_media_btn.isEnabled() and "selecionado: foto" in page.library_selection.text()
    assert _wait(qapp, lambda: items[0].data(Qt.DecorationRole) is not None)   # miniatura chegou da thread
    assert items[1].data(Qt.DecorationRole) is None   # vídeo mostra o ícone de reprodução, sem miniatura


def test_library_tile_delegate_paints_every_state_without_error(qapp, window, tmp_path):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QStyleOptionViewItem

    from syntra_studio.gui.lcd.library_grid import TILE_SIZE, MediaTileDelegate

    page = window.round5_page
    cfg = window.manager.config.round5
    image = _png(tmp_path / "1111111111_a.png")
    cfg["media"] = [str(image), str(tmp_path / "2222222222_b.mp4"), str(tmp_path / "3333333333_c.gif")]
    page.refresh()
    delegate = page.media_list.itemDelegate()
    assert isinstance(delegate, MediaTileDelegate) and delegate.sizeHint(None, None) == TILE_SIZE
    canvas = QImage(TILE_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    for row in range(page.media_list.count()):
        canvas.fill(0)
        painter = QPainter(canvas)
        option = QStyleOptionViewItem()
        option.rect = canvas.rect()
        option.font = page.font()
        delegate.paint(painter, option, page.media_list.model().index(row, 0))
        painter.end()
        assert canvas.pixelColor(TILE_SIZE.width() // 2, TILE_SIZE.height() // 2).alpha() > 0   # algo foi desenhado


def test_removing_the_last_media_returns_to_the_empty_state(qapp, window, tmp_path):
    page = window.round5_page
    _detected(window)
    imported = page._media_root() / "0123456789_unica.png"
    _png(imported)
    window.manager.config.round5["media"] = [str(imported)]
    page.refresh()
    assert page.media_list.count() == 1 and page.library_stack.currentIndex() == 0
    page.media_list.setCurrentRow(0)
    page._remove_media()
    assert page.media_list.count() == 0 and page.library_stack.currentIndex() == 1
    assert not page.remove_media_btn.isEnabled()
    assert page.now_playing.text() == "Nenhuma mídia selecionada" and not page.media_badge.isVisibleTo(page)


# --------------------------------------------------------- estado de reprodução e cabeçalho
def test_stream_pill_and_buttons_follow_the_playback_state(qapp, window, tmp_path):
    page = window.round5_page
    _detected(window)
    page.refresh()
    assert page.stream_pill.text() == "Parado" and page.stream_pill.property("state") == "idle"
    assert not page.pause_btn.isEnabled() and not page.stop_btn.isEnabled()

    page._sending, page._paused = True, False
    page._update_stream_state()
    assert page.stream_pill.text() == "Transmitindo" and page.stream_pill.property("state") == "live"
    assert page.pause_btn.isEnabled() and page.stop_btn.isEnabled()

    page._pause()
    assert page.stream_pill.property("state") == "paused" and page.pause_btn.text() == "Retomar"
    page._pause()
    assert page.stream_pill.property("state") == "live" and page.pause_btn.text() == "Pausar"

    page._layout_only = True
    page._update_stream_state()
    assert page.stream_pill.text() == "Layout no LCD" and "Layout personalizado" in page.now_playing.text()

    page._stop()
    assert page.stream_pill.property("state") == "idle" and not page._sending
    assert not page.pause_btn.isEnabled()


def test_device_header_shows_chips_when_connected_and_the_reason_when_not(qapp, window):
    from syntra_studio.round5 import Round5Status

    page = window.round5_page
    _detected(window, width=480, height=480, firmware="3.1", port="COM3")
    page.refresh()
    chips = [c.text() for c in page._device_chips]
    assert "Porta COM3" in chips and "480 × 480" in chips and "Firmware 3.1" in chips
    assert "30 KiB · 25 FPS" in chips and any(c.startswith("Giro no WC") for c in chips)
    assert page.device_model.text() == "TXW818-ST7701S-4.0inch"
    assert page.status_dot.property("state") == "ok" and page.device_details.isHidden()

    window.round5._set_status(Round5Status(detected=False, state="Controlador não encontrado",
                                           error="Porta COM3 ocupada por outro programa"))
    page.refresh()
    assert all(not c.text() for c in page._device_chips)
    assert page.device_model.text() == "ROUND5 Zephyro"
    assert page.status_dot.property("state") == "error"
    assert not page.device_details.isHidden() and "ocupada" in page.device_details.text()
    window.round5._set_status(Round5Status(detected=False, state="Procurando o controlador…"))
    page.refresh()
    assert page.status_dot.property("state") == "warn" and page.device_details.isHidden()


def test_flow_layout_wraps_chips_when_width_is_short(qapp):
    from PySide6.QtWidgets import QLabel, QWidget

    from syntra_studio.gui.lcd.stage import FlowLayout

    host = QWidget()
    flow = FlowLayout(host, spacing=6)
    labels = [QLabel(f"chip número {i}") for i in range(6)]
    for lbl in labels:
        flow.addWidget(lbl)
    wide, narrow = flow.heightForWidth(2000), flow.heightForWidth(200)
    assert narrow > wide
    host.resize(200, narrow)
    flow.setGeometry(host.rect())
    assert len({lbl.y() for lbl in labels}) > 1 and all(lbl.x() + lbl.width() <= 201 for lbl in labels)
    labels[1].hide()
    flow.invalidate()
    assert flow.count() == 6   # oculto continua no layout, só não ocupa espaço


def test_display_tab_reflows_between_two_columns_and_stacked(qapp, window):
    from PySide6.QtWidgets import QBoxLayout

    page = window.round5_page
    _detected(window)
    window.go("round5")
    window.resize(1600, 900)
    assert _wait(qapp, lambda: page.width() >= 900)
    assert page._display_box.direction() == QBoxLayout.LeftToRight and page.side_panel.maximumWidth() == 440
    assert page._layout_body.direction() == QBoxLayout.LeftToRight
    window.resize(window.minimumWidth(), 900)   # janela no tamanho mínimo: tudo empilha
    assert _wait(qapp, lambda: page.width() < 820)
    assert page._display_box.direction() == QBoxLayout.TopToBottom and page.side_panel.maximumWidth() > 440
    assert page._layout_body.direction() == QBoxLayout.TopToBottom
    window.resize(1600, 900)
    assert _wait(qapp, lambda: page.width() >= 900)
    assert page._display_box.direction() == QBoxLayout.LeftToRight
