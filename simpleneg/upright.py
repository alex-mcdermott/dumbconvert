"""Which way is up: a suggestion from the picture itself, for Suggest Turns. The person confirms each one.

One cue only: clear sky. A band of smooth, bright, blue picture along one side, and none along the
opposite side, is sky, and that side goes up. Tried on six real rolls (about 200 frames, the right
turn of each known from the finished frames of another converter) and on about 670 upright frames
of other rolls turned all four ways, it found about one in seven of the frames that needed a turn,
and every turn it suggested (282) was right. Asking for less sky (a third of the side instead of
half) found a few more, but also turned an upright building whose teal sky only partly read as sky.
Other cues were tried and left out: brightness above vs below, texture (ground) below, long
horizontal lines, overcast (white) sky, and small models fitted on many such cues. Each found a few
more frames but was wrong far more often (a blue pool or bed sheet read as sky, a bright window at
the side). A frame without clear sky gets no suggestion: people, rooms, overcast days and black and
white still have to be turned by eye.

Plain numpy, on the thumbnail the filmstrip already has (any size works: it is shrunk first).
"""

from __future__ import annotations

import numpy as np

SIZE = 160              # the picture is shrunk to this long edge first: the thresholds below are for it
TRIM = 0.08             # of each side, left out: film borders, light leaks, the rebate's edge
BAND = 0.2              # how deep into the picture a side reaches
MIN_SKY = 0.5           # at least half of the band along the side that goes up is clear sky
OTHER_SIDE = 0.05       # the opposite side may have at most this much of it (sky above water stays put)
NEIGHBOURS = 0.67       # the sides next to it must have clearly less (a corner of sky is no answer)
_LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


def _shrink(a: np.ndarray, long_edge: int) -> np.ndarray:
    """Average blocks down to about `long_edge` px, the same result whatever size came in."""
    h, w = a.shape[:2]
    n = max(h, w)
    if n <= long_edge:
        return a
    rows = np.linspace(0, h, round(h * long_edge / n) + 1).astype(int)[:-1]
    cols = np.linspace(0, w, round(w * long_edge / n) + 1).astype(int)[:-1]
    a = np.add.reduceat(np.add.reduceat(a, rows, axis=0), cols, axis=1)
    counts = np.diff(np.append(rows, h))[:, None, None] * np.diff(np.append(cols, w))[None, :, None]
    return a / counts


def _sky(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Clear sky in the trimmed, shrunk picture, and its brightness. Sky is bluer than red and green, not dark, and smooth
    (water and blue clothes have ripples or folds; a cyan pool is greener than sky)."""
    a = np.asarray(rgb, np.float32)[..., :3] / 255.0
    h, w = a.shape[:2]
    a = _shrink(a[int(h * TRIM):h - int(h * TRIM), int(w * TRIM):w - int(w * TRIM)], SIZE)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = a @ _LUMA
    gy, gx = np.gradient(lum)
    return (b - r > 0.03) & (b >= g) & (lum > 0.35) & (np.hypot(gx, gy) < 0.02), lum


def suggest_turn(rgb: np.ndarray) -> tuple[int, float] | None:
    """The quarter turns counter-clockwise (like Settings.rotation) that would put the picture as
    shown upright, and how sure (0..1: how much of the side that goes up is clear sky), or None
    when there is no clear answer or it is already upright."""
    sky, lum = _sky(rgb)
    if sky.size == 0:
        return None
    sides = []                       # for each turn k: sky along the side that k brings to the top...
    for k in range(4):
        m, light = np.rot90(sky, k), np.rot90(lum, k)
        d = max(1, int(m.shape[0] * BAND))
        sides.append((float(m[:d].mean()), float(m[-d:].mean()), float(light[:d].mean() - light[-d:].mean())))
    k = max(range(4), key=lambda i: sides[i][0])
    up, down, brighter = sides[k]
    clear = (up >= MIN_SKY and down <= OTHER_SIDE * up and brighter > 0
             and all(up * NEIGHBOURS > sides[o][0] for o in ((k + 1) % 4, (k + 3) % 4)))
    return (k, up) if clear and k else None
