use numpy::{PyArrayDyn, PyArrayMethods, PyReadonlyArrayDyn, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

fn contiguous<'a, T: numpy::Element>(a: &'a PyReadonlyArrayDyn<'_, T>) -> PyResult<&'a [T]> {
    a.as_slice()
        .map_err(|_| PyValueError::new_err("needs a contiguous array"))
}

/// Markesteijn's X-Trans demosaic of a LibRaw decode (HxWx3 uint16, any demosaic: only each site's
/// own channel is read), `pattern` the 6x6 site colours (0 red, 1 green, 2 blue), `rgb_cam` LibRaw's
/// 3x3 camera-to-sRGB matrix. HxWx3 uint16.
#[pyfunction]
fn xtrans_markesteijn<'py>(
    py: Python<'py>,
    decoded: PyReadonlyArrayDyn<'py, u16>,
    pattern: PyReadonlyArrayDyn<'py, u8>,
    rgb_cam: PyReadonlyArrayDyn<'py, f32>,
    passes: usize,
) -> PyResult<Bound<'py, PyArrayDyn<u16>>> {
    let shape = decoded.shape().to_vec();
    let (h, w) = match shape.as_slice() {
        [h, w, 3] => (*h, *w),
        _ => {
            return Err(PyValueError::new_err(
                "xtrans_markesteijn needs an HxWx3 array",
            ));
        }
    };
    if pattern.shape() != [6, 6] || rgb_cam.shape() != [3, 3] {
        return Err(PyValueError::new_err(
            "needs a 6x6 pattern and a 3x3 matrix",
        ));
    }
    let src = contiguous(&decoded)?;
    let p = contiguous(&pattern)?;
    let m = contiguous(&rgb_cam)?;
    let mut pat = [[0u8; 6]; 6];
    for (i, row) in pat.iter_mut().enumerate() {
        row.copy_from_slice(&p[i * 6..i * 6 + 6]);
    }
    if pat.iter().flatten().any(|&c| c > 2) {
        return Err(PyValueError::new_err("pattern colours must be 0, 1 or 2"));
    }
    let cam = [[m[0], m[1], m[2]], [m[3], m[4], m[5]], [m[6], m[7], m[8]]];
    let out = py
        .import("numpy")?
        .getattr("empty")?
        .call1((shape.clone(), "uint16"))?
        .cast_into::<PyArrayDyn<u16>>()?;
    {
        let mut rw = out.readwrite();
        let dst = rw
            .as_slice_mut()
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        super::detach(py, dst.len(), || {
            let site: Vec<u16> = (0..h * w)
                .map(|i| src[i * 3 + pat[(i / w) % 6][(i % w) % 6] as usize])
                .collect();
            crate::xtrans::markesteijn(&site, h, w, &pat, &cam, passes, dst)
        })
        .ok_or_else(|| PyValueError::new_err("not an X-Trans mosaic this demosaic can tile"))?;
    }
    Ok(out)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(xtrans_markesteijn, m)?)?;
    Ok(())
}
