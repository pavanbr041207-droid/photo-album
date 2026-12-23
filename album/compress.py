"""PDF size control. Decides, per placed photo, what actually goes into the PDF.

original : the file's own pixels (JPEG/PNG bytes kept, extra iPhone data stripped losslessly).
print    : photos above 300 ppi at their printed size are resampled down to 300 ppi (Lanczos), JPEG q92.
compact  : 220 ppi, q88.        share : 150 ppi, q82.        custom : your ppi / quality / target size.
A photo that is already at or below the target resolution is never resampled or enlarged.
"""
from __future__ import annotations

import dataclasses
import hashlib
import math
import os
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from . import images
from .layouts import crop_geometry

MODES = {"original": {"ppi": None, "q": 95, "sub": 1}, "print": {"ppi": 300.0, "q": 92, "sub": 1},
         "compact": {"ppi": 220.0, "q": 88, "sub": 2}, "share": {"ppi": 150.0, "q": 82, "sub": 2}}
BPP = {92: .36, 88: .27, 82: .19}          # typical JPEG bytes per pixel at these qualities (4:2:2 / 4:2:0)


def cfg(mode="print", ppi=None, quality=None) -> dict:
    base = dict(MODES.get(mode, MODES["print"]))
    base["mode"] = mode if mode in MODES else "custom"
    if ppi:
        base["ppi"] = float(ppi)
        base["mode"] = "custom"
    if quality:
        base["q"] = int(quality)
        base["mode"] = "custom"
    return base


def _bpp(q):
    ks = sorted(BPP)
    return BPP[min(ks, key=lambda k: abs(k - q))]


def _geom(pl):
    ph = pl.photo
    return crop_geometry(ph.prep.width, ph.prep.height, pl.inner.w, pl.inner.h, pl.cx, pl.cy, pl.zoom)


def _visible(pl):
    """Visible source rectangle in pixels (x0, y0, x1, y1) or None when the photo does not fill the frame."""
    left, top, W, H, s = _geom(pl)
    iw, ih = pl.inner.w, pl.inner.h
    if W < iw - 1e-6 or H < ih - 1e-6:
        return None
    pw, ph = pl.photo.prep.width, pl.photo.prep.height
    return (max(0, math.floor(-left / s)), max(0, math.floor(-top / s)),
            min(pw, math.ceil((iw - left) / s)), min(ph, math.ceil((ih - top) / s)))


def _key(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:20]


def _strip_copy(path: str, dest: str) -> bool:
    """Lossless: drop EXIF/XMP/HDR-gain-map/previews. True if the copy is at least 2% smaller."""
    with open(path, "rb") as f:
        raw = f.read()
    out = images.strip_jpeg_metadata(raw)
    if len(out) > len(raw) * 0.98:
        return False
    tmp = dest + f".{os.getpid()}.tmp"
    with open(tmp, "wb") as f:
        f.write(out)
    os.replace(tmp, dest)
    return True


def derive(pl, c: dict, cache: str, heic_lossless=False) -> dict:
    """Point placement `pl` at the file that should be embedded. Returns stats for the report."""
    prep = pl.photo.prep
    ext = os.path.splitext(prep.orig)[1].lower()
    out_dir = os.path.join(cache, "pdf")
    os.makedirs(out_dir, exist_ok=True)
    left, top, W, H, s = _geom(pl)
    vis = _visible(pl)
    ppi_src = 25.4 / s
    src_px = (vis[2] - vis[0]) if vis else prep.width
    target = c["ppi"]
    resample = target is not None and ppi_src > target * 1.05
    convert = prep.is_heif or prep.mirrored or (prep.needs_srgb and (resample or c["mode"] != "original"))
    jpeg = ext in (".jpg", ".jpeg") and not (prep.is_heif or prep.mirrored)
    stat = {"kind": "pass", "in": prep.size, "out": prep.size}
    if not resample and not convert:
        dest = os.path.join(out_dir, _key("strip", prep.orig, prep.size) + ".jpg")
        if jpeg and (os.path.exists(dest) or _strip_copy(prep.orig, dest)):
            new = dataclasses.replace(prep, src=dest)
            stat.update(kind="strip", out=os.path.getsize(dest))
        else:
            new = prep
            stat["out"] = prep.size
        pl.photo = dataclasses.replace(pl.photo, prep=new)
        return stat
    # ---- re-encode (resample and/or convert); crop to the visible part only when shrinking
    box = vis if (resample and vis) else (0, 0, prep.width, prep.height)
    new_w, new_h = box[2] - box[0], box[3] - box[1]
    scale = 1.0
    if resample:
        vis_ppi = (box[2] - box[0]) / (pl.inner.w / 25.4)
        scale = min(1.0, target / vis_ppi)
        new_w, new_h = max(8, round(new_w * scale)), max(8, round(new_h * scale))
    png = ext == ".png" or (prep.is_heif and heic_lossless)
    q = c["q"] if resample else max(c["q"], 94)
    dest = os.path.join(out_dir, _key("re", prep.orig, prep.size, box, new_w, new_h, q, c["sub"], png) + (".png" if png else ".jpg"))
    if not os.path.exists(dest):
        im = images.open_upright(prep)
        if box != (0, 0, prep.width, prep.height):
            im = im.crop(box)
        if (new_w, new_h) != im.size:
            im = im.resize((new_w, new_h), Image.LANCZOS, reducing_gap=3.0)
        tmp = dest + f".{os.getpid()}.tmp"
        if png:
            im.save(tmp, "PNG", compress_level=6)
        else:
            im.convert("RGB").save(tmp, "JPEG", quality=q, subsampling=c["sub"], optimize=True)
        os.replace(tmp, dest)
    new = dataclasses.replace(prep, src=dest, width=new_w, height=new_h, orient=1, is_heif=False, mirrored=False)
    pl.photo = dataclasses.replace(pl.photo, prep=new)
    if resample and vis:
        pl.cx, pl.cy, pl.zoom = .5, .5, 1.0       # the file now holds exactly the visible part
    stat.update(kind="resample" if resample else "convert", out=os.path.getsize(dest))
    return stat


def derive_all(placements, c: dict, cache: str, heic_lossless=False, progress=None, workers=None):
    workers = workers or images.workers(6)
    done = [0]

    def work(pl):
        r = derive(pl, c, cache, heic_lossless)
        done[0] += 1
        if progress:
            progress(done[0], len(placements))
        return r
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(work, placements))


# ------------------------------------------------------------------ size estimate (no pixels decoded)
def estimate(slots, photos: dict, c: dict) -> int:
    """slots: [(slot dict, photo dict)] -> estimated PDF image bytes. Accurate to about 25%."""
    total = 0
    for sl, p in slots:
        iw, ih = sl["inner"][2], sl["inner"][3]
        size = p.get("size") or 0
        pw, ph = p["w"], p["h"]
        left, top, W, H, s = crop_geometry(pw, ph, iw, ih, sl["cx"], sl["cy"], sl["zoom"])
        covers = W >= iw - 1e-6 and H >= ih - 1e-6
        vis_w = min(pw, math.ceil(iw / s)) if covers else pw
        vis_h = min(ph, math.ceil(ih / s)) if covers else ph
        ppi = 25.4 / s
        target = c["ppi"]
        if target is not None and ppi > target * 1.05:
            k = target / ppi
            total += (vis_w * k) * (vis_h * k) * _bpp(c["q"])
        elif p.get("heif") or p.get("needs_srgb") or p.get("mirrored"):
            total += pw * ph * .55
        else:
            total += size * .93
    return int(total)


def solve_target_mb(slots, photos, target_mb: float, q=88):
    """Highest ppi (150..400) whose estimate fits target_mb. -> (ppi, estimate_bytes, reachable)."""
    lo, hi, best = 150.0, 400.0, None
    c = {"ppi": hi, "q": q, "sub": 2, "mode": "custom"}
    for _ in range(14):
        mid = (lo + hi) / 2
        c["ppi"] = mid
        e = estimate(slots, photos, c)
        if e <= target_mb * 1e6:
            best, lo = (mid, e), mid
        else:
            hi = mid
    if best:
        return best[0], best[1], True
    c["ppi"] = 150.0
    return 150.0, estimate(slots, photos, c), False
