"""Pro toolbar measurements (simpleneg/pro.py): histogram, clipping, colour samplers, colour mask."""

import unittest

import numpy as np

import support  # noqa: F401  (a QApplication for the QImage and QPixmap calls)
from simpleneg import pro


class MeasureTest(unittest.TestCase):
    def test_the_histogram_counts_each_channel(self):
        rgb = np.zeros((10, 10, 3), np.uint8)
        rgb[..., 0], rgb[:5, :, 1], rgb[..., 2] = 200, 50, 255
        c = pro.histogram(rgb)
        self.assertEqual(c.shape, (3, 256))
        self.assertEqual(c[0, 200], 100)
        self.assertEqual((c[1, 50], c[1, 0]), (50, 50))
        self.assertEqual(c[2, 255], 100)

    def test_clipping_is_marked_only_above_a_trace(self):
        rgb = np.full((100, 100, 3), 128, np.uint8)
        self.assertEqual(pro.clipped(rgb), (False, False))
        rgb[0, 0] = 255                              # one pixel in 10 000: noise, not clipping
        self.assertEqual(pro.clipped(rgb), (False, False))
        rgb[:10, :, 0] = 255                         # one channel is enough
        rgb[-10:] = 0
        self.assertEqual(pro.clipped(rgb), (True, True))

    def test_the_mask_shares_its_work_between_bands(self):
        rgb = np.random.default_rng(5).integers(0, 256, (40, 60, 3), dtype=np.uint8)
        base = pro.MaskBase(rgb)
        for band in range(8):
            np.testing.assert_array_equal(base.mask(band), pro.colour_mask(rgb, band))
        total = sum(base.weight(b) for b in range(8))
        self.assertLessEqual(float(total.max()), 1.0001, "a pixel belongs to more than all of the bands")

    def test_the_overlay_paints_clipped_highlights_red_and_shadows_blue(self):
        rgb = np.full((4, 4, 3), 128, np.uint8)
        rgb[0, 0] = (255, 120, 120)
        rgb[3, 3] = (0, 0, 0)
        img = pro.clipping_overlay(rgb)
        self.assertEqual(img.pixelColor(0, 0).getRgb(), pro.HIGH_RGBA)
        self.assertEqual(img.pixelColor(3, 3).getRgb(), pro.LOW_RGBA)
        self.assertEqual(img.pixelColor(1, 1).alpha(), 0)

    def test_a_sampler_averages_a_small_patch(self):
        rgb = np.zeros((100, 100, 3), np.uint8)
        rgb[40:61, 40:61] = (180, 90, 30)
        self.assertEqual(pro.sample(rgb, 0.5, 0.5), (180, 90, 30))
        self.assertEqual(pro.sample(rgb, 0.0, 0.0), (0, 0, 0))
        self.assertEqual(pro.sample(rgb, 1.0, 1.0), (0, 0, 0))   # the far edge stays inside the picture

    def test_the_mask_keeps_one_band_and_greys_the_rest(self):
        rgb = np.zeros((2, 3, 3), np.uint8)
        rgb[0] = ((220, 40, 40), (40, 80, 220), (128, 128, 128))     # red, blue, grey
        rgb[1] = ((235, 140, 40), (60, 170, 70), (200, 60, 150))     # orange, green, magenta
        out = pro.colour_mask(rgb, 0)                                # Red
        self.assertEqual(tuple(out[0, 0]), tuple(rgb[0, 0]), "the red pixel lost colour")
        for y, x in ((0, 1), (1, 1), (0, 2)):
            self.assertLessEqual(int(out[y, x].max()) - int(out[y, x].min()), 1, f"pixel {y, x} kept its colour")
        self.assertGreater(pro.band_weight(rgb, 5)[0, 1], 0.95)      # blue is nearly all Blue
        self.assertEqual(pro.band_weight(rgb, 5)[0, 2], 0.0)         # a grey is in no band

    def test_band_at_matches_the_mixer_dropper(self):
        from simpleneg import engine
        rgb = np.full((20, 20, 3), (60, 170, 70), np.uint8)
        self.assertEqual(pro.band_at(rgb, 0.5, 0.5), engine.mixer_band((60, 170, 70)))
        self.assertIsNone(pro.band_at(np.full((20, 20, 3), 128, np.uint8), 0.5, 0.5))

    def test_a_pixmap_reads_back_as_the_same_pixels(self):
        rgb = np.random.default_rng(3).integers(0, 256, (31, 47, 3), dtype=np.uint8)   # an odd width pads each line
        from simpleneg.app import to_pixmap
        np.testing.assert_array_equal(pro.pixels(to_pixmap(rgb)), rgb)


if __name__ == "__main__":
    unittest.main()
