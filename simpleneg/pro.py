"""Pro toolbar: what the strip above the photo measures and draws (histogram, clipping, colour
samplers, colour mask). Everything here reads the picture as shown; nothing changes the edit or the export."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

CLIP_HIGH, CLIP_LOW = 254, 1          # 8-bit values counted as clipped
CLIP_SHARE = 0.0005                   # the histogram's clipping marks light above this share of the picture
HIGH_RGBA = (255, 64, 64, 210)        # clipped highlights on the photo and on the histogram's mark
LOW_RGBA = (64, 128, 255, 210)        # clipped shadows
MAX_SAMPLERS = 4


def pixels(pix: QPixmap) -> np.ndarray:
    """The picture of a pixmap as an (h, w, 3) uint8 RGB array (a copy)."""
    return image_rgb(pix.toImage())


def image_rgb(img: QImage) -> np.ndarray:
    """A QImage as an (h, w, 3) uint8 RGB array (a copy); safe off the UI thread, unlike a QPixmap."""
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    raw = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes()).reshape(h, img.bytesPerLine())
    return raw[:, :w * 3].reshape(h, w, 3).copy()


def histogram(rgb: np.ndarray) -> np.ndarray:
    """(3, 256) pixel counts per channel."""
    return np.stack([np.bincount(np.ascontiguousarray(rgb[..., c]).ravel(), minlength=256)[:256]
                     for c in range(3)]).astype(np.float64)


def clipped_counts(counts: np.ndarray) -> tuple[bool, bool]:
    """(shadows, highlights) from a histogram: whether enough of some channel clips to mark it."""
    n = max(float(counts[0].sum()), 1.0)
    low = counts[:, :CLIP_LOW + 1].sum(axis=1).max() / n
    high = counts[:, CLIP_HIGH:].sum(axis=1).max() / n
    return bool(low > CLIP_SHARE), bool(high > CLIP_SHARE)


def clipped(rgb: np.ndarray) -> tuple[bool, bool]:
    return clipped_counts(histogram(rgb))


def _any_channel(rgb: np.ndarray, test) -> np.ndarray:
    return test(rgb[..., 0]) | test(rgb[..., 1]) | test(rgb[..., 2])      # per plane: far quicker than min/max over the last axis


def clipping_overlay(rgb: np.ndarray) -> QImage:
    """Clipped highlights in red and clipped shadows in blue (any channel), clear elsewhere."""
    h, w = rgb.shape[:2]
    out = np.zeros((h, w, 4), np.uint8)
    out[_any_channel(rgb, lambda c: c <= CLIP_LOW)] = LOW_RGBA
    out[_any_channel(rgb, lambda c: c >= CLIP_HIGH)] = HIGH_RGBA
    return QImage(out.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()


def sample(rgb: np.ndarray, x: float, y: float, radius: int = 2) -> tuple[int, int, int]:
    """The average colour of a small square around (x, y), 0..1 of the picture."""
    h, w = rgb.shape[:2]
    cx, cy = min(max(int(x * w), 0), w - 1), min(max(int(y * h), 0), h - 1)
    patch = rgb[max(cy - radius, 0):cy + radius + 1, max(cx - radius, 0):cx + radius + 1].reshape(-1, 3)
    r, g, b = (int(round(v)) for v in patch.mean(axis=0))
    return r, g, b


def _oklab_ab(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Oklab a and b of sRGB pixels (uint8), as engine.mixer_band reads a picked colour."""
    c = rgb.astype(np.float32) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                  [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)
    lms = np.cbrt(lin @ m.T)
    a = 1.9779984951 * lms[..., 0] - 2.4285922050 * lms[..., 1] + 0.4505937099 * lms[..., 2]
    b = 0.0259040371 * lms[..., 0] + 0.7827717662 * lms[..., 1] - 0.8086757660 * lms[..., 2]
    return a, b


class MaskBase:
    """What every band's mask of one picture shares, worked out once: each pixel's two neighbouring
    mixer bands, the ease between them, how far it is from grey, and its grey."""

    def __init__(self, rgb: np.ndarray):
        from negpy.features.lab.logic import _band_weights

        a, b = _oklab_ab(rgb)
        k0, k1, s = _band_weights(np.degrees(np.arctan2(b, a)))
        colourful = np.clip(np.hypot(a, b) / 0.04, 0.0, 1.0).astype(np.float32)
        self.k0, self.k1 = k0.astype(np.uint8), k1.astype(np.uint8)
        self.w0 = ((1.0 - s) * colourful).astype(np.float32)
        self.w1 = (s * colourful).astype(np.float32)
        self.rgb = rgb.astype(np.float32)
        self.luma = (0.2126 * self.rgb[..., 0] + 0.7152 * self.rgb[..., 1] + 0.0722 * self.rgb[..., 2])[..., None]

    def weight(self, band: int) -> np.ndarray:
        return np.where(self.k0 == band, self.w0, 0.0) + np.where(self.k1 == band, self.w1, 0.0)

    def mask(self, band: int) -> np.ndarray:
        w = self.weight(band)[..., None]
        return np.clip(self.luma + w * (self.rgb - self.luma) + 0.5, 0, 255).astype(np.uint8)


def band_weight(rgb: np.ndarray, band: int) -> np.ndarray:
    """How much each pixel belongs to a colour mixer band (0..1), weighed as NegPy's mixer weighs it:
    the two neighbouring bands eased into each other, fading out towards grey."""
    return MaskBase(rgb).weight(band).astype(np.float32)


def colour_mask(rgb: np.ndarray, band: int) -> np.ndarray:
    """The picture with everything outside one mixer band turned grey: what that band's sliders change."""
    return MaskBase(rgb).mask(band)


def band_at(rgb: np.ndarray, x: float, y: float) -> int | None:
    """The mixer band of a small spot (0..1 of the picture), or None on a grey."""
    from . import engine

    return engine.mixer_band(sample(rgb, x, y))


def rgb_image(rgb: np.ndarray) -> QImage:
    h, w = rgb.shape[:2]
    data = np.ascontiguousarray(rgb)
    return QImage(data.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class Histogram(QWidget):
    """The picture's RGB histogram, the channels added where they overlap, with a clipping mark at each end
    (a click on one shows Clipping)."""

    W, H = 150, 60
    ARROW_HIT = 16                    # the clickable width at each end

    clip_clicked = Signal()

    def __init__(self, colors: dict):
        super().__init__()
        self.colors = colors
        self.setFixedSize(self.W, self.H)
        self.setMouseTracking(True)
        self.counts: np.ndarray | None = None
        self.clip = (False, False)

    def set_pixels(self, rgb: np.ndarray | None):
        if rgb is None or rgb.size == 0:
            self.counts, self.clip = None, (False, False)
        else:
            self.counts = histogram(rgb)
            self.clip = clipped_counts(self.counts)
        self.update()

    def _on_arrow(self, x: float) -> bool:
        return x <= self.ARROW_HIT or x >= self.width() - self.ARROW_HIT

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.PointingHandCursor if self._on_arrow(e.position().x()) else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._on_arrow(e.position().x()):
            self.clip_clicked.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        plate = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)      # the toolbar plate's look
        fall = QLinearGradient(0, 0, 0, self.height())
        fall.setColorAt(0, QColor(self.colors["button_top"]))
        fall.setColorAt(1, QColor(self.colors["button"]))
        p.setPen(QPen(QColor(self.colors["edge_lo"]), 1))
        p.setBrush(fall)
        p.drawRoundedRect(plate, 6, 6)
        p.setPen(QPen(QColor(self.colors["edge_hi"]), 1))
        p.drawLine(QPointF(plate.left() + 6, plate.top()), QPointF(plate.right() - 6, plate.top()))
        well = plate.adjusted(3, 3, -3, -3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(well, 4, 4)
        mark = 5.0                                    # room for the clipping marks at the ends
        area = well.adjusted(mark + 3, 3, -(mark + 3), -3)
        if self.counts is not None:
            c = self.counts
            # the bins near the ends hold the film rebate and the bare light around an uncropped scan;
            # the curve's scale leaves them out (they run off the top) and the marks report clipping
            peak = float(c[:, 8:-8].max()) or 1.0
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            for ch, rgb in enumerate(((200, 60, 60), (60, 180, 80), (70, 110, 230))):
                v = np.clip(c[ch] / peak, 0.0, 1.0)
                path = QPainterPath(QPointF(area.left(), area.bottom()))
                for i, y in enumerate(v):
                    path.lineTo(area.left() + area.width() * i / 255.0, area.bottom() - area.height() * y)
                path.lineTo(area.right(), area.bottom())
                path.closeSubpath()
                p.setBrush(QColor(*rgb, 190))
                p.drawPath(path)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        for on, x, rgba in ((self.clip[0], well.left() + 3, LOW_RGBA), (self.clip[1], well.right() - 3 - mark, HIGH_RGBA)):
            p.setBrush(QColor(*rgba[:3]) if on else QColor(self.colors["faint"]))
            y = well.center().y()
            tip = x if x < well.center().x() else x + mark
            base = x + mark if x < well.center().x() else x
            p.drawPolygon([QPointF(tip, y), QPointF(base, y - mark / 1.4), QPointF(base, y + mark / 1.4)])
        p.end()


def paint_sampler(p: QPainter, at: QPointF, index: int, rgb: tuple[int, int, int] | None, faded: bool = False):
    """A sampler on the photo: a ring with its number, and its colour values beside it on a dark plate."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(0.4 if faded else 1.0)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(0, 0, 0, 170), 3))
    p.drawEllipse(at, 6, 6)
    p.setPen(QPen(QColor(255, 255, 255, 235), 1.3))
    p.drawEllipse(at, 6, 6)
    p.drawLine(QPointF(at.x() - 2, at.y()), QPointF(at.x() + 2, at.y()))
    p.drawLine(QPointF(at.x(), at.y() - 2), QPointF(at.x(), at.y() + 2))
    f = p.font()
    f.setPixelSize(11)
    p.setFont(f)
    text = f"{index + 1}   R {rgb[0]}   G {rgb[1]}   B {rgb[2]}" if rgb else f"{index + 1}"
    w = p.fontMetrics().horizontalAdvance(text) + 14
    box = QRectF(at.x() + 11, at.y() - 10, w, 20)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 175))
    p.drawRoundedRect(box, 4, 4)
    p.setPen(QColor(255, 255, 255, 230))
    p.drawText(box, Qt.AlignCenter, text)
    p.restore()
