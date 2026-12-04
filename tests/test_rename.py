"""Rename Scans: new names for the scan files on disk (rename.py), the file name tokens and presets
(engine.file_name), and the window following the renamed frames (MainWindow.rename_scans)."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import support
from support import app, close, close_all, engine, idle, negative, window

from simpleneg import rename


def files(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*") if p.is_file())


class TempFolderCase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rename-", dir=support.TMP))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def make(self, *names: str) -> list[Path]:
        """Small files whose content is their own name, to tell them apart after renaming."""
        out = []
        for n in names:
            p = self.dir / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(n)
            out.append(p)
        return out


class FileNameTest(unittest.TestCase):
    """The tokens of the file name pattern (Export and Rename Scans)."""

    T = {"name": "DSCF1234", "roll": "KodakGold200-Roll7", "roll_number": "7", "film": "Kodak Gold 200",
         "format": "35mm", "iso": "200", "frame": 12, "n": 12, "camera": "X-T5", "lens": "", "date": "2024-06-21"}

    def test_frame_keeps_two_digits_and_takes_a_width(self):
        f = engine.file_name
        self.assertEqual(f("{roll}_{frame}", {"roll": "R", "frame": "01"}), "R_01", "old callers pass text")
        self.assertEqual(f("{frame}", {"frame": 3}), "03")
        self.assertEqual(f("{n}", {"n": 3}), "3")
        self.assertEqual(f("{frame:3}", {"frame": 3}), "003")
        self.assertEqual(f("{n:2}", {"n": 3}), "03")

    def test_the_users_convention(self):
        name = engine.file_name(engine.NAME_PRESETS["Film - Format - Roll - Frame"], self.T)
        self.assertEqual(name, "Kodak Gold 200 - 35mm - Roll 7 - 12")

    def test_unknown_or_half_typed_tokens_are_harmless(self):
        f = engine.file_name
        self.assertEqual(f("{roll_number}-{nope}", self.T), "7")
        self.assertEqual(f("{roll", self.T), "roll")
        self.assertEqual(f("{frame:>3}", self.T), "12")
        self.assertEqual(f("{film}: {date}", self.T), "Kodak Gold 200- 2024-06-21")

    def test_an_empty_token_leaves_no_double_dash(self):
        self.assertEqual(engine.file_name("{film} - {lens} - {n}", self.T), "Kodak Gold 200 - 12")

    def test_roll_number_and_format_from_names(self):
        self.assertEqual(engine.roll_number("KodakGold200-Roll7"), "7")
        self.assertEqual(engine.roll_number("Harman Phoenix 200 - 120 - Roll 2 - 3"), "2")
        self.assertEqual(engine.roll_number("DSCF1234"), "")
        self.assertEqual(engine.film_format("Harman Phoenix 200 - 120 - Roll 2 - 3"), "120")
        self.assertEqual(engine.film_format("KodakGold200-Roll7", "Kodak Gold 200 - 35mm - Roll 7 - 12"), "35mm")
        self.assertEqual(engine.film_format("DSCF1201"), "")
        self.assertEqual(engine.film_format("DSCF1201", stock={"format": "35mm"}), "35mm")


class RenameFilesTest(TempFolderCase):
    def test_sidecars_move_with_their_scan(self):
        scan, *_ = self.make("DSCF0001.RAF", "DSCF0001.xmp", "DSCF0001.RAF.xmp", "DSCF0001.pp3", "DSCF0001.RAF.dop",
                             "CaptureOne/Settings153/DSCF0001.RAF.cos", "DSCF0002.xmp", "DSCF00011.xmp")
        rows = rename.plan([(scan, "Gold - 1")])
        self.assertEqual(rows[0].problem, "")
        self.assertEqual(len(rows[0].sidecars), 5)
        rename.rename(rows[0].moves())
        self.assertEqual(files(self.dir), sorted([
            "CaptureOne/Settings153/Gold - 1.RAF.cos", "DSCF0002.xmp", "DSCF00011.xmp", "Gold - 1.RAF",
            "Gold - 1.RAF.dop", "Gold - 1.RAF.xmp", "Gold - 1.pp3", "Gold - 1.xmp"]))
        self.assertEqual((self.dir / "Gold - 1.RAF").read_text(), "DSCF0001.RAF", "the content changed")

    def test_two_scans_swap_names(self):
        a, b = self.make("a.tif", "b.tif")
        rows = rename.plan([(a, "b"), (b, "a")])
        self.assertEqual([r.problem for r in rows], ["", ""])
        rename.rename([m for r in rows for m in r.moves()])
        self.assertEqual((self.dir / "a.tif").read_text(), "b.tif")
        self.assertEqual((self.dir / "b.tif").read_text(), "a.tif")
        self.assertEqual(files(self.dir), ["a.tif", "b.tif"], "a temporary file was left behind")

    def test_a_change_of_case_only(self):
        a, side = self.make("frame.tif", "frame.xmp")
        rows = rename.plan([(a, "FRAME")])
        self.assertEqual(rows[0].problem, "")
        rename.rename(rows[0].moves())
        self.assertEqual(sorted(os.listdir(self.dir)), ["FRAME.tif", "FRAME.xmp"])

    def test_conflicts_and_invalid_names_are_found(self):
        a, b, c, _other = self.make("a.tif", "b.tif", "c.tif", "taken.tif")
        rows = rename.plan([(a, "same"), (b, "SAME"), (c, "taken")])
        self.assertIn("Another frame", rows[0].problem)
        self.assertIn("Another frame", rows[1].problem, "names that differ only in case are one file on Windows")
        self.assertIn("already there", rows[2].problem)
        self.assertIn("Windows keeps", rename.plan([(a, "con")])[0].problem)
        self.assertIn("character", rename.plan([(a, "a	b")])[0].problem)
        # a frame that keeps its name still holds it
        self.assertIn("Another frame", rename.plan([(a, "b"), (b, "b")])[0].problem)
        # a sidecar that would land on another file
        self.make("a.xmp", "new.xmp")
        self.assertIn("sidecar", rename.plan([(a, "new")])[0].problem)

    def test_a_failure_halfway_puts_everything_back(self):
        names = ["1.tif", "1.xmp", "2.tif", "3.tif"]
        a, _, b, c = self.make(*names)
        rows = rename.plan([(a, "x1"), (b, "x2"), (c, "x3")])
        moves = [m for r in rows for m in r.moves()]
        real, calls = rename._move, []

        def flaky(src, dst):
            calls.append(src)
            if len(calls) == 6:                       # in the second step, after one file got its new name
                raise PermissionError("the file is open in another program")
            real(src, dst)
        rename._move = flaky
        try:
            with self.assertRaises(rename.RenameError) as ctx:
                rename.rename(moves)
        finally:
            rename._move = real
        self.assertEqual(ctx.exception.not_undone, [])
        self.assertIn("open in another program", str(ctx.exception))
        self.assertEqual(files(self.dir), sorted(names))
        for n in names:
            self.assertEqual((self.dir / n).read_text(), n)

    @unittest.skipUnless(sys.platform == "win32", "only Windows refuses to rename an open file")
    def test_an_open_file_stops_the_batch_and_nothing_is_renamed(self):
        a, b, c = self.make("a.tif", "b.tif", "c.tif")
        rows = rename.plan([(a, "x"), (b, "y"), (c, "z")])
        with open(b, "rb"):                           # another program has it open
            with self.assertRaises(rename.RenameError):
                rename.rename([m for r in rows for m in r.moves()])
        self.assertEqual(files(self.dir), ["a.tif", "b.tif", "c.tif"])

    def test_never_writes_over_a_file_that_appeared_meanwhile(self):
        (a,) = self.make("a.tif")
        rows = rename.plan([(a, "b")])
        self.make("b.tif")                            # another program made it after the check
        with self.assertRaises(rename.RenameError):
            rename.rename(rows[0].moves())
        self.assertEqual((self.dir / "b.tif").read_text(), "b.tif")
        self.assertEqual((self.dir / "a.tif").read_text(), "a.tif")

    def test_undo_moves_and_its_check(self):
        a, b = self.make("a.tif", "b.tif")
        moves = [(a, self.dir / "c.tif"), (b, a)]
        rename.rename(moves)
        self.assertEqual(rename.check(moves), "")
        rename.rename(rename.undo_moves(moves))
        self.assertEqual((self.dir / "a.tif").read_text(), "a.tif")
        self.assertEqual((self.dir / "b.tif").read_text(), "b.tif")
        rename.rename(moves)
        (self.dir / "c.tif").unlink()
        self.assertIn("no longer there", rename.check(moves))


class RenameInWindowTest(unittest.TestCase):
    """The window follows renamed scans: same adjustments, history and EXIF, a session and recovery
    file that name the new files, and Undo Rename."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rename-roll-", dir=support.TMP)) / "KodakGold200-Roll7"
        for i in range(3):
            negative(self.dir / f"DSCF{i + 1:04d}.tif", size=(400, 600), exposure=0.8 + 0.15 * i)
        (self.dir / "DSCF0002.xmp").write_text("sidecar")
        for name in ("session.json", "recovery.json", "last_rename.json"):
            (support.TMP / name).unlink(missing_ok=True)
        app.set_pref("rename", "")                    # the user's convention comes first
        self.win = window()
        self.win.add_rolls([self.dir])
        idle(self.win)
        self.g = self.win.groups[0]
        self.g.stock_id = "film-gold-200"

    def tearDown(self):
        close(self.win)
        close_all()
        shutil.rmtree(self.dir.parent, True)
        for name in ("session.json", "recovery.json", "last_rename.json"):
            (support.TMP / name).unlink(missing_ok=True)

    def dialog(self, pattern=None, start=None, roll=False, photos=None):
        """Open Rename Scans and press Rename (or keep it open: return the dialog's rows)."""
        seen = {}

        def press(dlg):
            if pattern is not None:
                dlg.pattern.setText(pattern)
            if start is not None:
                dlg.start.setValue(start)
            dlg.rename_roll.setChecked(roll)
            seen["dlg"], seen["rows"] = dlg, dlg.rows()
            seen["enabled"] = dlg.go.isEnabled()
            return 1 if dlg.go.isEnabled() else 0
        real = app.RenameScansDialog.exec
        app.RenameScansDialog.exec = press
        try:
            self.win.open_rename_scans(photos)
        finally:
            app.RenameScansDialog.exec = real
        idle(self.win)
        return seen

    def test_renaming_the_roll_keeps_every_frame_and_its_work(self):
        win, g = self.win, self.g
        second = g.photos[1]
        second.settings.density = 1.15
        second.history.append(second.settings.copy())
        second.hindex = len(second.history) - 1
        second.exif["lens_model"] = "Sigma 50mm f/2.8 DG Macro"
        history = list(second.history)
        win.save_session()
        seen = self.dialog(roll=True)
        self.assertTrue(seen["enabled"], [r.problem for r in seen["rows"]])
        self.assertEqual(files(self.dir), ["Kodak Gold 200 - 35mm - Roll 7 - 1.tif", "Kodak Gold 200 - 35mm - Roll 7 - 2.tif",
                                           "Kodak Gold 200 - 35mm - Roll 7 - 2.xmp", "Kodak Gold 200 - 35mm - Roll 7 - 3.tif"])
        self.assertEqual(g.name, "Kodak Gold 200 - 35mm - Roll 7")
        self.assertEqual(second.path.name, "Kodak Gold 200 - 35mm - Roll 7 - 2.tif")
        self.assertEqual(second.settings.density, 1.15)
        self.assertEqual(second.history, history)
        self.assertEqual(second.exif["lens_model"], "Sigma 50mm f/2.8 DG Macro")
        # the recovery file and the saved session name the new files
        for name in ("recovery.json", "session.json"):
            data = json.loads((support.TMP / name).read_text())
            paths = [ph["path"] for gd in data["groups"] for ph in gd["photos"]]
            self.assertEqual(paths, [str(p.path) for p in g.photos], name)
        # and the next start opens them, with their adjustments
        fresh = window()
        fresh.offer_restore(ask=lambda text, detail: True)
        idle(fresh)
        self.assertEqual([p.path for p in fresh.all_photos()], [p.path for p in g.photos])
        self.assertAlmostEqual(fresh.all_photos()[1].settings.density, 1.15)
        self.assertEqual(fresh.all_photos()[1].exif.get("lens_model"), "Sigma 50mm f/2.8 DG Macro")
        close(fresh)

    def test_an_open_catalog_follows_the_new_names(self):
        win, g = self.win, self.g
        catalog = self.dir.parent / "Film.dumbconvert"
        self.assertTrue(win.save_catalog(catalog))
        self.dialog(pattern="{roll_number}-{frame:3}")
        raw = json.loads(catalog.read_text(encoding="utf-8"))
        self.assertEqual([ph["path"]["rel"] for gd in raw["groups"] for ph in gd["photos"]],
                         ["KodakGold200-Roll7/7-001.tif", "KodakGold200-Roll7/7-002.tif", "KodakGold200-Roll7/7-003.tif"])
        self.assertEqual([ph["path"] for gd in app.read_catalog(catalog)["groups"] for ph in gd["photos"]],
                         [str(p.path) for p in g.photos])
        self.assertFalse(win.session_dirty(), "a saved catalog became unsaved by the rename")

    def test_undo_rename_names_them_back(self):
        win, g = self.win, self.g
        before = [p.path for p in g.photos]
        self.dialog(pattern="{roll_number}-{frame:3}", roll=True)
        self.assertEqual([p.path.name for p in g.photos], ["7-001.tif", "7-002.tif", "7-003.tif"])
        self.assertTrue(win._undo_rename_btn.isVisible())
        self.assertTrue(win.undo_rename())
        self.assertEqual([p.path for p in g.photos], before)
        self.assertEqual(g.name, "KodakGold200-Roll7")
        self.assertTrue((self.dir / "DSCF0002.xmp").exists(), "the sidecar was not named back")
        self.assertFalse(win._undo_rename_btn.isVisible())
        self.assertFalse(win.undo_rename(), "a second undo did something")

    def test_selected_frames_start_at_their_own_number_and_conflicts_stop_it(self):
        g = self.g
        seen = self.dialog(pattern="frame{n}", photos=[g.photos[1], g.photos[2]])
        self.assertEqual([r.new.name for r in seen["rows"]], ["frame2.tif", "frame3.tif"])
        # a name another scan of the roll already has: Rename stays off, nothing changes
        (self.dir / "taken-2.tif").write_text("x")
        seen = self.dialog(pattern="taken-{n}", photos=[g.photos[1]])
        self.assertFalse(seen["enabled"])
        self.assertIn("already there", seen["rows"][0].problem)
        self.assertEqual(g.photos[1].path.name, "frame2.tif")

    def test_a_failed_rename_changes_nothing(self):
        g = self.g
        before = [p.path for p in g.photos]
        real = rename._move
        calls = []

        def flaky(src, dst):
            calls.append(src)
            if len(calls) == 5:
                raise OSError("disk unplugged")
            real(src, dst)
        rename._move = flaky
        messages = []
        self.win._rename_message = lambda text, detail: messages.append(text)
        try:
            self.dialog(pattern="new {n}")
        finally:
            rename._move = real
        self.assertEqual(messages, ["The scans could not be renamed."])
        self.assertEqual([p.path for p in g.photos], before)
        self.assertEqual(files(self.dir), ["DSCF0001.tif", "DSCF0002.tif", "DSCF0002.xmp", "DSCF0003.tif"])

    def test_presets_fill_the_pattern(self):
        from PySide6.QtWidgets import QLineEdit
        edit = QLineEdit("{name}")
        box = app.name_presets(edit)
        self.assertEqual(box.currentText(), "Original name")
        box.setCurrentIndex(box.findText("Roll_Frame"))
        box.activated.emit(box.currentIndex())
        self.assertEqual(edit.text(), "{roll}_{frame}")
        edit.setText("{roll} {n}")
        self.assertEqual(box.currentText(), "Custom")


if __name__ == "__main__":
    unittest.main()
