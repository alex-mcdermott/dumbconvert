"""Dates and places from a geotagging app (simpleneg/geotag.py and the roll's menu).

The app itself is never started: its process is a stand-in, and what it would write (XMP sidecars,
EXIF in a JPEG or in a Fujifilm RAF) is made here in code, the way Geotagger writes it with exiftool.
"""

import io
import struct
import unittest
from pathlib import Path

import piexif
from PIL import Image

import support
from support import TMP, close, close_all, engine, idle, window

from simpleneg import exif_panel, geotag

D = TMP / "geotag"

# A sidecar as Geotagger writes it in film mode (exiftool's own layout: elements).
FILM_SIDECAR = """<?xpacket begin='\ufeff' id='W5M0MpCehiHzreSzNTczkc9d'?>
<x:xmpmeta xmlns:x='adobe:ns:meta/' x:xmptk='Image::ExifTool 13.33'>
<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>
 <rdf:Description rdf:about='' xmlns:exif='http://ns.adobe.com/exif/1.0/'>
  <exif:DateTimeOriginal>{date}</exif:DateTimeOriginal>
  <exif:GPSAltitude>25/2</exif:GPSAltitude>
  <exif:GPSAltitudeRef>0</exif:GPSAltitudeRef>
  <exif:GPSLatitude>33,51.408S</exif:GPSLatitude>
  <exif:GPSLongitude>151,12.918E</exif:GPSLongitude>
  <exif:GPSTimeStamp>2024-06-21T12:32:05Z</exif:GPSTimeStamp>
 </rdf:Description>
 <rdf:Description rdf:about='' xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/'>
  <photoshop:DateCreated>{date}</photoshop:DateCreated>
  <photoshop:SidecarForExtension>RAF</photoshop:SidecarForExtension>
 </rdf:Description>
</rdf:RDF>
</x:xmpmeta>
<?xpacket end='w'?>"""

# A sidecar as Lightroom writes it for a scan (attributes): the scan's own time and the scanning
# camera's GPS, copied from the raw. None of it is the film's.
LIGHTROOM_SIDECAR = """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
 <rdf:Description rdf:about="" xmlns:exif="http://ns.adobe.com/exif/1.0/" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"
  exif:DateTimeOriginal="2026-05-11T23:16:21.0+01:00" photoshop:DateCreated="2026-05-11T23:16:21.0+01:00"
  exif:GPSLatitude="51,14.29583333N" exif:GPSLongitude="0,34.52150000W" exif:GPSTimeStamp="2026-05-11T22:13:36Z"/>
</rdf:RDF></x:xmpmeta>"""

SCAN_TIME = b"2026:05:11 23:16:21"          # when the X-T5 photographed the negative
CAMERA_GPS = {1: b"N", 2: ((51, 1), (14, 1), (1775, 100)), 3: b"W", 4: ((0, 1), (34, 1), (3129, 100)),
              5: 0, 6: (4000, 100), 7: ((22, 1), (13, 1), (36, 1)), 29: b"2026:05:11"}


def exif(dto=SCAN_TIME, digitized=SCAN_TIME, offset=b"+01:00", gps=CAMERA_GPS) -> dict:
    e = {36867: dto, 36881: offset}
    if digitized:
        e.update({36868: digitized, 36882: b"+01:00"})
    return {"0th": {}, "Exif": {k: v for k, v in e.items() if v}, "GPS": dict(gps or {})}


def jpeg(tags: dict) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8)).save(out, "JPEG", exif=piexif.dump(tags))
    return out.getvalue()


def fake_raf(name: str, tags: dict) -> Path:
    """A Fujifilm RAF as far as its EXIF goes: the header, then the preview JPEG that carries it."""
    data = jpeg(tags)
    head = b"FUJIFILMCCD-RAW 0201FF383501".ljust(84, b"\0") + struct.pack(">II", 100, len(data))
    path = D / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head.ljust(100, b"\0") + data)
    return path


class ReadFrameTest(unittest.TestCase):
    """Only what the geotagging app wrote is taken; the scanning camera's own date and GPS never are."""

    def test_a_film_mode_sidecar_gives_date_time_offset_place_and_altitude(self):
        raf = fake_raf("film.raf", exif())
        raf.with_suffix(".xmp").write_text(FILM_SIDECAR.format(date="2024-06-21T14:32:05+02:00"), encoding="utf-8")
        found = geotag.read_frame(raf)
        self.assertEqual(found.date, "2024-06-21 14:32:05+02:00")
        self.assertEqual(found.gps, "-33.856800, 151.215300")
        self.assertEqual(found.altitude, 12.5)

    def test_the_scanning_cameras_date_and_gps_are_not_the_films(self):
        raf = fake_raf("untagged.raf", exif())
        self.assertEqual(geotag.read_frame(raf), geotag.Found(), "the scan time or the desk's GPS was imported")
        raf.with_suffix(".xmp").write_text(LIGHTROOM_SIDECAR, encoding="utf-8")
        self.assertEqual(geotag.read_frame(raf), geotag.Found(), "a Lightroom sidecar's copy of them was imported")

    def test_why_nothing_was_taken(self):
        found = geotag.read_frame(fake_raf("scan-only.raf", exif()))
        self.assertEqual((found.scan_date, found.scan_gps), (True, True))
        found = geotag.read_frame(fake_raf("bare.raf", exif(dto=None, digitized=None, gps=None)))
        self.assertEqual((found.scan_date, found.scan_gps), (False, False))

    def test_a_camera_minute_between_its_two_dates_is_still_the_scan(self):
        # An X-T5 scan whose DateTimeOriginal is a minute after its DateTimeDigitized, untouched by any app
        raf = fake_raf("minute.raf", exif(dto=b"2026:05:11 23:17:21"))
        found = geotag.read_frame(raf)
        self.assertEqual(found, geotag.Found(), "the scanning camera's date and the desk's GPS were imported")
        self.assertTrue(found.scan_date and found.scan_gps)

    def test_geotagger_written_into_the_raf_itself(self):
        # Embedded mode, film mode: DateTimeOriginal is the film's, DateTimeDigitized still the scan's
        film_gps = {**CAMERA_GPS, 2: ((48, 1), (51, 1), (2400, 100)), 4: ((2, 1), (17, 1), (4000, 100)),
                    3: b"E", 7: ((12, 1), (32, 1), (5, 1)), 29: b"2024:06:21"}
        raf = fake_raf("embedded.raf", exif(dto=b"2024:06:21 14:32:05", offset=b"+02:00", gps=film_gps))
        found = geotag.read_frame(raf)
        self.assertEqual(found.date, "2024-06-21 14:32:05+02:00")
        self.assertEqual(found.gps, "48.856667, 2.294444")
        self.assertEqual(found.altitude, 40.0)

    def test_a_pin_set_by_hand_gives_the_place_only(self):
        pin = {1: b"N", 2: ((35, 1), (0, 1), (4176, 100)), 3: b"E", 4: ((135, 1), (46, 1), (52, 100))}
        raf = fake_raf("pin.raf", exif(gps=pin))                      # no GPS time, scan date untouched
        found = geotag.read_frame(raf)
        self.assertEqual((found.date, found.gps, found.altitude), ("", "35.011600, 135.766811", None))

    def test_a_file_without_a_scan_time_needs_an_offset_to_count(self):
        path = D / "flatbed.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(jpeg(exif(dto=b"2024:06:21 14:32:05", digitized=None, offset=b"+02:00", gps=None)))
        self.assertEqual(geotag.read_frame(path).date, "2024-06-21 14:32:05+02:00")
        path.write_bytes(jpeg(exif(dto=b"2024:06:21 14:32:05", digitized=None, offset=None, gps=None)))
        self.assertEqual(geotag.read_frame(path).date, "", "a bare date from scanner software was taken")

    def test_darktable_style_sidecar_name(self):
        raf = fake_raf("dt.raf", exif())
        Path(str(raf) + ".xmp").write_text(FILM_SIDECAR.format(date="2024-06-21T14:32:05+02:00"), encoding="utf-8")
        self.assertEqual(geotag.read_frame(raf).date, "2024-06-21 14:32:05+02:00")

    def test_launch_command(self):
        cmd = geotag.launch_command("C:/Apps/Geotagger.exe", Path("C:/Scans/Roll 1"), ["C:/t.gpx"])
        self.assertEqual(cmd, ["C:/Apps/Geotagger.exe", str(Path("C:/Scans/Roll 1")), "C:/t.gpx"])
        self.assertEqual(geotag.app_name("C:/Apps/Geotagger.exe"), "Geotagger")
        self.assertEqual(geotag.scan_folder([Path("a/1.raf"), Path("a/2.raf"), Path("b/3.raf")]), Path("a"))


class DateAndTimeTest(unittest.TestCase):
    """A full timestamp with its offset survives into the exported file."""

    def test_normalize_date_keeps_seconds_and_offset(self):
        self.assertEqual(engine.normalize_date("2024-06-21 14:32:05+02:00"), "2024-06-21 14:32:05+02:00")
        self.assertEqual(engine.normalize_date("2024-06-21T12:32:05Z"), "2024-06-21 12:32:05+00:00")
        self.assertEqual(engine.normalize_date("21/06/2024 14:32"), "2024-06-21 14:32")
        self.assertEqual(engine.normalize_date("2024-06-21"), "2024-06-21")

    def test_export_writes_time_offset_altitude_and_gps_time(self):
        from negpy.features.metadata.writer import embed_metadata
        meta = engine.metadata_from_exif({"capture_date": "2024-06-21 14:32:05+02:00",
                                          "gps": "-33.856800, 151.215300", "gps_alt": "12.5"})
        out = embed_metadata(jpeg({"0th": {}, "Exif": {}, "GPS": {}}), meta, None)
        e = piexif.load(out)
        self.assertEqual(e["Exif"][piexif.ExifIFD.DateTimeOriginal], b"2024:06:21 14:32:05")
        self.assertEqual(e["Exif"][piexif.ExifIFD.OffsetTimeOriginal], b"+02:00")
        gps = e["GPS"]
        self.assertEqual((gps[piexif.GPSIFD.GPSAltitudeRef], gps[piexif.GPSIFD.GPSAltitude]), (0, (1250, 100)))
        self.assertEqual(gps[piexif.GPSIFD.GPSDateStamp], b"2024:06:21")
        self.assertEqual(gps[piexif.GPSIFD.GPSTimeStamp], ((12, 1), (32, 1), (5, 1)), "GPS time is UTC")
        self.assertIn(b"2024-06-21T14:32:05+02:00", out, "XMP DateCreated")
        self.assertIn(b"2024-06-21T12:32:05Z", out, "XMP GPSTimeStamp")

    def test_a_date_alone_writes_no_gps_time_or_altitude(self):
        from negpy.features.metadata.writer import embed_metadata
        meta = engine.metadata_from_exif({"capture_date": "2024-06-21", "gps": "35.0, 135.0"})
        gps = piexif.load(embed_metadata(jpeg({"0th": {}, "Exif": {}, "GPS": {}}), meta, None))["GPS"]
        self.assertNotIn(piexif.GPSIFD.GPSTimeStamp, gps)
        self.assertNotIn(piexif.GPSIFD.GPSAltitude, gps)

    def test_the_date_field_shows_and_keeps_the_time(self):
        d = exif_panel.DateField()
        d.set_iso("2024-06-21 14:32:05+02:00")
        self.assertIn("14:32:05", d.text())
        self.assertEqual(d.iso(), "2024-06-21 14:32:05+02:00")
        got = []
        d.changed_iso.connect(got.append)
        from PySide6.QtCore import QDate
        d.setDate(QDate(2024, 6, 22))                     # another day picked: the time stays
        self.assertEqual(got, ["2024-06-22 14:32:05+02:00"])
        d.set_iso("2024-06-21")
        self.assertNotIn(":", d.text())
        self.assertEqual(d.iso(), "2024-06-21")


class FakeApp:
    """The geotagging app's process: running until `code` is set."""
    code = None

    def poll(self):
        return self.code


class GeotagWindowTest(unittest.TestCase):
    """The roll's menu opens the app on its folder and imports when the app closes."""

    def setUp(self):
        self.folder = support.test_roll(2, name="Geotag roll")
        self.exe = D / "Geotagger.exe"
        self.exe.parent.mkdir(parents=True, exist_ok=True)
        self.exe.touch()
        self.calls, self.proc = [], FakeApp()
        saved = geotag.launch, geotag.find_app
        geotag.launch = lambda app_, folder, tracks: self.calls.append((app_, folder, tracks)) or self.proc
        geotag.find_app = lambda: str(self.exe)
        self.addCleanup(lambda: setattr(geotag, "launch", saved[0]) or setattr(geotag, "find_app", saved[1]))
        self.addCleanup(lambda: [p.unlink() for p in self.folder.glob("*.xmp")])
        self.win = window()
        self.win.add_rolls([self.folder])
        idle(self.win)
        self.g = self.win.group

    def tearDown(self):
        close(self.win)
        close_all()

    def tag(self, date: str):
        """What the app writes on Save: a sidecar per frame."""
        for p in self.g.photos:
            p.path.with_suffix(".xmp").write_text(FILM_SIDECAR.format(date=date), encoding="utf-8")

    def test_geotag_launches_on_the_folder_and_imports_when_the_app_closes(self):
        win, g = self.win, self.g
        win.geotag_roll(g, tracks=["C:/tracks/day1.gpx"])
        self.assertEqual(self.calls, [(str(self.exe), self.folder, ["C:/tracks/day1.gpx"])])
        self.assertTrue(win._geotag_timer.isActive(), "nothing watches the app")
        win.geotag_roll(g, tracks=[])
        self.assertEqual(len(self.calls), 1, "a second copy of the app was opened on the same roll")
        self.tag("2024-06-21T14:32:05+02:00")
        win._poll_geotag()
        self.assertNotIn("capture_date", g.photos[0].exif, "imported while the app was still open")
        self.proc.code = 0                              # the app closed
        win._poll_geotag()
        self.assertFalse(win._geotag_timer.isActive())
        p = g.photos[0]
        self.assertEqual(p.exif["capture_date"], "2024-06-21 14:32:05+02:00")
        self.assertEqual(p.exif["gps"], "-33.856800, 151.215300")
        fields = win.exif_fields(p)
        self.assertEqual(fields["gps_alt"], "12.5")
        meta = engine.metadata_from_exif(fields, g.name, 1)
        self.assertEqual((meta.capture_date, meta.gps_altitude), ("2024-06-21 14:32:05+02:00", 12.5))
        self.assertIn("2 of 2 frames got a date, 2 a place", win.statusBar().currentMessage())

    def test_the_import_says_why_nothing_came_in(self):
        win, g = self.win, self.g
        win.import_geotags(g)                                   # the test scans carry no EXIF at all
        msg = win.statusBar().currentMessage()
        self.assertIn("No dates or places found in", msg)
        self.assertIn("the scans carry no date or GPS", msg)
        self.assertIn("Geotag in Geotagger…", msg)
        saved = geotag.read_frame
        self.addCleanup(lambda: setattr(geotag, "read_frame", saved))
        geotag.read_frame = lambda path: geotag.Found(scan_date=True, scan_gps=True)    # X-T5 scans, untagged
        win.import_geotags(g)
        self.assertIn("only the scanning camera's own date and GPS", win.statusBar().currentMessage())
        geotag.read_frame = lambda path: geotag.Found(scan_date=True)                   # DNGs from Lightroom
        geotag.find_app = lambda: ""
        win.import_geotags(g)
        msg = win.statusBar().currentMessage()
        self.assertIn("only the scanning camera's own date.", msg)
        self.assertIn("choose a geotagging app in Settings", msg)

    def test_a_partial_import_shows_at_once_and_counts_the_rest(self):
        win, g = self.win, self.g
        g.photos[0].path.with_suffix(".xmp").write_text(FILM_SIDECAR.format(date="2024-06-21T14:32:05+02:00"),
                                                        encoding="utf-8")
        saved = geotag.read_frame
        self.addCleanup(lambda: setattr(geotag, "read_frame", saved))
        geotag.read_frame = lambda path: saved(path) if path == g.photos[0].path else geotag.Found(scan_date=True)
        win.set_tab(1)                                          # Exif tab, on the first frame
        win.current = g.photos[0]
        win.import_geotags(g)
        self.assertEqual(win.statusBar().currentMessage(),
                         f"Dates and places for {g.name}: 1 of 2 frames got a date, 1 a place; "
                         "1 frame with only the scanning camera's own date.")
        date = win.exif_panel.widgets["capture_date"]
        self.assertEqual(date.iso(), "2024-06-21 14:32:05+02:00", "the Exif tab did not show the import")

    def test_an_import_replaces_an_earlier_import_but_never_what_you_set(self):
        win, g = self.win, self.g
        g.photos[0].exif["capture_date"] = "1999-01-01"         # typed in the Exif tab
        self.tag("2024-06-21T14:32:05+02:00")
        counts = win.import_geotags(g)
        self.assertEqual((counts["capture_date"], counts["kept"]), (1, 1))
        self.assertEqual(g.photos[0].exif["capture_date"], "1999-01-01")
        self.tag("2024-06-22T09:00:00+02:00")                   # placed again in the app
        counts = win.import_geotags(g)
        self.assertEqual(counts["replaced"], 1)
        self.assertEqual(g.photos[1].exif["capture_date"], "2024-06-22 09:00:00+02:00")
        self.assertEqual(g.photos[0].exif["capture_date"], "1999-01-01")
        self.assertIn("1 value you set here kept", win.statusBar().currentMessage())

    def test_a_new_place_drops_the_imported_altitude(self):
        win, g = self.win, self.g
        self.tag("2024-06-21T14:32:05+02:00")
        win.import_geotags(g)
        p = g.photos[0]
        win.current = p
        win.on_exif_edited("gps", "35.0116, 135.7681")
        self.assertNotIn("gps_alt", p.exif, "the altitude of the old place stayed with the new one")

    def test_no_app_found(self):
        win = self.win
        geotag.find_app = lambda: ""
        win._show_geotag_app()
        self.assertIn("not found", win.geotag_label.text())
        from PySide6.QtWidgets import QMenu
        m = QMenu(win)
        win._geotag_menu(m, self.g)
        self.assertEqual([a.text() for a in m.actions() if a.text()], ["Import Dates and Places"])
        win.geotag_roll(self.g, tracks=[])
        self.assertEqual(self.calls, [])
        self.assertIn("not found", win.statusBar().currentMessage())


if __name__ == "__main__":
    unittest.main()
