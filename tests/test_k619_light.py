"""Luz do K619: layout, modos, rascunho persistido e a tela (só rascunho: nada vai ao teclado)."""

import json

import pytest

from syntra_studio import k619_model as km
from syntra_studio.color import RGB


def test_layout_has_every_key_once_inside_the_board():
    z = km.layout_zone()
    names = [k for k in z.keys if k]
    assert len(names) == len(set(names)) == len(km.key_names()) == 114
    for name in ("G1", "M4", "MR", "Escape", "F12", "Num 0", "Num Enter", "Right Shift", "Space", "Menu", "\\"):
        assert name in names
    assert "Ç" not in names and "Anterior" not in names     # ANSI, como na imagem; mídia fica só no desenho
    assert z.round == {f"G{i}" for i in range(1, 6)} | {"M1", "M2", "M3", "M4", "MR"}
    assert [d[0] for d in z.decor].count("round") == 4 and {d[0] for d in z.decor} >= {"plate", "wheel", "dot"}
    # Enter largo (2,25), Shift direito 2,75, numérico com + e Enter altos, como na imagem
    geo = dict(zip(z.keys, z.geometry))
    assert geo["Enter"][2] == 2.25 and geo["Right Shift"][2] == 2.75 and geo["Num +"][3] == 2 and geo["Num Enter"][3] == 2
    geo = [g for g in z.geometry if g]
    assert max(g[0] + g[2] for g in geo) == pytest.approx(22.72)
    # nenhuma tecla em cima da outra (margem de 1 cm de tolerância em unidades de tecla)
    for i, a in enumerate(geo):
        for b in geo[i + 1:]:
            overlap_x = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
            overlap_y = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
            assert not (overlap_x > 0.01 and overlap_y > 0.01), (a, b)


def test_there_are_the_22_official_modes_in_order():
    assert [i for i, _ in km.MODES] == list(range(1, 23))
    assert km.MODE_NAME[21] == "Personalizado" and km.MODE_NAME[22] == "Desligado"


def test_every_mode_previews_one_color_per_led_and_off_is_dark():
    z = km.layout_zone()
    mirror = km.mirror_map(z)
    for mode, _ in km.MODES:
        d = km.Draft(mode=mode, keys={"Escape": "#ff0000"})
        cells = km.preview(d, z, 1.7, mirror)
        assert len(cells) == z.led_count
    assert all(c.r + c.g + c.b == 0 for c in km.preview(km.Draft(mode=km.OFF), z, 0.0))
    custom = km.preview(km.Draft(mode=km.CUSTOM, keys={"Escape": "#ff0000"}), z, 0.0)
    assert custom[z.keys.index("Escape")] == RGB(255, 0, 0)
    assert sum(1 for c in custom if c.r + c.g + c.b) == 1


def test_direction_mirrors_only_directional_modes():
    z = km.layout_zone()
    mirror = km.mirror_map(z)
    right = km.preview(km.Draft(mode=14, direction="right"), z, 0.4, mirror)
    left = km.preview(km.Draft(mode=14, direction="left"), z, 0.4, mirror)
    assert right != left
    fixed_r = km.preview(km.Draft(mode=2, direction="right"), z, 0.4, mirror)
    fixed_l = km.preview(km.Draft(mode=2, direction="left"), z, 0.4, mirror)
    assert fixed_r == fixed_l


def test_draft_roundtrip_and_hostile_input(tmp_path):
    f = tmp_path / "luz.json"
    d = km.Draft(mode=21, brightness=0.4, speed=0.8, direction="left", color="#112233", multicolor=True,
                 keys={"Q": "#ff0000"})
    km.save(d, f)
    assert km.load(f) == d
    f.write_text(json.dumps({"mode": 99, "brightness": 7, "speed": "x", "direction": "up", "color": "zzz",
                             "keys": {"Q": "nope", "Banana": "#ffffff", "W": "#00ff00"}}), encoding="utf-8")
    got = km.load(f)
    assert got.mode == 1 and got.brightness == 1.0 and got.speed == 0.5 and got.direction == "right"
    assert got.color == km.DEFAULT_COLOR and got.keys == {"Q": "#000000", "W": "#00ff00"}
    f.write_text("{", encoding="utf-8")
    assert km.load(f) == km.Draft()
    assert km.load(tmp_path / "nao-existe.json") == km.Draft()


def test_model_never_touches_the_hardware_modules():
    import syntra_studio.k619_model as m
    src = open(m.__file__, encoding="utf-8").read()
    assert "hidwin" not in src and "k619_hid" not in src
