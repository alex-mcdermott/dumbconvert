"""Auto crop on synthetic camera scans with a known picture box: every common way a frame is scanned.

The crop must not keep film border (rebate, holes, holder, bare light) past REBATE_SLACK on any side,
and must not cut more than PICTURE_CUT into the picture.
"""

import pytest

from negpy.features.geometry.logic import resolve_autocrop_rect
from negpy.features.geometry.models import AspectRatio, GeometryConfig
from scan_scenes import CLEAR_BASE, GREY_BASE, Scan, render

REBATE_SLACK = 0.004
PICTURE_CUT = 0.035

STRIP = Scan(fill=0.55)  # a whole strip on the light, both film edges in view
OFF = Scan(fill=0.78)  # the strip runs off the top and bottom, holes in view
TIGHT = Scan(fill=1.04, neighbours=False)  # the picture fills the scan
HOLDER = Scan(fill=0.80, holder=(37.0, 25.0))  # an opaque holder with a thin rebate inside it

SCENARIOS = {
    "strip on the light": STRIP,
    "strip, holes, film off the scan": OFF,
    "strip off the scan, edge print": OFF.with_(edge_print=True),
    "strip off the scan, thin negative": OFF.with_(scene="thin"),
    "strip off the scan, dense negative": OFF.with_(scene="dense"),
    "strip off the scan, night scene": OFF.with_(scene="dark_edges"),
    "strip off the scan, bright sky": OFF.with_(scene="sky"),
    "strip off the scan, soft gate edge": OFF.with_(gate_blur_mm=0.25, blur_px=2.0),
    "strip off the scan, skewed": OFF.with_(skew_deg=1.2),
    "strip off the scan, off centre": OFF.with_(centre=(2.5, -1.5)),
    "strip off the scan, dim scan": OFF.with_(exposure=0.35, noise=0.008),
    "strip off the scan, clipped light": OFF.with_(exposure=1.25),
    "strip off the scan, strong fall-off": OFF.with_(falloff=0.35),
    "strip off the scan, dust": OFF.with_(dust=40),
    "strip off the scan, light leak": OFF.with_(light_leak=True),
    "upright strip": OFF.with_(flip_vertical_strip=True, size=(1800, 1200)),
    "B&W strip": OFF.with_(base=GREY_BASE, gamma=(0.65, 0.65, 0.65)),
    "clear-base strip": OFF.with_(base=CLEAR_BASE, gamma=(0.65, 0.65, 0.65)),
    "whole strip, edge print": STRIP.with_(edge_print=True),
    "whole strip, night scene": STRIP.with_(scene="dark_edges"),
    "holder": HOLDER,
    "holder, night scene": HOLDER.with_(scene="dark_edges"),
    "holder, skewed": HOLDER.with_(skew_deg=0.8),
    "120 on the light": Scan(film="120", fill=0.65, size=(1500, 1800), neighbours=True),
    "120 off the scan": Scan(film="120", fill=0.85, size=(1500, 1800)),
    "half frame": OFF.with_(pic_mm=(18.0, 24.0), pitch=19.0, fill=0.40),
    "panorama": OFF.with_(pic_mm=(65.0, 24.0), pitch=68.0, fill=0.86),
    "wide camera gate": OFF.with_(pic_mm=(37.0, 24.6)),
    "picture off centre in the strip": OFF.with_(centre=(0.0, 0.6)),
    "small in the scan": OFF.with_(fill=0.45),
    "noisy, skewed, edge print": OFF.with_(noise=0.015, skew_deg=-0.9, edge_print=True),
    "skewed, dense, soft edge": OFF.with_(skew_deg=1.8, scene="dense", gate_blur_mm=0.15, blur_px=1.5),
    "low resolution": OFF.with_(size=(600, 900)),
    "645 on the light": Scan(film="120", pic_mm=(41.5, 56.0), fill=0.55, size=(1800, 1500), neighbours=True),
    "picture fills the scan": TIGHT,
    "picture fills the scan, sky": TIGHT.with_(scene="sky"),
    "picture fills the scan, thin": TIGHT.with_(scene="thin"),
}


def _crop(scan: Scan):
    img, box = render(scan)
    rect = resolve_autocrop_rect(img, GeometryConfig(autocrop_ratio=AspectRatio.FREE), 1600.0)
    return rect, box


# Known limits: each keeps a little border rather than risk cutting the picture.
LIMITS = {
    "strip off the scan, light leak": "fog darkens the rebate below the film base, so it reads as picture",
}


@pytest.mark.parametrize(
    "name",
    [pytest.param(n, marks=pytest.mark.xfail(reason=LIMITS[n], strict=True)) if n in LIMITS else n for n in SCENARIOS],
)
def test_auto_crop_finds_the_picture(name):
    rect, box = _crop(SCENARIOS[name])
    rect = rect or (0.0, 0.0, 1.0, 1.0)
    inward = (rect[0] - box[0], rect[1] - box[1], box[2] - rect[2], box[3] - rect[3])
    sides = ("left", "top", "right", "bottom")
    kept = [f"{s} {-d:.3f}" for s, d in zip(sides, inward) if d < -REBATE_SLACK]
    cut = [f"{s} {d:.3f}" for s, d in zip(sides, inward) if d > PICTURE_CUT]
    assert not kept, f"border kept: {', '.join(kept)} (crop {rect}, picture {box})"
    assert not cut, f"picture cut: {', '.join(cut)} (crop {rect}, picture {box})"
