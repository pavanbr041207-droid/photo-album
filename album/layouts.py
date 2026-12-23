"""Page layout engine: orientation- and face-aware, never distorts a photo."""
from __future__ import annotations

import itertools
from dataclasses import dataclass

MAX_CROP = 0.25      # more than 25% of the image area lost -> show whole photo instead
MAT = 2.2            # mm white mat around each photo


class Page(list):
    """List of Placements plus the name of the layout used."""
    layout = ""


@dataclass
class Rect:
    x: float; y: float; w: float; h: float


@dataclass
class Placement:
    photo: object
    box: Rect            # mat box (outer)
    inner: Rect          # image box
    mode: str            # 'cover' | 'contain'
    cx: float = .5       # crop centre in the photo, 0..1 (display orientation)
    cy: float = .5
    crop: float = 0.0    # fraction of image area cropped away (informational)
    zoom: float = 1.0    # 1 = photo just covers the frame; >1 zooms in
    rot: float | None = None   # user rotation in degrees; None = theme default
    locked: bool = False       # user edited: never re-flow
    style: dict | None = None  # per-frame border override {'border','border_color'}


def crop_geometry(pw, ph, iw, ih, cx, cy, zoom):
    """Photo placement inside the frame, all mm: (left, top, width, height, mm_per_px)."""
    s = max(iw / pw, ih / ph) * zoom
    W, H = pw * s, ph * s
    left, top = iw / 2 - cx * W, ih / 2 - cy * H
    left = min(0.0, max(iw - W, left)) if W >= iw else (iw - W) / 2
    top = min(0.0, max(ih - H, top)) if H >= ih else (ih - H) / 2
    return left, top, W, H, s


def _grid(cx, cy, cw, ch, g):
    return cx, cy, cw, ch, g


def layout_defs(cx, cy, cw, ch, g):
    h2, w2 = (ch - g) / 2, (cw - g) / 2
    big_h, big_w = ch * .58, cw * .58
    R = Rect
    return {
        "hero": [R(cx, cy, cw, ch)],
        "two_stack": [R(cx, cy, cw, h2), R(cx, cy + h2 + g, cw, h2)],
        "two_side": [R(cx, cy, w2, ch), R(cx + w2 + g, cy, w2, ch)],
        "three_top": [R(cx, cy, cw, big_h), R(cx, cy + big_h + g, w2, ch - big_h - g),
                      R(cx + w2 + g, cy + big_h + g, w2, ch - big_h - g)],
        "three_bottom": [R(cx, cy, w2, ch - big_h - g), R(cx + w2 + g, cy, w2, ch - big_h - g),
                         R(cx, cy + ch - big_h, cw, big_h)],
        "three_left": [R(cx, cy, big_w, ch), R(cx + big_w + g, cy, cw - big_w - g, h2),
                       R(cx + big_w + g, cy + h2 + g, cw - big_w - g, h2)],
        "three_stack": [R(cx, cy + i * ((ch - 2 * g) / 3 + g), cw, (ch - 2 * g) / 3) for i in range(3)],
        "three_col": [R(cx + i * ((cw - 2 * g) / 3 + g), cy, (cw - 2 * g) / 3, ch) for i in range(3)],
        "four_grid": [R(cx + c * (w2 + g), cy + r * (h2 + g), w2, h2) for r in (0, 1) for c in (0, 1)],
        "four_wide": [R(cx, cy, cw, ch * .55)] + [
            R(cx + i * ((cw - 2 * g) / 3 + g), cy + ch * .55 + g, (cw - 2 * g) / 3, ch * .45 - g) for i in range(3)],
        "four_left": [R(cx, cy, cw * .56, ch)] + [
            R(cx + cw * .56 + g, cy + i * ((ch - 2 * g) / 3 + g), cw * .44 - g, (ch - 2 * g) / 3) for i in range(3)],
        "five_left": [R(cx, cy, cw * .52, ch)] + [
            R(cx + cw * .52 + g + c * ((cw * .48 - 2 * g) / 2 + g), cy + r * (h2 + g), (cw * .48 - 2 * g) / 2, h2)
            for r in (0, 1) for c in (0, 1)],
        "five_rows": [R(cx + i * (w2 + g), cy, w2, ch * .42) for i in range(2)] + [
            R(cx + i * ((cw - 2 * g) / 3 + g), cy + ch * .42 + g, (cw - 2 * g) / 3, ch * .58 - g) for i in range(3)],
        "six_grid": [R(cx + c * (w2 + g), cy + r * ((ch - 2 * g) / 3 + g), w2, (ch - 2 * g) / 3)
                     for r in range(3) for c in range(2)],
    }


def _focus_window(photo, aspect_slot):
    """Return (mode_ok, pos%, crop) for a cover crop of photo into aspect_slot."""
    pa, sa = photo.aspect, aspect_slot
    crop = 1 - min(pa, sa) / max(pa, sa)
    faces = photo.faces or []
    if faces:
        fx1 = min(b[0] for b in faces); fy1 = min(b[1] for b in faces)
        fx2 = max(b[2] for b in faces); fy2 = max(b[3] for b in faces)
        fcx, fcy = (fx1 + fx2) / 2, (fy1 + fy2) / 2
    else:
        fx1 = fy1 = fx2 = fy2 = None
        fcx, fcy = .5, .42            # slightly high: heads sit above centre
    cx = cy = .5
    ok = True
    if pa > sa + 1e-6:                 # crop left/right
        vw = sa / pa
        x0 = min(max(fcx - vw / 2, 0), 1 - vw)
        cx = x0 + vw / 2
        if faces and (fx1 < x0 - .01 or fx2 > x0 + vw + .01):
            ok = False
    elif pa < sa - 1e-6:               # crop top/bottom
        vh = pa / sa
        y0 = min(max(fcy - vh / 2, 0), 1 - vh)
        cy = y0 + vh / 2
        if faces and (fy1 < y0 - .01 or fy2 > y0 + vh + .01):
            ok = False
    return ok, cx, cy, crop


def place(photo, slot: Rect, mat=MAT, extra_bottom=0.0) -> Placement:
    """extra_bottom = additional mat at the bottom (polaroid caption strip)."""
    inner = Rect(slot.x + mat, slot.y + mat, slot.w - 2 * mat, slot.h - 2 * mat - extra_bottom)
    ok, cx, cy, crop = _focus_window(photo, inner.w / inner.h)
    if crop <= MAX_CROP and ok:
        return Placement(photo, slot, inner, "cover", cx, cy, crop)
    pa, sa = photo.aspect, inner.w / inner.h          # contain: whole photo visible
    if pa > sa:
        iw, ih = inner.w, inner.w / pa
    else:
        iw, ih = inner.h * pa, inner.h
    bw, bh = iw + 2 * mat, ih + 2 * mat + extra_bottom
    bx, by = slot.x + (slot.w - bw) / 2, slot.y + (slot.h - bh) / 2
    return Placement(photo, Rect(bx, by, bw, bh), Rect(bx + mat, by + mat, iw, ih), "contain", .5, .5, 0.0)


def _cost(pl: Placement):
    return pl.crop if pl.mode == "cover" else .12 + .3 * (1 - min(pl.photo.aspect, 1 / pl.photo.aspect))


def _area_share(slots):
    tot = sum(s.w * s.h for s in slots)
    return [s.w * s.h / tot for s in slots]


def _rating(p):
    s = getattr(p, "stars_user", None) or getattr(p, "stars", None)
    if s:
        return s / 5.0
    sc = getattr(p, "score", None)
    return None if sc is None else sc / 100.0


def plan_pages(photos, W, H, per_page_max=4, target=3, gap=5.0, mat=MAT, extra_bottom=0.0, margin_k=.09,
               pattern=None):
    """Greedy page planner in chronological order. Best-rated photos get the biggest frames.

    pattern: optional list like [4, 3, 1, 2] = exact photos per page, repeated.
    Returns list of [Placement].
    """
    m = margin_k * min(W, H)
    cx, cy, cw, ch = m, m + 2, W - 2 * m, H - 2 * m - 9
    defs = layout_defs(cx, cy, cw, ch, gap)
    shares = {k: _area_share(v) for k, v in defs.items()}
    rated = sorted(p.score for p in photos if getattr(p, "score", None) is not None)
    hero_cut = rated[int(len(rated) * .88)] if len(rated) >= 8 else None
    pages, hist, i, pk = [], [], 0, 0
    while i < len(photos):
        want = None
        if pattern:
            want = max(1, min(6, pattern[pk % len(pattern)]))
            pk += 1
        best = None
        for name, slots in defs.items():
            n = len(slots)
            if n > per_page_max or i + n > len(photos):
                continue
            if want is not None and n != min(want, len(photos) - i):
                continue
            group = photos[i:i + n]
            top = None
            for perm in itertools.permutations(group):
                c = sum(_cost(place(p, s, mat, extra_bottom)) for p, s in zip(perm, slots))
                for p, sh in zip(perm, shares[name]):
                    r = _rating(p)
                    if r is not None and n > 1:
                        c -= .6 * r * sh * n
                if top is None or c < top[0]:
                    top = (c, perm)
            cost = top[0] / n + (0 if want else .02 * abs(n - target))
            if hist and hist[-1] == name: cost += .15
            if len(hist) > 1 and hist[-2] == name: cost += .05
            if n == 1 and want is None:
                p = group[0]
                hero = getattr(p, "fav", False) or getattr(p, "stars_user", None) == 5 or (
                    hero_cut is not None and getattr(p, "score", None) is not None and p.score >= hero_cut)
                cost += -.25 if hero else .18
            if best is None or cost < best[0]:
                best = (cost, name, top[1], slots)
        if best is None:                      # no layout for that count: fall back
            n_left = min(per_page_max, len(photos) - i)
            alt = [(k, v) for k, v in defs.items() if len(v) <= n_left and len(v) <= per_page_max]
            name, slots = max(alt, key=lambda kv: len(kv[1])) if alt else ("hero", defs["hero"])
            best = (0, name, tuple(photos[i:i + len(slots)]), slots)
        _, name, perm, slots = best
        pg = Page(place(p, s, mat, extra_bottom) for p, s in zip(perm, slots))
        pg.layout = name
        pages.append(pg)
        hist.append(name)
        i += len(slots)
    return pages


def layout_names(per_page_max=6):
    d = layout_defs(0, 0, 100, 100, 5)
    return {k: len(v) for k, v in d.items() if len(v) <= per_page_max}


def cover_rect(W, H):
    return Rect(W * .2, H * .45 - W * .3 * 1.2, W * .6, W * .6 * 1.2)


def fill_layout(photos, W, H, name, gap=5.0, mat=MAT, extra_bottom=0.0, margin_k=.09):
    """Put exactly these photos into the named layout (best assignment by crop cost and rating)."""
    if name == "cover":
        return Page([place(photos[0], cover_rect(W, H), mat, extra_bottom)])
    m = margin_k * min(W, H)
    defs = layout_defs(m, m + 2, W - 2 * m, H - 2 * m - 9, gap)
    if name not in defs:
        raise ValueError(f"unknown layout {name}")
    slots = defs[name]
    if len(photos) != len(slots):
        raise ValueError(f"layout {name} needs {len(slots)} photos, got {len(photos)}")
    shares = _area_share(slots)
    best = None
    for perm in itertools.permutations(photos):
        c = sum(_cost(place(p, s, mat, extra_bottom)) for p, s in zip(perm, slots))
        for p, sh in zip(perm, shares):
            r = _rating(p)
            if r is not None and len(slots) > 1:
                c -= .6 * r * sh * len(slots)
        if best is None or c < best[0]:
            best = (c, perm)
    pg = Page(place(p, s, mat, extra_bottom) for p, s in zip(best[1], slots))
    pg.layout = name
    return pg


def plan_fixed_size(photos, W, H, size_mm, gap=6.0, mat=MAT, margin_k=.09, extra_bottom=0.0, look=6):
    """Real print sizes: every photo exactly size_mm = (short, long) (inner image), landscape or portrait
    by the photo's orientation, shelf-packed per page with a small look-ahead so paper is not wasted.
    If the page is smaller than the print, all frames are scaled down equally (check placement.inner).
    """
    m = margin_k * min(W, H)
    aw, ah = W - 2 * m, H - 2 * m - 7
    short, long_ = size_mm
    k = min(1.0, aw / (long_ + 2 * mat), ah / (long_ + 2 * mat + extra_bottom))
    queue = []
    for p in photos:
        iw, ih = (long_, short) if p.aspect >= 1.12 else (short, long_) if p.aspect <= .89 else (short, short)
        queue.append((p, iw * k + 2 * mat, ih * k + 2 * mat + extra_bottom))
    pages = []
    while queue:
        rows, total = [], 0.0
        while queue:
            add = gap if rows else 0.0
            idx = next((j for j, (_, bw, bh) in enumerate(queue[:look]) if total + add + bh <= ah and bw <= aw), None)
            if idx is None:
                break
            row = [queue.pop(idx)]
            rowx, rowh = row[0][1], row[0][2]
            while True:
                j = next((j for j, (_, bw, bh) in enumerate(queue[:look])
                          if rowx + gap + bw <= aw and total + add + max(rowh, bh) <= ah), None)
                if j is None:
                    break
                it = queue.pop(j)
                row.append(it)
                rowx += gap + it[1]
                rowh = max(rowh, it[2])
            rows.append((row, rowh))
            total += add + rowh
        if not rows:                      # cannot happen after scaling, but never loop forever
            queue.pop(0)
            continue
        y = m + 2 + (ah - total) / 2
        pg = Page()
        pg.layout = f"fixed_{size_mm[0]:.0f}x{size_mm[1]:.0f}mm"
        for row, rh in rows:
            wsum = sum(bw for _, bw, _ in row) + gap * (len(row) - 1)
            x = m + (aw - wsum) / 2
            for p, bw, bh in row:
                pg.append(place_exact(p, Rect(x, y + (rh - bh) / 2, bw, bh), mat, extra_bottom))
                x += bw + gap
            y += rh + gap
        pages.append(pg)
    return pages


def place_exact(photo, box: Rect, mat=MAT, extra_bottom=0.0) -> Placement:
    """Frame whose size is fixed by the caller: crop (never stretch) the photo to it."""
    inner = Rect(box.x + mat, box.y + mat, box.w - 2 * mat, box.h - 2 * mat - extra_bottom)
    ok, cx, cy, crop = _focus_window(photo, inner.w / inner.h)
    return Placement(photo, box, inner, "cover", cx, cy, crop)
