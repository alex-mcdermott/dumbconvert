"""Rename Scans…: giving the scan files on disk new names, safely, with an undo.

The only place DumbConvert changes anything about the scans themselves, and only when asked: their
names change, never their content. How it works:
  * plan() turns (scan, new name) pairs into rows: the scan's move, its sidecars' moves, and what is
    wrong with each (an invalid name, two frames with one name, a file already there).
  * rename() moves the files in two steps, first every file to a temporary name and then each to its
    new one, so swapping two names (A -> B, B -> A) and changing only the case (a.raf -> A.raf, the
    same file to Windows and macOS) work. Nothing is ever written over. If any step fails, every step
    done so far is taken back, and RenameError says what happened.
  * The app keeps the last batch (save_log) so it can be renamed back (undo_moves).

Sidecars are the small files other raw editors keep next to a scan, with its name: Adobe's and
Capture One's `.xmp` (and Adobe's `.acr`), darktable's `name.raf.xmp`, RawTherapee's `.pp3`, DxO's
`.dop`, `.fprc`, and a Capture One session's settings (`CaptureOne/Settings*/name.raf.cos`).
They move with their scan, so the edits made there are not lost. Their content is not changed.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

SIDECAR_EXTS = (".xmp", ".acr", ".pp3", ".dop", ".fprc")
CAPTURE_ONE_EXTS = (".cos",)

# Names Windows keeps for devices: "CON.raf" cannot be made there.
_RESERVED = {"con", "prn", "aux", "nul"} | {f"{d}{i}" for d in ("com", "lpt") for i in range(1, 10)}

_move = os.rename          # the one call that changes the disk; the tests replace it to make a step fail


class RenameError(OSError):
    """A rename that failed and was taken back. `not_undone`: steps that could not be taken back."""

    def __init__(self, message: str, not_undone: list[tuple[Path, Path]]):
        super().__init__(message)
        self.not_undone = not_undone


@dataclass
class Row:
    """One scan: where it is, where it goes, its sidecars (from, to), and what stops it ("" = fine)."""
    old: Path
    new: Path
    sidecars: list[tuple[Path, Path]] = field(default_factory=list)
    problem: str = ""

    @property
    def changes(self) -> bool:
        return str(self.old) != str(self.new)     # as text: Windows paths compare without case

    def moves(self) -> list[tuple[Path, Path]]:
        return ([(self.old, self.new)] if self.changes else []) + [(a, b) for a, b in self.sidecars if str(a) != str(b)]


def _key(p: Path) -> str:
    """Windows and macOS see "a.raf" and "A.raf" as one file: compare names without case."""
    return os.path.normpath(str(p)).casefold()


def name_problem(name: str) -> str:
    """Why `name` cannot be a file name on Windows, macOS or Linux ("" when it can)."""
    stem = name.split(".")[0].strip().casefold()
    if not name.strip(" ."):
        return "The name is empty"
    if re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
        return "The name has a character files cannot have"
    if name != name.rstrip(" ."):
        return "A name cannot end with a space or a dot"
    if stem in _RESERVED:
        return f"Windows keeps the name “{stem.upper()}” for itself"
    if len(name) > 240:
        return "The name is too long"
    return ""


def find_sidecars(scans: list[Path]) -> dict[Path, list[Path]]:
    """Each scan's sidecars, looked up once (a folder is listed once however many scans it has).
    A sidecar named after a stem two scans share (x.raf, x.jpg -> x.xmp) goes with the first."""
    out: dict[Path, list[Path]] = {s: [] for s in scans}
    taken: set[str] = set()
    folders: dict[Path, list[Path]] = {}
    for s in scans:
        folders.setdefault(s.parent, []).append(s)
    for folder, its in folders.items():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        c1 = []                                   # a Capture One session's settings folders
        c1_root = folder / "CaptureOne"
        if c1_root.is_dir():
            try:
                c1 = [(c1_root / d, os.listdir(c1_root / d)) for d in os.listdir(c1_root)
                      if d.casefold().startswith("settings") and (c1_root / d).is_dir()]
            except OSError:
                c1 = []
        for s in its:
            full, stem = s.name.casefold(), s.stem.casefold()
            found = [folder / n for n in names
                     if any(n.casefold() in (stem + e, full + e) for e in SIDECAR_EXTS)]
            found += [d / n for d, listing in c1 for n in listing
                      if any(n.casefold() == full + e for e in CAPTURE_ONE_EXTS)]
            for f in found:
                if _key(f) not in taken:
                    taken.add(_key(f))
                    out[s].append(f)
    return out


def sidecar_target(sidecar: Path, scan: Path, new_scan: Path) -> Path:
    """The sidecar's new name: its scan's part of the name replaced, the rest kept
    (x.xmp -> y.xmp, x.raf.xmp -> y.raf.xmp)."""
    name = sidecar.name
    if name.casefold().startswith(scan.name.casefold()):
        return sidecar.with_name(new_scan.name + name[len(scan.name):])
    return sidecar.with_name(new_scan.stem + name[len(scan.stem):])


def plan(pairs: list[tuple[Path, str]], sidecars: dict[Path, list[Path]] | None = None) -> list[Row]:
    """Rows for renaming each scan to a new name (without its extension, which is kept), and what is
    wrong with each: a name that cannot be, a name another frame gets too, a file already there."""
    if sidecars is None:
        sidecars = find_sidecars([p for p, _ in pairs])
    rows = []
    for old, stem in pairs:
        new = old.with_name(stem + old.suffix)
        rows.append(Row(old, new, [(s, sidecar_target(s, old, new)) for s in sidecars.get(old, [])]))
    leaving = {_key(a) for r in rows for a, b in r.moves()}
    targets: dict[str, int] = {}
    for r in rows:                     # every name the batch ends with, unchanged ones too
        for _a, b in [(r.old, r.new)] + r.sidecars:
            targets[_key(b)] = targets.get(_key(b), 0) + 1
    for r in rows:
        if not r.old.exists():
            r.problem = "The scan is no longer there"
            continue
        r.problem = name_problem(r.new.name)
        if r.problem:
            continue
        for a, b in [(r.old, r.new)] + r.sidecars:
            if targets[_key(b)] > 1:
                r.problem = ("Another frame gets this name" if a == r.old else
                             f"Its sidecar {b.name} would get the name of another file")
            elif _key(a) != _key(b) and b.exists() and _key(b) not in leaving:
                r.problem = (f"{b.name} is already there" if a == r.old else
                             f"Its sidecar would replace {b.name}, already there")
            if r.problem:
                break
    return rows


def rename(moves: list[tuple[Path, Path]]) -> None:
    """Rename every (from, to), as one batch: all of it or, after an error, none of it.

    First every file goes to a temporary name in its own folder, then each to its new name: this is
    what lets two files swap names, and a name change only in case. A file already at a new name is
    never replaced (os.rename would on macOS and Linux): that stops the batch like any other error.
    """
    stamp = f"{os.getpid()}-{time.monotonic_ns()}"
    done: list[tuple[Path, Path]] = []        # the steps made so far, to take back after an error
    try:
        temps = []
        for i, (src, _dst) in enumerate(moves):
            tmp = src.with_name(f"~dumbconvert-rename-{stamp}-{i}.tmp")
            if tmp.exists():
                raise FileExistsError(f"{tmp} is in the way")
            _move(src, tmp)
            done.append((src, tmp))
            temps.append(tmp)
        for tmp, (_src, dst) in zip(temps, moves):
            if dst.exists():
                raise FileExistsError(f"{dst.name} is already there")
            _move(tmp, dst)
            done.append((tmp, dst))
    except OSError as err:
        not_undone = []
        for a, b in reversed(done):
            try:
                _move(b, a)
            except OSError:
                not_undone.append((a, b))
        raise RenameError(str(err), not_undone) from err


def check(moves: list[tuple[Path, Path]]) -> str:
    """What stops a batch of moves made earlier from being taken back ("" when nothing does):
    each file must still be at its new name, and nothing else at its old one."""
    leaving = {_key(b) for _a, b in moves}
    for a, b in moves:
        if not b.exists():
            return f"{b.name} is no longer there"
        if a.exists() and _key(a) not in leaving and _key(a) != _key(b):
            return f"{a.name} is there again"
    return ""


def save_log(path: Path, moves: list[tuple[Path, Path]], extra: dict | None = None) -> None:
    """Keep the last batch, to rename it back later (also after a restart)."""
    data = {"moves": [[str(a), str(b)] for a, b in moves], **(extra or {})}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def load_log(path: Path) -> dict | None:
    """The last batch as save_log kept it, with "moves" as (from, to) paths; None when there is none."""
    try:
        data = json.loads(path.read_text())
        data["moves"] = [(Path(a), Path(b)) for a, b in data.get("moves", [])]
    except (OSError, ValueError, TypeError):
        return None
    return data if data["moves"] else None


def undo_moves(moves: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    """The moves that rename a batch back."""
    return [(b, a) for a, b in moves]
