"""As otimizações de cor/efeitos não podem mudar nenhum pixel: compara com a implementação anterior (cópia aqui)."""
import colorsys
import math
import random

import pytest

from syntra_studio import effects
from syntra_studio.color import BLACK, RGB, calibrate
from syntra_studio.devices.base import Zone


def old_from_hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return RGB(round(r * 255), round(g * 255), round(b * 255))


def old_positions(zone):
    n = zone.led_count
    if zone.matrix:
        rows, cols = zone.matrix
        return [((i % cols) / max(1, cols - 1)) for i in range(n)]
    return [i / max(1, n - 1) for i in range(n)]


def old_render(effect, zone_idx, zone, t, colors, speed=1.0, brightness=1.0, custom=None, state=None):
    n = zone.led_count
    if n == 0:
        return []
    c1 = colors[0] if colors else RGB(255, 255, 255)
    c2 = colors[1] if len(colors) > 1 else BLACK
    pos = old_positions(zone)
    s = max(0.05, speed)
    if effect == "off":
        out = [BLACK] * n
    elif effect == "static":
        out = [c1] * n
    elif effect == "custom":
        custom = custom or []
        out = [custom[i] if i < len(custom) else BLACK for i in range(n)]
    elif effect == "gradient":
        out = [c1.lerp(c2, p) for p in pos]
    elif effect == "breathing":
        level = (math.sin(t * s * 2.0) + 1) / 2
        out = [c1.scaled(level)] * n
    elif effect == "rainbow":
        out = [old_from_hsv(p - t * 0.25 * s) for p in pos]
    elif effect == "spectrum":
        out = [old_from_hsv(t * 0.1 * s)] * n
    elif effect == "color_wave":
        out = [c1.lerp(c2, (math.sin((p * 2 - t * 0.6 * s) * math.pi) + 1) / 2) for p in pos]
    elif effect == "canvas":
        out = [BLACK] * n
    elif effect == "starlight":
        st = state or effects.EffectState()
        decay = 0.9 ** s
        for key in [k for k in st.stars if k[0] == zone_idx]:
            st.stars[key] *= decay
            if st.stars[key] < 0.02:
                del st.stars[key]
        for _ in range(max(1, n // 40)):
            if random.random() < 0.5 * s:
                st.stars[(zone_idx, random.randrange(n))] = 1.0
        out = [c1.scaled(st.stars.get((zone_idx, i), 0.0)) for i in range(n)]
    else:
        raise ValueError(effect)
    if brightness < 1.0:
        out = [c.scaled(brightness) for c in out]
    return out


def test_hue_matches_colorsys_for_every_kind_of_input():
    rng = random.Random(7)
    samples = [rng.uniform(-50, 50) for _ in range(60000)] + [i / 6 for i in range(-12, 13)] + [0.0, 1.0, -0.0, 0.999999999]
    samples += [k / 1536 for k in range(0, 3073)]
    for h in samples:
        assert RGB.hue(h) == old_from_hsv(h) == RGB.from_hsv(h), h


ZONES = [Zone("strip", 1), Zone("strip", 37), Zone("strip", 300), Zone("kb", 126, matrix=(6, 21)), Zone("one", 5, matrix=(1, 5))]
ALL = ["off", "static", "custom", "gradient", "breathing", "rainbow", "spectrum", "color_wave", "canvas", "starlight"]


@pytest.mark.parametrize("effect", ALL)
def test_render_is_identical_to_the_previous_implementation(effect):
    rng = random.Random(effect)
    custom = [RGB(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(40)]
    for zone in ZONES:
        new_state, old_state = effects.EffectState(), effects.EffectState()
        for step in range(12):
            t = step * 0.37 + rng.random()
            colors = [RGB(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(rng.choice([0, 1, 2]))]
            speed, bright = rng.choice([0.0, 0.5, 1.0, 2.5]), rng.choice([1.0, 0.8, 0.3, 0.0])
            random.seed(step)
            a = effects.render(effect, 1, zone, t, colors, speed, bright, custom, new_state)
            random.seed(step)
            b = old_render(effect, 1, zone, t, colors, speed, bright, custom, old_state)
            assert a == b, (effect, zone, step)
        assert new_state.stars == old_state.stars


def test_positions_are_shared_between_frames_and_not_changed_by_callers():
    z = Zone("s", 10)
    assert effects._positions(z) is effects._positions(Zone("other", 10))
    assert list(effects._positions(z)) == old_positions(z)
    assert list(effects._positions(Zone("kb", 8, matrix=(2, 4)))) == old_positions(Zone("kb", 8, matrix=(2, 4)))


def test_calibrate_neutral_gain_returns_the_same_colors_and_others_still_scale():
    cols = [RGB(10, 20, 30), RGB(255, 128, 0)]
    assert calibrate(cols, (1.0, 1.0, 1.0)) == cols
    assert calibrate(cols, (0.5, 1.0, 0.0)) == [RGB(5, 20, 0), RGB(128, 128, 0)]
    assert calibrate(cols, None) is cols


def test_rgb_still_rejects_out_of_range_and_is_hashable_and_immutable():
    for bad in ((256, 0, 0), (0, -1, 0), (0, 0, 300)):
        with pytest.raises(ValueError, match="fora de 0-255"):
            RGB(*bad)
    c = RGB(1, 2, 3)
    assert hash(c) == hash(RGB(1, 2, 3)) and {c: 1}[RGB(1, 2, 3)] == 1
    with pytest.raises(Exception):
        c.r = 9
    assert not hasattr(c, "__dict__")


def test_positions_accept_list_and_long_matrix_without_breaking_the_cache():
    """A grade pode chegar como lista ou com o mapa de células junto: a chave do cache precisa continuar hashável."""
    base = Zone("kb", 8, matrix=(2, 4))
    as_list = Zone("kb", 8, matrix=[2, 4])
    assert effects._positions(as_list) == effects._positions(base) == tuple(old_positions(base))
    with_cells = Zone("kb", 8, matrix=(2, 4, [0, 1, 2, 3, 4, 5, 6, 7]))
    assert effects._positions(with_cells) == effects._positions(base)
