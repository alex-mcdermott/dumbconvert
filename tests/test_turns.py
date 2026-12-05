"""Suggest Turns: which way is up, guessed from clear sky, and turned only when the person says so."""

import shutil
import unittest

import numpy as np
import tifffile
from PySide6.QtWidgets import QLabel

import support
from support import TMP, app, close, close_all, engine, idle, landscape, pump, scene, window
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


class OfferTurnsTest(unittest.TestCase):
    """Suggest Turns offered by itself for a roll you add (a setting, on unless turned off): once its
    thumbnails are in, only when something looks sideways, one dialog at a time, nothing turned until
    accepted, and never for a session brought back."""

    @classmethod
    def setUpClass(cls):
        SuggestTurnsTest.setUpClass()
        cls.folder = SuggestTurnsTest.folder
        cls.second = TMP / "rolls" / "Sky roll 2"
        if not cls.second.exists():
            shutil.copytree(cls.folder, cls.second)

    def setUp(self):
        self.win = None
        self.opened = []                              # (roll, offered, thumbnails all in, another dialog open)
        real, test = app.SuggestTurnsDialog, self

        class Watched(real):
            def __init__(self, parent, roll, found, offered=False):
                g = next(g for g in parent.groups if g.name == roll)
                ready = all((p.ok or p.failed) and p not in parent._thumb_busy and p not in parent._dirty_thumbs
                            for p in g.photos)
                other = parent._turns_dialog is not None and parent._turns_dialog.isVisible()
                test.opened.append((roll, offered, ready, other))
                super().__init__(parent, roll, found, offered)
        app.SuggestTurnsDialog = Watched
        self.addCleanup(setattr, app, "SuggestTurnsDialog", real)
        app.set_pref("suggest_turns_new", True)
        self.addCleanup(app.set_pref, "suggest_turns_new", False)

    def tearDown(self):
        if self.win is not None:
            close(self.win)
        close_all()

    def offered(self, win, besides=None, seconds=30.0):
        for _ in range(int(seconds / 0.05)):
            pump(0.05)
            dlg = win._turns_dialog
            if dlg is not None and dlg is not besides and dlg.isVisible():
                return dlg
        return None

    @staticmethod
    def rotations(win) -> list:
        return [[p.settings.rotation for p in g.photos] for g in win.groups]

    def test_offered_once_the_thumbnails_are_in(self):
        self.assertTrue(app.PREF_DEFAULTS["suggest_turns_new"], "on unless turned off")
        win = self.win = window()
        win.add_rolls([self.folder])
        dlg = self.offered(win)
        self.assertIsNotNone(dlg, "Suggest Turns was not offered for a roll with sideways frames")
        self.assertEqual(self.opened, [("Sky roll", True, True, False)], "offered before the thumbnails were in")
        photos = win.groups[0].photos
        self.assertEqual(sorted(photos.index(p) + 1 for p, _, _ in dlg.rows), [2, 3, 4, 6])
        self.assertIn("Settings", " ".join(lab.text() for lab in dlg.findChildren(QLabel)))
        idle(win)
        self.assertEqual(self.rotations(win), [[0] * 7], "a frame turned before the suggestion was accepted")
        dlg.go.click()
        idle(win)
        self.assertEqual(self.rotations(win), [[0, 3, 1, 2, 0, 3, 0]])
        pump(1.0)
        idle(win)
        self.assertEqual(len(self.opened), 1, "offered more than once")

    def test_off_in_settings(self):
        app.set_pref("suggest_turns_new", False)
        win = self.win = window()
        self.assertFalse(win.pref_suggest_turns.isChecked())
        win.add_rolls([self.folder])
        idle(win)
        pump(1.5)
        idle(win)
        self.assertEqual(self.opened, [])
        win.pref_suggest_turns.setChecked(True)       # the switch in Settings is the setting
        self.assertTrue(app.pref("suggest_turns_new"))

    def test_two_rolls_one_dialog_at_a_time(self):
        win = self.win = window()
        win.add_rolls([self.folder, self.second])
        first = self.offered(win)
        self.assertIsNotNone(first)
        pump(1.5)
        self.assertEqual(len(self.opened), 1, "a second dialog opened over the first")
        first.reject()
        second = self.offered(win, besides=first)
        self.assertIsNotNone(second, "the second roll was not offered after the first")
        self.assertEqual(sorted(roll for roll, *_ in self.opened), ["Sky roll", "Sky roll 2"])
        self.assertFalse(any(other for *_, other in self.opened), "two Suggest Turns dialogs at once")
        second.reject()
        idle(win)
        self.assertEqual(self.rotations(win), [[0] * 7, [0] * 7], "Cancel turned frames")

    def test_not_for_a_restored_session(self):
        app.set_pref("suggest_turns_new", False)
        before = window()
        before.add_rolls([self.folder])
        idle(before)
        data = before._session()
        close(before)
        app.set_pref("suggest_turns_new", True)
        win = self.win = window()
        win.restore_session(data)
        idle(win)
        pump(1.5)
        idle(win)
        self.assertEqual(len(win.groups[0].photos), 7)
        self.assertEqual(self.opened, [], "offered for a roll brought back from a session")


if __name__ == "__main__":
    unittest.main()
