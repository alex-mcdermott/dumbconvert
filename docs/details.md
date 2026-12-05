# DumbConvert in detail

How the app works, every key, what each control does in NegPy, and why the defaults are what
they are. For installing and running it, see the [README](../README.md).

## Rolls and single frames

When you add scans you choose how they are analysed:

- **A whole roll** (a folder, or drop on the left half): every frame is measured, the
  measurements are pooled with NegPy's `pool_frame_bounds` (median, unusual frames such as
  a red wall or a sunset left out), and the roll gets **one colour baseline** and one
  grey axis for cast removal (a frame with no grey in it is balanced like its neighbours).
  Each frame keeps its own brightness range, and an unusual frame keeps its own measurement. This is what lab scanners do: the Frontier reads the
  whole order before correcting colour. Choose the **film stock** first (type to search NegPy's
  catalogue of negative stocks, pick "Other colour negative" / "Other B&W negative", or "No film
  stock"): the roll is analysed once one is chosen, and until then the field and the roll ask for it.
  - B&W stocks convert in B&W automatically;
  - colour stocks use their own dye-unmix (crosstalk) matrix when NegPy ships one, and their own
    Lab print colours (see below); respools of Kodak Vision3 (CineStill, Flic Film, Silbersalz35)
    use Vision3's;
  - changing the stock while the roll is being analysed starts a new analysis at once;
  - each frame is measured inside its crop or auto crop (NegPy's `analysis_rect`; its Re-measure
    Inside Crop area if it has one), a frame with no crop on the whole scan less a 5 % edge. A roll
    is analysed when it is added, before anything is cropped, so a light leak or a black border on
    the scan can count. After cropping, right-click the roll > **Analyse Roll Again** (or give
    *Analyse this roll again* a key in the Keys tab): the roll is measured again inside the crops
    and gets a new baseline. Like the first analysis it is not an undo step and leaves each frame's
    own edits alone;
  - film, camera, lens, roll name and frame number are written into the exported file (EXIF/XMP),
    with the rest of the Exif tab (see below). The scan's own EXIF is not copied, because it names
    the scanning camera; it only fills in the "Scanned with" line of the caption.
- **Single frames** (drop on the right half): each picture is analysed on its own.

Each roll is a group in the left column; click it to see its frames. Exports go into one
subfolder per roll.

## Keyboard workflow (like a lab scanner)

Rolls are on the left, one card each (name, film stock, frame count; the chevron opens the roll's details);
the frames of the selected roll sit in a **filmstrip** at the bottom, numbered on the thumbnail. Once a roll is loaded you can work from the keyboard alone.

**Every key can be changed** in the **Keys** tab at the top of the window (or press F1). It shows a
keyboard with each key's job on it: click a key, or press it, and choose what it does from the list. Changes apply
at once and are saved (`keys.py` stores them with Qt's `QSettings`). Keys that aren't on the drawing, such as
Home or keys of a non-US layout, can be set by pressing them.

The defaults:

| Keys | Action |
|---|---|
| ← / → | Previous / next frame |
| Space or Return | Next frame, continuing into the next roll |
| ↑ / ↓ | Previous / next roll |
| **Hold Q, W or E, then ↑ / ↓** | Density (darker / lighter) · Contrast · Saturation |
| **Hold A, S or D, then ↑ / ↓** | Cyan ↔ Red · Magenta ↔ Green · Yellow ↔ Blue |
| Shift + ↑ / ↓ while holding | 4× step |
| Z / X / C / V | Zoom · Crop · Auto crop · Auto straighten |
| B (hold) / N / M | Before · Pick a neutral spot (then click it) · Mirror |
| J / K / L | Rotate left · Auto WB (also 0) · Rotate right |
| U / I | Heal dust (click specks, Alt+scroll for brush size) · Clean an area (draw around it) |
| F / P | Full screen: only the photo (F or Esc to leave) · Contact sheet of the roll |
| , / . | Straighten 0.1° (Shift: 1°) |
| Backspace | Reset the frame |
| Cmd + Backspace | Remove the selected frames from the list (right-click a frame or a roll does the same; files on disk are never touched) |
| Crop (X) | A frame appears on the photo. Pull its corners, drag inside to move it, pick a film format under the photo (3:2, 4:3, 5:4, 6:7, 1:1, XPan; Turn swaps upright and landscape). Return applies, Esc cancels |
| F1 | Keys tab |

The six corrections sit under the left hand (Q W E above A S D), so it never has to move: hold one and
press ↑ or ↓ with the right hand, which is on the arrows anyway to move through the frames. Each colour is one control with two directions: less
cyan is more red, which is why the on-screen C column has a cyan + and a red −. Unassigned actions you can
put on a key: one-step + / − keys for every correction, copy, paste, undo, redo, export, Rename Scans, Undo Rename, Suggest Turns.

Always the same (Ctrl instead of Cmd on Windows and Linux): Cmd+Z / Cmd+Shift+Z undo/redo, Cmd+C / Cmd+V copy/paste settings, Cmd+A select every frame
(then any correction changes them all), Cmd+E export, Esc to leave a text field. Letters typed in text fields
never change the picture.

## Zoom

Check grain, focus and dust like in Lightroom: **Z** or a click toggles between Fit and 100% (one scan pixel per
screen pixel) around the pointer; **pinch** or **Cmd + scroll** zooms smoothly; **drag** or **scroll** pans. Fit is
the furthest out. Past the preview's resolution DumbConvert renders the full-resolution picture in the background
("Loading detail…", a few seconds for a 24 MP raw) and swaps it in; edits while zoomed update it. Healing works
at any zoom (Alt + scroll sizes the brush). A new frame, a turn, a crop or straightening goes back to Fit.

## Exif tab

The **Exif** tab keeps the rolls, the photo and the filmstrip, and swaps the right column for the
metadata written into exported files, much as Negative Lab Pro's Lightroom exports carry it:

| Section | Fields |
|---|---|
| Date & place | **Date**, **Location** (GPS), **City**, **Region**, **Country** |
| Camera & lens | **Camera**, **Camera make**, **Lens**, **Lens make**, **Focal length**, **Aperture**, **Shutter** |
| Film | **Stock**, **Format** (35mm, Half frame, 120, 645, 6x6, 6x7, 6x9, 4x5, 8x10, or type another), **Process** (C41, ECN-2, E6, B&W), **Lab**, **Scanned with** |
| Description | **Rating** (1 to 5 stars), **Keywords** (a comma between them), **Notes** |

- The roll details on the left are every frame's defaults; they show greyed out ("· from roll").
  Typing in the Exif tab gives the selected frames their own value; clearing a field goes back to the roll's.
  The less common roll details (format, process, lab, focal length, aperture, scanner, keywords, notes)
  are folded away under **More details**, so the roll's card stays small. Shutter and rating are a
  frame's own only.
- Fields left empty in both places are worked out where that is safe, and show "· auto": the make
  from the start of the name ("Konica Hexar RF" is made by Konica, model Hexar RF; a make the app does
  not know stays part of the model, type it in the make field), the focal length from the lens's name
  ("35mm f/2.5"), the format from the roll or file name ("… - 120 - Roll 1"), the process from the film
  stock (ECN-2 for Kodak Vision3, B&W for black-and-white film, else C41), and "Scanned with" from the
  scan's own EXIF ("Fujifilm X-T5 with Sigma 50mm f/2.8 DG Macro").
- **Aperture** and **Shutter** are typed as you would write them: `8`, `f/8` or `F2.8`; `1/125`, `125`
  (read as 1/125, as a light meter shows it) or `2s`. They are written as EXIF *FNumber* and *ExposureTime*.
  The film's box speed is written as *ISO*; a push or pull shows in the caption ("Kentmere Pan 400 @ 800").
- **Settings ▸ In every exported file**: your name (**Photographer**, written as EXIF *Artist* and XMP
  *dc:creator*), the **Copyright** notice, and the **Light source** and **Film holder** of your scanning
  setup, named in the caption.
- **Date** is the day you shot the film, written as EXIF *DateTimeOriginal*: what the iPhone's Photos and
  Lightroom show as "taken" (without it they fall back to the scan or export date). It is a date picker:
  click it for a calendar, or type with the keyboard; an impossible date cannot be entered. Delete clears it.
  When exporting again from Lightroom, keep its metadata setting on "All Metadata" (or "All Except Camera Raw
  Info"): "Copyright Only" drops the date.
- **Location** (magnifying glass) works like the Weather app: type a place, pick it from the list (↑ ↓ Return or a click), and its GPS coordinates
  are attached, with its **City**, **Region** and **Country** (and the place's own name and country code, kept
  with them). You can also paste coordinates (`35.0116, 135.7681`, a Google Maps link, `40.7128° N, 74.0060° W`);
  then only the coordinates change. The roll's Location field on the left works the same way.
  The search uses Photon (photon.komoot.io, OpenStreetMap data); only the typed words are sent.
- Under the photo: **Copy EXIF**, **Paste to Selected**, **Paste to Whole Roll**, **Set as Roll Defaults**
  (this frame's values become the roll's details) and **Clear Selected** (back to the roll's details).
  Select several frames (Cmd/Shift-click, Cmd+A) and a field edit changes all of them.
- **Camera and lens presets**, in the Exif tab and in the roll details alike: typing suggests matching presets;
  the ▾ inside the field lists them, saves the current value as a preset, and opens **Edit Presets…**.
  One shared list, saved between sessions.
- **What the file gets.** EXIF: *Make* and *Model* (the film camera), *LensMake*, *LensModel*, *FocalLength*
  (and *FocalLengthIn35mmFormat* for a format whose frame size is known: 80 mm on 645 is 50 mm), *FNumber*,
  *ExposureTime*, *ISO*, *DateTimeOriginal*, GPS, *Artist*, *Copyright* and *ImageDescription*, the caption.
  EXIF text holds plain letters only, so accents are dropped there (Voigtländer becomes Voigtlander); the XMP
  copy keeps them. XMP: *dc:description* (the caption), *dc:subject* (the keywords), *dc:creator*, *dc:rights*,
  *photoshop:City / State / Country*, *Iptc4xmpCore:Location / CountryCode*, *aux:Lens*, *exifEX:LensModel*,
  *xmp:Rating*, and NegPy's own film fields. The caption is a few paragraphs: your notes; camera | lens | film
  (with the speed it was exposed at when pushed or pulled); "Digitized with" scanner | light source | holder;
  "Developed by" lab | process; and the DumbConvert version and print look. The keywords are Negative Lab
  Pro's set (Film, the format, the film's name and its speed, camera and lens make and model, "Digital Camera
  Scan", the scanner, light source and holder, the process), then your own.
- **Saved as you go**: a field lights up when its value is stored, and "✓ Saved · 3 frames" shows how many
  frames it reached. Roll details say so in the status bar.
- **Roll details** fold away (ROLL DETAILS), so a session with several rolls keeps the list in view.

### Dates and places from a geotagging app

DumbConvert does not put frames on a map itself; a geotagging app does that, by default the free
[Geotagger](https://github.com/alex-mcdermott/Image-GeoTagger-GUI). Its film mode places the scans along
the GPX track you recorded while shooting (a phone app such as a hiking or running logger): each frame
gets that point's place, altitude and time.

- **Settings › Dates and places › Geotagging app**: found by itself where Geotagger installs
  (`%LOCALAPPDATA%\Programs\Geotagger\Geotagger.exe` on Windows, `/Applications` on a Mac, `geotagger` on the
  PATH on Linux); **Choose…** picks it, or any other app that opens a folder given on its command line
  (`app <folder> [track.gpx …]`) and writes standard EXIF / XMP.
- **Right-click a roll › Geotag in Geotagger…** (or its key, unbound at first, in the Keys tab): choose
  the GPX tracks (optional; the folder is remembered) and the app opens with the roll's folder. Place the
  frames, **save there and close the app**: DumbConvert notices and imports at once. DumbConvert keeps
  working meanwhile.
- **Right-click a roll › Import Dates and Places** reads them again at any time: after tagging later, or
  with another app.
- Each frame gets its **own** date and place (the Exif tab shows them as the frame's values). An import
  replaces what an earlier import set; a value you typed or picked in DumbConvert is kept, and the status
  bar says how many were (Clear Selected, then import, to take the scans' ones).
- **Date and time**: an imported date keeps its time of day and its offset from UTC
  (`2024-06-21 14:32:05+02:00`). The Exif tab then shows the time beside the date and you can change it;
  the export writes *DateTimeOriginal* + *OffsetTimeOriginal*, XMP *DateCreated*, and the GPS time (UTC).
  The altitude goes in as *GPSAltitude*; typing or picking another place drops it.
- **What is read**: the scan's XMP sidecar first (`frame.xmp`, also `frame.raf.xmp`), then the scan's own
  EXIF (DNG, TIFF, JPEG, and the JPEG preview inside a Fujifilm RAF). No exiftool is needed.
- **The scan's own date and GPS are never taken for the film's.** The camera that photographed the negative
  wrote its own *DateTimeOriginal* (when the scan was made), and with a phone link the GPS of the desk it
  stood on. So a date only counts when it is more than an hour from the scan's *DateTimeDigitized*, which
  geotagging apps leave alone (a file without one: only a date with its UTC offset counts). A place counts unless it is
  the scanning camera's fix: a GPS time within a day of the scan, beside a date that was not changed. A pin
  set by hand (no GPS time) and a place from the film's track always count. When nothing comes in, the
  status bar says why (for example: the scans carry only the scanning camera's own date and GPS).
- Geotagger writes into DNG, TIFF and JPEG scans; a RAF gets a sidecar, the file itself or both, as its
  setting *Saving locations* says. All three are read. Turn on its film mode (Ctrl+M) before placing scans:
  without it a scan keeps the scanning time, and only its place comes in. A TIFF export carries the GPS in
  its XMP only (as before).

## Editing tools

- **Undo / Redo** (Cmd+Z / Cmd+Shift+Z), per frame. An edit becomes one step once you pause.
- **Hold for Before**: shows the automatic conversion without your adjustments (same crop).
- **Batch editing**: select several frames (Cmd/Shift-click) and any adjustment changes all of
  them. **Copy Settings / Paste to Selected** does the same between any frames. Crop, rotation
  and straightening always stay per frame.
- **Straighten**: ±15° slider, or **Auto**, which levels the picture using the film frame's edges.
  The empty corners are cropped away.
- **Turned scans**: a scan whose file says how it should be shown (EXIF Orientation, for example a raw
  turned or flipped in Lightroom) opens that way, and Rotate (J / L) and Mirror (M) turn it from there.
  A camera scan without it opens as the camera saw it, so a portrait frame comes in sideways: select
  the portrait frames and press J or L once to turn them all, or let Suggest Turns find some of them.
- **Suggest Turns** (right-click a roll, or put it on a key in the Keys tab): looks for frames of the roll
  that are sideways or upside down and lists them, each shown turned the suggested way, with a tick
  (on to begin with) and a choice of turn (left, right, 180°). **Turn N Frames** turns the ticked ones
  (the same rotation Rotate sets), and one Undo turns them all back. Cancel changes nothing. Nothing is
  ever turned without asking, because a guess from the picture is sometimes wrong: the person sees a
  wrong suggestion and unticks it, but a wrong turn made quietly would have to be found. Frames already
  turned, by you or in the scan's file (EXIF Orientation), are left as they are.
  A roll you add (Add Roll, or dropped on the roll side) is looked at by itself once all its thumbnails
  are in, and the same list opens if it has something to suggest; still nothing turns until you confirm.
  Settings ▸ New frames ▸ **Suggest turns for new rolls** turns this off. Rolls brought back from a saved
  session are not looked at again, and when several rolls are added their lists open one after another.
  The one cue is **clear sky**: smooth, bright blue along at least half of one side of the picture and
  none along the opposite side; that side goes up. On six real rolls (about 200 frames, the right way
  up taken from their finished frames in another converter) it suggested 8 turns, all right, but found
  only 8 of the 56 frames that needed one; on 670 more frames turned all four ways its 274 suggestions
  were all right (about one in seven of the turns needed). Frames without clear sky (people, rooms,
  overcast days, black and white) get no suggestion: turn those yourself. Brightness above vs below, texture below, long
  horizontal lines, white sky and small trained models were also tried: each found a few more frames
  but turned far more the wrong way (a blue pool or bed sheet read as sky, a bright window at one side).
- **Roll details**: film stock, camera, lens, date shot (2024 / 2024-06 / 2024-06-21), location
  and push/pull, and under **More details** format, process, lab, focal length, aperture, scanner,
  keywords and notes, all written into exported files. Below them, the roll's **lens correction**: none,
  or one of the flat fields listed in Settings (new rolls get the one chosen there).

## Export formats

**Export…** opens one dialog with every option: what to export (everything, this group, or the selected frames), format, size (full, long edge in pixels, or print size in cm at a dpi), colour space (sRGB, Display P3, Adobe RGB), a file-name pattern (see [File names](#file-names)), keep both or overwrite, one subfolder per roll, and Show in Finder (Explorer on Windows, the file manager on Linux). Every format gets the crop, rotation
and all adjustments, plus the roll's camera and film in its metadata.

| Format | Best for |
|---|---|
| JPEG | Sharing, anywhere |
| TIFF / PNG (16-bit) | Archiving, printing, editing without quality loss |
| HEIC (10-bit) | Small files with smooth gradients (Apple devices) |
| AVIF / WebP / JPEG XL | Very small files for the web |
| **DNG (compact, 14-bit, recommended)** | The best DNG for most uses. Editing further in any raw editor, at about the size of the original raw. The converted, cropped picture is stored like a camera raw: one 14-bit value per pixel in an RGGB pattern (linear, Adobe RGB primaries, lossless JPEG). The raw editor demosaics it again; fine colour edges soften slightly (avg error under 1 level out of 255). |
| **DNG (lossless, 16-bit, large files)** | The same picture with all three colours per pixel, exact 16-bit linear data. About 3× larger (≈85–105 MB for 24 MP), because film grain barely compresses. Saved as `*_lossless.dng`. |

JPEG XL has no Adobe RGB: with that colour space chosen, JPEG XL files are saved in Display P3.

## File names

Export and Rename Scans name files with the same pattern. Beside it, a few ready ones: **Original name**
(`{name}`), **Film - Format - Roll - Frame** (`{film} - {format} - Roll {roll_number} - {n}`, which gives
`Kodak Gold 200 - 35mm - Roll 7 - 12`) and **Roll_Frame** (`{roll}_{frame}`). The example under it shows the result.

| Token | |
|---|---|
| `{name}` | the scan's own file name, without its extension |
| `{roll}` | the roll's name (its folder's, unless you renamed it) |
| `{roll_number}` | the N of "Roll N" (also Roll7, roll_07) in the roll's name, else in the scan's |
| `{film}` | the film stock |
| `{format}` | 35mm, 120, 220, 127, 110 or 4x5 when the roll's or the scan's name says so, else the film stock's (NegPy's catalogue lists every stock as 35mm) |
| `{iso}` | the film's speed as shot: a 400 film pushed one stop is 800 |
| `{camera}`, `{lens}`, `{date}` | from the Exif tab (the frame's own, else the roll's); the date as 2024-06-21 |
| `{frame}` | the frame's number in the roll, two digits (01) |
| `{n}` | the same number without zeros in front (1) |
| `{frame:3}`, `{n:3}` | that number with three digits (001); any width works |

A token the app does not know, or a half-typed one, is left out; characters that files cannot have
become `-`.

## Rename Scans

Scans come off the camera as `DSCF1234.RAF`; **Rename Scans…** gives the files themselves names like
`Kodak Gold 200 - 35mm - Roll 7 - 12.RAF`. It renames the selected frames (right-click the filmstrip) or a whole
roll (right-click the roll, or **Rename Scans…** in its details; also an action you can put on a key). Only the
names change, never the files' content, and only when you press Rename.

- The window shows every scan's old and new name before anything happens. **First number** is the number the
  first frame gets ({frame}, {n}); the rest count on in the roll's order. Selected frames start from the first
  one's place in the roll.
- A name that cannot be used is marked ⚠ and Rename stays off: a file of that name is already there (never
  replaced), two frames would get one name (Windows and macOS see `a.raf` and `A.raf` as one), or the name is
  not allowed (Windows keeps `CON`, `NUL`, `COM1`…).
- **Sidecars** move with their scan: the files other raw editors keep beside it with its name
  (`DSCF1234.xmp`, `DSCF1234.RAF.xmp`, `.acr`, `.pp3`, `.dop`, `.fprc`) and a Capture One session's
  `CaptureOne/Settings*/DSCF1234.RAF.cos`. What they hold is not changed: a catalogue (Lightroom, Capture One)
  that knows a scan by its old name has to be told about the new one.
- Swapping names and changing only the case work: every file first gets a temporary name, then its new one.
  If anything fails halfway (a scan open in another program, a disconnected drive), every file gets its old name
  back and a message says why.
- The frames keep their adjustments, undo history and EXIF; the saved session and the recovery file name the
  new files.
- **Undo Rename** (in the status bar after a rename, in the Rename Scans window, or on a key) names the last batch
  back, also after a restart: the batch is kept in `last_rename.json` in the app's data folder.
- When a whole roll is renamed and its film and roll number are known, the roll itself can be named
  `<Film> - <format> - Roll N` too.

## Contact sheet

Every roll can be printed on one sheet, like a darkroom contact print: open the roll's details in
the left column and press **Contact Sheet** (or right-click the roll, or press **P**). The frames lie
on the paper at their real size, with their adjustments, in the roll's order. Options: paper size,
film (35mm, half frame, 120 sizes, or detected from the frames), strips of film with perforations and
edge print or upright frames in rows, black or white around the film, 150 or 300 dpi, and a line with
the roll's name, film, camera and date. Saved as JPEG (sRGB) next to the roll's exports; a roll that
does not fit continues on a second sheet. The sheet is drawn by NegPy's contact-sheet code.

## The files

| File | What it does |
|---|---|
| `simpleneg/engine.py` | Maps DumbConvert's sliders onto NegPy's `WorkspaceConfig` and calls its renderer. **Start here.** |
| `simpleneg/app.py` | The window: film strip, preview, sliders, export. |
| `simpleneg/keys.py` | Key bindings: the list of actions, the defaults, the keyboard drawing, saving. |
| `simpleneg/rename.py` | Rename Scans: checks the new names, renames scans with their sidecars (all or nothing), and names them back. |
| `vendor/negpy/` | NegPy's conversion engine (a trimmed copy, changed for this app). Its `docs/PIPELINE.md` explains the colour science. |

## How the controls map to NegPy

| DumbConvert | NegPy control |
|---|---|
| Contrast (1.00 = auto) | The contrast NegPy chose for the frame, scaled (+0.05 = about 3 % steeper). NegPy's own Grade cannot print softer than its automatic shadow floor, so DumbConvert reads the automatic result and prints it by hand with the new slope (`engine._with_contrast`) |
| Density (1.00 = auto) | Print Density (higher = darker) |
| Saturation | Chroma |
| C / M / Y | Cyan / Magenta / Yellow filtration, balanced so a step of each moves the picture equally (yellow ×1.40, magenta ×0.87). One step = 0.02; the fader covers the full range |
| L / Mirror / R | Rotation (quarter turns) / Flip horizontal |
| Crop: Edit / Auto | Manual crop rect / Auto Crop. Auto also levels a tilted scan (NegPy's frame-edge measure), unless you straightened it yourself |
| Auto WB | DumbConvert's own: makes the least colourful pixels neutral by setting C/M/Y |
| Refine ▸ Re-measure Inside Crop | Measures the film again inside the crop (`analysis_rect`), then Auto WB |
| Settings (gear tab) ▸ Lens correction | Flat field gain map from a photo of the bare light panel (NegPy's `compute_gain`): fixes uneven light and vignetting. A list of them by name (**Add Photo…**, **Rename…**, **Remove**), one per lens setup (35mm or 120, lens, height, aperture); the one chosen is for new rolls. Each roll picks its own in its details (or right-click the roll ▸ Lens Correction); changing it renders and measures only that roll again. A saved session keeps each roll's photo by its path, so it survives the list changing. The gain is computed in sensor layout (the photo's EXIF orientation not applied) and NegPy turns it like each scan's orientation, so scans flipped for the emulsion side or turned to portrait by their EXIF tag line up too. The map is stretched to each scan's size: a flat from the same camera lines up within a few pixels (a pixel-shift DNG and a RAF of the same sensor); one of another shape would be stretched, so shoot it with the camera that scans |
| Refine ▸ Light: Exposure, Highlights, Shadows, Whites, Blacks | Lightroom-like tone controls on the finished positive (`exposure_ev`, `tone_*`, Lab stage) |
| Refine ▸ Color: Temp / Tint | White balance on the positive, like a raw converter's (`wb_temp` / `wb_tint`); the dropper sets them from a spot that should be grey |
| Refine ▸ Color: Mixer | Hue, saturation and luminance per colour band, in Oklab (`hsl_*`); the dropper picks the band from the photo |
| Refine ▸ Finish: Print look | Lab print (the default, see below), None (a straight conversion) or one of NegPy's papers and minilab renderings (`paper_profile`) |
| (automatic) Dye separation | `dye_separation` 1.1 under white light, 1.0 under RGB light |
| Refine ▸ Finish: Glow | `glow_amount` (Lab stage): a soft glow around bright areas, like a minilab scan's soft focus |
| Refine ▸ Sharpen | `sharpen` (Lab stage), NegPy's default 0.25 |
| Refine ▸ Colour noise | `chroma_denoise` 0–3, default 1.0 (NegPy's 2.5 removes barely more speckle and costs some colour) |
| Heal Dust (H) | `manual_heal_strokes`: each click is a search area; NegPy repairs only what stands out from the film around it. Clicks are mapped to the raw scan with NegPy's UV grid, so crop and rotation can change later. Scroll for brush size; every spot is one undo step |
| Clean Area (A) | The shape you draw is filled with heal bands (`manual_heal_strokes`), so inside it NegPy repairs whatever stands out from the film around it and leaves clean film alone. Right-click a shape to remove it; each shape is one undo step. |
| Pick Grey (W) | DumbConvert's own: sets C/M/Y so the clicked spot comes out grey |
| (automatic) Film crosstalk | From the roll's film stock (`crosstalk_matrix`), the film's own dye matrix under either light |
| Settings ▸ Scanning light | White (a broadband panel: camera white balance in the decode, dye separation 1.1) or RGB (separate LEDs: a linear decode, no extra separation) |
| Settings ▸ Accent | The colour of what is chosen: purple, blue, gold or teal |

## Saving a session

There are no projects or sidecar files unless you ask for one (a catalog, below). The save icon in
the tab bar (Cmd+S, Ctrl+S on Windows and Linux) keeps the open rolls and their adjustments inside
the app; a dot beside it shows unsaved changes. Quitting with unsaved changes asks whether to save, and the next start offers the saved
session back. A crash loses nothing either: the work in progress is written to a small recovery
file every few seconds, in the app's data folder, and offered back at the next start.

**A catalog, if you want one.** To keep the session with the scans instead, for a drive you move
between computers, choose Save Catalog As… (Cmd+Shift+S, or the small arrow beside the save icon)
and save a `.dumbconvert` file next to your rolls, for instance `E:\Film\Film.dumbconvert` beside
`E:\Film\Kodak Gold 200 - Roll 7\`. While it is open its name is in the window's title and the save
icon saves into it. Open Catalog… (Cmd+O), Open Recent, dropping the file on the window, or opening
it with the app (a double-click, once you have told your system to open `.dumbconvert` files with
DumbConvert) brings it back; with unsaved rolls open, it asks to save them first. The next start
offers the catalog you last worked in, and a crash's work comes back into its catalog.

The catalog is a small JSON file (`"format": "dumbconvert-catalog"`, `"version": 1`). Each scan is
kept relative to the catalog's folder, with forward slashes, plus its absolute path as a hint: the
folder can move as a whole, to another drive letter (`F:\Film`) or a Mac (`/Volumes/Film`), and it
opens with everything in place. When the relative path finds nothing the absolute one is tried (the
catalog moved, the scans did not). A scan on another drive than the catalog has only its absolute
path. Settings that are paths (the flat field) are written the same way.

**Lens corrections go with it.** The list of flat fields in Settings, with their names and the one new
rolls get, is saved with the rolls: in the catalog (and in the saved session). Opening a catalog brings
its list, so a drive moved to another computer has its lens corrections ready; keep the flat-field
photos in the catalog's folder (`E:\Film\Flats\`) and they move with it. A catalog saved before
it kept the list leaves the list as it was. The list of the last session or catalog is also kept
in the app's preferences, for a session started without one.

**Missing scans.** A frame whose scan is in neither place stays in its roll, marked Missing in the
filmstrip, with the count on the roll's card; it keeps its adjustments and is saved with the rest,
and is left out of exports, contact sheets and the roll's colour baseline until it is found.
Right-click it (or the roll) › Locate… and show the folder it is in now: every missing frame that
kept the same layout around it is found with it, the other frames of the roll and the rolls beside
it (`E:\Film\Roll 7` found in `G:\Archive\Film\Roll 7` finds `E:\Film\Roll 8` in
`G:\Archive\Film\Roll 8`). The saved session works the same way: its missing frames are kept too.

The place search in the Exif tab sends the words you type to Photon (photon.komoot.io), a free
search over OpenStreetMap. No key or account is used, and nothing else leaves your computer.

## Why these defaults

DumbConvert starts from a more film-like setup than NegPy's neutral defaults:

| Setting | NegPy default | DumbConvert | Why |
|---|---|---|---|
| Look | Digital (a straight conversion) | Lab print | A straight scan conversion leaves out what printing on photo paper does to a negative's colour. Lab print adds it back, per film stock, from the makers' data sheets: a spectral simulation of each film exposed, scanned under a white LED by real camera sensors, and printed on the paper its maker pairs it with (`PRINT_CHARACTER` in `engine.py`, method in `tools/print_character/`). Kodak stocks turn yellows toward amber and blues toward teal with quieter greens; Fujifilm keeps lemon yellows and cooler greens. 70 % of the measured hue turns, with the overall colourfulness left as it is. |
| Crosstalk | off | the film's dye matrix (Generic C41 or the roll's stock), 1.0 | Under white light a camera mixes the dye layers a little; the film's own matrix unmixes the film. |
| Dye Separation | 1.0 | 1.1 (white light) | A small overall lift for what a broadband light and a Bayer sensor lose. |
| Cast Removal | 0.5 | 0.2 | Less neutralizing keeps the film's own colour character. |
| Skin Protection | 0.5 | 0.25 | Less damping of warm tones. |

To expose another NegPy control, find its field in `vendor/negpy/negpy/features/*/models.py`
(the comments there say what it does), add it to `Settings` in `engine.py`,
map it in `to_config()`, and add a `line(...)` row in `app.py`'s `_build_more` (the Refine section).

## Updating NegPy

```sh
cd vendor/negpy && git pull
cd ../.. && .venv/bin/pip install ./vendor/negpy/negpy_core
```

## License

DumbConvert includes NegPy, so the whole project is **GPLv3** (see `LICENSE`).
You can use and change it freely. If you share it, share the source under GPLv3 too.
