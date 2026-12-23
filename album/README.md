# album: print-quality Indian-style photo album (PDF)

## Install (Mac)
    brew install pango            # WeasyPrint needs it
    pip install "weasyprint>=68" pillow pillow-heif   # (pypdf + pytest only for tests)

## Use (the easy way)
    bash start.sh        # drag your photo folder in. First time: rates, builds, opens the editor. Next time: reopens where you stopped.

Everything is saved INSIDE your photo folder:
* `Trip.album/album.json`  the editable file (like a .psd: every page and frame, linked to your originals)
* `Trip.album/cache/`      working copies and previews; safe to delete, rebuilt automatically
* `Trip.pdf`               the print file. It carries a copy of album.json, so `python3 -m album open Trip.pdf`
                           brings the editable album back (needs `pip install pypdf` and the original photos)

## Step by step
    python3 -m album open  ~/Pictures/Trip            # folder, Trip.album, or Trip.pdf
    python3 -m album rate  --photos ~/Pictures/Trip   # ratings only
    python3 -m album build --photos ~/Pictures/Trip --title "Trip" --junk normal --best 150
    python3 -m album render ~/Pictures/Trip/Trip.album --pdf-size print --also-share
    python3 -m album --photos ~/Pictures/Trip         # one shot: build + PDF

## PDF size (`--pdf-size`, or the menu in the editor)
* `original` your photos' own pixels (extra iPhone data stripped losslessly; HEIC converted)
* `print` (default) photos above 300 ppi at their printed size are resized to 300 ppi (Lanczos), JPEG q92
* `compact` 220 ppi, `share` 150 ppi, `250ppi`, or a target like `200mb`. `--also-share` writes a second small PDF.
A photo already at or below the target resolution is never touched or enlarged.

## What gets left out (`--junk off|light|normal|strict`, `--best N`, `--min-stars K`)
Nothing is ever deleted. Every exclusion has a reason shown in the editor library, and one click restores it.
* light: screenshots, blank or lens-covered frames.   * normal (default): + very blurry, tiny, document-like,
  forwarded or downloaded images without camera data, near-duplicates.   * strict: + low scores, closed eyes.

## Layout (`--layout fill|classic`, `--margin`, `--gap`)
`fill` (default) sizes frames to the photos' shapes so pages are covered edge to edge (about 97% of the usable area).
Styles: `--border none|thin|thick|double|keyline|corners`, `--shadow`, `--no-page-frame`; all adjustable live in the editor.

Rating (0-100, 1-5 stars): sharpness, exposure, contrast, resolution, plus faces (size, smiling, eyes open).
It judges technical quality, not content, so the junk filter above handles screenshots and documents.
Smile and eyes are approximate (OpenCV Haar), so check `rate` output on your own photos.

Themes (default `--theme auto` analyses your photos and picks one; the report says why):
* Classic: `floral` (ivory/maroon/gold), `wedding` (deep maroon/gold), `heritage` (cream/emerald/gold, Karnataka temple border)
* Gen Z: `polaroid` (tilted polaroids, tape, doodles, date captions), `y2k` (pastel gradient stickers, sparkles),
  `film` (35mm strip, orange date stamp), `minimal` (editorial grid, hairlines)
* `--vibe classic|genz` limits auto-pick. `--theme X --match-palette` tints any theme with the trip's colours.
  Auto-pick tints by default (`--no-palette` to keep the theme's own colours).
* The picker is a heuristic on colour, brightness, greenery, pastel tones and how many photos have faces.
  It does not recognise scenes (temple vs beach). Override any time with `--theme`.
Sizes: A4, A4L, A3, A3L, SQ20 (20 cm square), SQ30 (30 cm square). Default bleed 3 mm (`--bleed 0` to disable, `--crop-marks`).

## Quality rules (tested in tests/test_album.py)
* JPEG and PNG: original bytes go into the PDF. Decoded pixels inside the PDF equal the original (test).
* Never downscaled. Crops are PDF clips, so nothing is re-encoded for cropping.
* EXIF rotation is applied with a PDF transform, not by re-saving pixels.
* HEIC cannot live inside a PDF. It is decoded once and saved as JPEG q98 4:4:4
  (`--heic-lossless` writes PNG instead). The report lists every re-encoded file.
* Wide-gamut files (Display P3, Adobe RGB) are converted to sRGB because PDF viewers ignore
  embedded JPEG profiles and would show them dull. `--bitexact` disables this.
* A photo whose crop would lose >25% of the picture, or would cut a detected face, is shown whole.
* Print check reports effective ppi per photo: >=250 excellent, >=200 good, >=150 soft, below LOW.

## Known WeasyPrint trap (handled)
WeasyPrint re-encodes any JPEG that has EXIF at Pillow's default quality (75). Every phone photo
has EXIF. `render.make_fetcher()` hands it the JPEG without APP1 so the original stream is embedded.
Do not remove it; `test_pdf_jpeg_is_not_recompressed` guards this.
