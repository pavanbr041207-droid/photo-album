# PDF size control

`--pdf-size` on the command line, or the "PDF size" menu in the editor.

| Mode | What goes into the PDF |
|---|---|
| `original` | the photo's own pixels: JPEG and PNG are embedded as they are (with EXIF/HDR/preview data stripped losslessly when that saves at least 2%); HEIC is converted to JPEG q95 |
| `print` (default) | photos that would print above 300 ppi at their placed size are cropped to the visible part and resized to 300 ppi (Lanczos), JPEG q92 |
| `compact` | 220 ppi, q88 |
| `share` | 150 ppi, q82 |
| `250ppi` | any resolution you type |
| `200mb` | a target size: the highest resolution between 150 and 400 ppi whose estimate fits |

Rules that protect quality:

- A photo is resized only when its effective resolution is more than 5% above the target. Anything at or below the
  target is never touched or enlarged.
- Wide-gamut colour profiles (Display P3 on iPhones) are converted to sRGB whenever a photo is re-encoded.
- Cropping, zoom and rotation are clipping and transforms inside the PDF, so a photo kept as is is never re-encoded.
- `--also-share` writes a second, small `(share)` PDF next to the main one.

The estimate shown in the editor is based on pixel counts and typical JPEG bytes per pixel; real photos can differ by about 25%.
