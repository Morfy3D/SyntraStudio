"""Regressões da página ROUND5 que cruzam módulos: giros independentes, layout salvo, erros de vídeo e crash log.

Os testes usam um serviço de LCD falso (sem hardware). O que depende do LCD físico (cores reais, 30 FPS contínuos,
reconexão USB) fica fora e está listado no relatório de testes como bloqueado.
"""
from syntra_studio.gui import dialogs  # noqa: E402
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtMultimedia")

from syntra_studio import round5_model as model  # noqa: E402
from syntra_studio.round5 import Round5Status  # noqa: E402

SUPPORTED_MODEL = "TXW818-ST7701S-4.0inch"


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def _pump(qapp, cond, ms=4000):
    from PySide6.QtCore import QEventLoop

    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < ms / 1000:
        qapp.processEvents(QEventLoop.AllEvents, 20)
    return cond()


class FakeService:
    def __init__(self, width=480, height=480):
        self.frames = []
        self.streaming = []
        self.width, self.height = width, height

    def status(self):
        return Round5Status(detected=True, port="COM3", model=SUPPORTED_MODEL, firmware="3.1",
                            width=self.width, height=self.height, max_frame_kb=60, live_rate=25, state="ok")

    def render_mode(self):
        return "highPerformance"

    def set_frame(self, jpeg):
        self.frames.append(bytes(jpeg))

    def set_streaming(self, enabled):
        self.streaming.append(bool(enabled))

    def set_brightness(self, value):
        return value

    def request_scan(self):
        pass


class FakeWin:
    """Janela mínima: mesma Config/serviço entre páginas, para provar o que fica salvo."""

    def __init__(self, tmp_path):
        from syntra_studio.config import Config
        from syntra_studio.fans import Snapshot

        self.round5 = FakeService()
        self.saves = 0
        outer = self

        class _Manager:
            config = Config()

            def save(self):
                outer.saves += 1

        self.manager = _Manager()
        self.fans = type("Fans", (), {"snapshot": lambda self: Snapshot()})()
        self.current = "round5"
        self.tmp_path = tmp_path


@pytest.fixture
def env(qapp, tmp_path, monkeypatch):
    from syntra_studio import config as config_module
    from syntra_studio.gui.round5_page import Round5Page

    monkeypatch.setattr(config_module, "config_dir", lambda: tmp_path)
    win = FakeWin(tmp_path)
    page = Round5Page(win)
    win.page = page
    yield win, page
    page._stop()
    page.deleteLater()
    qapp.processEvents()


def _marked(size=480, block=80):
    """Fundo preto com um bloco branco no canto superior esquerdo (sobrevive à compressão JPEG)."""
    from PySide6.QtGui import QColor, QImage, QPainter

    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(QColor("#000000"))
    painter = QPainter(image)
    painter.fillRect(0, 0, block, block, QColor("#FFFFFF"))
    painter.end()
    return image


def _bright_corner(image) -> str:
    """Qual canto da imagem está claro: tl/tr/bl/br."""
    w, h = image.width(), image.height()
    probes = {"tl": (w // 8, h // 8), "tr": (w - w // 8, h // 8), "bl": (w // 8, h - h // 8), "br": (w - w // 8, h - h // 8)}
    lit = [name for name, (x, y) in probes.items() if image.pixelColor(x, y).lightness() > 180]
    assert len(lit) == 1, f"esperava um único canto claro, achei {lit}"
    return lit[0]


def _decode(jpeg):
    from PySide6.QtGui import QImage

    image = QImage.fromData(jpeg, "JPG")
    assert not image.isNull()
    return image


def _select_rotation(combo, value):
    index = combo.findData(value)
    assert index >= 0, f"{value!r} não existe no combo"
    combo.setCurrentIndex(index)


# ------------------------------------------------------------------ giro do LCD x giro da prévia
def test_lcd_rotation_changes_only_the_wire_frame_and_preview_rotation_only_the_preview(env):
    win, page = env
    cfg = win.manager.config.round5
    page._sending = True                                            # como no envio real ("Enviar para o LCD")
    _select_rotation(page.rotation, 0)
    page._display_image(_marked(), send=True)
    assert _bright_corner(_decode(win.round5.frames[-1])) == "tl"
    assert _bright_corner(page._preview_frame) == "tl"

    # 1) Giro só do LCD: o quadro enviado gira, a prévia (e o giro da prévia) ficam como estavam.
    sent_before = len(win.round5.frames)
    preview_before = page._preview_frame.copy()
    _select_rotation(page.rotation, 90)
    assert len(win.round5.frames) == sent_before + 1            # reenvia o quadro atual girado
    assert _bright_corner(_decode(win.round5.frames[-1])) == "tr"
    assert page._preview_frame == preview_before
    assert cfg["rotation_lcd"] == 90 and cfg["rotation"] == 90   # espelho para versões antigas
    assert cfg["rotation_preview"] == 0

    # 2) Giro só da prévia: nada novo vai ao LCD, o quadro enviado e o giro do LCD não mudam.
    sent_before = len(win.round5.frames)
    last_wire = win.round5.frames[-1]
    _select_rotation(page.preview_rotation, 180)
    assert len(win.round5.frames) == sent_before
    assert win.round5.frames[-1] == last_wire
    assert cfg["rotation_preview"] == 180 and cfg["rotation_lcd"] == 90
    assert _bright_corner(page.preview.pixmap().toImage()) == "br"   # a prévia mostra o giro de 180°

    # 3) Um quadro novo com os dois giros ativos: LCD segue só o giro do LCD.
    page._display_image(_marked(), send=True)
    assert _bright_corner(_decode(win.round5.frames[-1])) == "tr"
    assert _bright_corner(page._preview_frame) == "tl"           # fonte lógica da prévia continua sem giro


def test_layout_frame_sent_to_the_lcd_ignores_the_preview_rotation(env):
    win, page = env
    _select_rotation(page.rotation, 0)
    _select_rotation(page.preview_rotation, 0)
    page._render_and_send_layout()
    base = win.round5.frames[-1]

    _select_rotation(page.preview_rotation, 90)
    page._render_and_send_layout()
    assert win.round5.frames[-1] == base                          # o editor/prévia girados não mudam o LCD

    _select_rotation(page.rotation, 180)
    page._render_and_send_layout()
    assert win.round5.frames[-1] != base                          # o giro do LCD muda o quadro enviado


def test_rotations_survive_a_restart_independently(env, qapp):
    from syntra_studio.gui.round5_page import Round5Page

    win, page = env
    _select_rotation(page.rotation, 270)
    _select_rotation(page.preview_rotation, 90)
    reopened = Round5Page(win)
    try:
        assert reopened.rotation.currentData() == 270
        assert reopened.preview_rotation.currentData() == 90
        assert reopened.canvas.view_rotation == 90               # o editor acompanha só a prévia
    finally:
        reopened._stop()
        reopened.deleteLater()


# ------------------------------------------------------------------ layout dos sensores
def test_sensor_layout_persists_positions_in_logical_coordinates_whatever_the_preview_rotation(env, qapp):
    from syntra_studio.gui.round5_page import Round5Page

    win, page = env
    page.canvas.load([model.normalize_widget({"type": "cpu_temp", "x": 40, "y": 30, "font_size": 28}),
                      model.normalize_widget({"type": "gpu_temp", "x": 300, "y": 400, "font_size": 28})])
    for angle in (90, 180, 270, 0):
        _select_rotation(page.preview_rotation, angle)
        page.canvas.move_item(page.canvas.items[0], 123, 77)
        page.canvas.save_timer.stop()
        page._persist_layout()
        saved = win.manager.config.round5["layout"]["items"]
        assert (saved[0]["x"], saved[0]["y"]) == (123, 77)         # a rotação da vista nunca vaza para o arquivo
        assert (saved[1]["x"], saved[1]["y"]) == (300, 400)

    reopened = Round5Page(win)
    try:
        positions = [(int(i.pos().x()), int(i.pos().y())) for i in reopened.canvas.items]
        assert positions == [(123, 77), (300, 400)]
    finally:
        reopened._stop()
        reopened.deleteLater()


def test_dragging_far_outside_keeps_a_visible_piece_under_rotation_and_survives_reload(env, qapp):
    from syntra_studio.gui.round5_page import Round5Page

    win, page = env
    _select_rotation(page.preview_rotation, 90)
    page.canvas.load([model.normalize_widget({"type": "cpu_temp", "x": 40, "y": 30, "font_size": 28})])
    item = page.canvas.items[0]
    page.canvas.move_item(item, 5000, -400)                        # muito fora do painel
    scene_rect = page.canvas.scene.sceneRect()
    assert scene_rect.intersects(item.sceneBoundingRect())          # um pedaço continua visível/recuperável
    page.canvas.save_timer.stop()
    page._persist_layout()
    saved = win.manager.config.round5["layout"]["items"][0]
    assert (saved["x"], saved["y"]) == (item.pos().x(), item.pos().y())

    reopened = Round5Page(win)
    try:
        again = reopened.canvas.items[0]
        assert scene_rect.intersects(again.sceneBoundingRect())
        assert (again.pos().x(), again.pos().y()) == (item.pos().x(), item.pos().y())
    finally:
        reopened._stop()
        reopened.deleteLater()


# ------------------------------------------------------------------ caminhos de erro do vídeo
def test_corrupt_video_reports_a_player_error_and_the_page_keeps_working(env, qapp, tmp_path):
    from PySide6.QtCore import QUrl

    win, page = env
    broken = tmp_path / "quebrado.mp4"
    broken.write_bytes(b"isto nao e um mp4" * 200)
    page._selected_path = broken
    page.player.setSource(QUrl.fromLocalFile(str(broken)))
    page.player.play()
    assert _pump(qapp, lambda: page.connection.text().startswith("Falha ao reproduzir vídeo"), 8000), \
        f"o erro do player não chegou à interface: {page.connection.text()!r}"
    page._stop()                                                    # parar depois do erro não pode levantar
    assert not page._sending and win.round5.streaming[-1] is False
    # A página continua utilizável: uma imagem normal ainda chega ao LCD.
    page._display_image(_marked(), send=True)
    assert win.round5.frames


def test_player_error_without_detail_is_ignored(env):
    win, page = env
    before = page.connection.text()
    page._player_error()                                            # errorString() vazio
    assert page.connection.text() == before


def test_video_that_disappeared_from_disk_is_reported_and_not_sent(env, qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    win, page = env
    shown = []
    monkeypatch.setattr(dialogs, "information", lambda *a, **k: shown.append(a[2]))
    ghost = tmp_path / "apagado.mp4"                                # está na biblioteca, mas não existe mais
    win.manager.config.round5["media"] = [str(ghost)]
    page.refresh()
    assert page.media_list.count() == 1

    page._media_selected(0)
    assert page.preview.text() == "Arquivo indisponível" and page._selected_path is None
    page._send_selected()
    assert shown and "Selecione" in shown[0]
    assert win.round5.frames == [] and not page._sending


def test_frames_from_a_stopped_player_do_not_reach_the_lcd(env):
    """Frame atrasado do decoder depois de Parar não pode reaparecer no LCD nem na prévia."""
    from PySide6.QtGui import QColor, QImage

    win, page = env
    page._sending = True
    page._stop()

    class Frame:
        def isValid(self):
            return True

        def toImage(self):
            image = QImage(64, 64, QImage.Format_RGB32)
            image.fill(QColor("#ff0000"))
            return image

    page._last_video_frame_at = 0.0
    page._video_frame(Frame())
    assert win.round5.frames == []                                  # _display_image(send=False): só prévia


# ------------------------------------------------------------------ crash log e presença do LCD
def test_crash_log_is_written_next_to_the_config_and_survives_failures(monkeypatch, tmp_path):
    from syntra_studio.gui import app as gui

    enabled = []
    monkeypatch.setattr(gui, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(gui.faulthandler, "enable", lambda file=None, all_threads=True: enabled.append((file, all_threads)))
    monkeypatch.setattr(gui, "_crash_log", None)

    gui._enable_crash_log()
    path = tmp_path / "syntra-studio-crash.log"
    assert enabled and enabled[0][1] is True and not enabled[0][0].closed   # o arquivo fica aberto para o crash
    enabled[0][0].close()
    assert "Syntra Studio" in path.read_text(encoding="utf-8")

    # Arquivo grande demais é recomeçado em vez de crescer para sempre.
    path.write_bytes(b"x" * 1_100_000)
    gui._enable_crash_log()
    gui._crash_log.close()
    assert path.stat().st_size < 1000

    # Pasta inexistente/sem permissão: o app inicia mesmo assim (só não registra o crash).
    monkeypatch.setattr(gui, "config_dir", lambda: tmp_path / "nao" / "existe")
    gui._enable_crash_log()


def test_lcd_unplugged_during_streaming_goes_back_to_scanning():
    from syntra_studio.round5 import Round5Service

    service = Round5Service(config=type("Config", (), {"round5": {}})(), port_provider=lambda: [])
    status = Round5Status(detected=True, port="COM3", model=SUPPORTED_MODEL, firmware="3.1")
    service._set_status(status)
    service._live_started = True

    assert service._lcd_still_present(status, 100.0) is False       # porta sumiu da lista
    service._disconnect()
    after = service.status()
    assert not after.detected and "desconectado" in after.state.lower()
    assert service._live_started is False and service._next_presence_check == 0.0
    service.stop()


# ------------------------------------------------------------------ encerramento
def test_shutdown_stops_playback_timers_and_releases_the_media_source(env, tmp_path):
    from PySide6.QtCore import QUrl

    win, page = env
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"\x00" * 64)
    page._selected_path = clip
    page._sending = True
    page.player.setSource(QUrl.fromLocalFile(str(clip)))
    page._layout_refresh_timer.start()

    page.shutdown()

    assert not page._sending and win.round5.streaming[-1] is False
    assert not page._layout_refresh_timer.isActive() and not page.game_media.timer.isActive()
    assert page.player.source().isEmpty()          # solta o arquivo e as threads de decodificação do FFmpeg
    page.shutdown()                                # chamar de novo (fechar duas vezes) não pode levantar
