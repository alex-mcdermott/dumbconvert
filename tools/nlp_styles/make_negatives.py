"""Synthetic film negatives for a black-box test of a converter.

Every frame is a linear DNG in X-T5 camera space, like the user's own scans:
raw = black + (white - black) * light_c * 10^-(base_c + D_c).
truth.json records each patch's scene log exposure x and its density D above base.
"""
import json
import sys
from pathlib import Path

import numpy as np
import tifffile

OUT = Path(sys.argv[1])
W, H = 3300, 2200
FX, FY, FW, FH = 225, 150, 2850, 1900  # picture frame on the strip
BLACK, WHITE = 4080, 65535
LIGHT = np.array([0.60, 0.90, 0.62])  # bare light bed, measured on the Phoenix 200 scans
BASES = {
    "c41": np.array([0.20, 0.50, 0.75]),  # orange mask, density over the light
    "phoenix": np.array([0.115, 0.062, 0.107]),  # Phoenix 200 v1, measured: almost no mask
    "c41_heavy": np.array([0.30, 0.70, 1.05]),
}
GAMMA, D_MID = 0.65, 0.75
GRAIN = 0.004
STOP = np.log10(2.0)

X_T5 = dict(
    ColorMatrix1=[13240, -8203, 1401, -2281, 9572, 3184, 329, 141, 6790],
    ColorMatrix2=[11809, -5358, -1141, -4248, 12164, 2343, -514, 1097, 5848],
)


def film(x):
    """Density above base for scene log exposure x (0 = 18 % grey), with a soft toe and shoulder."""
    d = D_MID + GAMMA * x
    k = 8.0
    d = np.logaddexp(0.0, k * d) / k  # toe into fog
    top = 2.4
    return top - np.logaddexp(0.0, k * (top - d)) / k  # shoulder


def srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def logx(lin):
    return np.log10(np.maximum(lin, 1e-4) / 0.18)


NAMED = {  # sRGB 0-255, roughly the ColorChecker
    "dark skin": (115, 82, 68), "light skin": (194, 150, 130), "blue sky": (98, 122, 157),
    "foliage": (87, 108, 67), "blue flower": (133, 128, 177), "bluish green": (103, 189, 170),
    "orange": (214, 126, 44), "purplish blue": (80, 91, 166), "moderate red": (193, 90, 99),
    "purple": (94, 60, 108), "yellow green": (157, 188, 64), "orange yellow": (224, 163, 46),
    "blue": (56, 61, 150), "green": (70, 148, 73), "red": (175, 54, 60), "yellow": (231, 199, 31),
    "magenta": (187, 86, 149), "cyan": (8, 133, 161),
}
DIRS = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "C": (0, 1, 1), "M": (1, 0, 1), "Y": (1, 1, 0)}


def chart_patches():
    """(name, x triple) for the patch grid: 4 rows of 12."""
    p = []
    for i, s in enumerate(np.linspace(-2.0, 1.3, 12)):  # neutral row, scene stops... in log10 units
        p.append((f"neutral {s:+.2f}", np.full(3, s)))
    for name, rgb in NAMED.items():
        p.append((name, logx(srgb_to_lin(np.array(rgb) / 255))))
    for lvl in (-0.6, 0.0):  # dark and mid neutral with a colour tilt of 0.15 log units
        for dn, v in DIRS.items():
            v = np.array(v, float)
            p.append((f"{dn} tilt at {lvl:+.1f}", lvl + 0.15 * (v - v.mean())))
    return p  # 12 + 18 + 12 = 42; padded below


def scene_field(kind, h, w):
    """Scene log exposure for the free region, by scene kind."""
    yy, xx = np.mgrid[0:h, 0:w]
    u, v = xx / (w - 1), yy / (h - 1)
    if kind == "sweep":
        hue = u * 2 * np.pi
        sat = 0.35 * (1 - v)
        lum = -0.3
        base = np.stack([np.cos(hue), np.cos(hue - 2.094), np.cos(hue + 2.094)], -1)
        return lum + sat[..., None] * base
    lums = {"night": -1.2, "snow": 0.6, "lowkey": -0.8, "highkey": 0.4}
    tints = {"foliage": (-0.12, 0.10, -0.20), "sky": (-0.15, -0.02, 0.18)}
    if kind in lums:
        lum = lums[kind] + 0.25 * np.sin(6 * u + 3 * v) * (1 - v * 0.5)
        return np.repeat(lum[..., None], 3, -1)
    if kind in tints:
        t = np.array(tints[kind])
        lum = -0.2 + 0.3 * np.sin(5 * u) * np.cos(4 * v)
        return lum[..., None] + t
    raise ValueError(kind)


def build(shift=np.zeros(3), contrast=1.0, scene="sweep", seed=0):
    """Scene log exposure map of the picture frame plus its truth records."""
    xmap = np.zeros((FH, FW, 3))
    regions = []

    def put(name, y0, x0, h, w, x):
        xmap[y0:y0 + h, x0:x0 + w] = x
        regions.append(dict(name=name, box=[FX + x0, FY + y0, w, h], x=[float(a) for a in np.broadcast_to(x, (3,))]))

    xmap[:] = -0.35  # surround: a grey a little under 18 %
    # wedge: 25 steps from -2.0 to +1.6
    steps = np.linspace(-2.0, 1.6, 25)
    sw = FW // 25
    for i, s in enumerate(steps):
        put(f"wedge {i:02d}", 10, i * sw + 4, 220, sw - 8, np.full(3, s))
    patches = chart_patches()
    cols, ph, pw = 12, 230, FW // 12
    for i, (name, x) in enumerate(patches):
        r, c = divmod(i, cols)
        put(name, 250 + r * (ph + 10), c * pw + 6, ph, pw - 12, x)
    # free scene region at the bottom: rows 250 + 4 * 240 = 1210 onward
    y0 = 1220
    sh = FH - y0 - 10
    field = scene_field(scene, sh, FW * 2 // 3)
    xmap[y0:y0 + sh, : FW * 2 // 3] = field
    ramp = np.linspace(1.6, -2.0, sh)[:, None, None] * np.ones((1, FW - FW * 2 // 3 - 10, 3))
    xmap[y0:y0 + sh, FW * 2 // 3 + 10:] = ramp
    regions.append(dict(name="ramp", box=[FX + FW * 2 // 3 + 10, FY + y0, FW - FW * 2 // 3 - 10, sh], x=[1.6, -2.0]))
    regions.append(dict(name=f"scene {scene}", box=[FX, FY + y0, FW * 2 // 3, sh]))

    xs = contrast * xmap + shift
    d = film(xs)
    for r in regions:
        if len(r.get("x", [])) == 3:
            xv = contrast * np.array(r["x"]) + shift
            r["x_exposed"] = [float(a) for a in xv]
            r["D"] = [float(a) for a in film(xv)]
    return d, regions


def negative(d_frame, base, seed):
    rng = np.random.default_rng(seed)
    dens = np.broadcast_to(base, (H, W, 3)).copy()
    dens[FY:FY + FH, FX:FX + FW] += d_frame
    for x0 in range(40, W, 160):  # sprocket holes in the rebates
        for y0 in (30, H - 120):
            dens[y0:y0 + 90, x0:x0 + 95] = 0.0
    dens += rng.normal(0, GRAIN, dens.shape) * (dens > 0)
    lin = LIGHT * 10.0 ** (-dens)
    return np.clip(np.round(BLACK + (WHITE - BLACK) * lin), 0, WHITE).astype(np.uint16)


def rational(vals, den=10000):
    out = []
    for v in vals:
        out += [int(round(v * den)), den]
    return out


def srational(vals, den=10000):
    return rational(vals, den)


def write_dng(path, raw):
    neutral = LIGHT / LIGHT.max()
    tags = [
        (50706, "B", 4, (1, 4, 0, 0), True),
        (50707, "B", 4, (1, 3, 0, 0), True),
        (271, "s", 0, "FUJIFILM", True),
        (272, "s", 0, "X-T5", True),
        (50708, "s", 0, "FUJIFILM X-T5", True),
        (50721, "2i", 9, tuple(v for m in X_T5["ColorMatrix1"] for v in (m, 10000)), True),
        (50722, "2i", 9, tuple(v for m in X_T5["ColorMatrix2"] for v in (m, 10000)), True),
        (50778, "H", 1, 17, True),
        (50779, "H", 1, 21, True),
        (50728, "2I", 3, tuple(rational(neutral, 1000000)), True),
        (50713, "H", 2, (1, 1), True),
        (50714, "H", 3, (BLACK, BLACK, BLACK), True),
        (50717, "H", 3, (WHITE, WHITE, WHITE), True),
        (50730, "2i", 1, (0, 100), True),
        (305, "s", 0, "synthetic test negative", True),
    ]
    tifffile.imwrite(path, raw, photometric=34892, planarconfig="contig", subfiletype=0,
                     extratags=tags, metadata=None, software=False)


def write_tiff(path, raw):
    lin = (raw.astype(np.float64) - BLACK) / (WHITE - BLACK)
    tifffile.imwrite(path, np.clip(np.round(lin * 65535), 0, 65535).astype(np.uint16), photometric="rgb", metadata=None)


def lattice(base, seed):
    """9x9x9 density lattice, D 0.1-1.7 above base per channel."""
    levels = np.linspace(0.1, 1.7, 9)
    d = np.full((FH, FW, 3), 0.75)
    regions = []
    gw, gh = 27, 27  # 729 patches in a 27 x 27 grid
    pw, ph = FW // gw, FH // gh
    i = 0
    for r in range(9):
        for g in range(9):
            for b in range(9):
                row, col = divmod(i, gw)
                y0, x0 = row * ph + 4, col * pw + 4
                v = np.array([levels[r], levels[g], levels[b]])
                d[y0:y0 + ph - 8, x0:x0 + pw - 8] = v
                regions.append(dict(name=f"L{r}{g}{b}", box=[FX + x0, FY + y0, pw - 8, ph - 8], D=[float(a) for a in v]))
                i += 1
    return d, regions


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    truth = {"light": LIGHT.tolist(), "bases": {k: v.tolist() for k, v in BASES.items()},
             "black": BLACK, "white": WHITE, "gamma": GAMMA, "d_mid": D_MID, "frames": {}}
    jobs = []
    for k, stops in enumerate([-2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2]):
        jobs.append(("Roll A - Exposure", f"Roll A - Exposure - {k + 1:02d}", dict(shift=np.full(3, stops * STOP)), "c41",
                     dict(stops=stops)))
    casts = [("none", (0, 0, 0)), ("+R", (0.1, 0, 0)), ("-R", (-0.1, 0, 0)), ("+G", (0, 0.1, 0)), ("-G", (0, -0.1, 0)),
             ("+B", (0, 0, 0.1)), ("-B", (0, 0, -0.1)), ("warm", (0.1, 0, -0.1)), ("cool", (-0.1, 0, 0.1))]
    for k, (n, v) in enumerate(casts):
        jobs.append(("Roll B - Colour cast", f"Roll B - Colour cast - {k + 1:02d}", dict(shift=np.array(v, float)), "c41",
                     dict(cast=n, shift=v)))
    for k, sc in enumerate(["sweep", "night", "snow", "lowkey", "highkey", "foliage", "sky"]):
        jobs.append(("Roll C - Scene", f"Roll C - Scene - {k + 1:02d}", dict(scene=sc), "c41", dict(scene=sc)))
    for k, c in enumerate([0.6, 0.8, 1.0, 1.2, 1.4]):
        jobs.append(("Roll D - Contrast", f"Roll D - Contrast - {k + 1:02d}", dict(contrast=c), "c41", dict(contrast=c)))
    for k, stops in enumerate([-1, -0.5, 0, 0.5, 1]):
        jobs.append(("Roll E - Phoenix base", f"Roll E - Phoenix base - {k + 1:02d}", dict(shift=np.full(3, stops * STOP)),
                     "phoenix", dict(stops=stops)))
    for k, b in enumerate(["c41", "phoenix", "c41_heavy"]):
        jobs.append(("Singles", f"Single - Base {b}", dict(), b, dict(base=b)))
    seed = 0
    for folder, name, kw, base, info in jobs:
        seed += 1
        d, regions = build(**kw)
        raw = negative(d, BASES[base], seed)
        p = OUT / folder / f"{name}.dng"
        p.parent.mkdir(parents=True, exist_ok=True)
        write_dng(p, raw)
        truth["frames"][f"{folder}/{name}"] = dict(base=base, info=info, regions=regions)
        print(p.name, flush=True)
    for base in ("c41", "phoenix"):
        seed += 1
        d, regions = lattice(BASES[base], seed)
        raw = negative(d, BASES[base], seed)
        name = f"Single - Lattice {base}"
        write_dng(OUT / "Singles" / f"{name}.dng", raw)
        (OUT / "Singles TIFF").mkdir(exist_ok=True)
        write_tiff(OUT / "Singles TIFF" / f"{name}.tif", raw)
        truth["frames"][f"Singles/{name}"] = dict(base=base, info=dict(lattice=True), regions=regions)
        print(name, flush=True)
    d, regions = build()
    raw = negative(d, BASES["c41"], 999)
    write_tiff(OUT / "Singles TIFF" / "Single - Chart c41.tif", raw)
    truth["frames"]["Singles TIFF/Single - Chart c41"] = dict(base="c41", info=dict(tiff=True), regions=regions)
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1))


if __name__ == "__main__":
    main()
