"""NLP's colour against DC's on the real-photo pairs, per colour-mixer band (Oklab), and NLP's grey tint by lightness.

argv: compare_dir. Reads merged.jsonl and the side-by-side pairs (DC crop | NLP export) the comparison saved.
Prints per band the median hue turn (degrees, NLP - DC) and chroma ratio, then grey a*/b* by L* for both.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

CMP = Path(sys.argv[1])
CENTERS = np.array([29.0, 60.0, 105.0, 142.0, 195.0, 264.0, 300.0, 335.0])
NAMES = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta")
M = {"srgb": np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]]),
     "p3": np.array([[0.4865709, 0.2656677, 0.1982173], [0.2289746, 0.6917385, 0.0792869], [0.0, 0.0451134, 1.0439444]])}
XYZ_LMS = np.array([[0.8189330101, 0.3618667424, -0.1288597137], [0.0329845436, 0.9293118715, 0.0361456387], [0.0482003018, 0.2643662691, 0.6338517070]])
LMS_LAB = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]])
WHITE = np.array([0.95047, 1.0, 1.08883])


def lin(rgb8):
    v = rgb8.astype(np.float32) / 255.0
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def oklab(rgb8, space):
    xyz = lin(rgb8) @ M[space].T
    return np.cbrt(np.maximum(xyz @ XYZ_LMS.T, 0)) @ LMS_LAB.T


def cielab(rgb8, space):
    xyz = lin(rgb8) @ M[space].T / WHITE
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def band_of(h):
    d = np.abs((h[:, None] - CENTERS[None, :] + 180) % 360 - 180)
    return d.argmin(1)


rows = [json.loads(line) for line in (CMP / "merged.jsonl").read_text().splitlines()]
skip = ("Kentmere", "Harman Red", "Provia")
per_band = {i: {"turn": [], "ratio": [], "w": []} for i in range(8)}
grey_bins = np.arange(10, 100, 10)
grey = {"nlp": [[] for _ in grey_bins], "dc": [[] for _ in grey_bins]}
used = 0
for r in rows:
    if r.get("outlier") or r.get("score", 0) < 0.5 or any(s in r["name"] for s in skip):
        continue
    p = next((d / "pairs" / f"{r['name']}.jpg" for d in (CMP / "red_fix", CMP / "fix120", CMP / "full") if (d / "pairs" / f"{r['name']}.jpg").exists()), None)
    if p is None:
        continue
    im = np.asarray(Image.open(p).convert("RGB"))
    w = (im.shape[1] - 8) // 2
    dc, nl = im[:, :w], im[:, w + 8: 2 * w + 8]
    my, mx = dc.shape[0] // 20, dc.shape[1] // 20
    dc, nl = dc[my:-my, mx:-mx].reshape(-1, 3), nl[my:-my, mx:-mx].reshape(-1, 3)
    a, b = oklab(dc, "srgb"), oklab(nl, r["space"])
    ca, cb = np.hypot(a[:, 1], a[:, 2]), np.hypot(b[:, 1], b[:, 2])
    ha, hb = np.degrees(np.arctan2(a[:, 2], a[:, 1])) % 360, np.degrees(np.arctan2(b[:, 2], b[:, 1])) % 360
    ok = (ca > 0.04) & (a[:, 0] > 0.25) & (a[:, 0] < 0.92)
    band = band_of(ha)
    for i in range(8):
        s = ok & (band == i)
        if s.sum() < 300:
            continue
        per_band[i]["turn"].append(float(np.median((hb[s] - ha[s] + 180) % 360 - 180)))
        per_band[i]["ratio"].append(float(np.median(cb[s]) / np.median(ca[s])))
        per_band[i]["w"].append(int(s.sum()))
    la, lb = cielab(dc, "srgb"), cielab(nl, r["space"])
    g = np.hypot(lb[:, 1], lb[:, 2]) < 8  # NLP's near-greys
    for k, lo in enumerate(grey_bins):
        s = g & (lb[:, 0] >= lo) & (lb[:, 0] < lo + 10)
        if s.sum() > 200:
            grey["nlp"][k].append(lb[s, 1:].mean(0))
            s2 = s & (np.hypot(la[:, 1], la[:, 2]) < 12)
            if s2.sum() > 100:
                grey["dc"][k].append(la[s2, 1:].mean(0))
    used += 1
print(f"{used} frames")
print("band     frames  hue turn (deg, NLP-DC)  chroma ratio NLP/DC")
out = {}
for i, n in enumerate(NAMES):
    t, q = np.array(per_band[i]["turn"]), np.array(per_band[i]["ratio"])
    if len(t) == 0:
        continue
    out[n] = (float(np.median(t)), float(np.median(q)), len(t))
    print(f"{n:8s} {len(t):5d}   {np.median(t):+6.1f} (IQR {np.percentile(t, 25):+.1f}..{np.percentile(t, 75):+.1f})   {np.median(q):.2f} (IQR {np.percentile(q, 25):.2f}..{np.percentile(q, 75):.2f})")
print("\nnear-grey tint by L*: NLP a*/b*  |  DC a*/b* on the same pixels")
for k, lo in enumerate(grey_bins):
    n_ = np.median(grey["nlp"][k], 0) if grey["nlp"][k] else (np.nan, np.nan)
    d_ = np.median(grey["dc"][k], 0) if grey["dc"][k] else (np.nan, np.nan)
    print(f"L {lo:2d}-{lo + 10:3d}: {n_[0]:+5.1f} / {n_[1]:+5.1f}  |  {d_[0]:+5.1f} / {d_[1]:+5.1f}   ({len(grey['nlp'][k])} frames)")
Path("bands.json").write_text(json.dumps(out, indent=1))
