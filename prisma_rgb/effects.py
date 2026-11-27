"""Efeitos calculados em software e o loop que os envia aos dispositivos."""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .color import BLACK, RGB
from .devices.base import Device, Zone

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class EffectInfo:
    id: str
    name: str
    colors: int  # nº de cores usadas
    animated: bool


SOFTWARE_EFFECTS = [
    EffectInfo("off", "Desligado", 0, False),
    EffectInfo("static", "Estático", 1, False),
    EffectInfo("custom", "Personalizado (pintar LEDs)", 1, False),
    EffectInfo("gradient", "Gradiente", 2, False),
    EffectInfo("breathing", "Respiração", 1, True),
    EffectInfo("rainbow", "Arco-íris (onda)", 0, True),
    EffectInfo("spectrum", "Ciclo de espectro", 0, True),
    EffectInfo("color_wave", "Onda de cor", 2, True),
    EffectInfo("starlight", "Starlight", 1, True),
]
EFFECTS_BY_ID = {e.id: e for e in SOFTWARE_EFFECTS}


def _positions(zone: Zone) -> list[float]:
    """Posição horizontal normalizada (0-1) de cada LED, usada em ondas/gradientes."""
    n = zone.led_count
    if zone.matrix:
        rows, cols = zone.matrix
        return [((i % cols) / max(1, cols - 1)) for i in range(n)]
    return [i / max(1, n - 1) for i in range(n)]


class EffectState:
    """Guarda estado entre quadros (ex.: starlight)."""

    def __init__(self) -> None:
        self.stars: dict[tuple[int, int], float] = {}


def render(
    effect: str,
    zone_idx: int,
    zone: Zone,
    t: float,
    colors: list[RGB],
    speed: float = 1.0,
    brightness: float = 1.0,
    custom: list[RGB] | None = None,
    state: EffectState | None = None,
) -> list[RGB]:
    n = zone.led_count
    if n == 0:
        return []
    c1 = colors[0] if colors else RGB(255, 255, 255)
    c2 = colors[1] if len(colors) > 1 else BLACK
    pos = _positions(zone)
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
        out = [RGB.from_hsv(p - t * 0.25 * s) for p in pos]
    elif effect == "spectrum":
        out = [RGB.from_hsv(t * 0.1 * s)] * n
    elif effect == "color_wave":
        out = [c1.lerp(c2, (math.sin((p * 2 - t * 0.6 * s) * math.pi) + 1) / 2) for p in pos]
    elif effect == "starlight":
        st = state or EffectState()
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
        raise ValueError(f"efeito desconhecido: {effect}")

    if brightness < 1.0:
        out = [c.scaled(brightness) for c in out]
    return out


@dataclass
class DeviceJob:
    effect: str
    colors: list[RGB]
    speed: float = 1.0
    brightness: float = 1.0
    custom: list[RGB] | None = None


class EffectEngine:
    """Thread que renderiza e envia quadros (~30 fps) aos dispositivos em modo software."""

    def __init__(self, fps: float = 30.0, on_error: Callable[[Device, Exception], None] | None = None) -> None:
        self.fps = fps
        self.on_error = on_error
        self._jobs: dict[str, tuple[Device, DeviceJob]] = {}
        self._states: dict[str, EffectState] = {}
        self._dirty: set[str] = set()
        self._lock = threading.Lock()
        self._tick_lock = threading.Lock()  # set_job(None) espera o quadro em andamento
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = time.monotonic()

    def set_job(self, device: Device, job: DeviceJob | None) -> None:
        if job is None:
            with self._tick_lock, self._lock:
                self._jobs.pop(device.id, None)
            return
        with self._lock:
            self._jobs[device.id] = (device, job)
            self._states.setdefault(device.id, EffectState())
            self._dirty.add(device.id)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="prisma-effects", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def tick(self) -> None:
        """Renderiza um quadro para todos os jobs (público para testes)."""
        with self._tick_lock:
            self._tick()

    def _tick(self) -> None:
        t = time.monotonic() - self._t0
        with self._lock:
            jobs = list(self._jobs.items())
            dirty, self._dirty = self._dirty, set()
        for dev_id, (device, job) in jobs:
            info = EFFECTS_BY_ID.get(job.effect)
            # efeitos estáticos só precisam ser enviados quando mudam
            if info and not info.animated and dev_id not in dirty:
                continue
            frame = {
                zi: render(job.effect, zi, z, t, job.colors, job.speed, job.brightness, job.custom, self._states[dev_id])
                for zi, z in enumerate(device.zones)
            }
            try:
                device.set_frame(frame)
            except Exception as exc:
                log.warning("falha ao atualizar %s: %s", device.name, exc)
                with self._lock:
                    self._jobs.pop(dev_id, None)
                if self.on_error:
                    self.on_error(device, exc)

    def _run(self) -> None:
        period = 1.0 / self.fps
        while not self._stop.is_set():
            start = time.monotonic()
            self.tick()
            self._stop.wait(max(0.0, period - (time.monotonic() - start)))
