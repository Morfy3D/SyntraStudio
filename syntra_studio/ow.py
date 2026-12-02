"""Overwatch lido da tela (sem tocar no jogo): ultimate pronta e barra de vida.

- Ultimate: quando fica cheia, o botão da ultimate fica branco. Na calibração (ultimate PRONTA) o Syntra acha o
  botão branco numa área larga embaixo no meio e guarda o recorte; depois só mede quanto branco tem nele.
- Vida: na calibração (vida CHEIA) acha a barra embaixo à esquerda (linhas com mais pontos de vida/armadura/escudo);
  depois mede quanto da barra continua preenchido.

Tudo aqui trabalha com imagens como listas de linhas de (r, g, b), para ser testável sem a tela.
"""

from __future__ import annotations

WIDE_ULT = (0.38, 0.70, 0.62, 0.99)  # área larga onde procurar o botão da ultimate (fração da tela)
WIDE_HP = (0.01, 0.76, 0.34, 0.99)   # área larga onde procurar a barra de vida
DEFAULT_ULT_BOX = (0.465, 0.80, 0.535, 0.94)


def is_white(p) -> bool:
    return min(p) > 195 and max(p) - min(p) < 45


def is_filled(p) -> bool:
    """Pedaço preenchido da barra: vida (branca), armadura (amarela/laranja) ou escudo (azul)."""
    r, g, b = p
    if is_white(p):
        return True
    if r > 200 and g > 120 and b < 120:  # armadura
        return True
    return b > 190 and g > 120 and r < 170  # escudo


def white_ratio(img: list[list]) -> float:
    total = sum(len(row) for row in img) or 1
    return sum(1 for row in img for p in row if is_white(p)) / total


def locate_white(img: list[list], region: tuple) -> tuple | None:
    """Caixa (frações da tela) em volta do maior grupo de pixels brancos da área: o botão da ultimate cheia."""
    h = len(img)
    w = len(img[0]) if h else 0
    pts = [(x, y) for y, row in enumerate(img) for x, p in enumerate(row) if is_white(p)]
    if len(pts) < 6:
        return None
    # o botão fica perto do meio da área: pega os brancos em volta da mediana (ignora HUD solto nas bordas)
    xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
    mx, my = xs[len(xs) // 2], ys[len(ys) // 2]
    near = [(x, y) for x, y in pts if abs(x - mx) < w * 0.18 and abs(y - my) < h * 0.3]
    if len(near) < 6:
        return None
    x0, x1 = min(p[0] for p in near), max(p[0] for p in near) + 1
    y0, y1 = min(p[1] for p in near), max(p[1] for p in near) + 1
    padx, pady = (x1 - x0) * 0.15 + 1, (y1 - y0) * 0.15 + 1
    rx0, ry0, rx1, ry1 = region
    fx = lambda x: rx0 + (rx1 - rx0) * max(0.0, min(w, x)) / w  # noqa: E731
    fy = lambda y: ry0 + (ry1 - ry0) * max(0.0, min(h, y)) / h  # noqa: E731
    return fx(x0 - padx), fy(y0 - pady), fx(x1 + padx), fy(y1 + pady)


def locate_bar(img: list[list], region: tuple) -> tuple | None:
    """Faixa (frações da tela) da barra de vida cheia: as linhas com mais pontos preenchidos, de ponta a ponta."""
    h = len(img)
    w = len(img[0]) if h else 0
    counts = [sum(1 for p in row if is_filled(p)) for row in img]
    if not counts or max(counts) < w * 0.12:
        return None
    best = max(range(h), key=lambda y: counts[y])
    y0 = y1 = best
    while y0 > 0 and counts[y0 - 1] >= counts[best] * 0.5:
        y0 -= 1
    while y1 < h - 1 and counts[y1 + 1] >= counts[best] * 0.5:
        y1 += 1
    cols = [x for x in range(w) if sum(1 for y in range(y0, y1 + 1) if is_filled(img[y][x])) * 2 > (y1 - y0 + 1)]
    if len(cols) < w * 0.1:
        return None
    rx0, ry0, rx1, ry1 = region
    return (rx0 + (rx1 - rx0) * cols[0] / w, ry0 + (ry1 - ry0) * y0 / h,
            rx0 + (rx1 - rx0) * (cols[-1] + 1) / w, ry0 + (ry1 - ry0) * (y1 + 1) / h)


def bar_fraction(img: list[list]) -> float:
    """Quanto da barra está preenchido (0-1), coluna por coluna."""
    if not img or not img[0]:
        return 0.0
    rows = len(img)
    filled = sum(1 for x in range(len(img[0])) if sum(1 for y in range(rows) if is_filled(img[y][x])) * 2 > rows)
    return filled / len(img[0])


class UltDetector:
    """Pronta = branco acima do limite em 2 leituras seguidas; continua pronta até ficar abaixo de 60% do limite em
    3 leituras seguidas (um efeito na tela não apaga o pisca antes de a pessoa usar a ultimate)."""

    def __init__(self, threshold: float = 0.3) -> None:
        self.threshold = threshold
        self.ready = False
        self._on = self._off = 0

    def feed(self, ratio: float) -> bool:
        if not self.ready:
            self._on = self._on + 1 if ratio >= self.threshold else 0
            if self._on >= 2:
                self.ready, self._off = True, 0
        else:
            self._off = self._off + 1 if ratio < self.threshold * 0.6 else 0
            if self._off >= 3:
                self.ready, self._on = False, 0
        return self.ready


def ult_threshold(ready_ratio: float | None, charging_ratio: float | None) -> float:
    if ready_ratio is None:
        return 0.3
    if charging_ratio is None:
        return max(0.05, ready_ratio * 0.6)
    return max(0.05, (ready_ratio + charging_ratio) / 2)


class HealthTracker:
    """Vida suavizada (mediana das últimas leituras), morte e "fora da partida" (barra some por muito tempo)."""

    DEAD_AFTER, MENU_AFTER = 0.6, 15.0

    def __init__(self) -> None:
        self.recent: list[float] = []
        self.missing_since: float | None = None
        self.health: float | None = None

    def feed(self, frac: float, now: float) -> tuple[float | None, bool, bool]:
        """(vida 0-1 ou None, vivo, em partida)."""
        if frac < 0.03:
            if self.missing_since is None:
                self.missing_since = now
            gone = now - self.missing_since
            if gone >= self.DEAD_AFTER:
                self.recent = []  # ao voltar, começa do zero (não mistura com a vida de antes)
            if gone >= self.MENU_AFTER:
                self.health = None
                return None, True, False  # menu/fora da partida: volta ao tema
            if gone >= self.DEAD_AFTER:
                self.health = 0.0
                return 0.0, False, True
            return self.health, (self.health or 0) > 0, self.health is not None
        self.missing_since = None
        self.recent = (self.recent + [frac])[-3:]
        self.health = sorted(self.recent)[len(self.recent) // 2]
        return self.health, True, True
