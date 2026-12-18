//! Cálculo de cores dos efeitos do Syntra Studio. Reproduz `syntra_studio/effects.py` bit a bit
//! (mesmas contas, `round` do Python = arredondar metade para par) e devolve os bytes RGB prontos.

use pyo3::prelude::*;
use pyo3::types::PyBytes;

mod canvas_fx;

type Rgb = (u8, u8, u8);

#[inline]
fn py_round(x: f64) -> u8 {
    x.round_ties_even().clamp(0.0, 255.0) as u8
}

#[inline]
fn scaled(c: Rgb, f: f64) -> Rgb {
    let f = f.clamp(0.0, 1.0);
    (py_round(c.0 as f64 * f), py_round(c.1 as f64 * f), py_round(c.2 as f64 * f))
}

#[inline]
fn lerp(a: Rgb, b: Rgb, t: f64) -> Rgb {
    let t = t.clamp(0.0, 1.0);
    let ch = |x: u8, y: u8| py_round(x as f64 + (y as f64 - x as f64) * t);
    (ch(a.0, b.0), ch(a.1, b.1), ch(a.2, b.2))
}

/// `colorsys.hsv_to_rgb(h % 1.0, 1, 1)` em 0-255, igual ao `RGB.from_hsv`.
#[inline]
fn from_hsv(h: f64) -> Rgb {
    let h = h.rem_euclid(1.0);
    let (s, v) = (1.0_f64, 1.0_f64);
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
    (py_round(r * 255.0), py_round(g * 255.0), py_round(b * 255.0))
}

#[inline]
fn position(i: usize, n: usize, cols: usize) -> f64 {
    if cols > 0 {
        (i % cols) as f64 / (cols.saturating_sub(1).max(1)) as f64
    } else {
        i as f64 / (n.saturating_sub(1).max(1)) as f64
    }
}

/// Efeitos sem estado. `cols` > 0 = zona em matriz (posição pela coluna). `None` = efeito que o
/// Python calcula (custom, canvas, starlight).
#[pyfunction]
#[pyo3(signature = (effect, n, cols, t, c1, c2, speed, brightness))]
fn render<'py>(
    py: Python<'py>,
    effect: &str,
    n: usize,
    cols: usize,
    t: f64,
    c1: Rgb,
    c2: Rgb,
    speed: f64,
    brightness: f64,
) -> Option<Bound<'py, PyBytes>> {
    let s = speed.max(0.05);
    let mut buf: Vec<u8> = Vec::with_capacity(n * 3);
    let mut put = |c: Rgb| {
        let c = if brightness < 1.0 { scaled(c, brightness) } else { c };
        buf.extend_from_slice(&[c.0, c.1, c.2]);
    };
    match effect {
        "off" | "canvas" => (0..n).for_each(|_| put((0, 0, 0))),
        "static" => (0..n).for_each(|_| put(c1)),
        "gradient" => (0..n).for_each(|i| put(lerp(c1, c2, position(i, n, cols)))),
        "breathing" => {
            let c = scaled(c1, ((t * s * 2.0).sin() + 1.0) / 2.0);
            (0..n).for_each(|_| put(c))
        }
        "rainbow" => (0..n).for_each(|i| put(from_hsv(position(i, n, cols) - t * 0.25 * s))),
        "spectrum" => {
            let c = from_hsv(t * 0.1 * s);
            (0..n).for_each(|_| put(c))
        }
        "color_wave" => (0..n).for_each(|i| {
            let p = position(i, n, cols);
            put(lerp(c1, c2, (((p * 2.0 - t * 0.6 * s) * std::f64::consts::PI).sin() + 1.0) / 2.0))
        }),
        _ => return None,
    }
    Some(PyBytes::new(py, &buf))
}

/// Corrige o tom: cada canal multiplicado pelo ganho. `data` = RGB sequencial.
#[pyfunction]
fn calibrate<'py>(py: Python<'py>, data: &[u8], gains: (f64, f64, f64)) -> Bound<'py, PyBytes> {
    let out: Vec<u8> = data
        .chunks_exact(3)
        .flat_map(|c| {
            [
                py_round(c[0] as f64 * gains.0),
                py_round(c[1] as f64 * gains.1),
                py_round(c[2] as f64 * gains.2),
            ]
        })
        .collect();
    PyBytes::new(py, &out)
}

fn f64s(b: &[u8]) -> impl Iterator<Item = f64> + '_ {
    b.chunks_exact(8).map(|c| f64::from_le_bytes(c.try_into().unwrap()))
}

/// Efeito do Canvas para todos os LEDs de uma zona (`pos` = pares x, y em f64 little-endian). Com `prev`
/// (cores já mostradas) suaviza no tempo com o fator `k`. Devolve (cores suavizadas, cores com brilho).
#[pyfunction]
#[pyo3(signature = (effect, pos, t, speed, c1, c2, prev, k, brightness))]
fn canvas_sample<'py>(
    py: Python<'py>,
    effect: &str,
    pos: &[u8],
    t: f64,
    speed: f64,
    c1: Rgb,
    c2: Rgb,
    prev: Option<&[u8]>,
    k: f64,
    brightness: f64,
) -> (Bound<'py, PyBytes>, Bound<'py, PyBytes>) {
    let f = canvas_fx::make(effect, t, speed.max(0.05), c1, c2);
    let xy: Vec<f64> = f64s(pos).collect();
    let mut out: Vec<u8> = Vec::with_capacity(xy.len() / 2 * 3);
    for p in xy.chunks_exact(2) {
        let c = f(p[0], p[1]);
        out.extend_from_slice(&[c.0, c.1, c.2]);
    }
    if let Some(pv) = prev {
        if pv.len() == out.len() {
            for (o, a) in out.iter_mut().zip(pv) {
                *o = py_round(*a as f64 + (*o as f64 - *a as f64) * k.clamp(0.0, 1.0));
            }
        }
    }
    let shown: Vec<u8> = if brightness < 1.0 {
        out.chunks_exact(3)
            .flat_map(|c| {
                let s = scaled((c[0], c[1], c[2]), brightness);
                [s.0, s.1, s.2]
            })
            .collect()
    } else {
        out.clone()
    };
    (PyBytes::new(py, &out), PyBytes::new(py, &shown))
}

/// Cor da imagem (w x h, RGB sequencial) sob cada ponto (x, y de 0 a 1), com brilho.
#[pyfunction]
fn sample_image<'py>(py: Python<'py>, pos: &[u8], w: usize, h: usize, data: &[u8], brightness: f64) -> Bound<'py, PyBytes> {
    let mut out: Vec<u8> = Vec::with_capacity(pos.len() / 16 * 3);
    let xy: Vec<f64> = f64s(pos).collect();
    for p in xy.chunks_exact(2) {
        let yi = ((p[1] * h as f64) as i64).clamp(0, h as i64 - 1) as usize;
        let xi = ((p[0] * w as f64) as i64).clamp(0, w as i64 - 1) as usize;
        let o = (yi * w + xi) * 3;
        let mut c = (data[o], data[o + 1], data[o + 2]);
        if brightness < 1.0 {
            c = scaled(c, brightness);
        }
        out.extend_from_slice(&[c.0, c.1, c.2]);
    }
    PyBytes::new(py, &out)
}

/// BGRA do Qt (Format_RGB32, `stride` bytes por linha) -> RGB sequencial.
#[pyfunction]
fn bgra_to_rgb<'py>(py: Python<'py>, data: &[u8], w: usize, h: usize, stride: usize) -> Bound<'py, PyBytes> {
    let mut out: Vec<u8> = Vec::with_capacity(w * h * 3);
    for y in 0..h {
        for px in data[y * stride..y * stride + w * 4].chunks_exact(4) {
            out.extend_from_slice(&[px[2], px[1], px[0]]);
        }
    }
    PyBytes::new(py, &out)
}

/// Camada do teclado por cima das cores: `reactive` = (força, LEDs da tecla); `ripples` = (cx, cy, raio, fade).
#[pyfunction]
fn apply_layer<'py>(
    py: Python<'py>,
    colors: &[u8],
    color: Rgb,
    reactive: Vec<(f64, Vec<usize>)>,
    pts: &[u8],
    ripples: Vec<(f64, f64, f64, f64)>,
) -> Bound<'py, PyBytes> {
    let mut out = colors.to_vec();
    let n = out.len() / 3;
    for (k, leds) in &reactive {
        for &i in leds {
            if i < n {
                let c = lerp((out[i * 3], out[i * 3 + 1], out[i * 3 + 2]), color, *k);
                out[i * 3..i * 3 + 3].copy_from_slice(&[c.0, c.1, c.2]);
            }
        }
    }
    if !ripples.is_empty() {
        let xy: Vec<f64> = f64s(pts).collect();
        for (cx, cy, r, fade) in &ripples {
            for (i, p) in xy.chunks_exact(2).take(n).enumerate() {
                let d = (p[0] - cx).hypot(p[1] - cy);
                let k = fade * (-((d - r) / 0.9).powi(2)).exp();
                if k > 0.02 {
                    let c = lerp((out[i * 3], out[i * 3 + 1], out[i * 3 + 2]), color, k.min(1.0));
                    out[i * 3..i * 3 + 3].copy_from_slice(&[c.0, c.1, c.2]);
                }
            }
        }
    }
    PyBytes::new(py, &out)
}

/// Estatística de FPS a partir dos instantes dos quadros: (fps, tempo de quadro ms, 1% low, últimos tempos).
#[pyfunction]
fn fps_stats(ts: Vec<f64>, window: f64) -> Option<(f64, f64, f64, Vec<f64>)> {
    if ts.len() < 2 {
        return None;
    }
    let end = ts[ts.len() - 1];
    let recent: Vec<f64> = ts.iter().copied().filter(|t| end - t <= window).collect();
    if recent.len() < 2 {
        return None;
    }
    let fps = (recent.len() - 1) as f64 / (recent[recent.len() - 1] - recent[0]).max(1e-6);
    let deltas: Vec<f64> = ts.windows(2).filter(|w| w[1] > w[0]).map(|w| (w[1] - w[0]) * 1000.0).collect();
    let mut worst = deltas.clone();
    worst.sort_by(|a, b| b.partial_cmp(a).unwrap());
    worst.truncate((deltas.len() / 100).max(1));
    let low1 = if worst.is_empty() { fps } else { 1000.0 / (worst.iter().sum::<f64>() / worst.len() as f64) };
    let tail = deltas.len().saturating_sub(120);
    Some((fps, if fps != 0.0 { 1000.0 / fps } else { 0.0 }, low1.min(fps), deltas[tail..].to_vec()))
}

#[pymodule]
fn syntra_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(render, m)?)?;
    m.add_function(wrap_pyfunction!(calibrate, m)?)?;
    m.add_function(wrap_pyfunction!(canvas_sample, m)?)?;
    m.add_function(wrap_pyfunction!(sample_image, m)?)?;
    m.add_function(wrap_pyfunction!(bgra_to_rgb, m)?)?;
    m.add_function(wrap_pyfunction!(apply_layer, m)?)?;
    m.add_function(wrap_pyfunction!(fps_stats, m)?)?;
    m.add("VERSION", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
