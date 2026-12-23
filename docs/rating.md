# How rating and the junk filter work

Rating judges **technical quality**, not what is in the picture.

## Score (0-100)

Each photo is measured on a 640 px copy: sharpness (variance of the Laplacian), exposure (clipped highlights and
shadows, average brightness), contrast, colourfulness and its resolution in pixels.

- quality = 0.45 sharpness + 0.25 exposure + 0.15 contrast + 0.15 resolution
- photos with faces: score = 0.55 quality + 0.45 people, where people = 0.30 + 0.25 face size + 0.25 smiling + 0.20 eyes open
- photos without faces: score = 0.85 quality + 0.15 colour (so landscapes are not punished for having no people)

Smile and eyes-open come from OpenCV Haar cascades, so they are approximate. Check `python -m album rate` on your own photos.

## Stars (1-5)

Relative to the album: the top 10% get 5 stars, the next 20% get 4, the next 40% get 3, the next 20% get 2, the last
10% get 1. A star rating you set in the editor always wins.

## Near-duplicates

A 64-bit difference hash is compared between photos. Two photos are duplicates when they differ in at most 4 bits, or
in at most 8 bits and were taken within 3 minutes. The highest-scoring photo of a group stays.

## Junk filter (`--junk off|light|normal|strict`)

Each rule has a level; a photo is left out when its level is at or below the chosen one.

| Level | Rule |
|---|---|
| light | file name contains "screenshot", or a PNG with no camera data; blank or lens-covered frame |
| normal | fewer than 0.7 megapixels; very blurry; document or text image; JPEG without camera data that is 2000 px or smaller (forwarded or downloaded) |
| strict | quality score below 40; faces with eyes closed and no smile and a score below 55 |

Near-duplicates are left out at every level except `off`. Nothing is deleted: every excluded photo is listed in the
editor with its reason and can be restored. `--best N` keeps only the N best photos and `--min-stars K` drops photos below K stars.
