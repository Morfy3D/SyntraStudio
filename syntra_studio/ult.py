"""Ultimate pronta, olhando a tela (sem ler a memória do jogo nem injetar nada).

O medidor da ultimate do Overwatch fica embaixo, no meio da tela, e muda de aparência quando ela fica pronta. Como
o visual muda com o herói, a resolução e o HUD, a pessoa calibra no jogo: uma amostra com a ultimate PRONTA e outra
CARREGANDO. Depois cada leitura da tela é comparada com as duas, só nos pontos onde elas diferem.
"""

from __future__ import annotations

import math

GRID_W, GRID_H = 24, 16
DEFAULT_REGION = (0.40, 0.74, 0.60, 0.98)  # x0, y0, x1, y1 (fração da tela): medidor da ultimate do Overwatch
ORANGE = (255, 95, 0)  # laranja vibrante


def _d(a, b) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def classify(cur: list, ready: list, charging: list | None) -> tuple[bool, float]:
    """(pronta?, confiança 0-1) comparando a leitura com as amostras calibradas."""
    if not ready or len(cur) != len(ready):
        return False, 0.0
    if charging and len(charging) == len(ready):
        diffs = sorted(((_d(r, c), i) for i, (r, c) in enumerate(zip(ready, charging))), reverse=True)
        keep = [i for dd, i in diffs[: max(8, len(diffs) // 4)] if dd > 35]
        if not keep:
            return False, 0.0
        dr = sum(_d(cur[i], ready[i]) for i in keep) / len(keep)
        dc = sum(_d(cur[i], charging[i]) for i in keep) / len(keep)
        conf = max(0.0, min(1.0, (dc - dr) / max(1.0, dc + dr)))
        return dr < dc * 0.7 and dr < 95, conf
    # só a amostra "pronta": compara os pontos claros (o brilho do medidor cheio)
    bright = [i for i, p in enumerate(ready) if max(p) > 170]
    if len(bright) < 6:
        return False, 0.0
    dr = sum(_d(cur[i], ready[i]) for i in bright) / len(bright)
    return dr < 45, max(0.0, 1 - dr / 90)


class UltState:
    """Liga/desliga com confirmação (2 leituras seguidas): uma explosão na tela não dispara o efeito."""

    def __init__(self) -> None:
        self.ready = False
        self._streak = 0

    def feed(self, is_ready: bool) -> bool:
        if is_ready == self.ready:
            self._streak = 0
        else:
            self._streak += 1
            if self._streak >= 2:
                self.ready, self._streak = is_ready, 0
        return self.ready


def blink(t: float, hz: float = 3.0) -> tuple[int, int, int]:
    """Cor do pisca-pisca: laranja cheio e quase apagado, com borda suave (não machuca a vista)."""
    k = 0.5 + 0.5 * math.cos(t * hz * 2 * math.pi)
    k = k ** 0.6
    lo = 0.08
    f = lo + (1 - lo) * k
    return round(ORANGE[0] * f), round(ORANGE[1] * f), round(ORANGE[2] * f)
