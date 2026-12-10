"""Ajustes de mouse do Windows (velocidade, precisão, rolagem, duplo clique) com uma user32 simulada."""
import ctypes

from syntra_studio import winmouse as wm


class FakeApi:
    def __init__(self):
        self.speed, self.lines, self.accel, self.dbl = 12, 5, [6, 10, 1], 400
        self.calls = []

    def spi(self, action, ui, pv, flags=0):
        self.calls.append((action, ui, flags))
        if action == wm.SPI_GETMOUSESPEED:
            pv._obj.value = self.speed
        elif action == wm.SPI_SETMOUSESPEED:
            self.speed = pv.value
        elif action == wm.SPI_GETWHEELSCROLLLINES:
            pv._obj.value = self.lines
        elif action == wm.SPI_SETWHEELSCROLLLINES:
            self.lines = ui
        elif action == wm.SPI_GETMOUSE:
            for i, v in enumerate(self.accel):
                pv[i] = v
        elif action == wm.SPI_SETMOUSE:
            self.accel = [pv[0], pv[1], pv[2]]
        return True

    def get_double_click(self):
        return self.dbl

    def set_double_click(self, ms):
        self.dbl = ms
        return True


def test_read_returns_the_current_windows_values():
    s = wm.WinMouse(FakeApi()).read()
    assert (s.speed, s.scroll, s.double_click, s.precision) == (12, 5, 400, True)


def test_setters_clamp_to_valid_ranges_and_save_for_the_user():
    api = FakeApi()
    m = wm.WinMouse(api)
    assert m.set_speed(99) and api.speed == 20
    assert m.set_speed(-3) and api.speed == 1
    assert m.set_scroll(500) and api.lines == 20
    assert m.set_double_click(50) and api.dbl == 200
    assert m.set_double_click(5000) and api.dbl == 900
    assert all(f == wm.SPIF_SAVE_AND_BROADCAST for a, _u, f in api.calls if a in (wm.SPI_SETMOUSESPEED, wm.SPI_SETWHEELSCROLLLINES))


def test_precision_toggle_and_reset():
    api = FakeApi()
    m = wm.WinMouse(api)
    assert m.set_precision(False) and api.accel == [0, 0, 0] and not m.read().precision
    assert m.set_precision(True) and api.accel == [6, 10, 1]
    m.set_speed(3), m.set_scroll(9), m.set_double_click(800), m.set_precision(False)
    assert m.reset()
    assert (api.speed, api.lines, api.dbl, api.accel) == (10, 3, 500, [6, 10, 1])


def test_whole_page_scroll_value_is_not_taken_as_a_line_count():
    api = FakeApi()
    api.lines = 0xFFFFFFFF  # "uma tela por clique"
    assert wm.WinMouse(api).read().scroll == 3


def test_without_windows_everything_is_a_safe_noop(monkeypatch):
    monkeypatch.setattr(wm, "supported", lambda: False)
    m = wm.WinMouse()
    assert m.api is None and m.read() == wm.MouseSettings() and not m.set_speed(5) and not m.reset()
