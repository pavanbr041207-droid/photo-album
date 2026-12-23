"""Junk filter: decides which photos are left out of the album automatically, and why.

Nothing is ever deleted from disk. Every exclusion has a plain-language reason and can be restored in the editor.
Levels (each includes the previous): light < normal < strict.
"""
from __future__ import annotations

import os

LEVELS = {"off": 0, "light": 1, "normal": 2, "strict": 3}


def classify(prep, m: dict, score: float) -> dict | None:
    """Return {'level','reason'} for the mildest rule the photo breaks, or None if it looks like a real photo."""
    name = os.path.basename(prep.orig).lower()
    ext = os.path.splitext(name)[1]
    long_side, px = max(prep.width, prep.height), prep.width * prep.height
    faces = len(m.get("faces") or [])
    if "screenshot" in name or "screen shot" in name or (ext == ".png" and not prep.camera):
        return {"level": "light", "reason": "screenshot"}
    if m.get("lum_mean", .5) < .07 or m.get("lum_std", .2) < .025:
        return {"level": "light", "reason": "blank or lens covered"}
    if px < 700_000:
        return {"level": "normal", "reason": "too small to print"}
    if m.get("sharp_var", 100) < (10 if faces else 18):
        return {"level": "normal", "reason": "very blurry"}
    if m.get("text_like"):
        return {"level": "normal", "reason": "document or text image"}
    if not prep.camera and long_side <= 2000 and ext in (".jpg", ".jpeg"):
        return {"level": "normal", "reason": "forwarded or downloaded (no camera data)"}
    if score < 40:
        return {"level": "strict", "reason": "low quality score"}
    if faces and m.get("eyes") == 0 and not m.get("smile") and score < 55:
        return {"level": "strict", "reason": "eyes closed / poor expression"}
    return None
