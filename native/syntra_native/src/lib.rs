//! Cálculo de cores dos efeitos do Syntra Studio. Reproduz `syntra_studio/effects.py` bit a bit
//! (mesmas contas, `round` do Python = arredondar metade para par) e devolve os bytes RGB prontos.

use pyo3::prelude::*;
use pyo3::types::PyBytes;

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

#[pymodule]
fn syntra_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(render, m)?)?;
    m.add_function(wrap_pyfunction!(calibrate, m)?)?;
    m.add("VERSION", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
