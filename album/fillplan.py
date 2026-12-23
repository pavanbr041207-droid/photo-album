"""Page-filling layout engine (default).

Every page is a slicing tree: photos are placed side by side or stacked, each cut splits the space in proportion
to the photos' shapes, so frames tile the page edge to edge with only the gap between them. The tree and the photo
order with the least cropping, no cut-off faces, and the biggest frames for the best-rated photos wins.
"""
from __future__ import annotations

import itertools
from functools import lru_cache

from .layouts import MAT, Page, Rect, _focus_window, _rating, place_exact

BETA = .15          # how much extra area a top-rated photo is allowed to claim
HARD_CROP = .35     # beyond this much cropped away a layout is heavily penalised


def content_rect(W, H, theme, margin_scale=1.0):
    """(x, y, w, h) available for photos on a page."""
    base = theme.margin_k * min(W, H) * .72 * margin_scale
    floor = {"film": 17.0, "minimal": 15.0, "polaroid": 14.0}.get(theme.style, 12.5)
    m = max(base, floor * min(1.0, max(.5, margin_scale)))
    top = m + (4 if theme.pn_style == "corner" else 0)
    bottom = m + (0 if theme.pn_style == "corner" else 9.5)
    return m, top, W - 2 * m, H - top - bottom


@lru_cache(maxsize=None)
def _trees(n):
    """All slicing trees over leaves 0..n-1 kept in order: int | (cut, left, right), cut in 'V','H'."""
    def rec(a, b):
        if b - a == 1:
            return [a]
        out = []
        for k in range(a + 1, b):
            for cut in "VH":
                for l in rec(a, k):
                    for r in rec(k, b):
                        out.append((cut, l, r))
        return out
    return tuple(rec(0, n))


def _aspect(tree, A):
    if isinstance(tree, int):
        return A[tree]
    cut, l, r = tree
    al, ar = _aspect(l, A), _aspect(r, A)
    return al + ar if cut == "V" else 1.0 / (1.0 / al + 1.0 / ar)


def _tile(tree, x, y, w, h, A, gap, out):
    if isinstance(tree, int):
        out[tree] = (x, y, w, h)
        return
    cut, l, r = tree
    al, ar = _aspect(l, A), _aspect(r, A)
    if cut == "V":
        wl = (w - gap) * al / (al + ar)
        _tile(l, x, y, wl, h, A, gap, out)
        _tile(r, x + wl + gap, y, w - gap - wl, h, A, gap, out)
    else:
        hl = (h - gap) * (1 / al) / (1 / al + 1 / ar)
        _tile(l, x, y, w, hl, A, gap, out)
        _tile(r, x, y + hl + gap, w, h - gap - hl, A, gap, out)


def _perms(n):
    idx = list(range(n))
    if n <= 4:
        return list(itertools.permutations(idx))
    out = [tuple(idx)]
    for i in range(n - 1):
        p = idx[:]
        p[i], p[i + 1] = p[i + 1], p[i]
        out.append(tuple(p))
    return out


def _best(photos, rect, gap, mat, extra):
    """Best (cost, ordered_photos, frames) for exactly these photos in `rect`=(x,y,w,h)."""
    n = len(photos)
    x, y, w, h = rect
    total = w * h
    rates = [_rating(p) for p in photos]
    best = None
    for perm in _perms(n):
        ph = [photos[i] for i in perm]
        A = [p.aspect * (1 + BETA * (r if r is not None else .5)) for p, r in zip(ph, (rates[i] for i in perm))]
        rt = [rates[i] for i in perm]
        for tree in _trees(n):
            out = [None] * n
            _tile(tree, x, y, w, h, A, gap, out)
            cost = 0.0
            for p, (fx, fy, fw, fh), r in zip(ph, out, rt):
                iw, ih = fw - 2 * mat, fh - 2 * mat - extra
                if iw < 12 or ih < 12:
                    cost += 5
                    continue
                ok, _cx, _cy, crop = _focus_window(p, iw / ih)
                cost += crop + (0 if ok else .35)
                if crop > HARD_CROP:
                    cost += 2 * (crop - HARD_CROP)
                share = fw * fh / total
                if n > 1 and share < .10:
                    cost += (.10 - share) * 3
                if r is not None and n > 1:
                    cost -= .6 * r * share * n
            if best is None or cost < best[0]:
                best = (cost, ph, list(out))
    return best


def _single(p, rect, mat, extra):
    """One photo: fill the page when the crop is small, otherwise show it whole, centred."""
    x, y, w, h = rect
    iw, ih = w - 2 * mat, h - 2 * mat - extra
    ok, _cx, _cy, crop = _focus_window(p, iw / ih)
    if crop <= .18 and ok:
        return Rect(x, y, w, h)
    pa = p.aspect
    fw, fh = (iw, iw / pa) if pa > iw / ih else (ih * pa, ih)
    bw, bh = fw + 2 * mat, fh + 2 * mat + extra
    return Rect(x + (w - bw) / 2, y + (h - bh) / 2, bw, bh)


def fill_page(photos, W, H, theme, gap=None, margin_scale=1.0) -> Page:
    """Exactly these photos on one page."""
    gap = theme.gap * .85 if gap is None else gap
    cx, cy, cw, ch = content_rect(W, H, theme, margin_scale)
    mat, extra = theme.mat_pad, theme.mat_extra_bottom
    pg = Page()
    if len(photos) == 1:
        pg.append(place_exact(photos[0], _single(photos[0], (cx, cy, cw, ch), mat, extra), mat, extra))
        pg.layout = "fill1"
        return pg
    cost, ph, frames = _best(photos, (cx, cy, cw, ch), gap, mat, extra)
    for p, (fx, fy, fw, fh) in zip(ph, frames):
        pg.append(place_exact(p, Rect(fx, fy, fw, fh), mat, extra))
    pg.layout = f"fill{len(photos)}"
    pg.cost = cost
    return pg


def plan_fill(photos, W, H, theme, per_page_max=4, pattern=None, gap=None, margin_scale=1.0, target=3):
    """Chronological page planner using fill_page. Returns list of Page."""
    gap = theme.gap * .85 if gap is None else gap
    cx, cy, cw, ch = content_rect(W, H, theme, margin_scale)
    mat, extra = theme.mat_pad, theme.mat_extra_bottom
    rated = sorted(p.score for p in photos if getattr(p, "score", None) is not None)
    hero_cut = rated[int(len(rated) * .88)] if len(rated) >= 8 else None
    pages, i, pk, hist = [], 0, 0, []
    while i < len(photos):
        left = len(photos) - i
        if pattern:
            ns = [max(1, min(6, pattern[pk % len(pattern)], left))]
            pk += 1
        else:
            ns = list(range(1, min(per_page_max, left) + 1))
        best = None
        for n in ns:
            group = photos[i:i + n]
            if n == 1:
                p = group[0]
                hero = getattr(p, "fav", False) or getattr(p, "stars_user", None) == 5 or (
                    hero_cut is not None and getattr(p, "score", None) is not None and p.score >= hero_cut)
                fr = _single(p, (cx, cy, cw, ch), mat, extra)
                crop = _focus_window(p, (fr.w - 2 * mat) / (fr.h - 2 * mat - extra))[3]
                fills_page = fr.w * fr.h >= .75 * cw * ch          # a hero page must not waste the page
                cost = crop + (-.30 if (hero and fills_page) else (.30 if fills_page else .60))
            else:
                c, _ph, _fr = _best(group, (cx, cy, cw, ch), gap, mat, extra)
                cost = c / n
            if not pattern:
                cost += .02 * abs(n - target)
                if hist and hist[-1] == n:
                    cost += .03
            if best is None or cost < best[0]:
                best = (cost, n)
        n = best[1]
        pages.append(fill_page(photos[i:i + n], W, H, theme, gap, margin_scale))
        hist.append(n)
        i += n
    return pages


def page_fill(page, W, H, theme, margin_scale=1.0) -> float:
    cx, cy, cw, ch = content_rect(W, H, theme, margin_scale)
    return sum(pl.box.w * pl.box.h for pl in page) / (cw * ch)
