"""Suggest Turns: which way is up, guessed from clear sky, and turned only when the person says so."""

import unittest

import numpy as np
import tifffile
from PySide6.QtWidgets import QLabel

import support
from support import TMP, close, close_all, engine, idle, landscape, pump, scene, window
from simpleneg import upright


def shown(pic: np.ndarray, k: int = 0) -> np.ndarray:
    """A positive (0..1) as the app shows it: 8-bit sRGB, turned `k` quarter turns counter-clockwise."""
    return np.ascontiguousarray(np.rot90((np.clip(pic, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8), k))


def ground(h: int, w: int) -> np.ndarray:
    return landscape(h, w, sky=0.0)


class SkyDetectorTest(unittest.TestCase):
    """The side with clear sky goes up; anything less clear gets no suggestion."""

    def test_an_upright_frame_needs_no_turn(self):
        self.assertIsNone(upright.suggest_turn(shown(landscape(160, 240))))

    def test_sideways_and_upside_down_frames_get_the_turn_back(self):
        pic = landscape(160, 240)
        for k in (1, 2, 3):
            got = upright.suggest_turn(shown(pic, k))
            self.assertIsNotNone(got, f"turned {k}")
            self.assertEqual(got[0], (4 - k) % 4, f"turned {k}")
            self.assertGreater(got[1], 0.5)
            self.assertIsNone(upright.suggest_turn(np.rot90(shown(pic, k), got[0])), "the turn should make it upright")

    def test_the_same_answer_at_any_size(self):
        for h, w in ((80, 120), (1067, 1600)):
            self.assertEqual(upright.suggest_turn(shown(landscape(h, w), 1))[0], 3, f"{w} x {h}")

    def test_no_sky_no_suggestion(self):
        for pic in (scene(160, 240), ground(160, 240)):
            for k in range(4):
                self.assertIsNone(upright.suggest_turn(shown(pic, k)))

    def test_sky_on_opposite_sides_is_no_answer(self):
        # a lake mirroring the sky: blue above and below
        pic = landscape(160, 240)
        pic[-50:] = pic[:50][::-1]
        for k in range(4):
            self.assertIsNone(upright.suggest_turn(shown(pic, k)))

    def test_a_corner_of_sky_is_no_answer(self):
        pic = landscape(160, 240)
        pic[:, -80:] = pic[:1, -80:]                   # sky along the top and down the right side
        for k in range(4):
            self.assertIsNone(upright.suggest_turn(shown(pic, k)))

    def test_a_pool_is_not_sky(self):
        # turquoise water is smooth and bright too, but greener than any sky
        pic = ground(160, 240)
        pic[:60] = (0.12, 0.62, 0.55)
        for k in range(4):
            self.assertIsNone(upright.suggest_turn(shown(pic, k)))

    def test_a_patch_of_sky_is_no_answer(self):
        # sky along 40 % of one side (between two buildings, say): not enough to say that side is up
        pic = ground(160, 240)
        pic[:60, 72:168] = landscape(60, 96, sky=1.0)
        for k in range(4):
            self.assertIsNone(upright.suggest_turn(shown(pic, k)))
        pic[:60, 24:216] = landscape(60, 192, sky=1.0)      # along 80 % of it: that is sky above
        self.assertEqual(upright.suggest_turn(shown(pic, 1))[0], 3)


def sky_negative(path, k: int):
    """A test negative of a landscape whose picture is turned `k` quarter turns counter-clockwise."""
    turned = lambda h, w: np.rot90(landscape(*((h, w) if k % 2 == 0 else (w, h))), k)  # noqa: E731
    return support.negative(path, size=(800, 1200), dust=False, picture=turned)


class SuggestTurnsTest(unittest.TestCase):
    """Suggest Turns on a roll: sideways and upside-down frames are offered, each shown turned; only the
    ticked ones turn, through Rotate's own setting (so Undo works); Cancel changes nothing."""

    @classmethod
    def setUpClass(cls):
        folder = TMP / "rolls" / "Sky roll"
        if not folder.exists():
            for i, k in enumerate((0, 1, 3, 2, None, 1, 1)):
                path = folder / f"frame{i + 1:02d}.tif"
                if k is None:                          # 5: no sky at all
                    support.negative(path, size=(800, 1200), dust=False)
                else:
                    sky_negative(path, k)
            # 7: the file itself says to show it upside down (sky right): someone decided already
            last = folder / "frame07.tif"
            tifffile.imwrite(last, tifffile.imread(last), photometric="rgb", extratags=[(274, "H", 1, 3, True)])
        cls.folder = folder

    def tearDown(self):
        close(self.win)
        close_all()

    def suggest(self):
        win = self.win
        win._turns_dialog = None
        win.suggest_turns(win.groups[0])
        for _ in range(600):
            pump(0.05)
            if win._turns_dialog is not None and win._turns_dialog.isVisible():
                return win._turns_dialog
        self.fail("Suggest Turns never asked")

    def rows(self, dlg) -> dict:
        """Frame number (1 = first) -> (tick box, turn box)."""
        photos = self.win.groups[0].photos
        return {photos.index(p) + 1: (tick, turn) for p, tick, turn in dlg.rows}

    def test_suggest_then_turn_the_ticked_frames(self):
        win = self.win = window()
        win.add_rolls([self.folder])
        idle(win)
        photos = win.groups[0].photos
        self.assertEqual(len(photos), 7)
        win.go_to_frame(5)                            # 6: already turned by hand
        win.rotate(-1)
        win.go_to_frame(2)                            # 3: mirrored by hand (its sky now shows on the left)
        win.mirror()
        win.go_to_frame(0)
        idle(win)

        dlg = self.suggest()
        rows = self.rows(dlg)
        self.assertEqual(sorted(rows), [2, 3, 4], "upright, sky-less and already turned frames are left out")
        self.assertEqual({n: turn.currentData() for n, (_, turn) in rows.items()}, {2: 3, 3: 3, 4: 2})
        self.assertTrue(all(tick.isChecked() for tick, _ in rows.values()), "every suggestion starts ticked")
        self.assertEqual(dlg.go.text(), "Turn 3 Frames")
        # each frame is shown turned the suggested way: the sideways ones as portraits
        pictures = [lab.pixmap() for lab in dlg.findChildren(QLabel) if lab.pixmap() and not lab.pixmap().isNull()]
        self.assertEqual(sum(p.height() > p.width() for p in pictures), 2)

        rows[2][0].setChecked(False)                  # right as it is, says the person
        self.assertEqual(dlg.go.text(), "Turn 2 Frames")
        rows[4][1].setCurrentIndex(rows[4][1].findData(1))   # and frame 4 wants a turn left instead
        dlg.go.click()
        idle(win)
        rot = lambda: [p.settings.rotation for p in photos]  # noqa: E731
        # 3 is mirrored: Rotate turns the scan before Mirror flips it, so its scan turns the other way
        self.assertEqual(rot(), [0, 0, 1, 1, 0, 3, 0])
        self.assertTrue(photos[2].settings.mirror)
        thumb = engine.thumbnail(photos[2].path, photos[2].settings, 240).astype(float) / 255
        top, bottom = thumb[30:60, 30:-30], thumb[-60:-30, 30:-30]
        self.assertGreater((top[..., 2] - top[..., 0]).mean(), 0.2, "frame 3 should now have its sky on top")
        self.assertLess((bottom[..., 2] - bottom[..., 0]).mean(), 0.05)

        win.undo()                                    # one step turns them all back
        idle(win)
        self.assertEqual(rot(), [0, 0, 0, 0, 0, 3, 0])
        win.redo()
        idle(win)
        self.assertEqual(rot(), [0, 0, 1, 1, 0, 3, 0])
        win.undo()
        idle(win)

        dlg = self.suggest()                          # Cancel changes nothing
        self.assertEqual(sorted(self.rows(dlg)), [2, 3, 4])
        dlg.reject()
        idle(win)
        self.assertEqual(rot(), [0, 0, 0, 0, 0, 3, 0])

        dlg = self.suggest()                          # all of them this time
        dlg.go.click()
        idle(win)
        self.assertEqual(rot(), [0, 3, 1, 2, 0, 3, 0])
        dlg = self.suggest()                          # and then there is nothing left to suggest
        self.assertEqual(dlg.rows, [])
        self.assertIn("No turns to suggest", " ".join(lab.text() for lab in dlg.findChildren(QLabel)))
        dlg.reject()


if __name__ == "__main__":
    unittest.main()
