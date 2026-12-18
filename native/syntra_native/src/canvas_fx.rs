//! Efeitos do Canvas (`syntra_studio/canvas_fx.py`) em Rust: mesmas contas, mesma ordem, mesmo arredondamento.
//! Cada efeito monta uma vez por quadro o que é igual para todos os LEDs e depois só calcula (x, y) -> cor.

use std::sync::OnceLock;

use crate::{lerp, scaled, Rgb};

const TAU: f64 = std::f64::consts::PI * 2.0;
const ASPECT: f64 = 16.0 / 9.0;
const BLACK: Rgb = (0, 0, 0);
const WHITE: Rgb = (255, 255, 255);

type Point = Box<dyn Fn(f64, f64) -> Rgb>;

// ------------------------------------------------------------------ ruído
fn hh(ix: i64, iy: i64, seed: i64) -> f64 {
    let mut n = (ix as u32)
        .wrapping_mul(374761393)
        .wrapping_add((iy as u32).wrapping_mul(668265263))
        .wrapping_add((seed as u32).wrapping_mul(2246822519));
    n = (n ^ (n >> 13)).wrapping_mul(1274126177);
    ((n ^ (n >> 16)) & 0xFFFF) as f64 / 65535.0
}

fn noise(x: f64, y: f64, seed: i64) -> f64 {
    let (ix, iy) = (x.floor(), y.floor());
    let (fx, fy) = (x - ix, y - iy);
    let (ux, uy) = (fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy));
    let (ix, iy) = (ix as i64, iy as i64);
    let (a, b) = (hh(ix, iy, seed), hh(ix + 1, iy, seed));
    let (c, d) = (hh(ix, iy + 1, seed), hh(ix + 1, iy + 1, seed));
    a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy
}

fn fbm(mut x: f64, mut y: f64, octaves: i64, seed: i64) -> f64 {
    let (mut v, mut amp, mut tot) = (0.0, 0.5, 0.0);
    for o in 0..octaves {
        v += noise(x, y, seed + o * 17) * amp;
        tot += amp;
        x *= 2.03;
        y *= 2.03;
        amp *= 0.5;
    }
    v / tot
}

fn clamp(v: f64) -> f64 {
    if v < 0.0 {
        0.0
    } else if v > 1.0 {
        1.0
    } else {
        v
    }
}

fn add(a: Rgb, b: Rgb) -> Rgb {
    (a.0.saturating_add(b.0), a.1.saturating_add(b.1), a.2.saturating_add(b.2))
}

/// `colorsys.hsv_to_rgb(h % 1.0, s, v)` em 0-255, igual a `RGB.from_hsv`.
fn hsv(h: f64, s: f64, v: f64) -> Rgb {
    let h = h.rem_euclid(1.0);
    let (s, v) = (s.clamp(0.0, 1.0), v.clamp(0.0, 1.0));
    let r8 = |x: f64| (x * 255.0).round_ties_even() as u8;
    if s == 0.0 {
        return (r8(v), r8(v), r8(v));
    }
    let i = (h * 6.0).trunc();
    let f = h * 6.0 - i;
    let p = v * (1.0 - s);
    let q = v * (1.0 - s * f);
    let t = v * (1.0 - s * (1.0 - f));
    let (r, g, b) = match (i as i64).rem_euclid(6) {
        0 => (v, t, p),
        1 => (q, v, p),
        2 => (p, v, t),
        3 => (p, q, v),
        4 => (t, p, v),
        _ => (v, p, q),
    };
    (r8(r), r8(g), r8(b))
}

fn seg_dist(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> (f64, f64) {
    let (dx, dy) = (bx - ax, by - ay);
    let mut ll = dx * dx + dy * dy;
    if ll == 0.0 {
        ll = 1e-9;
    }
    let k = clamp(((px - ax) * dx + (py - ay) * dy) / ll);
    ((px - ax - dx * k).hypot(py - ay - dy * k), k)
}

// ---------------------------------------------------------------- paletas
fn hex(s: &str) -> Rgb {
    let v = |i: usize| u8::from_str_radix(&s[i..i + 2], 16).unwrap();
    (v(1), v(3), v(5))
}

fn palette(stops: &[(f64, &str)]) -> Vec<Rgb> {
    let pts: Vec<(f64, Rgb)> = stops.iter().map(|(p, c)| (*p, hex(c))).collect();
    (0..128)
        .map(|i| {
            let v = i as f64 / 127.0;
            for w in pts.windows(2) {
                let ((p0, c0), (p1, c1)) = (w[0], w[1]);
                if v <= p1 {
                    return lerp(c0, c1, if p1 == p0 { 0.0 } else { (v - p0) / (p1 - p0) });
                }
            }
            pts[pts.len() - 1].1
        })
        .collect()
}

struct Pals {
    fire: Vec<Rgb>,
    ice: Vec<Rgb>,
    magma: Vec<Rgb>,
    wither: Vec<Rgb>,
    toxic: Vec<Rgb>,
    arctic: Vec<Rgb>,
    ocean: Vec<Rgb>,
    aurora: Vec<Rgb>,
    sunset: Vec<Rgb>,
    gold: Vec<Rgb>,
    nebula: Vec<Rgb>,
    candy: Vec<Rgb>,
}

fn pals() -> &'static Pals {
    static P: OnceLock<Pals> = OnceLock::new();
    P.get_or_init(|| Pals {
        fire: palette(&[(0.0, "#000000"), (0.18, "#3a0000"), (0.38, "#b31200"), (0.58, "#ff5a00"), (0.78, "#ffb000"), (0.92, "#ffe680"), (1.0, "#ffffff")]),
        ice: palette(&[(0.0, "#000008"), (0.3, "#001a5e"), (0.55, "#0066ff"), (0.78, "#33ddff"), (0.92, "#bff6ff"), (1.0, "#ffffff")]),
        magma: palette(&[(0.0, "#0a0000"), (0.35, "#3d0500"), (0.55, "#a01800"), (0.72, "#ff4d00"), (0.88, "#ffa21a"), (1.0, "#fff1a8")]),
        wither: palette(&[(0.0, "#000000"), (0.35, "#12001c"), (0.6, "#3c0a55"), (0.8, "#6d2b8f"), (0.92, "#a7a0b5"), (1.0, "#e8e2f0")]),
        toxic: palette(&[(0.0, "#000a00"), (0.35, "#0b3d00"), (0.6, "#36c700"), (0.82, "#b6ff00"), (1.0, "#f6ff9a")]),
        arctic: palette(&[(0.0, "#001428"), (0.35, "#003a70"), (0.6, "#00a6d6"), (0.8, "#9be8ff"), (1.0, "#ffffff")]),
        ocean: palette(&[(0.0, "#000c2a"), (0.4, "#003c8f"), (0.65, "#0086c9"), (0.85, "#29d4e8"), (1.0, "#d9fbff")]),
        aurora: palette(&[(0.0, "#000814"), (0.3, "#00203a"), (0.55, "#00c46a"), (0.75, "#1affb0"), (0.88, "#7a3cff"), (1.0, "#ff4fd8")]),
        sunset: palette(&[(0.0, "#12002e"), (0.35, "#5a0a7a"), (0.6, "#ff2e88"), (0.8, "#ff7a2e"), (1.0, "#ffd23a")]),
        gold: palette(&[(0.0, "#000000"), (0.3, "#4a2a00"), (0.55, "#ffb000"), (0.8, "#ffe94a"), (1.0, "#ffffff")]),
        nebula: palette(&[(0.0, "#000005"), (0.35, "#0d0430"), (0.6, "#3a0f8f"), (0.8, "#c2187a"), (1.0, "#ff8ad8")]),
        candy: palette(&[(0.0, "#ff7ad9"), (0.5, "#9b8cff"), (1.0, "#6ff3ff")]),
    })
}

fn pal(lut: &[Rgb], v: f64) -> Rgb {
    lut[(clamp(v) * 127.0) as usize]
}

fn rain_cols(t: f64, s: f64, n: usize, speed: f64, seed: i64) -> Vec<f64> {
    (0..n as i64)
        .map(|c| {
            let sp = speed * (0.6 + hh(c, 1, seed) * 0.9);
            ((t * sp * s + hh(c, 2, seed) * 3.0).rem_euclid(1.6)) - 0.3
        })
        .collect()
}

fn col_index(x: f64, cols: usize) -> usize {
    let ci = ((x * cols as f64) as i64).min(cols as i64 - 1);
    ci.rem_euclid(cols as i64) as usize
}

fn sq(v: f64) -> f64 {
    v * v
}

/// Monta o efeito `id` (desconhecido = onda arco-íris). Velocidade já com o mínimo de 0,05.
pub fn make(id: &str, t: f64, s: f64, c1: Rgb, c2: Rgb) -> Point {
    let p = pals();
    let tt = t * s;
    match id {
        "fireplace" => Box::new(move |x, y| {
            let n = fbm(x * 5.0, y * 4.0 + tt * 2.2, 3, 0);
            let mut heat = (y - 0.3) * 1.45 + (n - 0.5) * 1.1;
            heat += 0.12 * (x * 23.0 + tt * 3.0).sin() * (1.0 - y);
            if heat > 0.35 && hh((x * 60.0) as i64, (y * 30.0 + tt * 18.0) as i64, 7) > 0.985 {
                heat = 1.0;
            }
            pal(&p.fire, heat)
        }),
        "bonfire" => Box::new(move |x, y| {
            let dx = (x - 0.5).abs() * ASPECT;
            let width = 0.15 + (y - 0.15) * 0.7;
            let n = fbm(x * 6.0, y * 5.0 + tt * 2.8, 3, 3);
            let heat = (1.0 - dx / width.max(0.05)) * 0.9 + (n - 0.5) * 1.2 + (y - 0.5) * 0.6;
            let spark = hh((x * 70.0 + (y * 9.0 + tt).sin() * 3.0) as i64, (y * 40.0 + tt * 26.0) as i64, 11);
            if spark > 0.992 && dx < 0.6 {
                return (255, 200, 90);
            }
            pal(&p.fire, heat)
        }),
        "saber_duel" => {
            let a1 = -0.9 + 0.55 * (tt * 1.7).sin() + 0.25 * (tt * 4.3).sin();
            let a2 = std::f64::consts::PI + 0.9 + 0.55 * (tt * 1.9 + 1.2).sin() + 0.25 * (tt * 3.7).sin();
            let (h1, h2) = ((0.28 * ASPECT, 0.78), (0.72 * ASPECT, 0.78));
            let l = 0.62;
            let t1 = (h1.0 + a1.cos() * l, h1.1 - a1.sin().abs() * l);
            let t2 = (h2.0 + a2.cos() * l, h2.1 - a2.sin().abs() * l);
            let col1 = if c1 != BLACK { c1 } else { (0, 120, 255) };
            let col2 = if c2 != BLACK { c2 } else { (255, 0, 20) };
            let mut clash: Option<(f64, f64)> = None;
            let mut best = 9.0;
            for k in [0.55, 0.65, 0.75, 0.85, 0.95] {
                let pt = (h1.0 + (t1.0 - h1.0) * k, h1.1 + (t1.1 - h1.1) * k);
                let (d, _) = seg_dist(pt.0, pt.1, h2.0, h2.1, t2.0, t2.1);
                if d < best {
                    best = d;
                    clash = Some(pt);
                }
            }
            let flash = clamp(1.0 - best / 0.06) * (0.6 + 0.4 * (tt * 40.0).sin());
            let hum = 0.85 + 0.15 * (tt * 31.0).sin();
            Box::new(move |x, y| {
                let px = x * ASPECT;
                let mut c = (2, 2, 6);
                for ((hx, hy), (tx, ty), col) in [(h1, t1, col1), (h2, t2, col2)] {
                    let (d, _) = seg_dist(px, y, hx, hy, tx, ty);
                    let core = (-sq(d / 0.03)).exp();
                    let halo = (-d / 0.09).exp() * hum;
                    c = add(c, add(scaled(col, clamp(halo)), scaled(WHITE, core * 0.9)));
                }
                if let Some(cl) = clash {
                    if flash > 0.0 {
                        let d = (px - cl.0).hypot(y - cl.1);
                        c = add(c, scaled((255, 240, 200), flash * (-sq(d / 0.07)).exp()));
                    }
                }
                c
            })
        }
        "wither" => {
            let pulse = 0.5 + 0.5 * (tt * 0.9).sin();
            Box::new(move |x, y| {
                let sw = fbm(x * 3.0 + (y * 4.0 + tt * 0.6).sin() * 0.6, y * 3.0 - tt * 0.35, 3, 5);
                let mut v = sw * 0.95 + 0.08 * pulse - 0.08;
                let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
                let r = dx.hypot(dy);
                v += 0.25 * clamp(1.0 - (r - (tt * 0.25).rem_euclid(1.1)).abs() / 0.06);
                pal(&p.wither, v)
            })
        }
        "cyber_rain" => {
            let cols = 48;
            let heads = rain_cols(t, s, cols, 0.55, 21);
            let a = if c1 != BLACK { c1 } else { (0, 255, 230) };
            let b = if c2 != BLACK { c2 } else { (255, 0, 200) };
            Box::new(move |x, y| {
                let ci = col_index(x, cols);
                let d = heads[ci] - y;
                let base = lerp((4, 0, 14), (18, 0, 40), y);
                if (0.0..0.45).contains(&d) {
                    let k = 1.0 - d / 0.45;
                    let col = lerp(a, b, hh(ci as i64, 3, 21));
                    let flick = 0.75 + 0.25 * hh(ci as i64, (y * 40.0 + tt * 20.0) as i64, 22);
                    let mut c = scaled(col, k * k * flick);
                    if d < 0.025 {
                        c = lerp(c, WHITE, 0.7);
                    }
                    return add(base, c);
                }
                base
            })
        }
        "super_aura" => {
            let burst = 0.5 + 0.5 * (tt * 2.4).sin();
            let slot = (tt * 7.0) as i64;
            let bolt_on = hh(slot, 0, 31) > 0.7;
            let bx = 0.3 + hh(slot, 1, 31) * 0.4;
            Box::new(move |x, y| {
                let dx = (x - 0.5).abs() * ASPECT;
                let n = fbm(x * 7.0, y * 4.0 + tt * 3.2, 3, 30);
                let v = (1.0 - dx / (0.35 + 0.5 * y)) * 0.75 + (n - 0.5) * 1.1 + (y - 0.4) * 0.5 + burst * 0.15;
                let mut c = pal(&p.gold, v);
                if bolt_on {
                    let path = bx + 0.06 * (y * 30.0 + tt * 50.0).sin() + 0.03 * (y * 71.0).sin();
                    let k = (-sq((x - path) * ASPECT / 0.012)).exp();
                    c = add(c, scaled((170, 220, 255), k));
                }
                c
            })
        }
        "neon_sunset" => {
            let hz = 0.58;
            Box::new(move |x, y| {
                if y < hz {
                    let sky = pal(&p.sunset, 0.15 + y / hz * 0.75);
                    let (dx, dy) = ((x - 0.5) * ASPECT, y - hz + 0.02);
                    let r = dx.hypot(dy);
                    if r < 0.3 {
                        let band = ((y - tt * 0.03) * 70.0).sin();
                        if !(y > hz - 0.16 && band < -0.2) {
                            return lerp((255, 220, 60), (255, 40, 140), clamp((y - (hz - 0.3)) / 0.3));
                        }
                    }
                    let glow = (-(r - 0.3).max(0.0) / 0.12).exp() * 0.5;
                    return add(sky, scaled((255, 60, 150), glow));
                }
                let z = 1.0 / (y - hz).max(0.02);
                let gx = (((x - 0.5) * z * 0.6).rem_euclid(1.0) - 0.5).abs();
                let gz = ((z * 0.25 + tt * 0.8).rem_euclid(1.0) - 0.5).abs();
                let line = (-sq(gx / 0.05) * z * 0.05).exp().max((-sq(gz / 0.04)).exp());
                let floor = (10, 0, 30);
                add(floor, scaled(lerp((255, 0, 200), (0, 230, 255), clamp((y - hz) * 2.2)), line))
            })
        }
        "fire_ice" => Box::new(move |x, y| {
            let edge = 0.5 + 0.18 * (y * 5.0 + tt * 0.9).sin() + (fbm(x * 3.0, y * 3.0 + tt * 0.4, 2, 40) - 0.5) * 0.5;
            let n = fbm(x * 5.0, y * 5.0 + tt * (if x < edge { 1.5 } else { -0.8 }), 2, 41);
            let mut c = if x < edge { pal(&p.fire, 0.45 + n * 0.6) } else { pal(&p.ice, 0.4 + n * 0.6) };
            let d = (x - edge).abs();
            if d < 0.04 {
                c = lerp(c, WHITE, (1.0 - d / 0.04) * 0.6);
            }
            c
        }),
        "pinwheel" => {
            let use_c = c1 != BLACK && c2 != BLACK;
            Box::new(move |x, y| {
                let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
                let a = dy.atan2(dx) / TAU + tt * 0.25 + dx.hypot(dy) * 0.6;
                let blade = (a * 6.0).rem_euclid(1.0);
                let k = if blade < 0.5 { 1.0 } else { 0.25 };
                if use_c {
                    scaled(if ((a * 6.0) as i64).rem_euclid(2) == 0 { c1 } else { c2 }, 0.4 + 0.6 * k)
                } else {
                    hsv((a * 6.0).floor() / 6.0, 1.0, 0.35 + 0.65 * k)
                }
            })
        }
        "arctic" => Box::new(move |x, y| {
            let n = fbm(x * 2.5 + tt * 0.15, y * 2.0 + (x * 3.0 + tt * 0.4).sin() * 0.4, 3, 50);
            let mut c = pal(&p.arctic, n * 1.1 - 0.05 + (1.0 - y) * 0.15);
            let flake = hh((x * 64.0 + (y * 7.0 + tt).sin() * 2.0) as i64, (y * 36.0 - tt * 6.0) as i64, 51);
            if flake > 0.985 {
                c = lerp(c, WHITE, 0.85);
            }
            c
        }),
        "electric_space" => {
            let slot = (tt * 2.5) as i64;
            let phase = tt * 2.5 - slot as f64;
            let on = hh(slot, 0, 61) > 0.35 && phase < 0.35;
            let (ax, ay) = (hh(slot, 1, 61) * ASPECT, hh(slot, 2, 61) * 0.4);
            let (bx, by) = (hh(slot, 3, 61) * ASPECT, 0.6 + hh(slot, 4, 61) * 0.4);
            let strength = if on { 1.0 - phase / 0.35 } else { 0.0 };
            let sl = slot as f64;
            Box::new(move |x, y| {
                let px = x * ASPECT;
                let neb = fbm(x * 2.2 + tt * 0.05, y * 2.2, 2, 60);
                let mut c = pal(&p.nebula, neb * 1.2 - 0.12);
                let st = hh((x * 90.0) as i64, (y * 50.0) as i64, 62);
                if st > 0.992 {
                    c = add(c, scaled(WHITE, 0.5 + 0.5 * (tt * 3.0 + st * 50.0).sin()));
                }
                if strength > 0.0 {
                    let (mut d, k) = seg_dist(px, y, ax, ay, bx, by);
                    d += 0.03 * ((k * 37.0 + sl).sin() + (k * 83.0 + sl * 2.0).sin()).abs();
                    c = add(c, scaled((160, 200, 255), strength * (-sq(d / 0.015)).exp()));
                    c = add(c, scaled((60, 40, 160), strength * 0.4));
                }
                c
            })
        }
        "biohazard" => Box::new(move |x, y| {
            let n = fbm(x * 4.0, y * 4.0 - tt * 0.5, 2, 70);
            let bub = noise(x * 14.0, y * 10.0 + tt * 2.5, 71);
            let v = n * 0.85 + clamp((bub - 0.68) * 2.5) * 0.3;
            let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
            let r = dx.hypot(dy);
            let ring = (-sq((r - (tt * 0.35).rem_euclid(1.0)) / 0.035)).exp();
            add(pal(&p.toxic, v), scaled((200, 255, 0), ring * 0.7))
        }),
        "magma" => Box::new(move |x, y| {
            let n = fbm(x * 3.2 + tt * 0.06, y * 3.2 - tt * 0.1, 3, 80);
            let ridge = 1.0 - (n - 0.5).abs() * 2.0;
            let glow = ridge.powf(6.0);
            let flow = 0.5 + 0.5 * (tt * 0.8 + x * 4.0 + n * 6.0).sin();
            pal(&p.magma, 0.18 + glow * 0.8 + flow * 0.06)
        }),
        "ocean" => Box::new(move |x, y| {
            let w = (x * 9.0 + tt * 1.2 + (y * 5.0 + tt).sin() * 1.5).sin() * 0.5 + 0.5;
            let caust = noise(x * 9.0 + tt * 0.6, y * 7.0 - tt * 0.4, 90);
            pal(&p.ocean, 0.25 + w * 0.35 + caust.powf(3.0) * 0.6 + (1.0 - y) * 0.1)
        }),
        "aurora" => Box::new(move |x, y| {
            let curtain = (x * 6.0 + tt * 0.5 + fbm(x * 2.0, tt * 0.2, 2, 100) * 4.0).sin();
            let top = 0.22 + 0.12 * curtain;
            let band = (-sq((y - top) / 0.07)).exp() + clamp(1.0 - (y - top) / 0.45) * (if y > top { 1.0 } else { 0.0 }) * 0.8;
            let rays = 0.45 + 0.55 * noise(x * 28.0 + tt * 0.6, tt * 0.4, 101);
            let v = band * rays;
            let mut c = pal(&p.aurora, 0.15 + v * 0.68);
            if hh((x * 90.0) as i64, (y * 50.0) as i64, 102) > 0.994 && y < 0.6 {
                c = add(c, (200, 220, 255));
            }
            c
        }),
        "galaxy" => Box::new(move |x, y| {
            let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
            let r = dx.hypot(dy);
            let a = dy.atan2(dx);
            let arm = (2.0 * a - r * 14.0 + tt * 0.8).sin();
            let dens = clamp((arm * 0.5 + 0.5) * (-r * 2.4).exp() * 1.6 + (-sq(r / 0.07)).exp());
            let mut c = lerp(pal(&p.nebula, dens * 0.9 + 0.05), (255, 230, 200), (-sq(r / 0.05)).exp());
            if hh((x * 100.0) as i64, (y * 56.0) as i64, 110) > 0.993 {
                c = add(c, (180, 180, 255));
            }
            c
        }),
        "hyperspace" => Box::new(move |x, y| {
            let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
            let a = dy.atan2(dx);
            let r = dx.hypot(dy);
            let lane = ((a / TAU + 0.5) * 140.0) as i64;
            let head = (tt * (0.5 + hh(lane, 1, 120)) + hh(lane, 2, 120)).rem_euclid(1.2);
            let d = head - r;
            if (0.0..0.25).contains(&d) && hh(lane, 3, 120) > 0.45 {
                let k = (1.0 - d / 0.25) * r * 1.6;
                return scaled(lerp((150, 190, 255), WHITE, k), clamp(k));
            }
            (0, 0, 8)
        }),
        "lava_lamp" => {
            let blobs: Vec<(f64, f64, f64)> = (0..5)
                .map(|i| {
                    let fi = i as f64;
                    (0.5 + 0.35 * (tt * 0.31 + fi * 1.7).sin(), 0.5 + 0.42 * (tt * 0.23 + fi * 2.3).sin(), 0.02 + 0.008 * fi)
                })
                .collect();
            let a = if c1 != BLACK { c1 } else { (255, 40, 120) };
            let b = if c2 != BLACK { c2 } else { (255, 170, 0) };
            Box::new(move |x, y| {
                let mut v = 0.0;
                for (bx, by, r) in &blobs {
                    v += r / (sq((x - bx) * ASPECT) + sq(y - by) + 1e-4);
                }
                if v > 1.0 {
                    return lerp(a, b, clamp((v - 1.0) / 3.0));
                }
                lerp((30, 0, 40), a, clamp(v.powf(3.0)) * 0.6)
            })
        }
        "storm" => {
            let slot = (tt * 1.3) as i64;
            let ph = tt * 1.3 - slot as f64;
            let b2f = |b: bool| if b { 1.0 } else { 0.0 };
            let flash = b2f(hh(slot, 0, 130) > 0.5) * (1.0 - ph * 5.0).max(0.0)
                + b2f(hh(slot, 1, 130) > 0.6) * (1.0 - (ph - 0.3).abs() * 9.0).max(0.0);
            let bx = hh(slot, 2, 130);
            let sl = slot as f64;
            Box::new(move |x, y| {
                let cloud = fbm(x * 3.0 + tt * 0.08, y * 2.5, 3, 131);
                let mut c = lerp((6, 8, 30), (70, 80, 130), cloud.powf(1.5) * 1.3);
                if flash > 0.0 {
                    c = lerp(c, (200, 210, 255), clamp(flash * (0.4 + cloud * 0.6)));
                    let path = bx + 0.05 * (y * 25.0 + sl).sin() + 0.025 * (y * 61.0).sin();
                    c = add(c, scaled((230, 235, 255), flash * (-sq((x - path) * ASPECT / 0.01)).exp()));
                }
                let rain = hh((x * 120.0) as i64, (y * 24.0 - tt * 40.0 + x * 10.0) as i64, 132) > 0.96;
                if rain { add(c, (60, 80, 140)) } else { c }
            })
        }
        "matrix" => {
            let cols = 56;
            let heads = rain_cols(t, s, cols, 0.4, 140);
            Box::new(move |x, y| {
                let ci = col_index(x, cols);
                let d = heads[ci] - y;
                if (0.0..0.5).contains(&d) {
                    let k = 1.0 - d / 0.5;
                    let g = (255.0 * k * (0.6 + 0.4 * hh(ci as i64, (y * 45.0 + tt * 8.0) as i64, 141))) as i64;
                    return if d < 0.02 { (200, 255, 200) } else { (0, g as u8, (g as f64 * 0.25) as u8) };
                }
                (0, 6, 0)
            })
        }
        "siren" => {
            let ph = (tt * 2.2).rem_euclid(2.0);
            let on = ((ph * 6.0) as i64).rem_euclid(2) == 0;
            let (left_on, right_on) = (ph < 1.0 && on, ph >= 1.0 && on);
            Box::new(move |x, _y| {
                if x < 0.5 {
                    if left_on { (255, 0, 20) } else { (25, 0, 0) }
                } else if right_on {
                    (0, 60, 255)
                } else {
                    (0, 0, 25)
                }
            })
        }
        "heartbeat" => {
            let ph = (tt * 1.1).rem_euclid(1.0);
            let beat = (-sq((ph - 0.05) / 0.05)).exp() + 0.7 * (-sq((ph - 0.25) / 0.05)).exp();
            let col = if c1 != BLACK { c1 } else { (255, 0, 40) };
            Box::new(move |x, y| {
                let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
                let r = dx.hypot(dy);
                let wave = (-sq((r - ph * 1.3) / 0.08)).exp() * (1.0 - ph);
                scaled(col, clamp(0.08 + beat * (-r * 2.0).exp() + wave * 0.8))
            })
        }
        "fireflies" => {
            let flies: Vec<(f64, f64, f64)> = (0..26i64)
                .map(|i| {
                    let fi = i as f64;
                    let fx = (hh(i, 1, 150) + 0.05 * (tt * (0.3 + hh(i, 2, 150)) + fi).sin()).rem_euclid(1.0);
                    let fy = (hh(i, 3, 150) + 0.06 * (tt * (0.25 + hh(i, 4, 150)) + fi * 2.0).sin()).rem_euclid(1.0);
                    let blink = (tt * (0.8 + hh(i, 5, 150)) + fi * 3.0).sin().max(0.0).powf(3.0);
                    (fx * ASPECT, fy, blink)
                })
                .collect();
            Box::new(move |x, y| {
                let px = x * ASPECT;
                let mut c = lerp((0, 14, 6), (0, 30, 20), fbm(x * 3.0, y * 3.0 + tt * 0.05, 2, 151));
                for (fx, fy, b) in &flies {
                    if *b > 0.02 {
                        let d2 = sq(px - fx) + sq(y - fy);
                        if d2 < 0.01 {
                            c = add(c, scaled((255, 230, 60), b * (-d2 / 0.0012).exp()));
                        }
                    }
                }
                c
            })
        }
        "cotton_candy" => Box::new(move |x, y| {
            let v = ((x * 5.0 + tt * 0.7).sin() + (y * 4.0 - tt * 0.5).sin() + ((x + y) * 3.0 + tt * 0.3).sin()) / 6.0 + 0.5;
            pal(&p.candy, v + 0.15 * noise(x * 4.0, y * 4.0 + tt * 0.3, 160))
        }),
        "sakura" => {
            let petals: Vec<(f64, f64)> = (0..40i64)
                .map(|i| {
                    let fi = i as f64;
                    let px = (hh(i, 1, 170) + tt * 0.05 * (0.5 + hh(i, 2, 170)) + 0.04 * (tt * 1.3 + fi).sin()).rem_euclid(1.0);
                    let py = (hh(i, 3, 170) + tt * 0.12 * (0.6 + hh(i, 4, 170))).rem_euclid(1.1) - 0.05;
                    (px * ASPECT, py)
                })
                .collect();
            Box::new(move |x, y| {
                let px = x * ASPECT;
                let mut c = lerp((40, 0, 30), (255, 120, 180), 0.25 + 0.2 * (1.0 - y));
                for (ax, ay) in &petals {
                    let d2 = sq(px - ax) + sq((y - ay) * 1.6);
                    if d2 < 0.004 {
                        c = lerp(c, (255, 205, 225), (-d2 / 0.0008).exp());
                    }
                }
                c
            })
        }
        "hypnosis" => Box::new(move |x, y| {
            let (dx, dy) = ((x - 0.5) * ASPECT, y - 0.5);
            let r = dx.hypot(dy);
            let a = dy.atan2(dx) / TAU;
            hsv(a + r * 1.5 - tt * 0.3, 1.0, 0.6 + 0.4 * (r * 30.0 - tt * 4.0).sin())
        }),
        "plasma" => Box::new(move |x, y| {
            let v = ((x * 9.0 + tt * 1.3).sin() + (y * 7.0 - tt).sin() + ((x + y) * 6.0 + tt * 0.7).sin()) / 3.0;
            hsv(0.55 + v * 0.35, 1.0, 1.0)
        }),
        "spin" => Box::new(move |x, y| hsv((y - 0.5).atan2(x - 0.5) / TAU + tt * 0.15, 1.0, 1.0)),
        "ripple" => Box::new(move |x, y| {
            let d = (x - 0.5).hypot((y - 0.5) * 0.6);
            lerp(c1, c2, ((d * 25.0 - tt * 4.0).sin() + 1.0) / 2.0)
        }),
        // "wave" e qualquer id desconhecido
        _ => Box::new(move |x, y| hsv(x * 0.8 + y * 0.3 - tt * 0.2, 1.0, 1.0)),
    }
}
