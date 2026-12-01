"""Biblioteca de efeitos do Canvas (criados do zero no Syntra, inspirados nos temas clássicos de RGB).

Cada efeito monta, uma vez por quadro, uma função ``(x, y) -> RGB`` (x e y de 0 a 1, y para baixo) com o que é
igual para o quadro inteiro já calculado (posição dos sabres, gotas, raios...). Assim cada LED custa só alguns
microssegundos e o mesmo efeito vale para a prévia na tela e para todos os dispositivos.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from .color import RGB

TAU = math.pi * 2
ASPECT = 16 / 9  # o canvas é largo: distâncias "redondas" usam x * ASPECT
Point = Callable[[float, float], RGB]


# ------------------------------------------------------------------ ruído
def _h(ix: int, iy: int, seed: int = 0) -> float:
    """Aleatório fixo por célula (0-1)."""
    n = (ix * 374761393 + iy * 668265263 + seed * 2246822519) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def noise(x: float, y: float, seed: int = 0) -> float:
    """Ruído suave (value noise) de 0 a 1."""
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = _h(ix, iy, seed), _h(ix + 1, iy, seed)
    c, d = _h(ix, iy + 1, seed), _h(ix + 1, iy + 1, seed)
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def fbm(x: float, y: float, octaves: int = 3, seed: int = 0) -> float:
    v, amp, tot = 0.0, 0.5, 0.0
    for o in range(octaves):
        v += noise(x, y, seed + o * 17) * amp
        tot += amp
        x, y, amp = x * 2.03, y * 2.03, amp * 0.5
    return v / tot


def _clamp(v: float) -> float:
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def palette(*stops: tuple[float, str]) -> list[RGB]:
    """Tabela de 128 cores interpolando as paradas (posição 0-1, cor hex)."""
    pts = [(p, RGB.from_hex(c)) for p, c in stops]
    out = []
    for i in range(128):
        v = i / 127
        for (p0, c0), (p1, c1) in zip(pts, pts[1:]):
            if v <= p1:
                out.append(c0.lerp(c1, 0 if p1 == p0 else (v - p0) / (p1 - p0)))
                break
        else:
            out.append(pts[-1][1])
    return out


def _pal(lut: list[RGB], v: float) -> RGB:
    return lut[int(_clamp(v) * 127)]


FIRE = palette((0, "#000000"), (.18, "#3a0000"), (.38, "#b31200"), (.58, "#ff5a00"), (.78, "#ffb000"),
               (.92, "#ffe680"), (1, "#ffffff"))
EMBER = palette((0, "#000000"), (.3, "#2a0300"), (.55, "#c21f00"), (.8, "#ff7a00"), (1, "#ffd27a"))
ICE = palette((0, "#000008"), (.3, "#001a5e"), (.55, "#0066ff"), (.78, "#33ddff"), (.92, "#bff6ff"), (1, "#ffffff"))
MAGMA = palette((0, "#0a0000"), (.35, "#3d0500"), (.55, "#a01800"), (.72, "#ff4d00"), (.88, "#ffa21a"),
                (1, "#fff1a8"))
WITHER = palette((0, "#000000"), (.35, "#12001c"), (.6, "#3c0a55"), (.8, "#6d2b8f"), (.92, "#a7a0b5"),
                 (1, "#e8e2f0"))
TOXIC = palette((0, "#000a00"), (.35, "#0b3d00"), (.6, "#36c700"), (.82, "#b6ff00"), (1, "#f6ff9a"))
ARCTIC = palette((0, "#001428"), (.35, "#003a70"), (.6, "#00a6d6"), (.8, "#9be8ff"), (1, "#ffffff"))
OCEAN = palette((0, "#000c2a"), (.4, "#003c8f"), (.65, "#0086c9"), (.85, "#29d4e8"), (1, "#d9fbff"))
AURORA = palette((0, "#000814"), (.3, "#00203a"), (.55, "#00c46a"), (.75, "#1affb0"), (.88, "#7a3cff"),
                 (1, "#ff4fd8"))
SUNSET = palette((0, "#12002e"), (.35, "#5a0a7a"), (.6, "#ff2e88"), (.8, "#ff7a2e"), (1, "#ffd23a"))
GOLD = palette((0, "#000000"), (.3, "#4a2a00"), (.55, "#ffb000"), (.8, "#ffe94a"), (1, "#ffffff"))
NEBULA = palette((0, "#000005"), (.35, "#0d0430"), (.6, "#3a0f8f"), (.8, "#c2187a"), (1, "#ff8ad8"))
CANDY = palette((0, "#ff7ad9"), (.5, "#9b8cff"), (1, "#6ff3ff"))


def hsv(h: float, s: float = 1.0, v: float = 1.0) -> RGB:
    return RGB.from_hsv(h % 1.0, s, v)


def _glow(c: RGB, k: float) -> RGB:
    return c.scaled(_clamp(k))


def _add(a: RGB, b: RGB) -> RGB:
    return RGB(min(255, a.r + b.r), min(255, a.g + b.g), min(255, a.b + b.b))


def _seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> tuple[float, float]:
    """Distância do ponto ao segmento AB e a posição (0-1) ao longo dele."""
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy or 1e-9
    k = _clamp(((px - ax) * dx + (py - ay) * dy) / ll)
    return math.hypot(px - ax - dx * k, py - ay - dy * k), k


# ----------------------------------------------------------------- efeitos
@dataclass(frozen=True)
class Fx:
    id: str
    name: str
    group: str
    make: Callable[[float, float, RGB, RGB], Point]  # (t, velocidade, cor 1, cor 2) -> cor do ponto
    colors: bool = False  # usa as cores escolhidas pela pessoa


def _fireplace(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        n = fbm(x * 5, y * 4 + tt * 2.2, 3)
        heat = (y - 0.3) * 1.45 + (n - 0.5) * 1.1  # mais quente embaixo, chamas recortadas pelo ruído
        heat += 0.12 * math.sin(x * 23 + tt * 3) * (1 - y)
        if heat > 0.35 and _h(int(x * 60), int(y * 30 + tt * 18), 7) > 0.985:  # brasa subindo
            heat = 1.0
        return _pal(FIRE, heat)
    return f


def _bonfire(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        dx = abs(x - 0.5) * ASPECT
        width = 0.15 + (y - 0.15) * 0.7  # chama em cone, larga embaixo
        n = fbm(x * 6, y * 5 + tt * 2.8, 3, 3)
        heat = (1 - dx / max(0.05, width)) * 0.9 + (n - 0.5) * 1.2 + (y - 0.5) * 0.6
        spark = _h(int(x * 70 + math.sin(y * 9 + tt) * 3), int(y * 40 + tt * 26), 11)
        if spark > 0.992 and dx < 0.6:  # faíscas
            return RGB(255, 200, 90)
        return _pal(FIRE, heat)
    return f


def _saber_duel(t, s, c1, c2):
    tt = t * s
    a1 = -0.9 + 0.55 * math.sin(tt * 1.7) + 0.25 * math.sin(tt * 4.3)
    a2 = math.pi + 0.9 + 0.55 * math.sin(tt * 1.9 + 1.2) + 0.25 * math.sin(tt * 3.7)
    h1, h2 = (0.28 * ASPECT, 0.78), (0.72 * ASPECT, 0.78)
    L = 0.62
    t1 = (h1[0] + math.cos(a1) * L, h1[1] - abs(math.sin(a1)) * L)
    t2 = (h2[0] + math.cos(a2) * L, h2[1] - abs(math.sin(a2)) * L)
    col1 = c1 if c1 != RGB(0, 0, 0) else RGB(0, 120, 255)
    col2 = c2 if c2 != RGB(0, 0, 0) else RGB(255, 0, 20)
    # onde as lâminas se cruzam: clarão
    clash = None
    best = 9.0
    for k in (0.55, 0.65, 0.75, 0.85, 0.95):
        p = (h1[0] + (t1[0] - h1[0]) * k, h1[1] + (t1[1] - h1[1]) * k)
        d, _ = _seg_dist(p[0], p[1], *h2, *t2)
        if d < best:
            best, clash = d, p
    flash = _clamp(1 - best / 0.06) * (0.6 + 0.4 * math.sin(tt * 40))
    hum = 0.85 + 0.15 * math.sin(tt * 31)

    def f(x, y):
        px = x * ASPECT
        c = RGB(2, 2, 6)
        for (hx, hy), (tx, ty), col in ((h1, t1, col1), (h2, t2, col2)):
            d, _ = _seg_dist(px, y, hx, hy, tx, ty)
            core = math.exp(-(d / 0.03) ** 2)
            halo = math.exp(-d / 0.09) * hum
            c = _add(c, _add(col.scaled(_clamp(halo)), RGB(255, 255, 255).scaled(core * 0.9)))
        if clash is not None and flash > 0:
            d = math.hypot(px - clash[0], y - clash[1])
            c = _add(c, RGB(255, 240, 200).scaled(flash * math.exp(-(d / 0.07) ** 2)))
        return c
    return f


def _wither(t, s, c1, c2):
    tt = t * s
    pulse = 0.5 + 0.5 * math.sin(tt * 0.9)

    def f(x, y):
        sw = fbm(x * 3 + math.sin(y * 4 + tt * 0.6) * 0.6, y * 3 - tt * 0.35, 3, 5)
        v = sw * 0.95 + 0.08 * pulse - 0.08
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        r = math.hypot(dx, dy)
        v += 0.25 * _clamp(1 - abs(r - (tt * 0.25) % 1.1) / 0.06)  # onda de decomposição saindo do centro
        return _pal(WITHER, v)
    return f


def _rain_cols(t, s, n_cols, speed, seed):
    """Cabeça de cada gota (y) por coluna, para o quadro inteiro."""
    heads = []
    for c in range(n_cols):
        sp = speed * (0.6 + _h(c, 1, seed) * 0.9)
        heads.append(((t * sp * s + _h(c, 2, seed) * 3) % 1.6) - 0.3)
    return heads


def _cyber_rain(t, s, c1, c2):
    cols = 48
    heads = _rain_cols(t, s, cols, 0.55, 21)
    a = c1 if c1 != RGB(0, 0, 0) else RGB(0, 255, 230)
    b = c2 if c2 != RGB(0, 0, 0) else RGB(255, 0, 200)
    tt = t * s

    def f(x, y):
        ci = min(cols - 1, int(x * cols))
        d = heads[ci] - y
        base = RGB(4, 0, 14).lerp(RGB(18, 0, 40), y)
        if 0 <= d < 0.45:
            k = 1 - d / 0.45
            col = a.lerp(b, _h(ci, 3, 21))
            flick = 0.75 + 0.25 * _h(ci, int(y * 40 + tt * 20), 22)
            c = col.scaled(k * k * flick)
            if d < 0.025:
                c = c.lerp(RGB(255, 255, 255), 0.7)
            return _add(base, c)
        return base
    return f


def _super_aura(t, s, c1, c2):
    tt = t * s
    burst = 0.5 + 0.5 * math.sin(tt * 2.4)
    bolt_on = _h(int(tt * 7), 0, 31) > 0.7
    bx = 0.3 + _h(int(tt * 7), 1, 31) * 0.4

    def f(x, y):
        dx = abs(x - 0.5) * ASPECT
        n = fbm(x * 7, y * 4 + tt * 3.2, 3, 30)
        v = (1 - dx / (0.35 + 0.5 * y)) * 0.75 + (n - 0.5) * 1.1 + (y - 0.4) * 0.5 + burst * 0.15
        c = _pal(GOLD, v)
        if bolt_on:  # raios elétricos em volta da aura
            path = bx + 0.06 * math.sin(y * 30 + tt * 50) + 0.03 * math.sin(y * 71)
            k = math.exp(-((x - path) * ASPECT / 0.012) ** 2)
            c = _add(c, RGB(170, 220, 255).scaled(k))
        return c
    return f


def _neon_sunset(t, s, c1, c2):
    tt = t * s
    hz = 0.58  # horizonte

    def f(x, y):
        if y < hz:  # céu + sol listrado
            sky = _pal(SUNSET, 0.15 + y / hz * 0.75)
            dx, dy = (x - 0.5) * ASPECT, y - hz + 0.02
            r = math.hypot(dx, dy)
            if r < 0.3:
                band = math.sin((y - tt * 0.03) * 70)
                if not (y > hz - 0.16 and band < -0.2):  # faixas recortadas na parte de baixo do sol
                    sun = RGB(255, 220, 60).lerp(RGB(255, 40, 140), _clamp((y - (hz - 0.3)) / 0.3))
                    return sun
            glow = math.exp(-max(0.0, r - 0.3) / 0.12) * 0.5
            return _add(sky, RGB(255, 60, 150).scaled(glow))
        # chão: grade em perspectiva andando para frente
        z = 1 / max(0.02, y - hz)
        gx = abs(((x - 0.5) * z * 0.6) % 1 - 0.5)
        gz = abs((z * 0.25 + tt * 0.8) % 1 - 0.5)
        line = max(math.exp(-(gx / 0.05) ** 2 * z * 0.05), math.exp(-((gz / 0.04) ** 2)))
        floor = RGB(10, 0, 30)
        return _add(floor, RGB(255, 0, 200).lerp(RGB(0, 230, 255), _clamp((y - hz) * 2.2)).scaled(line))
    return f


def _fire_ice(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        edge = 0.5 + 0.18 * math.sin(y * 5 + tt * 0.9) + (fbm(x * 3, y * 3 + tt * 0.4, 2, 40) - 0.5) * 0.5
        n = fbm(x * 5, y * 5 + tt * (1.5 if x < edge else -0.8), 2, 41)
        if x < edge:
            c = _pal(FIRE, 0.45 + n * 0.6)
        else:
            c = _pal(ICE, 0.4 + n * 0.6)
        d = abs(x - edge)
        if d < 0.04:  # vapor na fronteira
            c = c.lerp(RGB(255, 255, 255), (1 - d / 0.04) * 0.6)
        return c
    return f


def _pinwheel(t, s, c1, c2):
    tt = t * s
    use = c1 != RGB(0, 0, 0) and c2 != RGB(0, 0, 0)

    def f(x, y):
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        a = math.atan2(dy, dx) / TAU + tt * 0.25 + math.hypot(dx, dy) * 0.6  # pás levemente curvas
        blade = (a * 6) % 1
        k = 1.0 if blade < 0.5 else 0.25
        if use:
            return (c1 if int(a * 6) % 2 == 0 else c2).scaled(0.4 + 0.6 * k)
        return hsv(math.floor(a * 6) / 6, 1, 0.35 + 0.65 * k)
    return f


def _arctic(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        n = fbm(x * 2.5 + tt * 0.15, y * 2 + math.sin(x * 3 + tt * 0.4) * 0.4, 3, 50)
        c = _pal(ARCTIC, n * 1.1 - 0.05 + (1 - y) * 0.15)
        flake = _h(int(x * 64 + math.sin(y * 7 + tt) * 2), int(y * 36 - tt * 6), 51)
        if flake > 0.985:  # neve
            c = c.lerp(RGB(255, 255, 255), 0.85)
        return c
    return f


def _electric_space(t, s, c1, c2):
    tt = t * s
    slot = int(tt * 2.5)
    phase = tt * 2.5 - slot
    on = _h(slot, 0, 61) > 0.35 and phase < 0.35
    ax, ay = _h(slot, 1, 61) * ASPECT, _h(slot, 2, 61) * 0.4
    bx, by = _h(slot, 3, 61) * ASPECT, 0.6 + _h(slot, 4, 61) * 0.4
    strength = (1 - phase / 0.35) if on else 0.0

    def f(x, y):
        px = x * ASPECT
        neb = fbm(x * 2.2 + tt * 0.05, y * 2.2, 2, 60)
        c = _pal(NEBULA, neb * 1.2 - 0.12)
        st = _h(int(x * 90), int(y * 50), 62)
        if st > 0.992:  # estrelas piscando
            c = _add(c, RGB(255, 255, 255).scaled(0.5 + 0.5 * math.sin(tt * 3 + st * 50)))
        if strength > 0:
            d, k = _seg_dist(px, y, ax, ay, bx, by)
            d += 0.03 * abs(math.sin(k * 37 + slot) + math.sin(k * 83 + slot * 2))  # raio em zigue-zague
            c = _add(c, RGB(160, 200, 255).scaled(strength * math.exp(-(d / 0.015) ** 2)))
            c = _add(c, RGB(60, 40, 160).scaled(strength * 0.4))  # clarão no céu
        return c
    return f


def _biohazard(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        n = fbm(x * 4, y * 4 - tt * 0.5, 2, 70)
        bub = noise(x * 14, y * 10 + tt * 2.5, 71)
        v = n * 0.85 + _clamp((bub - 0.68) * 2.5) * 0.3
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        r = math.hypot(dx, dy)
        ring = math.exp(-((r - (tt * 0.35) % 1.0) / 0.035) ** 2)  # pulso tóxico
        return _add(_pal(TOXIC, v), RGB(200, 255, 0).scaled(ring * 0.7))
    return f


def _magma(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        n = fbm(x * 3.2 + tt * 0.06, y * 3.2 - tt * 0.1, 3, 80)
        ridge = 1 - abs(n - 0.5) * 2  # rachaduras brilhantes entre placas escuras
        glow = ridge ** 6
        flow = 0.5 + 0.5 * math.sin(tt * 0.8 + x * 4 + n * 6)
        return _pal(MAGMA, 0.18 + glow * 0.8 + flow * 0.06)
    return f


# ------------------------------------------------------------------ extras
def _ocean(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        w = math.sin(x * 9 + tt * 1.2 + math.sin(y * 5 + tt) * 1.5) * 0.5 + 0.5
        caust = noise(x * 9 + tt * 0.6, y * 7 - tt * 0.4, 90)
        return _pal(OCEAN, 0.25 + w * 0.35 + (caust ** 3) * 0.6 + (1 - y) * 0.1)
    return f


def _aurora(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        curtain = math.sin(x * 6 + tt * 0.5 + fbm(x * 2, tt * 0.2, 2, 100) * 4)
        top = 0.22 + 0.12 * curtain
        # cortina: borda de cima marcada e raios verticais que descem e somem
        band = math.exp(-((y - top) / 0.07) ** 2) + _clamp(1 - (y - top) / 0.45) * (y > top) * 0.8
        rays = 0.45 + 0.55 * noise(x * 28 + tt * 0.6, tt * 0.4, 101)
        v = band * rays
        c = _pal(AURORA, 0.15 + v * 0.68)
        if _h(int(x * 90), int(y * 50), 102) > 0.994 and y < 0.6:
            c = _add(c, RGB(200, 220, 255))
        return c
    return f


def _galaxy(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        r = math.hypot(dx, dy)
        a = math.atan2(dy, dx)
        arm = math.sin(2 * a - r * 14 + tt * 0.8)
        dens = _clamp((arm * 0.5 + 0.5) * math.exp(-r * 2.4) * 1.6 + math.exp(-(r / 0.07) ** 2))
        c = _pal(NEBULA, dens * 0.9 + 0.05).lerp(RGB(255, 230, 200), math.exp(-(r / 0.05) ** 2))
        if _h(int(x * 100), int(y * 56), 110) > 0.993:
            c = _add(c, RGB(180, 180, 255))
        return c
    return f


def _hyperspace(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        a = math.atan2(dy, dx)
        r = math.hypot(dx, dy)
        lane = int((a / TAU + 0.5) * 140)
        head = (tt * (0.5 + _h(lane, 1, 120)) + _h(lane, 2, 120)) % 1.2
        d = head - r
        if 0 <= d < 0.25 and _h(lane, 3, 120) > 0.45:
            k = (1 - d / 0.25) * r * 1.6
            return RGB(150, 190, 255).lerp(RGB(255, 255, 255), k).scaled(_clamp(k))
        return RGB(0, 0, 8)
    return f


def _lava_lamp(t, s, c1, c2):
    tt = t * s
    blobs = [(0.5 + 0.35 * math.sin(tt * 0.31 + i * 1.7), 0.5 + 0.42 * math.sin(tt * 0.23 + i * 2.3), 0.02 + 0.008 * i)
             for i in range(5)]
    a = c1 if c1 != RGB(0, 0, 0) else RGB(255, 40, 120)
    b = c2 if c2 != RGB(0, 0, 0) else RGB(255, 170, 0)

    def f(x, y):
        v = sum(r / (((x - bx) * ASPECT) ** 2 + (y - by) ** 2 + 1e-4) for bx, by, r in blobs)
        if v > 1:
            return a.lerp(b, _clamp((v - 1) / 3))
        return RGB(30, 0, 40).lerp(a, _clamp(v ** 3) * 0.6)
    return f


def _storm(t, s, c1, c2):
    tt = t * s
    slot = int(tt * 1.3)
    ph = tt * 1.3 - slot
    flash = (_h(slot, 0, 130) > 0.5) * max(0.0, 1 - ph * 5) + (_h(slot, 1, 130) > 0.6) * max(0.0, 1 - abs(ph - .3) * 9)
    bx = _h(slot, 2, 130)

    def f(x, y):
        cloud = fbm(x * 3 + tt * 0.08, y * 2.5, 3, 131)
        c = RGB(6, 8, 30).lerp(RGB(70, 80, 130), cloud ** 1.5 * 1.3)
        if flash > 0:
            c = c.lerp(RGB(200, 210, 255), _clamp(flash * (0.4 + cloud * 0.6)))
            path = bx + 0.05 * math.sin(y * 25 + slot) + 0.025 * math.sin(y * 61)
            c = _add(c, RGB(230, 235, 255).scaled(flash * math.exp(-((x - path) * ASPECT / 0.01) ** 2)))
        rain = _h(int(x * 120), int(y * 24 - tt * 40 + x * 10), 132) > 0.96
        return _add(c, RGB(60, 80, 140)) if rain else c
    return f


def _matrix(t, s, c1, c2):
    cols = 56
    heads = _rain_cols(t, s, cols, 0.4, 140)
    tt = t * s

    def f(x, y):
        ci = min(cols - 1, int(x * cols))
        d = heads[ci] - y
        if 0 <= d < 0.5:
            k = 1 - d / 0.5
            g = int(255 * k * (0.6 + 0.4 * _h(ci, int(y * 45 + tt * 8), 141)))
            return RGB(200, 255, 200) if d < 0.02 else RGB(0, g, int(g * 0.25))
        return RGB(0, 6, 0)
    return f


def _siren(t, s, c1, c2):
    tt = t * s
    ph = (tt * 2.2) % 2
    left_on = ph < 1 and int(ph * 6) % 2 == 0
    right_on = ph >= 1 and int(ph * 6) % 2 == 0

    def f(x, y):
        if x < 0.5:
            return RGB(255, 0, 20) if left_on else RGB(25, 0, 0)
        return RGB(0, 60, 255) if right_on else RGB(0, 0, 25)
    return f


def _heartbeat(t, s, c1, c2):
    tt = t * s
    ph = (tt * 1.1) % 1
    beat = math.exp(-((ph - 0.05) / 0.05) ** 2) + 0.7 * math.exp(-((ph - 0.25) / 0.05) ** 2)
    col = c1 if c1 != RGB(0, 0, 0) else RGB(255, 0, 40)

    def f(x, y):
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        r = math.hypot(dx, dy)
        wave = math.exp(-((r - ph * 1.3) / 0.08) ** 2) * (1 - ph)
        return col.scaled(_clamp(0.08 + beat * math.exp(-r * 2) + wave * 0.8))
    return f


def _fireflies(t, s, c1, c2):
    tt = t * s
    flies = []
    for i in range(26):
        fx = (_h(i, 1, 150) + 0.05 * math.sin(tt * (0.3 + _h(i, 2, 150)) + i)) % 1
        fy = (_h(i, 3, 150) + 0.06 * math.sin(tt * (0.25 + _h(i, 4, 150)) + i * 2)) % 1
        blink = max(0.0, math.sin(tt * (0.8 + _h(i, 5, 150)) + i * 3)) ** 3
        flies.append((fx * ASPECT, fy, blink))

    def f(x, y):
        px = x * ASPECT
        c = RGB(0, 14, 6).lerp(RGB(0, 30, 20), fbm(x * 3, y * 3 + tt * 0.05, 2, 151))
        for fx, fy, b in flies:
            if b > 0.02:
                d2 = (px - fx) ** 2 + (y - fy) ** 2
                if d2 < 0.01:
                    c = _add(c, RGB(255, 230, 60).scaled(b * math.exp(-d2 / 0.0012)))
        return c
    return f


def _cotton_candy(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        v = (math.sin(x * 5 + tt * 0.7) + math.sin(y * 4 - tt * 0.5) + math.sin((x + y) * 3 + tt * 0.3)) / 6 + .5
        return _pal(CANDY, v + 0.15 * noise(x * 4, y * 4 + tt * 0.3, 160))
    return f


def _sakura(t, s, c1, c2):
    tt = t * s
    petals = []
    for i in range(40):
        px = (_h(i, 1, 170) + tt * 0.05 * (0.5 + _h(i, 2, 170)) + 0.04 * math.sin(tt * 1.3 + i)) % 1
        py = (_h(i, 3, 170) + tt * 0.12 * (0.6 + _h(i, 4, 170))) % 1.1 - 0.05
        petals.append((px * ASPECT, py))

    def f(x, y):
        px = x * ASPECT
        c = RGB(40, 0, 30).lerp(RGB(255, 120, 180), 0.25 + 0.2 * (1 - y))
        for ax, ay in petals:
            d2 = (px - ax) ** 2 + ((y - ay) * 1.6) ** 2
            if d2 < 0.004:
                c = c.lerp(RGB(255, 205, 225), math.exp(-d2 / 0.0008))
        return c
    return f


def _hypnosis(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        dx, dy = (x - 0.5) * ASPECT, y - 0.5
        r = math.hypot(dx, dy)
        a = math.atan2(dy, dx) / TAU
        return hsv(a + r * 1.5 - tt * 0.3, 1, 0.6 + 0.4 * math.sin(r * 30 - tt * 4))
    return f


def _rainbow_wave(t, s, c1, c2):
    tt = t * s
    return lambda x, y: hsv(x * .8 + y * .3 - tt * .2)


def _plasma(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        v = (math.sin(x * 9 + tt * 1.3) + math.sin(y * 7 - tt) + math.sin((x + y) * 6 + tt * .7)) / 3
        return hsv(.55 + v * .35)
    return f


def _spin(t, s, c1, c2):
    tt = t * s
    return lambda x, y: hsv(math.atan2(y - .5, x - .5) / TAU + tt * .15)


def _ripple(t, s, c1, c2):
    tt = t * s

    def f(x, y):
        d = math.hypot(x - .5, (y - .5) * .6)
        return c1.lerp(c2, (math.sin(d * 25 - tt * 4) + 1) / 2)
    return f


EFFECTS: list[Fx] = [
    # pedidos (inspirados nos temas clássicos)
    Fx("fireplace", "Lareira", "Fogo e calor", _fireplace),
    Fx("bonfire", "Fogueira", "Fogo e calor", _bonfire),
    Fx("magma", "Magma", "Fogo e calor", _magma),
    Fx("fire_ice", "Fogo e Gelo", "Fogo e calor", _fire_ice),
    Fx("saber_duel", "Duelo de Sabres", "Energia", _saber_duel, colors=True),
    Fx("super_aura", "Aura Dourada", "Energia", _super_aura),
    Fx("electric_space", "Espaço Elétrico", "Espaço", _electric_space),
    Fx("cyber_rain", "Chuva Cyber", "Neon", _cyber_rain, colors=True),
    Fx("neon_sunset", "Pôr do Sol Neon", "Neon", _neon_sunset),
    Fx("pinwheel", "Cata-vento", "Clássicos", _pinwheel, colors=True),
    Fx("arctic", "Ártico", "Gelo e água", _arctic),
    Fx("wither", "Wither", "Sombrio", _wither),
    Fx("biohazard", "Risco Biológico", "Sombrio", _biohazard),
    # mais efeitos
    Fx("aurora", "Aurora Boreal", "Espaço", _aurora),
    Fx("galaxy", "Galáxia", "Espaço", _galaxy),
    Fx("hyperspace", "Hiperespaço", "Espaço", _hyperspace),
    Fx("ocean", "Oceano", "Gelo e água", _ocean),
    Fx("storm", "Tempestade", "Gelo e água", _storm),
    Fx("matrix", "Código Verde", "Neon", _matrix),
    Fx("lava_lamp", "Lâmpada de Lava", "Neon", _lava_lamp, colors=True),
    Fx("cotton_candy", "Algodão-doce", "Clássicos", _cotton_candy),
    Fx("hypnosis", "Hipnose", "Clássicos", _hypnosis),
    Fx("fireflies", "Vaga-lumes", "Natureza", _fireflies),
    Fx("sakura", "Sakura", "Natureza", _sakura),
    Fx("heartbeat", "Batimento", "Energia", _heartbeat, colors=True),
    Fx("siren", "Sirene", "Energia", _siren),
    Fx("wave", "Onda Arco-íris", "Clássicos", _rainbow_wave),
    Fx("plasma", "Plasma", "Clássicos", _plasma),
    Fx("spin", "Giro", "Clássicos", _spin),
    Fx("ripple", "Ondulação", "Clássicos", _ripple, colors=True),
]
BY_ID = {e.id: e for e in EFFECTS}
GROUPS = ["Fogo e calor", "Energia", "Espaço", "Neon", "Gelo e água", "Sombrio", "Natureza", "Clássicos"]


class FrameCache:
    """Uma função por quadro, reaproveitada por todas as zonas do mesmo quadro."""

    def __init__(self) -> None:
        self._key = None
        self._fn: Point | None = None

    def get(self, fx_id: str, t: float, speed: float, c1: RGB, c2: RGB) -> Point:
        key = (fx_id, round(t, 3), speed, c1, c2)
        if key != self._key or self._fn is None:
            fx = BY_ID.get(fx_id) or BY_ID["wave"]
            self._fn = fx.make(t, max(0.05, speed), c1, c2)
            self._key = key
        return self._fn
