"""Dates and places from a geotagging app: open a roll's folder in it, then read back what it wrote.

DumbConvert does not place frames on a map itself. A geotagging app does that well: by default
Geotagger (https://github.com/alex-mcdermott/Image-GeoTagger-GUI), whose film mode puts scans on
the GPX track you recorded while shooting and gives each one that point's place and time. Any app
that opens a folder (`app <folder> [track.gpx ...]`) and writes standard EXIF / XMP works too.

How it fits together:
  * find_app() / launch(): where the app is, and starting it on a folder (MainWindow watches the
    process and imports when it closes).
  * read_frame(): the date, place and altitude the app left in one scan: its XMP sidecar first
    (frame.xmp or frame.raf.xmp), then the file's own EXIF (DNG, TIFF, JPEG and the JPEG inside a
    Fujifilm RAF). Plain Python: no exiftool needed here.

The scan's own date and place are not the film's. The camera that photographed the negative
wrote its DateTimeOriginal (when the scan was made) and, with a phone link, the GPS of the desk it
stood on. So a value is only taken when it is not the scanning camera's own:
  * a date counts when it is more than an hour from the scan's DateTimeDigitized (CreateDate). The
    app rewrites DateTimeOriginal but never DateTimeDigitized, so that one still says when the scan
    was made (a camera may put a minute between the two of its own; a film was never shot, developed
    and scanned within the hour).
    A file without DateTimeDigitized: the date counts only with its offset from UTC (an app that
    dates film writes one; scanner software rarely does).
  * a place counts unless it looks like the scanning camera's fix: the date beside it was not
    changed AND its GPS time is within a day of the scan. A pin set by hand has no GPS time; a
    place from a track has the film's time.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_NAME = "Geotagger"


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------
def find_app() -> str:
    """Where Geotagger is installed, or "" when it is not found."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", "")
        candidates = [Path(base) / "Programs" / "Geotagger" / "Geotagger.exe"] if base else []
    elif sys.platform == "darwin":
        candidates = [Path("/Applications/Geotagger.app"), Path.home() / "Applications" / "Geotagger.app"]
    else:
        found = shutil.which("Geotagger") or shutil.which("geotagger")
        candidates = [Path(found)] if found else []
    return next((str(c) for c in candidates if c.exists()), "")


def app_name(path: str) -> str:
    """The app's name as people know it: "Geotagger" for …/Geotagger.exe or Geotagger.app."""
    return Path(path).stem if path else DEFAULT_NAME


def launch_command(app: str, folder: Path, tracks: list[str]) -> list[str]:
    """The command line that opens `folder` (and the GPX `tracks`) in the app."""
    args = [str(folder), *tracks]
    if sys.platform == "darwin" and app.endswith(".app"):
        return ["open", "-n", "-W", "-a", app, "--args", *args]     # -W: lives as long as the app
    return [app, *args]


def launch(app: str, folder: Path, tracks: list[str]) -> subprocess.Popen:
    """Start the app on a folder; returns at once. The caller polls the process to see it close."""
    return subprocess.Popen(launch_command(app, folder, tracks), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def scan_folder(paths: list[Path]) -> Path | None:
    """The folder a roll's scans are in (the one most of them share)."""
    folders = Counter(Path(p).parent for p in paths)
    return folders.most_common(1)[0][0] if folders else None


# ---------------------------------------------------------------------------
# Reading what it wrote
# ---------------------------------------------------------------------------
@dataclass
class Found:
    date: str = ""                 # "YYYY-MM-DD HH:MM:SS" (+ "+hh:mm"), as engine.normalize_date keeps it
    gps: str = ""                  # "lat, lon", as the Location field stores it
    altitude: float | None = None  # metres
    # What the scan carried that is the scanning camera's own, so not taken: says why nothing came in
    scan_date: bool = field(default=False, compare=False)
    scan_gps: bool = field(default=False, compare=False)


@dataclass
class _Source:
    """What one place (a sidecar or the file itself) says."""
    date: str = ""                 # "YYYY-MM-DD HH:MM:SS"
    offset: str = ""               # "+02:00"
    lat: float | None = None
    lon: float | None = None
    altitude: float | None = None
    gps_utc: datetime | None = None
    scan: str = ""                 # the file only: DateTimeDigitized, when the scan was made
    scan_offset: str = ""


def read_frame(path: Path) -> Found:
    """The film's date, place and altitude for one scan, as a geotagging app left them."""
    path = Path(path)
    own = _embedded(path)
    sources = [s for s in (_sidecar(path), own) if s is not None]
    out = Found()
    scan = own.scan if own else ""
    scan_offset = own.scan_offset if own else ""
    for s in sources:
        date_is_film = bool(s.date) and (not _is_scan_date(s.date, s.offset, scan, scan_offset) if scan
                                         else bool(s.offset))
        if date_is_film and not out.date:
            out.date = s.date + s.offset
        out.scan_date |= bool(s.date) and not date_is_film
        if s.lat is None or s.lon is None or out.gps:
            continue
        if not date_is_film and _near_scan(s.gps_utc, scan, scan_offset):
            out.scan_gps = True
        else:
            out.gps = f"{s.lat:.6f}, {s.lon:.6f}"
            out.altitude = s.altitude
    return out


def _is_scan_date(date: str, offset: str, scan: str, scan_offset: str) -> bool:
    """Is this date the scan's own: within an hour of DateTimeDigitized (in UTC when both have an offset)?"""
    try:
        a, b = (datetime.strptime(t, "%Y-%m-%d %H:%M:%S") for t in (date, scan))
    except ValueError:
        return date == scan
    if offset and scan_offset:
        a, b = a - _offset(offset), b - _offset(scan_offset)
    return abs(a - b) <= timedelta(hours=1)


def _near_scan(gps_utc: datetime | None, scan: str, offset: str) -> bool:
    """Was this GPS fix taken around when the scan was made (the scanning camera's own)?"""
    if gps_utc is None or not scan:
        return False
    try:
        local = datetime.strptime(scan, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    slack = timedelta(days=1)
    if offset:
        local -= _offset(offset)
    else:
        slack += timedelta(hours=14)                      # the scan's time zone is not known
    return abs(gps_utc - local) <= slack


def _offset(text: str) -> timedelta:
    sign = -1 if text.startswith("-") else 1
    return sign * timedelta(hours=int(text[1:3]), minutes=int(text[4:6]))


_DATE = re.compile(r"(\d{4})[-:](\d{2})[-:](\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?")


def _date(text) -> tuple[str, str]:
    """An EXIF ("2024:06:21 14:32:05") or XMP ("2024-06-21T14:32:05+02:00") date and time ->
    ("2024-06-21 14:32:05", "+02:00"); ("", "") when it has no time of day or no date."""
    m = _DATE.match(_text(text))
    if not m:
        return "", ""
    y, mo, d, h, mi, s, tz = m.groups()
    if y == "0000":
        return "", ""
    return f"{y}-{mo}-{d} {h}:{mi}:{s or '00'}", _norm_offset(tz or "")


def _norm_offset(tz: str) -> str:
    tz = tz.strip()
    if tz.upper() == "Z":
        return "+00:00"
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", tz)
    return f"{m.group(1)}{m.group(2)}:{m.group(3)}" if m else ""


def _text(v) -> str:
    if isinstance(v, bytes):
        v = v.decode("ascii", errors="ignore")
    return str(v or "").strip("\x00 ")


# --- the file's own EXIF ------------------------------------------------------
def _embedded(path: Path) -> _Source | None:
    """DateTimeOriginal, DateTimeDigitized and GPS from the scan itself, read fast (a pixel-shift
    DNG is 235 MB: only its first IFD is read)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(100)
            if head.startswith(b"FUJIFILMCCD-RAW"):          # a RAF keeps its EXIF in the preview JPEG
                start, length = struct.unpack(">II", head[84:92])
                fh.seek(start)
                exif, gps = _piexif_tags(fh.read(length))
            elif head[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
                exif, gps = _tiff_tags(path)
            else:
                exif, gps = _piexif_tags(str(path))
    except Exception:
        return None
    if not exif and not gps:
        return None
    s = _Source()
    s.date, offset = _date(exif.get("DateTimeOriginal"))
    s.offset = _norm_offset(_text(exif.get("OffsetTimeOriginal"))) or offset
    s.scan, offset = _date(exif.get("DateTimeDigitized"))
    s.scan_offset = _norm_offset(_text(exif.get("OffsetTimeDigitized") or exif.get("OffsetTime"))) or offset
    s.lat = _dms(gps.get("GPSLatitude"), gps.get("GPSLatitudeRef"))
    s.lon = _dms(gps.get("GPSLongitude"), gps.get("GPSLongitudeRef"))
    alt = _numbers(gps.get("GPSAltitude"))
    if alt:
        s.altitude = -alt[0] if gps.get("GPSAltitudeRef") in (1, b"\x01", "1") else alt[0]
    day, hms = _text(gps.get("GPSDateStamp")), _numbers(gps.get("GPSTimeStamp"))
    if day and len(hms) == 3:
        try:
            s.gps_utc = datetime.strptime(day[:10].replace("-", ":"), "%Y:%m:%d") + \
                timedelta(hours=hms[0], minutes=hms[1], seconds=hms[2])
        except ValueError:
            pass
    return s


def _piexif_tags(data) -> tuple[dict, dict]:
    """Exif and GPS tags by name, from JPEG bytes or a file piexif can read."""
    import piexif
    d = piexif.load(data)
    names = lambda ifd: {piexif.TAGS[ifd].get(k, {}).get("name", k): v for k, v in (d.get(ifd) or {}).items()}  # noqa: E731
    return names("Exif"), names("GPS")


def _tiff_tags(path: Path) -> tuple[dict, dict]:
    import tifffile
    with tifffile.TiffFile(str(path)) as tif:
        tags = tif.pages[0].tags
        exif, gps = tags.get("ExifTag"), tags.get("GPSTag")
        return (dict(exif.value) if exif is not None else {}), (dict(gps.value) if gps is not None else {})


def _numbers(v) -> list[float]:
    """EXIF rationals in either shape -> floats: ((51, 1), (14, 1), (1775, 100)) from piexif,
    (51, 1, 14, 1, 1775, 100) from tifffile, (81, 2) for one value."""
    if v is None:
        return []
    flat = []
    for x in (v if isinstance(v, (tuple, list)) else [v]):
        flat.extend(x if isinstance(x, (tuple, list)) else [x])
    try:
        return [flat[i] / flat[i + 1] for i in range(0, len(flat) - 1, 2) if flat[i + 1]]
    except TypeError:
        return []


def _dms(v, ref) -> float | None:
    n = _numbers(v)
    if not n:
        return None
    value = n[0] + (n[1] / 60 if len(n) > 1 else 0) + (n[2] / 3600 if len(n) > 2 else 0)
    return -value if _text(ref).upper() in ("S", "W") else value


# --- the XMP sidecar ----------------------------------------------------------
_NS = {"exif": "http://ns.adobe.com/exif/1.0/", "photoshop": "http://ns.adobe.com/photoshop/1.0/"}


def sidecar_paths(path: Path) -> list[Path]:
    """frame.xmp (Adobe, Geotagger) and frame.raf.xmp (darktable, digiKam), as they exist."""
    path = Path(path)
    out = []
    for name in (path.stem + ".xmp", path.stem + ".XMP", path.name + ".xmp", path.name + ".XMP"):
        p = path.with_name(name)
        if p.is_file() and not any(p.samefile(q) for q in out):
            out.append(p)
    return out


def _sidecar(path: Path) -> _Source | None:
    for p in sidecar_paths(path):
        values = _xmp_values(p)
        if values is None:
            continue
        s = _Source()
        s.date, s.offset = _date(values.get("exif:DateTimeOriginal") or values.get("photoshop:DateCreated"))
        s.lat = _xmp_coord(values.get("exif:GPSLatitude"))
        s.lon = _xmp_coord(values.get("exif:GPSLongitude"))
        alt = _xmp_number(values.get("exif:GPSAltitude"))
        if alt is not None:
            s.altitude = -alt if values.get("exif:GPSAltitudeRef", "").strip() == "1" else alt
        utc, tz = _date(values.get("exif:GPSTimeStamp"))
        if utc:
            s.gps_utc = datetime.strptime(utc, "%Y-%m-%d %H:%M:%S") - (_offset(tz) if tz else timedelta())
        return s
    return None


def _xmp_values(path: Path) -> dict | None:
    """The exif: and photoshop: properties of an XMP file, whether written as attributes
    (Lightroom) or as elements (exiftool)."""
    try:
        root = ET.fromstring(path.read_bytes())
    except (OSError, ET.ParseError):
        return None
    prefix = {uri: name for name, uri in _NS.items()}
    out = {}
    for desc in root.iter("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}Description"):
        items = list(desc.attrib.items()) + [(child.tag, (child.text or "").strip()) for child in desc]
        for tag, value in items:
            m = re.match(r"\{(.*)\}(.*)", tag)
            if m and m.group(1) in prefix and value:
                out.setdefault(f"{prefix[m.group(1)]}:{m.group(2)}", value)
    return out


def _xmp_coord(text) -> float | None:
    """"51,14.2958N" or "51,14,17.75N" (XMP's form) or plain decimal degrees."""
    t = _text(text)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:,(\d+(?:\.\d+)?))?(?:,(\d+(?:\.\d+)?))?\s*([NSEWnsew])", t)
    if m:
        value = float(m.group(1)) + float(m.group(2) or 0) / 60 + float(m.group(3) or 0) / 3600
        return -value if m.group(4).upper() in "SW" else value
    return _xmp_number(t)


def _xmp_number(text) -> float | None:
    """"25/2" (an XMP rational) or "12.5"."""
    t = _text(text)
    try:
        if "/" in t:
            a, b = t.split("/", 1)
            return float(a) / float(b) if float(b) else None
        return float(t) if t else None
    except ValueError:
        return None
