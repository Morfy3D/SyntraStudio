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


def test_no_k619_mode_has_a_direction_and_the_flags_come_from_the_official_config():
    """O Cfg.ini do software oficial tem direção 0 em todos os modos: a prévia nunca espelha."""
    assert km.DIRECTIONAL == set()
    z = km.layout_zone()
    mirror = km.mirror_map(z)
    for mode in (2, 14):
        assert km.preview(km.Draft(mode=mode, direction="right"), z, 0.4, mirror) == \
            km.preview(km.Draft(mode=mode, direction="left"), z, 0.4, mirror)
    assert km.NO_SPEED == {1, 21, 22} and km.RAINBOW_ONLY == {3, 6, 15, 16, 17}
    assert km.NO_COLOR == km.RAINBOW_ONLY | {21, 22}


def test_look_palette_and_adopt_translate_between_draft_and_keyboard():
    from pathlib import Path

    from syntra_studio import k619_proto as kp

    d = km.Draft(mode=5, brightness=0.5, speed=1.0, color="#ff8000")
    assert km.look_for(d) == kp.Look(speed=4, bright=4, color=0) and km.palette_for(d) == {5: (255, 128, 0)}
    d.multicolor = True
    assert km.look_for(d).color == kp.MULTI and km.palette_for(d) == {}
    d.multicolor = False
    km.remember_sent_color(d)
    d.mode = 7
    assert km.palette_for(d) == {5: (255, 128, 0), 7: (255, 128, 0)}
    assert km.Draft.from_dict(d.to_dict()).mode_colors == {5: "#ff8000"}
    assert km.look_for(km.Draft(mode=3)).color == 0           # Arco-íris não tem cor: nada vai para a paleta
    assert km.palette_for(km.Draft(mode=3)) == {} and km.palette_for(km.Draft(mode=km.OFF)) == {}
    # o que o teclado do usuário guarda vira o rascunho
    dump = (Path(__file__).parent / "fixtures" / "k619-leitura-real.txt").read_text(encoding="utf-8")
    data = kp.data_of(kp.parse_dump(dump, "C6"))
    fresh = km.Draft(mode=1, brightness=0.2, speed=0.1)
    assert km.adopt(fresh, data) and fresh.mode == 11 and fresh.brightness == 1.0 and fresh.multicolor
    assert fresh.speed == pytest.approx(2 / 3)
    assert not km.adopt(fresh, b"\x00" * 136)
    assert all(km.writable(km.Draft(mode=m)) for m in km.MODE_NAME)       # os 22 modos gravam, o Personalizado também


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


def test_preview_uses_the_keyboard_palette_speed_levels_and_brightness_levels():
    """A prévia mostra o que o teclado vai fazer: paleta do software oficial, 4 velocidades e 10 brilhos."""
    from syntra_studio import k619_proto as kp

    zone = km.layout_zone()
    d = km.Draft(mode=1, color="#00ff00", multicolor=False)
    pal = km.preview_palette(d)
    assert len(pal) == 7 and (pal[0].r, pal[0].g, pal[0].b) == (0, 255, 0)          # a cor escolhida vai para a posição 0
    assert [(c.r, c.g, c.b) for c in pal[1:]] == list(kp.DEFAULT_PALETTE[1:])        # o resto é a paleta K619, não a do Ucal
    multi = km.Draft(mode=1, color="#00ff00", multicolor=True)
    assert km.preview_palette(multi)[0].r == 255                                   # colorido: a posição 0 é a que já está no teclado
    multi.mode_colors[1] = "#123456"
    assert km.preview_palette(multi)[0].to_hex() == "#123456"
    assert km.preview_palette(km.Draft(mode=3, color="#00ff00"))[0].r == 255       # modo sem cor: paleta de fábrica
    # brilho e velocidade andam nos mesmos degraus do teclado: valores entre dois níveis dão a mesma prévia
    a = km.preview(km.Draft(mode=2, brightness=0.50), zone, 1.0)
    b = km.preview(km.Draft(mode=2, brightness=0.45), zone, 1.0)
    assert a == b
    assert km.preview(km.Draft(mode=7, speed=0.50), zone, 1.7) == km.preview(km.Draft(mode=7, speed=0.55), zone, 1.7)


def test_custom_preview_shows_the_exact_painted_colors_and_ignores_brightness():
    zone = km.layout_zone()
    d = km.Draft(mode=km.CUSTOM, brightness=0.3, keys={"Escape": "#ff8000", "G1": "#00ff00"})
    out = km.preview(d, zone, 0.0)
    esc = out[zone.keys.index("Escape")]
    assert (esc.r, esc.g, esc.b) == (255, 128, 0)
    assert km.custom_colors(d) == {"Escape": (255, 128, 0)} and km.skipped_keys(d) == ["G1"]
    assert km.custom_colors(km.Draft(mode=km.CUSTOM, keys={"A": "#000000"})) == {}
