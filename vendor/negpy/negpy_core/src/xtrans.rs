//! Frank Markesteijn's demosaic for Fuji X-Trans sensors, ported from LibRaw 0.22's
//! `xtrans_interpolate` (LGPL 2.1 / CDDL; from dcraw.c by Dave Coffin). See NOTICE.md.
//!
//! LibRaw's serial loop writes each tile's result back into the mosaic the next tile reads, so its
//! output depends on the order the tiles run in. Here every tile reads the untouched mosaic and
//! writes its own block of the output, so the tiles run in parallel and the result never depends
//! on the core count.

use multiversion::multiversion;
use rayon::prelude::*;

/// LibRaw's LIBRAW_AHD_TILE: the side of a tile, overlapping its neighbours by 16 pixels.
const TS: usize = 512;
const TSI: isize = TS as isize;

const XYZ_RGB: [[f64; 3]; 3] = [
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
];
const D65_WHITE: [f32; 3] = [0.95047, 1.0, 1.08883];

type Pattern = [[u8; 6]; 6];

#[inline]
fn fcol(p: &Pattern, row: isize, col: isize) -> usize {
    p[(row + 6).rem_euclid(6) as usize][(col + 6).rem_euclid(6) as usize] as usize
}

#[inline]
fn clip(x: i32) -> u16 {
    x.clamp(0, 65535) as u16
}

#[inline]
fn lim(x: i32, lo: i32, hi: i32) -> i32 {
    lo.max(x.min(hi))
}

/// LibRaw's `cielab`: camera RGB through its sRGB matrix to a scaled CIELab, with a lookup cube root.
struct Lab {
    cbrt: Vec<f32>,
    xyz_cam: [[f32; 3]; 3],
}

impl Lab {
    fn new(rgb_cam: &[[f32; 3]; 3]) -> Self {
        let cbrt = (0..0x10000)
            .map(|i| {
                let r = i as f32 / 65535.0f32;
                if r > 0.008856f32 {
                    libm::powf(r, 1.0f32 / 3.0f32)
                } else {
                    7.787f32 * r + 16.0f32 / 116.0f32
                }
            })
            .collect();
        let mut xyz_cam = [[0f32; 3]; 3];
        for (i, row) in xyz_cam.iter_mut().enumerate() {
            for (j, v) in row.iter_mut().enumerate() {
                for k in 0..3 {
                    *v += (XYZ_RGB[i][k] * rgb_cam[k][j] as f64 / D65_WHITE[i] as f64) as f32;
                }
            }
        }
        Lab { cbrt, xyz_cam }
    }

    #[inline]
    fn of(&self, rgb: [u16; 3]) -> [i16; 3] {
        let mut xyz = [0.5f32; 3];
        for (c, &v) in rgb.iter().enumerate() {
            for (i, x) in xyz.iter_mut().enumerate() {
                *x = self.xyz_cam[i][c].mul_add(v as f32, *x);
            }
        }
        let t = xyz.map(|x| self.cbrt[clip(x as i32) as usize]);
        [
            (64.0f32 * 116.0f32.mul_add(t[1], -16.0f32)) as i16,
            (64.0f32 * 500.0f32 * (t[0] - t[1])) as i16,
            (64.0f32 * 200.0f32 * (t[1] - t[2])) as i16,
        ]
    }
}

/// Per worker: the tile's direction buffers (LibRaw's single malloc split four ways).
struct Scratch {
    rgb: Vec<[u16; 3]>,
    lab: Vec<[i16; 3]>,
    drv: Vec<f32>,
    homo: Vec<u8>,
}

impl Scratch {
    fn new(ndir: usize) -> Self {
        Scratch {
            rgb: vec![[0; 3]; ndir * TS * TS],
            lab: vec![[0; 3]; TS * TS],
            drv: vec![0.0; ndir * TS * TS],
            homo: vec![0; ndir * TS * TS],
        }
    }
}

struct Plan<'a> {
    img: &'a [[u16; 4]],
    pat: &'a Pattern,
    allhex: [[[[isize; 8]; 2]; 3]; 3],
    sgrow: isize,
    sgcol: isize,
    h: isize,
    w: isize,
    passes: usize,
    ndir: usize,
    lab: Lab,
}

/// One tile's finished block: `rows` x `cols` pixels whose top-left is (`row0`, `col0`).
struct Block {
    row0: usize,
    col0: usize,
    rows: usize,
    cols: usize,
    px: Vec<[u16; 3]>,
}

impl Plan<'_> {
    #[inline]
    fn pix(&self, at: isize, off: isize, ch: usize) -> i32 {
        self.img[(at + off) as usize][ch] as i32
    }
}

// mul_add is one instruction only on a CPU with FMA (see the crate's rules)
#[multiversion(targets("x86_64+avx2+fma", "aarch64+neon"))]
fn tile(plan: &Plan, s: &mut Scratch, top: isize, left: isize) -> Block {
    let (h, w, pat, ndir) = (plan.h, plan.w, plan.pat, plan.ndir);
    let (sgrow, sgcol) = (plan.sgrow, plan.sgcol);
    let plane = TSI * TSI;
    let idx = |d: isize, row: isize, col: isize| (d * plane + row * TSI + col) as usize;
    let mut mrow = (top + TSI).min(h - 3);
    let mut mcol = (left + TSI).min(w - 3);

    s.rgb[..TS * TS].fill([0; 3]);
    for row in top..mrow {
        for col in left..mcol {
            let p = plan.img[(row * w + col) as usize];
            s.rgb[idx(0, row - top, col - left)] = [p[0], p[1], p[2]];
        }
    }
    let (first, rest) = s.rgb.split_at_mut(TS * TS);
    for c in 0..3 {
        rest[c * TS * TS..(c + 1) * TS * TS].copy_from_slice(first);
    }

    // Interpolate green horizontally, vertically, and along both diagonals
    let mut color = [[0i32; 8]; 3];
    for row in top..mrow {
        for col in left..mcol {
            let f = fcol(pat, row, col);
            if f == 1 {
                continue;
            }
            let at = row * w + col;
            let hex = &plan.allhex[(row % 3) as usize][(col % 3) as usize][0];
            color[1][0] = 174 * (plan.pix(at, hex[1], 1) + plan.pix(at, hex[0], 1))
                - 46 * (plan.pix(at, 2 * hex[1], 1) + plan.pix(at, 2 * hex[0], 1));
            color[1][1] = 223 * plan.pix(at, hex[3], 1)
                + plan.pix(at, hex[2], 1) * 33
                + 92 * (plan.pix(at, 0, f) - plan.pix(at, -hex[2], f));
            for c in 0..2 {
                color[1][2 + c] = 164 * plan.pix(at, hex[4 + c], 1)
                    + 92 * plan.pix(at, -2 * hex[4 + c], 1)
                    + 33 * (2 * plan.pix(at, 0, f)
                        - plan.pix(at, 3 * hex[4 + c], f)
                        - plan.pix(at, -3 * hex[4 + c], f));
            }
            let swap = ((row - sgrow) % 3 == 0) as usize;
            let (lo, hi) = (plan.pix(at, 0, 1), plan.pix(at, 0, 3));
            for (c, &v) in color[1][..4].iter().enumerate() {
                s.rgb[idx((c ^ swap) as isize, row - top, col - left)][1] =
                    lim(v >> 8, lo, hi) as u16;
            }
        }
    }

    let mut base: isize = 0;
    for pass in 0..plan.passes {
        if pass == 1 {
            let (first, rest) = s.rgb.split_at_mut(4 * TS * TS);
            rest[..4 * TS * TS].copy_from_slice(first);
            base = 4;
        }
        let rgb = &mut s.rgb;
        let r = |rgb: &Vec<[u16; 3]>, at: isize, off: isize, ch: usize| {
            rgb[(at + off) as usize][ch] as i32
        };

        // Recalculate green from interpolated values of closer pixels
        if pass > 0 {
            for row in top + 2..mrow - 2 {
                for col in left + 2..mcol - 2 {
                    let f = fcol(pat, row, col);
                    if f == 1 {
                        continue;
                    }
                    let at = row * w + col;
                    let hex = &plan.allhex[(row % 3) as usize][(col % 3) as usize][1];
                    let swap = ((row - sgrow) % 3 == 0) as isize;
                    for (d, &o) in hex.iter().enumerate().take(6).skip(3) {
                        let rix =
                            idx(base + ((d as isize - 2) ^ swap), row - top, col - left) as isize;
                        let val = r(rgb, rix, -2 * o, 1) + 2 * r(rgb, rix, o, 1)
                            - r(rgb, rix, -2 * o, f)
                            - 2 * r(rgb, rix, o, f)
                            + 3 * r(rgb, rix, 0, f);
                        rgb[rix as usize][1] =
                            lim(val / 3, plan.pix(at, 0, 1), plan.pix(at, 0, 3)) as u16;
                    }
                }
            }
        }

        // Interpolate red and blue values for solitary green pixels
        let mut row = (top - sgrow + 4) / 3 * 3 + sgrow;
        while row < mrow - 2 {
            let mut col = (left - sgcol + 4) / 3 * 3 + sgcol;
            while col < mcol - 2 {
                let mut rix = idx(base, row - top, col - left) as isize;
                let mut hc = fcol(pat, row, col + 1);
                if hc == 1 {
                    break; // an incorrect pattern
                }
                let mut diff = [0f32; 6];
                let mut i: isize = 1;
                for d in 0..6 {
                    for c in 0..2 {
                        let o = i << c;
                        let g = 2 * r(rgb, rix, 0, 1) - r(rgb, rix, o, 1) - r(rgb, rix, -o, 1);
                        color[hc][d] = g + r(rgb, rix, o, hc) + r(rgb, rix, -o, hc);
                        if d > 1 {
                            let t = r(rgb, rix, o, 1) as f32
                                - r(rgb, rix, -o, 1) as f32
                                - r(rgb, rix, o, hc) as f32
                                + r(rgb, rix, -o, hc) as f32;
                            diff[d] += t.mul_add(t, (g as f32) * (g as f32));
                        }
                        hc ^= 2;
                    }
                    if d > 1 && (d & 1) == 1 && diff[d - 1] < diff[d] {
                        for c in 0..2 {
                            color[c * 2][d] = color[c * 2][d - 1];
                        }
                    }
                    if d < 2 || (d & 1) == 1 {
                        for c in 0..2 {
                            rgb[rix as usize][c * 2] = clip(color[c * 2][d] / 2);
                        }
                        rix += plane;
                    }
                    i ^= TSI ^ 1;
                    hc ^= 2;
                }
                col += 3;
            }
            row += 3;
        }

        // Interpolate red for blue pixels and vice versa
        for row in top + 3..mrow - 3 {
            for col in left + 3..mcol - 3 {
                let f = 2 - fcol(pat, row, col) as isize;
                if f == 1 {
                    continue;
                }
                let f = f as usize;
                let mut rix = idx(base, row - top, col - left) as isize;
                let c: isize = if (row - sgrow) % 3 != 0 { TSI } else { 1 };
                let hh: isize = 3 * (c ^ TSI ^ 1);
                for d in 0..4isize {
                    let g0 = r(rgb, rix, 0, 1);
                    let i = if d > 1
                        || ((d ^ c) & 1) != 0
                        || ((g0 - r(rgb, rix, c, 1)).abs() + (g0 - r(rgb, rix, -c, 1)).abs())
                            < 2 * ((g0 - r(rgb, rix, hh, 1)).abs()
                                + (g0 - r(rgb, rix, -hh, 1)).abs())
                    {
                        c
                    } else {
                        hh
                    };
                    rgb[rix as usize][f] = clip(
                        (r(rgb, rix, i, f) + r(rgb, rix, -i, f) + 2 * g0
                            - r(rgb, rix, i, 1)
                            - r(rgb, rix, -i, 1))
                            / 2,
                    );
                    rix += plane;
                }
            }
        }

        // Fill in red and blue for 2x2 blocks of green
        for row in top + 2..mrow - 2 {
            if (row - sgrow) % 3 == 0 {
                continue;
            }
            for col in left + 2..mcol - 2 {
                if (col - sgcol) % 3 == 0 {
                    continue;
                }
                let mut rix = idx(base, row - top, col - left) as isize;
                let hex = &plan.allhex[(row % 3) as usize][(col % 3) as usize][1];
                for d in (0..8).step_by(2) {
                    if hex[d] + hex[d + 1] != 0 {
                        let g = 3 * r(rgb, rix, 0, 1)
                            - 2 * r(rgb, rix, hex[d], 1)
                            - r(rgb, rix, hex[d + 1], 1);
                        for c in [0, 2] {
                            rgb[rix as usize][c] = clip(
                                (g + 2 * r(rgb, rix, hex[d], c) + r(rgb, rix, hex[d + 1], c)) / 3,
                            );
                        }
                    } else {
                        let g = 2 * r(rgb, rix, 0, 1)
                            - r(rgb, rix, hex[d], 1)
                            - r(rgb, rix, hex[d + 1], 1);
                        for c in [0, 2] {
                            rgb[rix as usize][c] =
                                clip((g + r(rgb, rix, hex[d], c) + r(rgb, rix, hex[d + 1], c)) / 2);
                        }
                    }
                    rix += plane;
                }
            }
        }
    }
    mrow -= top;
    mcol -= left;

    // Convert to CIELab and differentiate in all directions
    let dirs: [isize; 4] = [1, TSI, TSI + 1, TSI - 1];
    for d in 0..ndir {
        for row in 2..mrow - 2 {
            for col in 2..mcol - 2 {
                s.lab[(row * TSI + col) as usize] = plan.lab.of(s.rgb[idx(d as isize, row, col)]);
            }
        }
        let f = dirs[d & 3];
        for row in 3..mrow - 3 {
            for col in 3..mcol - 3 {
                let at = row * TSI + col;
                let l = |off: isize, ch: usize| s.lab[(at + off) as usize][ch] as i32;
                let g = 2 * l(0, 0) - l(f, 0) - l(-f, 0);
                let a = 2 * l(0, 1) - l(f, 1) - l(-f, 1) + g * 500 / 232;
                let b = 2 * l(0, 2) - l(f, 2) - l(-f, 2) - g * 500 / 580;
                // int arithmetic as in C, where a large sum wraps
                let v = g
                    .wrapping_mul(g)
                    .wrapping_add(a.wrapping_mul(a))
                    .wrapping_add(b.wrapping_mul(b));
                s.drv[idx(d as isize, row, col)] = v as f32;
            }
        }
    }

    // Build homogeneity maps from the derivatives
    s.homo[..ndir * TS * TS].fill(0);
    for row in 4..mrow - 4 {
        for col in 4..mcol - 4 {
            let mut tr = f32::MAX;
            for d in 0..ndir {
                let v = s.drv[idx(d as isize, row, col)];
                if tr > v {
                    tr = v;
                }
            }
            tr *= 8.0;
            for dd in 0..ndir {
                let mut n = 0u8;
                for v in -1..=1 {
                    for hh in -1..=1 {
                        if s.drv[idx(dd as isize, row + v, col + hh)] <= tr {
                            n += 1;
                        }
                    }
                }
                s.homo[idx(dd as isize, row, col)] = n;
            }
        }
    }

    // Average the most homogeneous pixels for the final result
    if h - top < TSI + 4 {
        mrow = h - top + 2;
    }
    if w - left < TSI + 4 {
        mcol = w - left + 2;
    }
    let r0 = top.min(8);
    let c0 = left.min(8);
    let rows = (mrow - 8 - r0).max(0) as usize;
    let cols = (mcol - 8 - c0).max(0) as usize;
    let mut px = vec![[0u16; 3]; rows * cols];
    for (ri, row) in (r0..mrow - 8).enumerate() {
        for (ci, col) in (c0..mcol - 8).enumerate() {
            let mut hm = [0i32; 8];
            for (d, m) in hm.iter_mut().enumerate().take(ndir) {
                for v in -2..=2 {
                    for hh in -2..=2 {
                        *m += s.homo[idx(d as isize, row + v, col + hh)] as i32;
                    }
                }
            }
            for d in 0..ndir - 4 {
                if hm[d] < hm[d + 4] {
                    hm[d] = 0;
                } else if hm[d] > hm[d + 4] {
                    hm[d + 4] = 0;
                }
            }
            let mut max = hm[0] as u16;
            for &m in &hm[1..ndir] {
                if (max as i32) < m {
                    max = m as u16;
                }
            }
            max -= max >> 3;
            let mut avg = [0i32; 4];
            for (dd, &m) in hm.iter().enumerate().take(ndir) {
                if m >= max as i32 {
                    let p = s.rgb[idx(dd as isize, row, col)];
                    for c in 0..3 {
                        avg[c] += p[c] as i32;
                    }
                    avg[3] += 1;
                }
            }
            px[ri * cols + ci] = [
                (avg[0] / avg[3]) as u16,
                (avg[1] / avg[3]) as u16,
                (avg[2] / avg[3]) as u16,
            ];
        }
    }
    Block {
        row0: (top + r0) as usize,
        col0: (left + c0) as usize,
        rows,
        cols,
        px,
    }
}

/// Markesteijn's demosaic of an X-Trans mosaic: `site` holds each pixel's own sensor value (h x w),
/// `pattern` the 6x6 colour of each site (0 red, 1 green, 2 blue), `rgb_cam` the camera-to-sRGB
/// matrix its homogeneity test reads colours through. `passes` is 1 or 3 (LibRaw's choice above PPG).
/// Writes h x w x 3 into `dst`. None for a mosaic that is not X-Trans or too small to tile.
pub fn markesteijn(
    site: &[u16],
    h: usize,
    w: usize,
    pattern: &Pattern,
    rgb_cam: &[[f32; 3]; 3],
    passes: usize,
    dst: &mut [u16],
) -> Option<()> {
    if h < TS
        || w < TS
        || site.len() != h * w
        || dst.len() != h * w * 3
        || !(passes == 1 || passes == 3)
    {
        return None;
    }
    let mut cstat = [0usize; 4];
    for row in pattern {
        for &c in row {
            cstat[(c as usize).min(3)] += 1;
        }
    }
    if !(6..=10).contains(&cstat[0])
        || !(16..=24).contains(&cstat[1])
        || !(6..=10).contains(&cstat[2])
        || cstat[3] != 0
    {
        return None;
    }
    let (hi, wi) = (h as isize, w as isize);

    // Map a green hexagon around each non-green pixel and vice versa
    const ORTH: [isize; 12] = [1, 0, 0, 1, -1, 0, 0, -1, 1, 0, 0, 1];
    const PATT: [[isize; 16]; 2] = [
        [0, 1, 0, -1, 2, 0, -1, 0, 1, 1, 1, -1, 0, 0, 0, 0],
        [0, 1, 0, -2, 1, 0, -2, 0, 1, 1, -2, -2, 1, -1, -1, 1],
    ];
    let mut allhex = [[[[32700isize; 8]; 2]; 3]; 3];
    let (mut sgrow, mut sgcol) = (0isize, 0isize);
    for row in 0..3isize {
        for col in 0..3isize {
            let mut ng = 0;
            for d in (0..10).step_by(2) {
                let g = (fcol(pattern, row, col) == 1) as usize;
                if fcol(pattern, row + ORTH[d], col + ORTH[d + 2]) == 1 {
                    ng = 0;
                } else {
                    ng += 1;
                }
                if ng == 4 {
                    sgrow = row;
                    sgcol = col;
                }
                if ng == g + 1 {
                    for c in 0..8 {
                        let v = ORTH[d] * PATT[g][c * 2] + ORTH[d + 1] * PATT[g][c * 2 + 1];
                        let hh = ORTH[d + 2] * PATT[g][c * 2] + ORTH[d + 3] * PATT[g][c * 2 + 1];
                        let k = c ^ ((g * 2) & d);
                        allhex[row as usize][col as usize][0][k] = hh + v * wi;
                        allhex[row as usize][col as usize][1][k] = hh + v * TSI;
                    }
                }
            }
        }
    }
    if allhex
        .iter()
        .flatten()
        .flatten()
        .flatten()
        .any(|&v| v == 32700)
    {
        return None;
    }

    // The mosaic as LibRaw holds it: each site's own channel, the rest zero
    let mut img = vec![[0u16; 4]; h * w];
    for row in 0..hi {
        for col in 0..wi {
            let i = (row * wi + col) as usize;
            img[i][fcol(pattern, row, col)] = site[i];
        }
    }

    // Set green1 and green3 to the minimum and maximum allowed values (LibRaw's own walk, which
    // reuses a pixel's range for the pixel under it)
    let mut row = 2isize;
    while row < hi - 2 {
        let (mut min, mut max) = (0xffffu16, 0u16);
        let mut col = 2isize;
        while col < wi - 2 {
            if fcol(pattern, row, col) == 1 {
                min = 0xffff;
                max = 0;
                col += 1;
                continue;
            }
            let at = row * wi + col;
            let hex = &allhex[(row % 3) as usize][(col % 3) as usize][0];
            if max == 0 {
                for &o in &hex[..6] {
                    let val = img[(at + o) as usize][1];
                    min = min.min(val);
                    max = max.max(val);
                }
            }
            img[at as usize][1] = min;
            img[at as usize][3] = max;
            match (row - sgrow) % 3 {
                1 => {
                    if row < hi - 3 {
                        row += 1;
                        col -= 1;
                    }
                }
                2 => {
                    min = 0xffff;
                    max = 0;
                    col += 2;
                    if col < wi - 3 && row > 2 {
                        row -= 1;
                    }
                }
                _ => {}
            }
            col += 1;
        }
        row += 1;
    }

    // Pixels no tile reaches keep what LibRaw's image holds there
    for (o, p) in dst.as_chunks_mut::<3>().0.iter_mut().zip(&img) {
        o.copy_from_slice(&p[..3]);
    }

    let ndir = 4 << (passes > 1) as usize;
    let plan = Plan {
        img: &img,
        pat: pattern,
        allhex,
        sgrow,
        sgcol,
        h: hi,
        w: wi,
        passes,
        ndir,
        lab: Lab::new(rgb_cam),
    };
    let step = TSI - 16;
    let lefts: Vec<isize> = (0..)
        .map(|k| 3 + k * step)
        .take_while(|&l| l < wi - 19)
        .collect();
    let mut top = 3isize;
    while top < hi - 19 {
        // a band of tiles at a time: its blocks share rows, so they are copied in after the band
        let blocks: Vec<Block> = lefts
            .par_iter()
            .map_init(|| Scratch::new(ndir), |s, &left| tile(&plan, s, top, left))
            .collect();
        for b in blocks {
            for r in 0..b.rows {
                let o = ((b.row0 + r) * w + b.col0) * 3;
                for (c, p) in b.px[r * b.cols..(r + 1) * b.cols].iter().enumerate() {
                    dst[o + c * 3..o + c * 3 + 3].copy_from_slice(p);
                }
            }
        }
        top += step;
    }

    border_interpolate(site, h, w, pattern, 8, dst);
    Some(())
}

/// LibRaw's `border_interpolate`: each colour a border pixel lacks is the mean of that colour's
/// sites in its 3x3 neighbourhood.
fn border_interpolate(
    site: &[u16],
    h: usize,
    w: usize,
    pattern: &Pattern,
    border: usize,
    dst: &mut [u16],
) {
    for row in 0..h {
        let mut col = 0usize;
        while col < w {
            if col == border && row >= border && row < h - border {
                col = w - border;
            }
            let mut sum = [0u32; 8];
            for y in row.saturating_sub(1)..(row + 2).min(h) {
                for x in col.saturating_sub(1)..(col + 2).min(w) {
                    let f = fcol(pattern, y as isize, x as isize);
                    sum[f] += site[y * w + x] as u32;
                    sum[f + 4] += 1;
                }
            }
            let f = fcol(pattern, row as isize, col as isize);
            for c in 0..3 {
                if c != f && sum[c + 4] != 0 {
                    dst[(row * w + col) * 3 + c] = (sum[c] / sum[c + 4]) as u16;
                }
            }
            col += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The X-T5's layout (any X-Trans generation shares its 6x6 shape).
    const XT: Pattern = [
        [1, 1, 0, 1, 1, 2],
        [1, 1, 2, 1, 1, 0],
        [2, 0, 1, 0, 2, 1],
        [1, 1, 2, 1, 1, 0],
        [1, 1, 0, 1, 1, 2],
        [0, 2, 1, 2, 0, 1],
    ];
    const CAM: [[f32; 3]; 3] = [
        [1.256, -0.042, -0.214],
        [-0.150, 1.550, -0.400],
        [0.005, -0.362, 1.357],
    ];

    fn mosaic(h: usize, w: usize, f: impl Fn(usize, usize, usize) -> u16) -> Vec<u16> {
        (0..h * w)
            .map(|i| f(i / w, i % w, XT[(i / w) % 6][(i % w) % 6] as usize))
            .collect()
    }

    #[test]
    fn a_flat_colour_comes_back_exactly() {
        let (h, w) = (530, 600);
        let rgb = [9000u16, 21000, 5000];
        let site = mosaic(h, w, |_, _, c| rgb[c]);
        let mut out = vec![0u16; h * w * 3];
        markesteijn(&site, h, w, &XT, &CAM, 3, &mut out).unwrap();
        // the outermost ring: a corner's 2x2 can hold no red or blue site, which LibRaw leaves unset too
        let bad: Vec<(usize, usize, [u16; 3])> = out
            .as_chunks::<3>()
            .0
            .iter()
            .enumerate()
            .filter(|(i, p)| {
                (1..h - 1).contains(&(i / w)) && (1..w - 1).contains(&(i % w)) && **p != rgb
            })
            .map(|(i, p)| (i / w, i % w, *p))
            .collect();
        assert!(
            bad.is_empty(),
            "{} wrong, first {:?}",
            bad.len(),
            &bad[..bad.len().min(4)]
        );
    }

    #[test]
    fn the_result_never_depends_on_the_core_count() {
        let (h, w) = (700, 1100); // two bands of three tiles
        let site = mosaic(h, w, |r, c, ch| {
            ((r * 37 + c * 91 + ch * 5000) % 60000) as u16
        });
        let run = |threads: usize| {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            let mut out = vec![0u16; h * w * 3];
            pool.install(|| markesteijn(&site, h, w, &XT, &CAM, 3, &mut out))
                .unwrap();
            out
        };
        assert_eq!(run(1), run(6));
    }

    #[test]
    fn sites_keep_their_own_value() {
        let (h, w) = (540, 560);
        let site = mosaic(h, w, |r, c, ch| {
            ((r * 131 + c * 17 + ch * 7001) % 50000) as u16
        });
        let mut out = vec![0u16; h * w * 3];
        markesteijn(&site, h, w, &XT, &CAM, 1, &mut out).unwrap();
        for i in 0..h * w {
            assert_eq!(out[i * 3 + XT[(i / w) % 6][(i % w) % 6] as usize], site[i]);
        }
    }

    #[test]
    fn refuses_what_it_cannot_demosaic() {
        let mut out = vec![0u16; 100 * 100 * 3];
        assert!(markesteijn(&[0; 100 * 100], 100, 100, &XT, &CAM, 3, &mut out).is_none()); // smaller than a tile
        let bayer: Pattern =
            std::array::from_fn(|r| std::array::from_fn(|c| [[0, 1], [1, 2]][r % 2][c % 2]));
        let mut out = vec![0u16; 600 * 600 * 3];
        assert!(markesteijn(&vec![0; 600 * 600], 600, 600, &bayer, &CAM, 3, &mut out).is_none());
        assert!(markesteijn(&vec![0; 600 * 600], 600, 600, &XT, &CAM, 2, &mut out).is_none());
    }
}
