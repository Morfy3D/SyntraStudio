"""Modelo do LCD ROUND5 sem Qt: migração, rotação tela/WC, playlists por jogo e widgets de sensor."""
from types import SimpleNamespace

import pytest

from syntra_studio import round5_model as model


# ------------------------------------------------------------- migração
def test_legacy_single_rotation_migrates_to_lcd_rotation_and_preview_defaults_to_zero():
    cfg = {"rotation": 90, "rotation_auto_migrated": True, "media": ["a.png", " "]}
    assert model.normalize_config(cfg) is True
    assert cfg["rotation_lcd"] == 90
    assert cfg["rotation"] == 90  # espelho para versões antigas do app
    assert cfg["rotation_preview"] == 0
    assert cfg["media"] == ["a.png"]
    assert cfg["schema"] == model.SCHEMA_VERSION
    assert [w["type"] for w in cfg["layout"]["items"]] == ["cpu_temp", "gpu_temp", "pump_rpm", "fan_rpm", "text"]
    # Idempotente: rodar de novo não muda nada (não grava a config à toa).
    assert model.normalize_config(cfg) is False


def test_pre_087_config_without_auto_flag_resets_rotation_to_auto():
    cfg = {"rotation": 0}
    model.normalize_config(cfg)
    assert cfg["rotation_lcd"] == "auto" and cfg["rotation"] == "auto"
    assert cfg["rotation_auto_migrated"] is True


def test_empty_config_gets_complete_defaults():
    cfg = {}
    model.normalize_config(cfg)
    assert model.lcd_rotation(cfg) == "auto"
    assert model.preview_rotation(cfg) == 0
    assert cfg["game_media_enabled"] is False and cfg["game_media"] == {}


@pytest.mark.parametrize("value, lcd, preview", [
    ("auto", "auto", 0), (90, 90, 90), ("180", 180, 180), (450, 90, 90), (45, "auto", 0), ("x", "auto", 0),
])
def test_rotation_setters_validate_angles(value, lcd, preview):
    cfg = {}
    model.set_lcd_rotation(cfg, value)
    model.set_preview_rotation(cfg, value)
    assert model.lcd_rotation(cfg) == lcd
    assert model.preview_rotation(cfg) == preview


def test_lcd_and_preview_rotation_are_independent():
    cfg = {}
    model.normalize_config(cfg)
    model.set_preview_rotation(cfg, 270)
    assert model.lcd_rotation(cfg) == "auto"
    model.set_lcd_rotation(cfg, 180)
    assert model.preview_rotation(cfg) == 270


# -------------------------------------------------------------- widgets
def test_saved_layout_keeps_known_widgets_and_drops_unknown_types():
    cfg = {"rotation_auto_migrated": True, "layout": {"items": [
        {"id": "a", "type": "cpu_temp", "label": "CPU", "x": "12", "y": 30, "font_size": 300, "extra": 1},
        {"id": "b", "type": "unknown"},
        "lixo",
    ]}}
    model.normalize_config(cfg)
    items = cfg["layout"]["items"]
    assert len(items) == 1
    item = items[0]
    assert item["x"] == 12.0 and item["font_size"] == 72
    assert item["extra"] == 1  # chaves desconhecidas são preservadas
    assert item["font"] == model.DEFAULT_FONT and item["visible"] and item["show_label"] and item["show_unit"]


def test_widget_text_keeps_previous_format_and_supports_customization():
    temp = model.normalize_widget({"type": "cpu_temp", "label": "CPU"})
    rpm = model.normalize_widget({"type": "pump_rpm", "label": "BOMBA"})
    text = model.normalize_widget({"type": "text", "text": "SYNTRA"})
    values = {"cpu_temp": 45.26, "pump_rpm": 1999.6}
    assert model.format_widget(temp, values) == "CPU  45.3 °C"
    assert model.format_widget(rpm, values) == "BOMBA  2000 RPM"
    assert model.format_widget(temp, {}) == "CPU  -- °C"
    assert model.format_widget(text, values) == "SYNTRA"
    temp.update(show_label=False, show_unit=False, decimals=0)
    assert model.format_widget(temp, values) == "45"


def test_every_catalog_type_creates_a_valid_widget():
    for index, widget_type in enumerate(model.WIDGET_TYPES):
        widget = model.new_widget(widget_type, index)
        assert widget["type"] == widget_type
        assert widget["y"] == 18 + index * 34
        assert isinstance(model.format_widget(widget, {}), str)


def _metric(name, hardware, hw_type, kind, value):
    return SimpleNamespace(name=name, hardware=hardware, hw_type=hw_type, kind=kind, value=value)


def test_sensor_values_reuse_overlay_readings_and_selected_sensors():
    snapshot = SimpleNamespace(
        temps=[SimpleNamespace(id="t-cpu", name="CPU Package", hardware="Ryzen", value=61.0),
               SimpleNamespace(id="t-gpu", name="GPU Core", hardware="NVIDIA RTX 3080", value=55.0)],
        rpm_sensors=[SimpleNamespace(id="r-pump", rpm=2400.0), SimpleNamespace(id="r-fan", rpm=900.0)],
        metrics=[
            _metric("GPU Core", "NVIDIA RTX 3080", "GpuNvidia", "Load", 87.0),
            _metric("CPU Total", "Ryzen", "Cpu", "Load", 23.0),
            _metric("Memory Used", "Generic Memory", "Memory", "Data", 8.0),
            _metric("Memory Available", "Generic Memory", "Memory", "Data", 24.0),
        ],
    )
    cfg = {"temperature_sensor": "t-cpu", "pump_rpm_sensor": "r-pump", "fan_rpm_sensor": "r-fan"}
    values = model.sensor_values(snapshot, cfg)
    assert values["cpu_temp"] == 61.0
    assert values["gpu_temp"] == 55.0  # sem escolha: primeiro sensor que parece de GPU
    assert values["pump_rpm"] == 2400.0 and values["fan_rpm"] == 900.0
    assert values["gpu_load"] == 87.0 and values["cpu_load"] == 23.0
    assert values["ram"] == 8.0 and values["ram_load"] == pytest.approx(25.0)
    assert set(model.WIDGET_TYPES) - {"text", "clock"} <= set(values)


# ------------------------------------------------------ mídias por jogo
def test_game_playlist_is_used_only_when_enabled_and_falls_back_to_default_media():
    cfg = {"last_media": "C:/m/padrao.gif"}
    model.set_game_playlist(cfg, "cs2", [model.PlaylistItem("C:/m/a.gif", 5), model.PlaylistItem("C:/m/b.png", 0.1)])
    assert [i.duration for i in model.game_playlist(cfg, "cs2")] == [5, model.ITEM_DURATION_RANGE[0]]

    assert model.resolve_playlist(cfg, "cs2") == ("", [model.PlaylistItem("C:/m/padrao.gif", 0.0)])
    cfg["game_media_enabled"] = True
    game, items = model.resolve_playlist(cfg, "cs2")
    assert game == "cs2" and [i.path for i in items] == ["C:/m/a.gif", "C:/m/b.png"]
    assert model.resolve_playlist(cfg, "dota2")[0] == ""
    assert model.resolve_playlist(cfg, "")[0] == ""

    model.set_game_playlist(cfg, "cs2", [])
    assert "cs2" not in cfg["game_media"]


def test_game_media_normalization_drops_unsupported_files():
    cfg = {"game_media": {"lol": {"items": ["a.gif", {"path": "b.txt"}, {"path": ""}, {"path": "c.mp4"}]},
                          "bad": "x"}}
    model.normalize_config(cfg)
    assert cfg["game_media"] == {"lol": {"items": [
        {"path": "a.gif", "duration": model.DEFAULT_ITEM_DURATION},
        {"path": "c.mp4", "duration": model.DEFAULT_ITEM_DURATION},
    ], "shuffle": False}}


def test_playlist_cursor_rotates_items_by_duration_and_restarts_on_game_change():
    a, b = model.PlaylistItem("a.gif", 5), model.PlaylistItem("b.png", 3)
    cursor = model.PlaylistCursor()
    assert cursor.update("cs2", [a, b], now=0) == a
    assert cursor.update("cs2", [a, b], now=4.9) is None
    assert cursor.update("cs2", [a, b], now=5) == b
    assert cursor.update("cs2", [a, b], now=8) == a
    default = model.PlaylistItem("padrao.gif", 0)
    assert cursor.update("", [default], now=9) == default
    assert cursor.update("", [default], now=1000) is None  # mídia padrão fica até a playlist mudar
    assert cursor.update("", [], now=1001) is None and cursor.current is None


def test_media_kind_by_extension():
    assert model.media_kind("x.GIF") == "gif"
    assert model.media_kind("x.mp4") == "video"
    assert model.media_kind("x.webp") == "image"
    assert model.media_kind("x.txt") == ""


# ------------------------------------------- catálogo e leituras ampliadas
def test_catalog_groups_cover_every_kind_and_match_overlay_sensors():
    from syntra_studio import overlay

    grouped = [kind.id for _group, kinds in model.catalog() for kind in kinds]
    assert sorted(grouped) == sorted(model.WIDGET_TYPES)
    assert [group for group, _ in model.catalog()][:3] == ["CPU", "GPU", "Resfriamento"]
    # Tudo o que o Overlay mostra como sensor (menos o gráfico) pode ser posto no LCD.
    assert {item for item, _name, _group in overlay.ITEMS} - {"graph"} <= set(model.WIDGET_TYPES)


def test_sensor_values_adds_fps_ram_free_and_memory_clock_from_the_overlay_sources():
    snapshot = SimpleNamespace(
        temps=[], rpm_sensors=[],
        metrics=[_metric("GPU Memory", "NVIDIA RTX 3080", "GpuNvidia", "Clock", 9501.0)],
    )
    values = model.sensor_values(
        snapshot, {}, fps_stats={"fps": 143.0, "frametime": 6.9, "low1": 110.0}, ram=(12.0, 32.0),
    )
    assert values["gpu_memclock"] == 9501.0
    assert (values["ram"], values["ram_free"], values["ram_load"]) == (12.0, 20.0, pytest.approx(37.5))
    assert (values["fps"], values["frametime"], values["low1"]) == (143.0, 6.9, 110.0)
    # Sem medidor de FPS ligado, o widget mostra "--" em vez de inventar valor.
    values = model.sensor_values(snapshot, {})
    assert values["fps"] is None
    fps = model.normalize_widget({"type": "fps"})
    assert model.format_widget(fps, values) == "FPS  --"
    assert model.format_widget(fps, {"fps": 143.4}) == "FPS  143"


@pytest.mark.parametrize("angle", model.ROTATION_ANGLES)
def test_display_and_logical_points_are_inverse_under_preview_rotation(angle):
    width, height = 480, 320
    for point in ((0, 0), (10, 20), (479, 319), (240, 160)):
        shown = model.logical_to_display(*point, angle, width, height)
        assert model.display_to_logical(*shown, angle, width, height) == pytest.approx(point)
    shown_w, shown_h = model.displayed_size(width, height, angle)
    assert (shown_w, shown_h) == ((height, width) if angle in (90, 270) else (width, height))
    # O canto lógico (0,0) cai no canto certo da prévia girada no sentido horário.
    corner = {0: (0, 0), 90: (height, 0), 180: (width, height), 270: (0, width)}[angle]
    assert model.logical_to_display(0, 0, angle, width, height) == corner


def test_elements_of_the_editor_toolbar_become_normalized_shapes():
    from syntra_studio import round5_model as model

    shapes = {key: model.new_element(key)["shape"] for key, _name, _glyph in model.ELEMENTS}
    assert shapes == {"text": "text", "data": "text", "progress": "progress", "arc": "arc", "media": "image",
                      "block": "block", "chart": "chart"}
    arc = model.new_element("arc", source="gpu_temp")
    assert (arc["type"], arc["min"], arc["max"], arc["fill_mode"]) == ("gpu_temp", 0.0, 100.0, "gradient")
    assert model.normalize_widget({**arc, "max": -5})["max"] > arc["min"]       # faixa sempre válida
    assert model.normalize_widget({"shape": "estrela", "type": "cpu_temp"}) is None


def test_wc_profiles_save_rename_duplicate_delete_and_one_profile_per_game():
    from syntra_studio import round5_model as model

    cfg = {}
    a = model.save_theme(cfg, "A", [model.new_element("block")], "fundo.png", "cs2")
    b = model.save_theme(cfg, "B", [], "", "cs2")
    assert model.theme_for_game(cfg, "cs2")["id"] == b["id"] and model.get_theme(cfg, a["id"])["game"] == ""
    model.save_theme(cfg, "A2", a["items"], "fundo.png", "", a["id"])
    assert [t["name"] for t in model.themes(cfg)] == ["A2", "B"]
    copy = model.duplicate_theme(cfg, a["id"])
    assert copy["items"][0]["id"] != a["items"][0]["id"] and copy["game"] == ""
    cfg["active_theme"] = b["id"]
    model.delete_theme(cfg, b["id"])
    assert cfg["active_theme"] == "" and model.theme_for_game(cfg, "cs2") is None
    assert model.normalize_config(cfg) is True and cfg["themes"]


def test_profiles_from_0_9_0_get_a_background_list_and_a_screen_color():
    from syntra_studio import round5_model as model

    cfg = {"themes": [{"id": "a", "name": "Velho", "background": "x.png", "game": "cs2"}]}
    t = model.themes(cfg)[0]
    assert t["backgrounds"] == [{"path": "x.png", "duration": model.DEFAULT_ITEM_DURATION}]
    assert t["bg_color"] == model.DEFAULT_BG_COLOR
    model.set_theme_game(cfg, "", "cs2")
    assert model.theme_for_game(cfg, "cs2") is None
