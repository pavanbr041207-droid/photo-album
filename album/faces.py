"""Face boxes + smile / eyes-open proxies (OpenCV Haar cascades, no model download).

Approximate by design: a smile or open eyes is inferred when the cascade fires, so treat the
numbers as a ranking aid. Needs opencv-python-headless<5 (OpenCV 5 wheels ship without cascades).
"""
from __future__ import annotations

import os
import threading

import numpy as np
from PIL import Image, ImageOps

_TLS = threading.local()


def _cascade(name):
    """One classifier per thread: OpenCV cascades are NOT thread-safe (shared use raises
    'scaleIdx < scaleData->size()' assertion errors on multi-core machines)."""
    import cv2
    cache = getattr(_TLS, "cache", None)
    if cache is None:
        cache = _TLS.cache = {}
    if name not in cache:
        p = os.path.join(cv2.data.haarcascades, name)
        cache[name] = cv2.CascadeClassifier(p) if os.path.exists(p) else None
    return cache[name]


def available() -> bool:
    try:
        return _cascade("haarcascade_frontalface_default.xml") is not None
    except Exception:
        return False


def analyze(path: str, max_side=900) -> dict:
    """{'boxes': [(x1,y1,x2,y2) normalised], 'smile': share|None, 'eyes': share|None, 'area': largest face frac}"""
    out = {"boxes": [], "smile": None, "eyes": None, "area": 0.0}
    if not available():
        return out
    import cv2
    try:
        with Image.open(path) as im:
            im.draft("RGB", (max_side, max_side))
            im = ImageOps.exif_transpose(im).convert("L")
            im.thumbnail((max_side, max_side))
            g = np.asarray(im)
    except Exception:
        return out
    h, w = g.shape
    eq = cv2.equalizeHist(g)
    m = max(24, int(min(w, h) * .05))
    try:
        found = _cascade("haarcascade_frontalface_default.xml").detectMultiScale(eq, 1.1, 6, minSize=(m, m))
    except Exception:                      # never let one odd photo stop an album
        return out
    if len(found) == 0:
        return out
    smile_c, eye_c = _cascade("haarcascade_smile.xml"), _cascade("haarcascade_eye.xml")
    smiles = eyes = 0
    for x, y, fw, fh in found:
        out["boxes"].append((float(x / w), float(y / h), float((x + fw) / w), float((y + fh) / h)))
        out["area"] = max(out["area"], fw * fh / (w * h))
        try:
            if smile_c is not None:
                roi = eq[y + int(fh * .55): y + fh, x: x + fw]
                if roi.size and len(smile_c.detectMultiScale(roi, 1.7, 20, minSize=(max(12, fw // 4),) * 2)):
                    smiles += 1
            if eye_c is not None:
                roi = eq[y + int(fh * .15): y + int(fh * .6), x: x + fw]
                if roi.size and len(eye_c.detectMultiScale(roi, 1.1, 6, minSize=(max(8, fw // 10),) * 2)):
                    eyes += 1
        except Exception:
            pass
    out["smile"] = smiles / len(found) if smile_c is not None else None
    out["eyes"] = eyes / len(found) if eye_c is not None else None
    return out
