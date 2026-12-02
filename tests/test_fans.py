import time

from syntra_studio.config import Config
from syntra_studio.fans import (FanChannel, FanService, RpmSensor, Temp, _enable_sensor_groups,
                                compute_targets, curve_value, visible_fan_channels)


def fan(cid, name, lo=0, hi=100):
    return FanChannel(cid, name, "placa", 1000, 40, lo, hi)


FANS = [fan("c/0", "CPU Fan"), fan("c/1", "Pump Fan"), fan("c/2", "System Fan #1"), fan("g/1", "GPU Fan 1", 30, 100)]
TEMPS = [Temp("t/cpu", "CPU", "placa", 50.0), Temp("t/gpu", "GPU Core", "gpu", 60.0)]



def test_visible_fans_distinguishes_unknown_rpm_from_stopped():
    unknown = FanChannel("c/unknown", "System Fan #4", "placa", None, None, 0, 100)
    stopped = FanChannel("c/stopped", "System Fan #5", "placa", 0.0, 0.0, 0, 100)
    running = fan("c/running", "System Fan #1")
    manual = FanChannel("c/manual", "System Fan #2", "placa", 0.0, 35.0, 0, 100)
    cfg = {"controls": {"c/manual": {"mode": "fixed", "fixed": 35}}}

    assert visible_fan_channels([unknown, stopped, running, manual], cfg) == [unknown, running, manual]
    assert visible_fan_channels([unknown, stopped, running, manual], cfg, show_stopped=True) == [
        unknown, stopped, running, manual
    ]


def test_lhm_sensor_groups_include_dimm_memory():
    class FakeComputer:
        IsMotherboardEnabled = False
        IsGpuEnabled = False
        IsCpuEnabled = False
        IsMemoryEnabled = False

    computer = FakeComputer()
    _enable_sensor_groups(computer)

    assert computer.IsMotherboardEnabled
    assert computer.IsGpuEnabled
    assert computer.IsCpuEnabled
    assert computer.IsMemoryEnabled


def test_curve_interpolation():
    pts = [(30, 30), (50, 50), (80, 100)]
    assert curve_value(pts, 20) == 30 and curve_value(pts, 40) == 40 and curve_value(pts, 90) == 100
    assert abs(curve_value(pts, 65) - 75) < 1e-9


def test_default_is_auto_and_untouched():
    targets, failsafe = compute_targets({}, FANS, TEMPS, {})
    assert all(v is None for v in targets.values()) and not failsafe


def test_floors_and_gpu_minimum():
    cfg = {"controls": {"c/0": {"mode": "fixed", "fixed": 10}, "c/1": {"mode": "fixed", "fixed": 10},
                        "c/2": {"mode": "fixed", "fixed": 10}, "g/1": {"mode": "fixed", "fixed": 10}}}
    t, _ = compute_targets(cfg, FANS, TEMPS, {})
    assert t["c/0"] == 30 and t["c/1"] == 50 and t["c/2"] == 10 and t["g/1"] == 30


def test_curve_follows_source_and_failsafe():
    cfg = {"failsafe_temp": 85, "controls": {"c/2": {"mode": "curve", "source": "t/cpu", "curve": [(40, 20), (60, 60)]}}}
    t, fs = compute_targets(cfg, FANS, TEMPS, {})
    assert t["c/2"] == 40 and not fs
    hot = [Temp("t/cpu", "CPU", "placa", 90.0)]
    t, fs = compute_targets(cfg, FANS, hot, {})
    assert fs and t["c/2"] == 100
    gone = [Temp("t/gpu", "GPU", "gpu", 60.0)]  # sensor da curva sumiu
    t, fs = compute_targets(cfg, FANS, gone, {})
    assert fs and t["c/2"] == 100
    assert t["c/0"] is None  # quem está em automático continua com a placa


def test_slow_ramp_down():
    cfg = {"controls": {"c/2": {"mode": "fixed", "fixed": 20}}}
    t, _ = compute_targets(cfg, FANS, TEMPS, {"c/2": 80.0}, dt=1.0)
    assert t["c/2"] == 76.0  # desce no máximo 4%/s
    cfg["controls"]["c/2"]["fixed"] = 90
    t, _ = compute_targets(cfg, FANS, TEMPS, {"c/2": 30.0}, dt=1.0)
    assert t["c/2"] == 90  # sobe na hora


class FakeLhm:
    def __init__(self):
        self.sets, self.defaults, self.closed = [], [], False
        self.rpm_sensors = [RpmSensor("rpm/read-only", "Radiator Fan", "water cooler", 1120)]

    def read(self):
        return list(FANS), list(TEMPS)

    def set_percent(self, cid, v):
        self.sets.append((cid, v))

    def set_default(self, cid):
        self.defaults.append(cid)

    def close(self):
        self.closed = True


def test_service_applies_and_restores_on_stop():
    fake = FakeLhm()
    cfg = Config(fans={"controls": {"c/2": {"mode": "fixed", "fixed": 70}}})
    svc = FanService(cfg, backend_factory=lambda: fake, interval=0.05)
    svc.start()
    t0 = time.monotonic()
    while not fake.sets and time.monotonic() - t0 < 3:
        time.sleep(0.02)
    snap = svc.snapshot()
    assert ("c/2", 70.0) in fake.sets and snap.available and snap.targets == {"c/2": 70.0}
    rpm_ids = {sensor.id for sensor in snap.rpm_sensors}
    assert "rpm/read-only" in rpm_ids
    assert {"c/0", "c/1", "c/2", "g/1"}.issubset(rpm_ids)
    cfg.fans["controls"]["c/2"]["mode"] = "auto"  # devolver ao automático em tempo real
    t0 = time.monotonic()
    while "c/2" not in fake.defaults and time.monotonic() - t0 < 3:
        time.sleep(0.02)
    assert "c/2" in fake.defaults
    cfg.fans["controls"]["c/2"] = {"mode": "fixed", "fixed": 60}
    time.sleep(0.2)
    svc.stop()
    assert fake.defaults.count("c/2") >= 2 and fake.closed  # ao sair, tudo volta para a placa


def test_service_reports_missing_library():
    def boom():
        raise RuntimeError("biblioteca de sensores não encontrada")

    svc = FanService(Config(), backend_factory=boom)
    svc.start()
    svc.stop()
    s = svc.snapshot()
    assert not s.available and "biblioteca" in s.error


def test_presets_are_valid_and_ordered():
    from syntra_studio.fans import PRESETS

    for key, pts in PRESETS.items():
        temps = [t for t, _ in pts]
        assert temps == sorted(temps) and all(0 <= p <= 100 for _, p in pts), key
    assert curve_value(PRESETS["silent"], 60) < curve_value(PRESETS["balanced"], 60) < curve_value(PRESETS["performance"], 60)


def test_identify_spins_to_100_then_returns_to_board():
    fake = FakeLhm()
    cfg = Config()
    svc = FanService(cfg, backend_factory=lambda: fake, interval=0.05)
    svc.start()
    svc.identify("c/2", seconds=0.3)
    t0 = time.monotonic()
    while ("c/2", 100.0) not in fake.sets and time.monotonic() - t0 < 3:
        time.sleep(0.02)
    assert ("c/2", 100.0) in fake.sets
    t0 = time.monotonic()
    while "c/2" not in fake.defaults and time.monotonic() - t0 < 3:
        time.sleep(0.02)
    svc.stop()
    assert "c/2" in fake.defaults  # estava em automático: voltou para a placa


def test_service_survives_a_failed_read():
    class Flaky:
        def __init__(self):
            self.calls, self.defaults = 0, []

        def read(self):
            self.calls += 1
            if self.calls <= 2:
                raise TypeError("'PropertyObject' object is not iterable")
            return [fan("c/2", "System Fan #1")], [Temp("t/cpu", "CPU", "placa", 50.0)]

        def set_percent(self, cid, v):
            pass

        def set_default(self, cid):
            self.defaults.append(cid)

        def close(self):
            pass

    fake = Flaky()
    svc = FanService(Config(), backend_factory=lambda: fake, interval=0.02)
    svc.start()
    try:
        t0 = time.monotonic()
        while not svc.snapshot().available and time.monotonic() - t0 < 3:
            time.sleep(0.02)
        assert svc.snapshot().available and fake.calls > 2  # duas falhas e o controle continuou
    finally:
        svc.stop()
