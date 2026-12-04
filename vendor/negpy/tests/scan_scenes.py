"""Synthetic camera scans of film with a known picture box, for the auto crop scenario tests.

A scan is built in millimetres on the film and imaged by a camera: the light bed (with fall-off),
the film strip (base, sprocket holes, edge print, frame gaps), each frame's picture as a negative
of a scene, an optional opaque holder, then camera scale, skew, blur and noise. The picture box
is returned in normalized scan coordinates (x1, y1, x2, y2).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Optional, Tuple

import numpy as np

# 135 film (ISO 1007): width, picture, frame pitch, KS perforations.
FILM_W_135 = 35.0
PIC_135 = (36.0, 24.0)
PITCH_135 = 38.0
HOLE_PITCH = 4.75
HOLE_LONG, HOLE_ACROSS = 1.98, 2.79
HOLE_FROM_EDGE = 2.01

ORANGE_BASE = (0.62, 0.36, 0.20)
GREY_BASE = (0.55, 0.55, 0.55)
CLEAR_BASE = (0.85, 0.85, 0.85)
C41_GAMMA = (0.55, 0.62, 0.70)


@dataclass(frozen=True)
class Scan:
    """Everything that varies between camera scans; the defaults are a clean 35 mm strip."""

    size: Tuple[int, int] = (1200, 1800)  # scan h, w in px
    mm_per_px: Optional[float] = None  # None: the picture fills `fill` of the width
    fill: float = 0.80  # picture width / scan width when mm_per_px is None
    centre: Tuple[float, float] = (0.0, 0.0)  # picture centre offset from the scan centre, mm
    skew_deg: float = 0.0
    film: str = "135"  # "135" or "120"
    pic_mm: Optional[Tuple[float, float]] = None  # picture (along, across); None: the format's own
    film_w: Optional[float] = None
    pitch: Optional[float] = None
    holes: bool = True
    base: Tuple[float, float, float] = ORANGE_BASE
    gamma: Tuple[float, float, float] = C41_GAMMA
    neighbours: bool = True  # the frames either side, in part
    edge_print: bool = False
    holder: Optional[Tuple[float, float]] = None  # opaque mask window (along, across), mm, centred on the picture
    bed: float = 0.92  # bare light level
    falloff: float = 0.12  # light lost at the scan corners
    exposure: float = 1.0  # camera exposure: >1 clips the bed
    gate_blur_mm: float = 0.06  # softness of the picture's edge (gate, focus)
    blur_px: float = 0.7
    noise: float = 0.004
    scene: str = "mixed"  # mixed, thin, dense, dark_edges, sky
    scene_seed: int = 0
    dust: int = 0
    light_leak: bool = False
    flip_vertical_strip: bool = False  # holes run along the left and right (strip upright)
    extra: dict = field(default_factory=dict)

    def with_(self, **kw) -> "Scan":
        return replace(self, **kw)


def _smooth_noise(rng: np.random.Generator, h: int, w: int, scale: int) -> np.ndarray:
    small = rng.standard_normal((max(2, h // scale), max(2, w // scale)))
    ys = np.linspace(0, small.shape[0] - 1, h)
    xs = np.linspace(0, small.shape[1] - 1, w)
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    y1, x1 = np.minimum(y0 + 1, small.shape[0] - 1), np.minimum(x0 + 1, small.shape[1] - 1)
    fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
    a = small[y0][:, x0] * (1 - fx) + small[y0][:, x1] * fx
    b = small[y1][:, x0] * (1 - fx) + small[y1][:, x1] * fx
    return a * (1 - fy) + b * fy


def _scene_log_exposure(u: np.ndarray, v: np.ndarray, half: Tuple[float, float], kind: str, seed: int) -> np.ndarray:
    """log10 scene exposure over a frame (0 = a white, -2.3 = deep shadow), `u`, `v` in mm from the frame centre."""
    rng = np.random.default_rng(seed)
    h, w = u.shape
    nu, nv = u / half[0], v / half[1]
    base = -1.0 + 0.45 * _smooth_noise(rng, h, w, 60) + 0.15 * _smooth_noise(rng, h, w, 8)
    for _ in range(6):  # objects with hard edges
        cx, cy, rx, ry = rng.uniform(-0.8, 0.8), rng.uniform(-0.8, 0.8), rng.uniform(0.05, 0.3), rng.uniform(0.05, 0.4)
        inside = (np.abs(nu - cx) < rx) & (np.abs(nv - cy) < ry)
        base = np.where(inside, base + rng.uniform(-0.9, 0.9), base)
    base += 0.25 * rng.standard_normal((h, w)) * 0.2
    if kind == "thin":  # an underexposed negative: most of it near the base
        base = base - 0.9
    elif kind == "dense":
        base = base + 0.7
    elif kind == "dark_edges":  # a night scene: shadow at every edge
        edge = np.minimum(1 - np.abs(nu), 1 - np.abs(nv))
        base = np.where(edge < 0.3, -2.0 + 0.1 * _smooth_noise(rng, h, w, 20), base)
    elif kind == "sky":  # bright sky across the top
        base = np.where(nv < -0.2, -0.1 + 0.05 * _smooth_noise(rng, h, w, 40), base)
    return np.clip(base, -2.4, 0.3)


def render(scan: Scan) -> Tuple[np.ndarray, Tuple[float, float, float, float]]:
    """The scan as linear float32 RGB and its picture box (x1, y1, x2, y2) in 0..1."""
    rng = np.random.default_rng(1000 + scan.scene_seed)
    h, w = scan.size
    is120 = scan.film == "120"
    pic = scan.pic_mm or ((56.0, 56.0) if is120 else PIC_135)
    film_w = scan.film_w or (61.0 if is120 else FILM_W_135)
    pitch = scan.pitch or (pic[0] + (6.0 if is120 else PITCH_135 - PIC_135[0]))
    mm = scan.mm_per_px or pic[0] / (scan.fill * w)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    x_mm = (xx - (w - 1) / 2) * mm - scan.centre[0]
    y_mm = (yy - (h - 1) / 2) * mm - scan.centre[1]
    a = np.deg2rad(scan.skew_deg)
    u = np.cos(a) * x_mm + np.sin(a) * y_mm  # along the film
    v = -np.sin(a) * x_mm + np.cos(a) * y_mm  # across the film
    if scan.flip_vertical_strip:
        u, v = v, u

    r2 = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
    light = scan.bed * (1 - scan.falloff * r2 / 2)

    def soft(d, s):  # 1 inside (d < 0), 0 outside, a blurred step
        return 1 / (1 + np.exp(np.clip(d / max(s, 1e-6), -50, 50)))

    film = soft(np.abs(v) - film_w / 2, 0.02)
    t = np.ones((h, w, 3)) * (1 - film[..., None]) + film[..., None] * np.array(scan.base)

    if scan.holes and not is120:
        k = np.round(u / HOLE_PITCH)
        du = u - k * HOLE_PITCH
        dv = np.abs(v) - (film_w / 2 - HOLE_FROM_EDGE - HOLE_ACROSS / 2)
        hole = soft(np.maximum(np.abs(du) - HOLE_LONG / 2, np.abs(dv) - HOLE_ACROSS / 2), 0.03) * film
        t = t * (1 - hole[..., None]) + hole[..., None]

    if scan.edge_print and not is120:
        band = (np.abs(v) > pic[1] / 2 + 0.6) & (np.abs(v) < pic[1] / 2 + 1.4)
        marks = (np.floor(u / 0.9).astype(int) * 7 % 5 < 3) & band
        t = np.where(marks[..., None], t * 0.55, t)
        stripe = (v > -(pic[1] / 2 + 3.0)) & (v < -(pic[1] / 2 + 2.6))
        t = np.where(stripe[..., None], t * np.array([0.5, 0.8, 0.6]), t)

    frames = [0] + ([-1, 1] if scan.neighbours else [])
    for f in frames:
        fu = u - f * pitch
        inside = soft(np.maximum(np.abs(fu) - pic[0] / 2, np.abs(v) - pic[1] / 2), scan.gate_blur_mm)
        if inside.max() < 1e-3:
            continue
        logE = _scene_log_exposure(fu, v, (pic[0] / 2, pic[1] / 2), scan.scene, scan.scene_seed * 10 + f + 5)
        density = np.clip(logE + 2.35, 0.0, None)[..., None] * np.array(scan.gamma)
        pic_t = np.array(scan.base) * 10 ** (-density)
        t = t * (1 - inside[..., None]) + pic_t * inside[..., None]

    if scan.light_leak:  # fog across one end of the frame and its rebate
        leak = np.clip(1 - (u + pic[0] / 2 + 3) / 8, 0, 1) * film
        t = t * 10 ** (-0.8 * leak[..., None])

    if scan.holder is not None:
        win = soft(np.maximum(np.abs(u) - scan.holder[0] / 2, np.abs(v) - scan.holder[1] / 2), 0.05)
        t = t * win[..., None] + 0.002 * (1 - win[..., None])

    img = light[..., None] * t * scan.exposure
    for _ in range(scan.dust):
        cy, cx, r = rng.integers(0, h), rng.integers(0, w), rng.integers(2, 6)
        img[max(0, cy - r) : cy + r, max(0, cx - r) : cx + r] *= 0.1

    if scan.blur_px > 0:
        img = _blur(img, scan.blur_px)
    img = img + scan.noise * rng.standard_normal(img.shape) * np.sqrt(np.clip(img, 1e-4, None))
    img = np.clip(img, 0.0, 1.0).astype(np.float32)

    corners = []
    for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        pu, pv = su * pic[0] / 2, sv * pic[1] / 2
        if scan.flip_vertical_strip:
            pu, pv = pv, pu
        x = np.cos(a) * pu - np.sin(a) * pv + scan.centre[0]
        y = np.sin(a) * pu + np.cos(a) * pv + scan.centre[1]
        corners.append((x / mm + (w - 1) / 2, y / mm + (h - 1) / 2))
    cx, cy = zip(*corners)
    # the largest axis-aligned box inside the (skewed) picture
    xs, ys = sorted(cx), sorted(cy)
    box = (max(xs[1], 0) / w, max(ys[1], 0) / h, min(xs[2], w) / w, min(ys[2], h) / h)
    return img, box


def _blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Separable Gaussian blur, edges repeated."""
    r = max(1, int(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = img
    for axis in (0, 1):
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r, r)
        p = np.pad(out, pad, mode="edge")
        n = out.shape[axis]
        out = sum(k[i] * np.take(p, np.arange(i, i + n), axis=axis) for i in range(2 * r + 1))
    return out
