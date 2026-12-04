"""Componentes Qt da página ROUND5 (gui/lcd): quadro, JPEG e editor de layout, sem abrir a janela."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    yield QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _marked(width, height):
    from PySide6.QtGui import QColor, QImage

    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor("#000000"))
    image.setPixelColor(0, 0, QColor("#FFFFFF"))
    return image


def test_cover_crop_fills_the_panel_and_keeps_the_center(qapp):
    from syntra_studio.gui.lcd.frames import cover_crop

    wide = _marked(200, 100)
    out = cover_crop(wide, 50, 50)
    assert (out.width(), out.height()) == (50, 50)


def test_rotate_frame_moves_the_corner_and_keeps_size(qapp):
    from PySide6.QtGui import QColor
    from syntra_studio.gui.lcd.frames import rotate_frame

    image = _marked(40, 40)
    assert rotate_frame(image, 0) is image
    for angle, corner in ((90, (39, 0)), (180, (39, 39)), (270, (0, 39))):
        out = rotate_frame(image, angle)
        assert (out.width(), out.height()) == (40, 40)
        assert out.pixelColor(*corner) == QColor("#FFFFFF")
    # Painel retangular: o quadro girado volta ao tamanho do framebuffer.
    out = rotate_frame(_marked(60, 30), 90, 60, 30)
    assert (out.width(), out.height()) == (60, 30)


def test_rotate_preview_swaps_dimensions_without_cropping(qapp):
    from PySide6.QtGui import QColor
    from syntra_studio.gui.lcd.frames import rotate_preview

    image = _marked(60, 30)
    assert rotate_preview(image, 0) is image
    assert rotate_preview(image, 360) is image
    out = rotate_preview(image, 90)
    assert (out.width(), out.height()) == (30, 60)
    assert out.pixelColor(29, 0) == QColor("#FFFFFF")
    out = rotate_preview(image, 180)
    assert (out.width(), out.height()) == (60, 30)
    assert out.pixelColor(59, 29) == QColor("#FFFFFF")
    assert rotate_preview(image, 270).size().width() == 30


def test_jpeg_encoder_respects_the_firmware_limit_and_adapts_quality(qapp):
    from PySide6.QtGui import QColor, QImage
    from syntra_studio.gui.lcd.frames import JpegEncoder

    image = QImage(480, 480, QImage.Format.Format_RGB32)
    for x in range(0, 480, 4):
        for y in range(0, 480, 4):
            image.setPixelColor(x, y, QColor((x * 7) % 255, (y * 13) % 255, (x * y) % 255))
    encoder = JpegEncoder(90)
    data = encoder.encode(image, 60 * 1024, "balanced")
    assert data is not None and data[:2] == b"\xff\xd8" and len(data) <= 60 * 1024
    assert encoder.quality <= 84
    assert encoder.encode(image, 10, "balanced") is None
    assert encoder.encode(QImage(), 1024, "balanced") is None
    encoder.reset("highQuality")
    assert encoder.quality == 90


def test_layout_canvas_loads_renders_and_persists_all_catalog_widgets(qapp):
    from PySide6.QtCore import QObject
    from syntra_studio import round5_model as model
    from syntra_studio.gui.lcd.layout_canvas import LayoutCanvas

    saved = []
    owner = QObject()
    values = {"cpu_temp": 50.0, "gpu_load": 99.0}
    canvas = LayoutCanvas(owner, lambda: (320, 240), lambda: values, saved.append)
    canvas.load(model.default_widgets() + [{"type": "nao-existe"}])
    assert len(canvas.items) == 5
    assert canvas.items[0].toPlainText() == "CPU  50.0 °C"

    for widget_type in model.WIDGET_TYPES:
        canvas.add(widget_type)
    assert len(canvas.items) == 5 + len(model.WIDGET_TYPES)
    gpu_load = next(i for i in canvas.items if i.spec["type"] == "gpu_load")
    assert gpu_load.toPlainText() == "GPU  99 %"

    gpu_load.spec.update(font="Consolas", visible=False)
    canvas.restyle(gpu_load)
    assert not gpu_load.isVisible() and gpu_load.font().family()
    gpu_load.setPos(100, 120)
    canvas.persist()
    persisted = next(s for s in saved[-1] if s["id"] == gpu_load.spec["id"])
    assert (persisted["x"], persisted["y"], persisted["visible"]) == (100, 120, False)

    rendered = canvas.render(_marked(10, 10))
    assert (rendered.width(), rendered.height()) == (320, 240)
    canvas.scene.clearSelection()
    gpu_load.setSelected(True)
    assert canvas.remove_selected() == 0  # o Qt não seleciona item oculto
    assert canvas.remove([gpu_load]) == 1
    assert all(s["id"] != gpu_load.spec["id"] for s in saved[-1])
    canvas.items[0].setSelected(True)
    assert canvas.remove_selected() == 1


# ------------------------------------------------------- editor arrastável
def _canvas(qapp, size=(200, 120), values=None, saved=None):
    from PySide6.QtCore import QObject
    from syntra_studio.gui.lcd.layout_canvas import LayoutCanvas

    owner = QObject()
    canvas = LayoutCanvas(owner, lambda: size, lambda: values or {}, (saved if saved is not None else []).append)
    canvas._owner = owner
    canvas.load([])
    return canvas


def test_selected_widget_outline_never_reaches_the_lcd_frame(qapp):
    from syntra_studio import round5_model as model

    canvas = _canvas(qapp, (200, 120), {"cpu_temp": 50.0})
    canvas.load([model.normalize_widget({"type": "cpu_temp", "x": 20, "y": 20, "color": "#00FF00"})])
    background = _marked(200, 120)
    canvas.scene.clearSelection()
    plain = canvas.render(background)
    canvas.items[0].setSelected(True)
    selected = canvas.render(background)
    assert plain == selected  # o tracejado de seleção é só do editor
    empty = _canvas(qapp, (200, 120)).render(background)
    assert plain != empty  # o widget foi mesmo desenhado sobre a mídia


def test_dragging_is_clamped_to_the_panel_and_hidden_widgets_render_nothing(qapp):
    from syntra_studio import round5_model as model
    from syntra_studio.gui.lcd.layout_canvas import MIN_VISIBLE_PX

    saved = []
    canvas = _canvas(qapp, (200, 120), {"cpu_temp": 50.0}, saved)
    canvas.load([model.normalize_widget({"type": "cpu_temp", "x": 20, "y": 20, "font_size": 30})])
    item = canvas.items[0]
    item.setPos(5000, 5000)
    assert item.pos().x() == 200 - MIN_VISIBLE_PX and item.pos().y() == 120 - MIN_VISIBLE_PX
    item.setPos(-5000, -5000)
    assert item.pos().x() < 0 and item.pos().x() + item.boundingRect().width() == pytest.approx(MIN_VISIBLE_PX)
    item.setPos(20, 20)

    blank = _canvas(qapp, (200, 120)).render(_marked(200, 120))
    item.spec["visible"] = False
    canvas.restyle(item)
    hidden = canvas.render(_marked(200, 120))
    item.spec["visible"] = True
    canvas.restyle(item)
    shown = canvas.render(_marked(200, 120))
    assert hidden == blank and shown != hidden
    assert saved[-1][0]["visible"] is True


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_view_rotation_maps_the_mouse_back_to_logical_panel_coordinates(qapp, angle):
    from PySide6.QtCore import QPoint, QPointF
    from syntra_studio import round5_model as model

    canvas = _canvas(qapp, (200, 120))
    canvas.view.resize(500, 500)
    canvas.set_view_rotation(angle)
    assert canvas.view_rotation == angle
    scene_rect = canvas.scene.sceneRect()
    box = canvas.view.mapFromScene(scene_rect).boundingRect()
    shown_w, shown_h = model.displayed_size(200, 120, angle)
    assert box.width() / box.height() == pytest.approx(shown_w / shown_h, rel=0.03)
    for logical in ((20, 10), (150, 100), (0, 0)):
        viewport = canvas.view.mapFromScene(QPointF(*logical))
        # posição relativa dentro da prévia girada == posição calculada pelo modelo
        u, v = model.logical_to_display(*logical, angle, 200, 120)
        assert (viewport.x() - box.left()) / box.width() == pytest.approx(u / shown_w, abs=0.03)
        assert (viewport.y() - box.top()) / box.height() == pytest.approx(v / shown_h, abs=0.03)
        back = canvas.view.mapToScene(QPoint(viewport.x(), viewport.y()))
        assert (back.x(), back.y()) == pytest.approx(logical, abs=3)


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_dragging_with_the_preview_rotated_moves_the_widget_by_the_logical_delta(qapp, angle):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    from syntra_studio import round5_model as model

    saved = []
    canvas = _canvas(qapp, (200, 120), {"cpu_temp": 50.0}, saved)
    canvas.load([model.normalize_widget({"type": "cpu_temp", "x": 60, "y": 40, "font_size": 20})])
    canvas.view.resize(600, 600)
    canvas.set_view_rotation(angle)
    canvas.view.show()
    qapp.processEvents()
    item = canvas.items[0]
    start = canvas.view.mapFromScene(item.mapToScene(item.boundingRect().center()))
    # Arrasta 40 px na tela para a direita e 20 para baixo (na prévia girada).
    shift = QPoint(40, 20)
    viewport = canvas.view.viewport()
    QTest.mousePress(viewport, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(viewport, start + QPoint(shift.x() // 2, shift.y() // 2))
    QTest.mouseMove(viewport, start + shift)
    QTest.mouseRelease(viewport, Qt.LeftButton, Qt.NoModifier, start + shift)
    qapp.processEvents()
    assert item.isSelected()
    scale = canvas.view.transform().m11() ** 2 + canvas.view.transform().m12() ** 2
    scale = scale ** 0.5
    # Deslocamento esperado na cena = inverso do giro aplicado ao deslocamento da tela.
    expect = model.display_to_logical(shift.x() / scale, shift.y() / scale, angle, 0, 0)
    expect = (expect[0] - model.display_to_logical(0, 0, angle, 0, 0)[0],
              expect[1] - model.display_to_logical(0, 0, angle, 0, 0)[1])
    assert item.pos().x() - 60 == pytest.approx(expect[0], abs=2.5)
    assert item.pos().y() - 40 == pytest.approx(expect[1], abs=2.5)
    canvas.save_timer.stop()
    canvas.persist()
    assert saved[-1][0]["x"] == pytest.approx(item.pos().x(), abs=0.1)
    canvas.view.hide()


def test_duplicate_and_move_item_keep_unique_ids_and_persist(qapp):
    from syntra_studio import round5_model as model

    saved = []
    canvas = _canvas(qapp, (200, 120), {}, saved)
    canvas.load([model.normalize_widget({"type": "gpu_load", "x": 10, "y": 10})])
    clone = canvas.duplicate(canvas.items[0])
    assert clone is not None and clone.spec["id"] != canvas.items[0].spec["id"]
    assert (clone.pos().x(), clone.pos().y()) == (24, 24)
    canvas.move_item(clone, 77, 55)
    canvas.persist()
    assert {(s["x"], s["y"]) for s in saved[-1]} == {(10, 10), (77, 55)}
    assert canvas.duplicate(object()) is None


def test_shape_elements_draw_their_value_resize_with_handles_and_persist(qapp):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor
    from syntra_studio import round5_model as model
    from syntra_studio.gui.lcd.layout_canvas import ShapeItem

    saved = []
    values = {"cpu_temp": 50.0, "gpu_load": 75.0}
    canvas = _canvas(qapp, (320, 240), values, saved)
    for key, _name, _glyph in model.ELEMENTS:
        canvas.add_element(key, "gpu_load")
    shapes = [i for i in canvas.items if isinstance(i, ShapeItem)]
    assert {i.spec["shape"] for i in shapes} == {"progress", "arc", "image", "block", "chart"}

    bar = next(i for i in shapes if i.spec["shape"] == "progress")
    assert bar.value == 75.0 and bar._frac() == 0.75
    bar.spec.update(fill="#FF0000", fill_mode="mono", track="#000000", radius=0, w=100, h=20)
    bar.setPos(0, 0)
    for other in canvas.items:
        if other is not bar:
            other.spec["visible"] = False
            canvas.restyle(other)
    canvas.restyle(bar)
    from PySide6.QtGui import QImage
    frame = canvas.render(QImage())
    assert QColor(frame.pixel(50, 10)).red() > 200          # 75% preenchido em vermelho
    assert QColor(frame.pixel(90, 10)).red() < 60           # o resto é a trilha

    # alça inferior direita aumenta o tamanho e mantém a proporção quando pedido
    bar.setSelected(True)
    bar.spec["keep_ratio"] = True
    bar._handle = 7
    bar._start = (QPointF(bar.pos()), 100.0, 20.0, QPointF(100, 20))

    class Ev:
        def scenePos(self):
            return QPointF(150, 30)

        def accept(self):
            pass

    bar.mouseMoveEvent(Ev())
    assert (bar.spec["w"], bar.spec["h"]) == (150.0, 30.0)
    bar._handle = -1
    canvas.persist()
    persisted = next(s for s in saved[-1] if s["id"] == bar.spec["id"])
    assert (persisted["w"], persisted["shape"]) == (150.0, "progress")

    chart = next(i for i in shapes if i.spec["shape"] == "chart")
    for _ in range(3):
        canvas.update_values(force=True)
    assert len(chart.history) >= 3


def test_layers_order_background_color_and_text_resize_with_the_mouse(qapp):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage

    saved = []
    canvas = _canvas(qapp, (100, 100), {}, saved)
    block = canvas.add_element("block")
    block.spec.update(color="#00FF00", opacity=1.0, w=100, h=100)
    block.setPos(0, 0)
    canvas.restyle(block)
    red = canvas.add_element("block")
    red.spec.update(color="#FF0000", opacity=1.0, w=100, h=100)
    red.setPos(0, 0)
    canvas.restyle(red)
    canvas.scene.clearSelection()
    assert QColor(canvas.render(QImage()).pixel(50, 50)).red() > 200        # o último fica por cima
    canvas.move_layer(red, "back")
    assert canvas.items[0] is red and red.zValue() < block.zValue()
    assert QColor(canvas.render(QImage()).pixel(50, 50)).green() > 200
    assert [s["id"] for s in saved[-1]] == [red.spec["id"], block.spec["id"]]

    canvas.remove([red, block])
    canvas.bg_color = "#0000FF"
    assert QColor(canvas.render(QImage()).pixel(5, 5)).blue() > 200          # cor da tela sem mídia

    text = canvas.add_element("text")
    text.setPos(10, 10)
    size0, width0 = text.spec["font_size"], text.boundingRect().width()
    text._handle = 3
    text._start = (size0, width0, QPointF(0, 0), QPointF(text.pos()))

    class Ev:
        def scenePos(self):
            return QPointF(width0, 0)   # arrasta o canto direito o dobro da largura

        def accept(self):
            pass

    text.mouseMoveEvent(Ev())
    assert text.spec["font_size"] >= size0 * 1.8
