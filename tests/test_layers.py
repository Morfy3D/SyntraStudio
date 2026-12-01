"""Efeito personalizado: camadas por cima do efeito (tecla acende, onda), lidas pela posição da tecla."""

from syntra_studio import layers
from syntra_studio.color import RGB
from syntra_studio.devices import ucal
from syntra_studio.devices.base import Zone

US_SCAN = {0xBA: 0x27, 0xDE: 0x28, 0xC0: 0x29, 0xBF: 0x35}  # layout americano: ; ' ` /
ABNT_SCAN = {0xBA: 0x27, 0xDE: 0x29, 0xC0: 0x28, 0xBF: 0x73}  # layout ABNT2: Ç ' ~ /


class FakeInput(layers.KeyInput):
    def __init__(self, scan):
        super().__init__()
        self._user32 = None
        self._scan = scan

    def scan_codes(self):
        return self._scan


def openrgb_kb():
    names = ["Escape", "G", "H", ";", "'", "Left Control", "Space"]
    return Zone("Teclado", len(names), (1, len(names)), names, names)


def test_reactive_lights_while_pressed_then_fades():
    z = openrgb_kb()
    base = [RGB(255, 0, 0)] * z.led_count
    inp = FakeInput(US_SCAN)
    lay = layers.parse_layers([{"type": "reactive", "color": "#ffffff", "duration": 1.0}])
    inp.update({0x47}, 10.0)  # G
    out = layers.apply_layers(z, base, lay, 10.1, inp)
    assert out[1] == RGB(255, 255, 255) and out[2] == RGB(255, 0, 0)  # só o G acende
    inp.update(set(), 10.2)  # soltou
    mid = layers.apply_layers(z, base, lay, 10.7, inp)[1]
    assert mid.r == 255 and 0 < mid.g < 255  # apagando devagar
    assert layers.apply_layers(z, base, lay, 11.3, inp)[1] == RGB(255, 0, 0)


def test_punctuation_follows_physical_position_in_both_namings():
    z = openrgb_kb()  # nomes do OpenRGB = posição do teclado americano
    inp = FakeInput(ABNT_SCAN)
    m = layers.zone_keymap(z, inp.scan_codes())
    assert m[0xBA] == [3]  # Ç no Windows ABNT2 = tecla ";" do teclado (mesma posição)
    kb = ucal.layout_zone()  # Ucal: legendas ABNT2
    m = layers.zone_keymap(kb, ABNT_SCAN)
    assert [kb.keys[i] for i in m[0xBA]] == ["Ç"] and [kb.keys[i] for i in m[0xBF]] == ["/"]
    assert [kb.keys[i] for i in m[0xA2]] == ["Left Control"] and [kb.keys[i] for i in m[0x20]] == ["Space"]


def test_ripple_spreads_from_pressed_key():
    kb = ucal.layout_zone()
    base = [RGB(0, 0, 0)] * kb.led_count
    inp = FakeInput(ABNT_SCAN)
    lay = layers.parse_layers([{"type": "ripple", "color": "#00ffff", "duration": 1.0}])
    inp.update({0x47}, 0.0)  # G
    g, esc = kb.keys.index("G"), kb.keys.index("Escape")
    early = layers.apply_layers(kb, base, lay, 0.02, inp)
    late = layers.apply_layers(kb, base, lay, 0.45, inp)
    assert early[g].g > 150 and early[esc] == RGB(0, 0, 0)
    assert late[esc].g > early[esc].g  # a onda chega longe depois


def test_engine_paints_layers_over_the_effect(monkeypatch):
    import time

    from syntra_studio.effects import DeviceJob, EffectEngine

    class Dev:
        id, name = "kb", "Teclado"

        def __init__(self):
            self.zones, self.sent = [openrgb_kb()], []

        def set_frame(self, frame):
            self.sent.append(frame)

        def on_software_mode(self):
            pass

    inp = FakeInput(US_SCAN)
    monkeypatch.setattr(layers, "key_input", lambda: inp)
    inp.poll = lambda now=None: None
    inp.update({0x47}, time.monotonic())
    d = Dev()
    e = EffectEngine()
    e.set_job(d, DeviceJob("static", [RGB(255, 0, 0)], layers=layers.parse_layers([{"type": "reactive"}])))
    e.tick()
    assert d.sent[-1][0][1] == RGB(255, 255, 255) and d.sent[-1][0][0] == RGB(255, 0, 0)
