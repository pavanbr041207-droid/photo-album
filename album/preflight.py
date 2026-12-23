"""Print-resolution checks on the actual placement (after crop)."""
from __future__ import annotations

GOOD, OK, SOFT = 250, 200, 150


def effective_ppi(pl) -> float:
    from .layouts import crop_geometry
    ph = pl.photo
    *_, mm_per_px = crop_geometry(ph.w, ph.h, pl.inner.w, pl.inner.h, pl.cx, pl.cy, pl.zoom)
    return 25.4 / mm_per_px


def grade(ppi: float) -> str:
    return "excellent" if ppi >= GOOD else "good" if ppi >= OK else "soft" if ppi >= SOFT else "LOW"


def summarize(pages):
    rows = []
    for n, page in enumerate(pages, 1):
        for pl in page:
            ppi = effective_ppi(pl)
            rows.append((n, pl.photo.prep.orig, ppi, grade(ppi), pl.mode))
    return rows
