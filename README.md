# Photo Album Creator

Turn a folder of trip photos into a print-quality photo album. It rates the photos, leaves out screenshots, blurry
shots and near-duplicates, lays the pages out so they are filled edge to edge, and gives you a browser editor and a PDF
whose size you control.

## Features

- **Rating** (0-100 and 1-5 stars) from sharpness, exposure, contrast, resolution and faces: see [docs/rating.md](docs/rating.md)
- **Junk filter** (light / normal / strict): screenshots, blank frames, very blurry, tiny, document-like and forwarded
  images are left out with a reason and a one-click restore. Nothing is ever deleted
- **Page-filling layouts**: a slicing-tree engine sizes frames to the photos so pages are covered edge to edge
  (about 97% of the usable area on my test sets); classic templates, exact photos-per-page patterns and real print
  sizes (4x6, 5x7 ...) are also available
- **7 themes**: 3 classic Indian-album styles and 4 Gen Z styles, chosen automatically from the photos' colours,
  plus a style panel (borders, mat, shadow, page frame, background)
- **Browser editor**: move, resize, rotate, fine crop and zoom each photo, change layouts, swap photos, undo/redo
- **PDF size control**: `original`, `print` (300 ppi), `compact`, `share`, or a target size in MB: see [docs/pdf-size.md](docs/pdf-size.md)
- **Editable project** (`album.json`) saved next to your photos; the PDF carries a copy, so an album can be reopened from its PDF
- **Online version**: upload photos in the browser (sessions, limits, automatic cleanup) for small free servers: see [docs/online-deploy.md](docs/online-deploy.md)

## Quick start (macOS)

```bash
brew install pango
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
bash start.sh          # drag your photo folder in: it builds the album and opens the editor
```

## Command line

```bash
python3 -m album open   ~/Pictures/Trip            # folder, Trip.album or Trip.pdf: build or reopen
python3 -m album rate   --photos ~/Pictures/Trip   # ratings only
python3 -m album build  --photos ~/Pictures/Trip --title "Trip" --junk normal --best 150
python3 -m album render ~/Pictures/Trip/Trip.album --pdf-size print --also-share
python3 -m album web                               # online version (PORT and ALBUM_* environment variables)
```

More options are in [`album/README.md`](album/README.md). How the pieces fit together: [docs/architecture.md](docs/architecture.md).

## Tests

```bash
pip install pytest playwright && playwright install chromium   # editor tests need Chromium and poppler (pdftoppm)
python -m pytest tests -q
```

## Development notes

Built with AI pair-programming assistance (Claude). Not yet done: book mode, phone export of the best originals,
face search by person, and a browser-only version that needs no server.

## License

MIT
