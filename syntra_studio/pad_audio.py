"""Hápticos e alto-falante do DualSense pelo áudio USB.

No cabo USB o DualSense é também uma placa de som de 4 canais: 1-2 vão para o fone (ou para o alto-falante,
quando o relatório HID escolhe essa saída) e 3-4 movem os dois atuadores hápticos. O Syntra:

- toca padrões de teste nos atuadores e um som de teste no alto-falante;
- opcionalmente captura o som do PC (loopback da saída padrão), filtra os graves e manda para os atuadores
  ("hápticos pelo som do jogo") e/ou para o alto-falante do controle.

No Bluetooth o Windows não expõe esse áudio: só a vibração comum funciona.
A parte de DSP é pura (testável); ``PadAudio`` roda numa thread com o WASAPI (``audio_win``).
"""
from __future__ import annotations

import logging
import math
import random
import threading
import time
from array import array
from typing import Callable

log = logging.getLogger(__name__)

RATE = 48000
NAMES = ("dualsense", "wireless controller")

PATTERNS = {"pulse": "Pulsos", "heartbeat": "Batimento", "rain": "Chuva", "engine": "Motor", "sweep": "Esquerda → direita"}


# ------------------------------------------------------------------------------------------------ DSP puro
def lowpass_coef(cutoff: float, rate: int = RATE) -> float:
    return 1 - math.exp(-2 * math.pi * cutoff / rate)


def haptic_block(stereo: array | list, state: list[float], gain: float, rate: int = RATE,
                 cutoff: float = 180.0) -> tuple[list[float], list[float], list[float]]:
    """Som estéreo intercalado -> (háptico esq., háptico dir., mono para o alto-falante).

    Dois passa-baixas de 1 polo em cascata por lado (os atuadores só respondem aos graves); ``state`` guarda
    os 4 acumuladores entre blocos.
    """
    a = lowpass_coef(cutoff, rate)
    l1, l2, r1, r2 = state
    hl, hr, mono = [], [], []
    left, right = stereo[0::2], stereo[1::2]
    for lv, rv in zip(left, right):
        l1 += a * (lv - l1)
        l2 += a * (l1 - l2)
        r1 += a * (rv - r1)
        r2 += a * (r1 - r2)
        hl.append(max(-1.0, min(1.0, l2 * gain)))
        hr.append(max(-1.0, min(1.0, r2 * gain)))
        mono.append((lv + rv) * 0.5)
    state[:] = [l1, l2, r1, r2]
    return hl, hr, mono


def _tone(freq: float, seconds: float, amp: float = 1.0, rate: int = RATE) -> list[float]:
    n = int(seconds * rate)
    fade = max(1, int(0.004 * rate))
    out = []
    for i in range(n):
        env = min(1.0, i / fade, (n - i) / fade)
        out.append(amp * env * math.sin(2 * math.pi * freq * i / rate))
    return out


def _silence(seconds: float, rate: int = RATE) -> list[float]:
    return [0.0] * int(seconds * rate)


def pattern(kind: str, rate: int = RATE) -> tuple[list[float], list[float]]:
    """Padrão de teste dos atuadores: (esquerdo, direito)."""
    if kind == "heartbeat":
        beat = _tone(55, .09, 1, rate) + _silence(.12, rate) + _tone(50, .12, .8, rate) + _silence(.55, rate)
        b = beat * 2
        return b, list(b)
    if kind == "rain":
        n = int(1.6 * rate)
        hl, hr = [0.0] * n, [0.0] * n
        rnd = random.Random(7)
        for _ in range(45):
            at = rnd.randrange(0, n - rate // 50)
            drop = _tone(rnd.choice((160, 200, 240)), .012, rnd.uniform(.4, 1), rate)
            target = hl if rnd.random() < .5 else hr
            for i, v in enumerate(drop):
                target[at + i] += v
        return hl, hr
    if kind == "engine":
        n = int(1.8 * rate)
        out = []
        for i in range(n):
            t = i / rate
            f = 30 + 40 * t / 1.8
            amp = 0.35 + 0.65 * t / 1.8
            out.append(amp * math.sin(2 * math.pi * f * t) * (0.7 + 0.3 * math.sin(2 * math.pi * 9 * t)))
        return out, list(out)
    if kind == "sweep":
        n = int(1.2 * rate)
        hl, hr = [], []
        for i in range(n):
            pan = i / n
            v = math.sin(2 * math.pi * 140 * i / rate)
            hl.append(v * (1 - pan))
            hr.append(v * pan)
        return hl, hr
    one = _tone(120, .07, 1, rate) + _silence(.12, rate)  # pulse
    b = one * 3
    return b, list(b)


def chime(rate: int = RATE) -> list[float]:
    """Som de teste do alto-falante."""
    return _tone(880, .16, .6, rate) + _tone(1320, .26, .6, rate)


def interleave(channels: int, frames: int, parts: dict[int, list[float]]) -> array:
    """Junta canais (índice -> amostras) em float32 intercalado; canais sem dados ficam em silêncio."""
    out = array("f", bytes(4 * channels * frames))
    for ch, data in parts.items():
        if ch < channels and data:
            seg = array("f", data[:frames])
            if len(seg) < frames:
                seg.extend([0.0] * (frames - len(seg)))
            out[ch::channels] = seg
    return out


# ------------------------------------------------------------------------------------------- motor de áudio
class PadAudio:
    """Thread que fala com a placa de som do DualSense. ``settings()`` -> {"haptic", "gain", "speaker", "spk_gain"}."""

    def __init__(self, settings: Callable[[], dict]) -> None:
        self.settings = settings
        self.status = ""
        self.device = ""
        self._queue: list[tuple[list[float], list[float], list[float]]] = []  # (háptico E, háptico D, alto-falante)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def kick(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="pad-audio", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def play_pattern(self, kind: str) -> None:
        hl, hr = pattern(kind)
        with self._lock:
            self._queue.append((hl, hr, []))
        self.kick()

    def play_chime(self) -> None:
        with self._lock:
            self._queue.append(([], [], chime()))
        self.kick()

    def _take(self, frames: int) -> tuple[list[float], list[float], list[float]]:
        hl, hr, sp = [0.0] * frames, [0.0] * frames, [0.0] * frames
        with self._lock:
            if not self._queue:
                return [], [], []
            a, b, c = self._queue[0]
            for src, dst in ((a, hl), (b, hr), (c, sp)):
                dst[:min(frames, len(src))] = src[:frames]
            rest = (a[frames:], b[frames:], c[frames:])
            if any(rest):
                self._queue[0] = rest
            else:
                self._queue.pop(0)
        return hl, hr, sp

    @staticmethod
    def find_device() -> tuple[str, str]:
        from . import audio_win

        for dev_id, name in audio_win.outputs():
            if any(n in name.lower() for n in NAMES):
                return dev_id, name
        return "", ""

    def _run(self) -> None:
        from . import audio_win

        audio_win.co_init()
        player = loop = None
        state = [0.0, 0.0, 0.0, 0.0]
        idle_since = time.monotonic()
        try:
            while not self._stop.is_set():
                want = self.settings() or {}
                live = bool(want.get("haptic") or want.get("speaker"))
                with self._lock:
                    queued = bool(self._queue)
                if not live and not queued:
                    if time.monotonic() - idle_since > 5:
                        break
                    self._stop.wait(0.05)
                    continue
                idle_since = time.monotonic()
                if player is None:
                    dev_id, name = self.find_device()
                    if not dev_id:
                        self.status = ("Placa de som do controle não encontrada: os hápticos e o alto-falante só "
                                       "funcionam com o DualSense no cabo USB.")
                        with self._lock:
                            self._queue.clear()
                        self._stop.wait(2.0)
                        continue
                    try:
                        player = audio_win.Player(dev_id, RATE)
                    except OSError as exc:
                        self.status = f"Não abriu o som do controle ({exc})."
                        self._stop.wait(2.0)
                        continue
                    self.device = dev_id
                    self.status = f"Usando a saída de som \"{name}\" ({player.channels} canais)."
                    if player.channels < 4:
                        self.status += " Ela não tem os canais dos hápticos: só o alto-falante funciona."
                if live and loop is None:
                    if audio_win.default_output_id() == self.device:
                        self.status = ("O controle é a saída de som padrão do Windows: escolha outra saída padrão "
                                       "para o Syntra repassar o som do jogo.")
                    else:
                        try:
                            loop = audio_win.Loopback("", RATE)
                        except OSError as exc:
                            self.status = f"Não conseguiu ouvir o som do PC ({exc})."
                if not live and loop is not None:
                    loop.close()
                    loop = None
                try:
                    if loop is not None:
                        block = loop.read()
                        frames = len(block) // 2
                    else:
                        block, frames = array("f"), min(480 * 2, player.free())
                    if frames <= 0:
                        self._stop.wait(0.004)
                        continue
                    parts: dict[int, list[float]] = {}
                    if loop is not None:
                        gain = float(want.get("gain", 3.0))
                        hl, hr, mono = haptic_block(block, state, gain)
                        if want.get("haptic"):
                            parts[2], parts[3] = hl, hr
                        if want.get("speaker"):
                            sg = float(want.get("spk_gain", 1.0))
                            parts[0] = parts[1] = [v * sg for v in mono]
                    ql, qr, qs = self._take(frames)
                    for ch, extra in ((2, ql), (3, qr), (0, qs), (1, qs)):
                        if extra:
                            base = parts.get(ch) or [0.0] * frames
                            parts[ch] = [max(-1.0, min(1.0, x + y)) for x, y in zip(base, extra)]
                    if parts:
                        player.write(interleave(player.channels, frames, parts))
                    elif loop is None:
                        self._stop.wait(0.01)
                except OSError as exc:  # controle desconectado no meio
                    log.info("áudio do controle: %s", exc)
                    for s in (loop, player):
                        if s is not None:
                            s.close()
                    player = loop = None
                    self._stop.wait(1.0)
                    continue
                self._stop.wait(0.005)
        except Exception:  # noqa: BLE001
            log.exception("áudio do controle")
        finally:
            for s in (loop, player):
                if s is not None:
                    s.close()
