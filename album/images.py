"""Photo discovery and preparation. Originals are never modified."""
from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageCms, ImageFile, ImageOps

try:  # HEIC/HEIF support (iPhone photos)
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF_OK = True
except Exception:  # pragma: no cover - depends on install
    HEIF_OK = False

PROXY_SIDE = 1200


def workers(cap: int) -> int:
    """Thread count: ALBUM_WORKERS if set (use 1 on tiny free servers), else min(cap, CPUs)."""
    w = os.environ.get("ALBUM_WORKERS")
    return max(1, int(w)) if w else max(1, min(cap, os.cpu_count() or 1))
Image.MAX_IMAGE_PIXELS = 600_000_000  # allow big panoramas, still bomb-safe
ImageFile.MAXBLOCK = 1 << 27          # optimize=True needs the whole encoded image in one block

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif"}
HEIF_EXT = {".heic", ".heif"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".3gp", ".mts", ".wmv"}


@dataclass
class Prepared:
    orig: str            # original file (untouched)
    src: str             # file embedded in the PDF (== orig when passthrough)
    width: int           # pixels, display orientation
    height: int
    reencoded: bool
    note: str            # why it was re-encoded ('' when passthrough)
    taken: datetime | None
    orient: int = 1      # EXIF orientation still to apply at render time (passthrough JPEG only: 1,3,6,8)
    proxy: str = ""      # upright <=1200px JPEG: the ONLY thing rating, faces, duplicates, themes and the editor read
    camera: bool = True  # EXIF Make/Model present (False for screenshots, downloads, forwarded images)
    needs_srgb: bool = False   # wide-gamut profile (Display P3 ...): converted when the PDF is made
    is_heif: bool = False
    mirrored: bool = False     # mirrored EXIF orientation: needs a pixel transpose when the PDF is made
    size: int = 0              # file size in bytes
    mtime_ns: int = 0


def discover(inputs, recursive=True):
    """Return (photos, skipped). skipped = [(path, reason)]. Videos are ignored.
    Hidden folders and *.album project folders are never scanned (they hold our own cache)."""
    photos, skipped, files = [], [], []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not d.endswith(".album"))
                files.extend(Path(root) / n for n in sorted(names))
                if not recursive:
                    break
        elif p.is_file():
            files.append(p)
        else:
            skipped.append((str(p), "not found: check the folder path (ls the folder first)"))
    seen = set()
    for f in files:
        name, ext = f.name, f.suffix.lower()
        if name.startswith("."):          # ._ AppleDouble, .DS_Store
            continue
        if ext in VIDEO_EXT:
            skipped.append((str(f), "video ignored"))
            continue
        if ext in HEIF_EXT and not HEIF_OK:
            skipped.append((str(f), "HEIC support missing: pip install pillow-heif"))
            continue
        if ext in PHOTO_EXT:
            key = str(f.resolve())
            if key not in seen:
                seen.add(key)
                photos.append(str(f))
        elif ext in {".aae", ".xmp", ".json", ".txt", ".pdf", ".command", ".sh"}:
            continue                      # sidecars and our own outputs: silent
        else:
            skipped.append((str(f), f"unsupported type {ext or '(none)'}"))
    return photos, skipped


def strip_jpeg_metadata(data: bytes) -> bytes:
    """Remove EXIF/XMP (APP1), MPF (APP2 'MPF') and bytes after EOI. Pixel data untouched.

    WeasyPrint re-encodes any JPEG that carries EXIF (default quality 75), so JPEGs are
    handed to it without APP1. The compressed image data is copied byte-for-byte.
    """
    if data[:2] != b"\xff\xd8":
        return data
    out = bytearray(b"\xff\xd8")
    i, n = 2, len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            return data                      # unexpected structure: leave file alone
        marker = data[i + 1]
        if marker == 0xFF:                   # fill byte
            i += 1
            continue
        if marker == 0xDA:                   # start of scan: rest is entropy data (+ later scans)
            eoi = data.find(b"\xff\xd9", i + 2)
            end = n if eoi < 0 else eoi + 2
            out += data[i:end]
            return bytes(out)
        seglen = int.from_bytes(data[i + 2:i + 4], "big")
        seg = data[i:i + 2 + seglen]
        payload = seg[4:]
        drop = marker == 0xE1 or (marker == 0xE2 and payload.startswith(b"MPF\x00"))
        if not drop:
            out += seg
        i += 2 + seglen
    return data


def _is_srgb(icc: bytes | None) -> bool:
    if not icc:
        return True
    try:
        desc = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc)))
        return "srgb" in desc.lower()
    except Exception:
        return True


def _can_convert(icc: bytes) -> bool:
    try:
        ImageCms.buildTransform(ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                ImageCms.createProfile("sRGB"), "RGB", "RGB")
        return True
    except Exception:
        return False


def _to_srgb(im: Image.Image, icc: bytes) -> Image.Image:
    src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
    dst = ImageCms.createProfile("sRGB")
    mode = "RGBA" if im.mode in ("RGBA", "LA") else "RGB"
    return ImageCms.profileToProfile(
        im.convert(mode), src, dst, outputMode=mode,
        renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
        flags=ImageCms.Flags.BLACKPOINTCOMPENSATION)


def _taken(im: Image.Image, path: str):
    try:
        ex = im.getexif()
        raw = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)
        if raw:
            return datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    try:
        return datetime.fromtimestamp(os.path.getmtime(path))
    except OSError:
        return None


def _proxy_key(path: str, st) -> str:
    return hashlib.sha1(f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}|p2".encode()).hexdigest()[:16]


def prepare(path: str, cache_dir: str, heic_lossless=False, bitexact=False) -> Prepared:
    """Read metadata and make ONE small upright working copy (proxy). Nothing is converted here:
    full-size conversion (HEIC, colour profile, resizing) happens only when the PDF is made."""
    ext = Path(path).suffix.lower()
    st = os.stat(path)
    pdir = os.path.join(cache_dir, "proxy")
    os.makedirs(pdir, exist_ok=True)
    proxy = os.path.join(pdir, _proxy_key(path, st) + ".jpg")
    is_heif, jpeg = ext in HEIF_EXT, ext in (".jpg", ".jpeg")
    with Image.open(path) as im:
        exif = im.getexif()
        icc = im.info.get("icc_profile")
        orient = exif.get(0x0112, 1) or 1
        taken = _taken(im, path)
        w, h = im.size
        camera = bool(exif.get(0x010F) or exif.get(0x0110))
        if jpeg and orient in (5, 6, 7, 8):
            w, h = h, w
        mirrored = jpeg and orient in (2, 4, 5, 7)
        needs_srgb = (not bitexact) and (not _is_srgb(icc)) and _can_convert(icc)
        if not os.path.exists(proxy):
            im.draft("RGB", (PROXY_SIDE * 2, PROXY_SIDE * 2))      # JPEG: decode at reduced size
            im.load()
            px = ImageOps.exif_transpose(im)
            if px.mode not in ("RGB", "L"):
                px = px.convert("RGB")
            px.thumbnail((PROXY_SIDE, PROXY_SIDE), Image.LANCZOS)
            if needs_srgb and icc:
                px = _to_srgb(px.convert("RGB"), icc)
            tmp = proxy + f".{os.getpid()}.tmp"
            px.convert("RGB").save(tmp, "JPEG", quality=88)
            os.replace(tmp, proxy)
    note = "HEIC cannot be embedded in PDF; converted when the PDF is made" if is_heif else (
        "mirrored EXIF orientation needs a pixel transpose" if mirrored else "")
    keep = orient if (jpeg and orient in (3, 6, 8)) else 1
    return Prepared(path, path, w, h, bool(is_heif or mirrored), note, taken, keep, proxy, camera, needs_srgb,
                    is_heif, mirrored, st.st_size, st.st_mtime_ns)


def open_upright(prep: Prepared) -> Image.Image:
    """Full-resolution, upright, sRGB (if the file had a wide-gamut profile) copy of the original."""
    with Image.open(prep.orig) as im:
        icc = im.info.get("icc_profile")
        im.load()
        out = ImageOps.exif_transpose(im)
    if out.mode not in ("RGB", "RGBA", "L", "LA"):
        out = out.convert("RGB")
    if prep.needs_srgb and icc and _can_convert(icc):
        out = _to_srgb(out, icc)
    return out


def materialize(prep: Prepared, cache_dir: str, lossless=False, quality=95) -> str:
    """A full-size file that can be embedded when the original cannot (HEIC, mirrored). Cached."""
    if not (prep.is_heif or prep.mirrored):
        return prep.orig
    st = os.stat(prep.orig)
    png = lossless or False
    tag = hashlib.sha1(f"{prep.orig}|{st.st_mtime_ns}|{st.st_size}|{png}|{quality}".encode()).hexdigest()[:16]
    d = os.path.join(cache_dir, "full")
    os.makedirs(d, exist_ok=True)
    dest = os.path.join(d, tag + (".png" if png else ".jpg"))
    if not os.path.exists(dest):
        im = open_upright(prep)
        tmp = dest + f".{os.getpid()}.tmp"
        if png:
            im.save(tmp, "PNG", compress_level=6)
        else:
            im.convert("RGB").save(tmp, "JPEG", quality=quality, subsampling=1, optimize=True)
        os.replace(tmp, dest)
    return dest
