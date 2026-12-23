"""Automatic photo rating (0-100 and 1-5 stars) and near-duplicate detection.

Quality: sharpness, exposure, contrast, resolution. People: face size, smiles, eyes open.
Landscapes are judged on quality and colour only, so they are not punished for having no faces.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps

from . import faces as faces_mod


def _clip(x, lo=0.0, hi=1.0):
    return float(min(hi, max(lo, x)))


def _lap_var(g: np.ndarray) -> float:
    try:
        import cv2
        return float(cv2.Laplacian(g, cv2.CV_64F).var())
    except Exception:
        g = g.astype(float)
        lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
        return float(lap.var())


def _thumb(path, side=640):
    with Image.open(path) as im:
        im.draft("RGB", (side * 2, side * 2))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((side, side))
        return im.copy()


def dhash(path, size=8) -> int:
    with Image.open(path) as im:
        im.draft("L", (128, 128))
        g = ImageOps.exif_transpose(im).convert("L").resize((size + 1, size), Image.LANCZOS)
    a = np.asarray(g, dtype=int)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def measure(src_path: str, px: int, detect_faces=True) -> dict:
    im = _thumb(src_path)
    rgb = np.asarray(im).astype(float) / 255.0
    lum = rgb @ np.array([.299, .587, .114])
    g8 = (lum * 255).astype("uint8")
    sharp_var = _lap_var(g8)
    mx, mn = rgb.max(axis=2), rgb.min(axis=2)
    sat = float(np.mean(np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)))
    gx = np.abs(np.diff(lum, axis=1))[:-1, :]
    gy = np.abs(np.diff(lum, axis=0))[:, :-1]
    edge = float(((gx + gy) > .25).mean())
    bright, dark = float((lum > .82).mean()), float((lum < .2).mean())
    text_like = bool(edge > .05 and (1 - bright - dark) < .25 and (bright > .5 or dark > .5))
    m = {
        "text_like": text_like,
        "sharp_var": round(sharp_var, 1),
        "clip_hi": round(float((lum > .98).mean()), 4), "clip_lo": round(float((lum < .02).mean()), 4),
        "lum_mean": round(float(lum.mean()), 3), "lum_std": round(float(lum.std()), 3),
        "sat": round(sat, 3), "px": int(px), "faces": [], "smile": None, "eyes": None, "face_area": 0.0,
    }
    if detect_faces:
        f = faces_mod.analyze(src_path)
        m.update(faces=[[round(v, 4) for v in b] for b in f["boxes"]], smile=f["smile"], eyes=f["eyes"],
                 face_area=round(f["area"], 4))
    return m


def score(m: dict) -> tuple[float, list]:
    """-> (0-100, notes)."""
    notes = ["could not analyse"] if m.get("failed") else []
    sharp = _clip((np.log10(m["sharp_var"] + 1) - .8) / 2.0)
    clipped = m["clip_hi"] + m["clip_lo"]
    expo = 1 - _clip(2.5 * clipped)
    expo *= 1 - .5 * _clip((abs(m["lum_mean"] - .5) - .2) / .3)
    contrast = _clip(m["lum_std"] / .25)
    colour = _clip(m["sat"] / .5)
    res = _clip(m["px"] / 8e6)
    if sharp < .35:
        notes.append("soft or blurry")
    if m["clip_hi"] > .12:
        notes.append("blown highlights")
    if m["lum_mean"] < .22:
        notes.append("underexposed")
    quality = .45 * sharp + .25 * expo + .15 * contrast + .15 * res
    nfaces = len(m["faces"])
    if nfaces:
        size = _clip(m["face_area"] / .04) if m["face_area"] < .04 else _clip(1 - (m["face_area"] - .25) / .5)
        smile = m["smile"] if m["smile"] is not None else .4
        eyes = m["eyes"] if m["eyes"] is not None else .7
        people = .30 + .25 * size + .25 * smile + .20 * eyes
        s = .55 * quality + .45 * people
        notes.append(f"{nfaces} face{'s' if nfaces > 1 else ''}")
        if m["smile"]:
            notes.append("smiling")
        if m["eyes"] is not None and m["eyes"] < .5:
            notes.append("eyes maybe closed")
    else:
        s = .85 * quality + .15 * colour
    return round(100 * _clip(s), 1), notes


def stars_from_scores(scores: list[float]) -> list[int]:
    """Percentile based so every trip gets a spread: top 10% = 5, next 20% = 4, 40% = 3, 20% = 2, rest 1."""
    if not scores:
        return []
    order = np.argsort(np.argsort(-np.asarray(scores)))       # rank 0 = best
    n = len(scores)
    out = []
    for r in order:
        q = r / n
        out.append(5 if q < .10 else 4 if q < .30 else 3 if q < .70 else 2 if q < .90 else 1)
    return out


def find_duplicates(items, ham=8, seconds=180, strict_ham=4):
    """items: [(id, dhash, taken datetime|None, score)] -> {dupe_id: best_id}. Best score survives."""
    n = len(items)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            d = hamming(items[i][1], items[j][1])
            ti, tj = items[i][2], items[j][2]
            near = ti is not None and tj is not None and abs((ti - tj).total_seconds()) <= seconds
            if d <= strict_ham or (d <= ham and near):
                parent[find(i)] = find(j)
    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    res = {}
    for g in groups.values():
        if len(g) > 1:
            best = max(g, key=lambda k: items[k][3])
            for k in g:
                if k != best:
                    res[items[k][0]] = items[best][0]
    return res


def measure_safe(src_path: str, px: int, detect_faces=True) -> dict:
    """measure() that never raises: retries without faces, then falls back to neutral metrics."""
    for faces_on in ((detect_faces, False) if detect_faces else (False,)):
        try:
            return measure(src_path, px, faces_on)
        except Exception:
            continue
    return {"sharp_var": 100.0, "clip_hi": 0.0, "clip_lo": 0.0, "lum_mean": .5, "lum_std": .2, "sat": .3, "px": int(px),
            "faces": [], "smile": None, "eyes": None, "face_area": 0.0, "failed": True}


def dhash_safe(path: str) -> int:
    try:
        return dhash(path)
    except Exception:
        import random
        return random.getrandbits(64)            # unique: an unreadable photo is never called a duplicate
