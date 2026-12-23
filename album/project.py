"""The editable project: album.json. Everything the PDF needs, nothing the PDF cannot reproduce.

Folder layout:  <photo folder>/Name.album/album.json   (the editable file, like a .psd with linked photos)
                <photo folder>/Name.album/cache/       (working copies; safe to delete, rebuilt automatically)
                <photo folder>/Name.pdf                (print / share output; carries a copy of album.json inside)
Original photos are referenced by path and never copied, changed or moved.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
from datetime import datetime

from . import compress, fillplan, images, junk, layouts, preflight, rating, render
from .layouts import Page, Placement, Rect
from .source import Photo
from .themes import THEMES, Theme, apply_style

VERSION = 1
FILE = "album.json"


# ------------------------------------------------------------------ (de)serialise
def _r(v, n=3):
    return round(float(v), n)


def pl_to_dict(pl: Placement, pid: str) -> dict:
    return {"photo": pid, "box": [_r(pl.box.x), _r(pl.box.y), _r(pl.box.w), _r(pl.box.h)],
            "inner": [_r(pl.inner.x), _r(pl.inner.y), _r(pl.inner.w), _r(pl.inner.h)],
            "mode": pl.mode, "cx": _r(pl.cx, 4), "cy": _r(pl.cy, 4), "zoom": _r(pl.zoom, 4),
            "rot": None if pl.rot is None else _r(pl.rot, 2), "locked": bool(pl.locked), "style": pl.style}


def dict_to_pl(d: dict, photos: dict) -> Placement:
    return Placement(photos[d["photo"]], Rect(*d["box"]), Rect(*d["inner"]), d.get("mode", "cover"),
                     d.get("cx", .5), d.get("cy", .5), 0.0, d.get("zoom", 1.0), d.get("rot"), d.get("locked", False),
                     d.get("style"))


def theme_overrides(theme: Theme) -> dict:
    base = THEMES[theme.key]
    out = {}
    for f in dataclasses.fields(Theme):
        a, b = getattr(theme, f.name), getattr(base, f.name)
        if a != b:
            out[f.name] = list(a) if isinstance(a, tuple) else a
    return out


def theme_from_settings(st: dict) -> Theme:
    base = THEMES[st["theme"]["key"]]
    ov = dict(st["theme"].get("overrides", {}))
    if "palette" in ov:
        ov["palette"] = tuple(ov["palette"])
    t = dataclasses.replace(base, **ov) if ov else base
    return apply_style(t, st.get("style"))


def photo_to_dict(p: Photo) -> dict:
    pr = p.prep
    return {"id": p.id, "path": pr.orig, "w": p.w, "h": p.h, "taken": pr.taken.isoformat() if pr.taken else None,
            "score": p.score, "stars": p.stars, "stars_user": p.stars_user, "notes": p.notes, "faces": p.faces,
            "metrics": {k: v for k, v in p.metrics.items() if k != "faces"}, "dupe_of": p.dupe_of,
            "excluded": p.excluded, "excluded_reason": p.excluded_reason, "override": p.override, "junk": p.junk,
            "dhash": None if p.dhash is None else format(p.dhash, "x"), "size": pr.size, "mtime_ns": pr.mtime_ns,
            "camera": pr.camera, "heif": pr.is_heif, "needs_srgb": pr.needs_srgb, "mirrored": pr.mirrored,
            "converted": pr.reencoded, "convert_note": pr.note}


def build_project(photos, pages, cover_pl, settings, theme, analysis) -> dict:
    ids = {id(p): p.id for p in photos}
    pg = [{"id": f"pg{n:03d}", "kind": "photos", "layout": getattr(page, "layout", ""), "pinned": False,
           "slots": [pl_to_dict(pl, ids[id(pl.photo)]) for pl in page]} for n, page in enumerate(pages, 1)]
    st = dict(settings)
    st["theme"] = {"key": theme.key, "overrides": theme_overrides(theme)}
    proj = {"version": VERSION, "tool": "album", "created": datetime.now().isoformat(timespec="seconds"),
            "settings": st, "analysis": analysis, "photos": [photo_to_dict(p) for p in photos],
            "cover": pl_to_dict(cover_pl, ids[id(cover_pl.photo)]) if cover_pl else None, "pages": pg}
    materialize_rotations(proj)
    return proj


def save(project: dict, folder: str):
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, FILE + ".tmp")
    with open(tmp, "w") as f:
        json.dump(project, f, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(folder, FILE))        # atomic: a crash never leaves a half-written file


def load(folder: str) -> dict:
    p = folder if folder.endswith(".json") else os.path.join(folder, FILE)
    if not os.path.exists(p):
        raise SystemExit(f"No {FILE} in {folder}")
    with open(p) as f:
        proj = json.load(f)
    if proj.get("version", 0) > VERSION:
        raise SystemExit("album.json is from a newer tool version")
    return proj


# ------------------------------------------------------------------ project -> photos -> PDF
def photos_from_project(proj: dict, cache: str, heic_lossless=False, bitexact=False) -> tuple[dict, list]:
    photos, missing = {}, []
    for d in proj["photos"]:
        if not os.path.exists(d["path"]):
            missing.append(d["path"])
            continue
        prep = images.prepare(d["path"], cache, heic_lossless, bitexact)
        photos[d["id"]] = Photo(prep, d.get("score"), False, [tuple(b) for b in d.get("faces", [])], d["id"],
                                d.get("stars"), d.get("stars_user"), d.get("notes", []), d.get("metrics", {}),
                                d.get("dupe_of"), d.get("excluded", False), d.get("excluded_reason", ""),
                                d.get("override"), d.get("junk"),
                                int(d["dhash"], 16) if d.get("dhash") else None)
    return photos, missing


def _placements(proj, photos):
    pages, skipped = [], 0
    for pg in proj["pages"]:
        if pg.get("kind", "photos") != "photos":
            continue
        slots = [s for s in pg["slots"] if s["photo"] in photos]
        skipped += len(pg["slots"]) - len(slots)
        page = Page(dict_to_pl(s, photos) for s in slots)
        page.layout = pg.get("layout", "")
        if page:
            pages.append(page)
    cover = dict_to_pl(proj["cover"], photos) if proj.get("cover") and proj["cover"]["photo"] in photos else None
    return pages, cover, skipped


def render_project(proj: dict, out_pdf: str, folder: str, dry_run=False, mode="print", ppi=None, quality=None,
                   progress=None):
    """-> (pages, preflight_rows, missing_paths, skipped_slots, stats). stats shows what went into the PDF."""
    st = proj["settings"]
    theme = theme_from_settings(st)
    cache = os.path.join(folder, "cache")
    photos, missing = photos_from_project(proj, cache, st.get("heic_lossless", False), st.get("bitexact", False))
    W, H = st["w"], st["h"]
    pages, cover, skipped_slots = _placements(proj, photos)
    allp = [pl for pg in pages for pl in pg] + ([cover] if cover else [])
    used = {pl.photo.id: pl.photo.prep for pl in allp}
    stats = {"mode": compress.cfg(mode, ppi, quality)["mode"], "input_bytes": sum(p.size for p in used.values()),
             "embedded_bytes": 0, "pass": 0, "strip": 0, "resample": 0, "convert": 0}
    if not dry_run:
        c = compress.cfg(mode, ppi, quality)
        res = compress.derive_all(allp, c, cache, st.get("heic_lossless", False), progress)
        for r in res:
            stats[r["kind"]] += 1
            stats["embedded_bytes"] += r["out"]
    rows = preflight.summarize(pages)
    if not dry_run:
        embed_dir = os.path.join(cache, "embed")
        os.makedirs(embed_dir, exist_ok=True)
        embed = os.path.join(embed_dir, "album.json")
        with open(embed, "w") as f:
            json.dump(proj, f, ensure_ascii=False)
        html = render.build_html(theme, W, H, st.get("bleed", 3.0), pages, cover, st["title"], st.get("subtitle", ""),
                                 st.get("dates", ""), tuple(st["closing"]), st.get("crop_marks", False), attach=embed)
        render.write_pdf(html, out_pdf)
        stats["pdf_bytes"] = os.path.getsize(out_pdf)
    return pages, rows, missing, skipped_slots, stats


def extract_project_from_pdf(pdf_path: str, dest_folder: str) -> str:
    """Pull the embedded album.json out of a PDF made by this tool and save it as a project folder."""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise SystemExit("Opening a PDF needs one more package: pip install pypdf")
    att = PdfReader(pdf_path).attachments
    data = None
    for name, blobs in att.items():
        if name.lower().endswith(".json") and blobs:
            data = blobs[0]
            break
    if data is None:
        raise SystemExit("This PDF has no embedded album project (it was not made by this tool, or by an old version).")
    os.makedirs(dest_folder, exist_ok=True)
    with open(os.path.join(dest_folder, FILE), "wb") as f:
        f.write(data)
    return dest_folder


# ------------------------------------------------------------------ rotations, closing text, validation
def tilt_for(path: str, t: Theme) -> float:
    import hashlib
    if not t or not t.tilt:
        return 0.0
    h = int(hashlib.md5(path.encode()).hexdigest()[:6], 16) % 2000 / 1000 - 1
    return round(h * t.tilt, 2)


def materialize_rotations(proj: dict) -> bool:
    """Make the theme's automatic tilt explicit (rot_auto) so the editor and the PDF always agree, and
    refresh it when the theme changes. A rotation the user typed or dragged (rot_auto False) is never touched."""
    t = theme_from_settings(proj["settings"])
    path = {p["id"]: p["path"] for p in proj["photos"]}
    changed = False
    slots = [s for pg in proj["pages"] for s in pg["slots"]] + ([proj["cover"]] if proj.get("cover") else [])
    for s in slots:
        if s.get("rot") is None or s.get("rot_auto"):
            new = tilt_for(path[s["photo"]], t)
            if s.get("rot") != new or not s.get("rot_auto"):
                s["rot"], s["rot_auto"], changed = new, True, True
    return changed


def refresh_closing(proj: dict):
    kept = [p for p in proj["photos"] if not p.get("excluded")]
    dates = proj["settings"].get("dates", "")
    proj["settings"]["closing"] = ["Thank You", f"{len(kept)} photographs \u00b7 {dates}".strip(" \u00b7")]


def validate(proj: dict):
    """Reject a project the renderer could not draw. Raises ValueError with a readable message."""
    if not isinstance(proj, dict) or proj.get("version") != VERSION:
        raise ValueError("bad project version")
    ids = {p["id"] for p in proj["photos"]}
    st = proj["settings"]
    if not (50 <= st["w"] <= 2000 and 50 <= st["h"] <= 2000):
        raise ValueError("paper size out of range")

    def chk(s):
        if s["photo"] not in ids:
            raise ValueError(f"unknown photo {s['photo']}")
        for key in ("box", "inner"):
            v = s[key]
            if len(v) != 4 or not all(isinstance(x, (int, float)) for x in v) or v[2] < 5 or v[3] < 5:
                raise ValueError(f"bad {key}")
        if not (0 <= s["cx"] <= 1 and 0 <= s["cy"] <= 1 and 0.05 <= s["zoom"] <= 20):
            raise ValueError("bad crop")
        if s.get("rot") is not None and abs(s["rot"]) > 360:
            raise ValueError("bad rotation")
    for pg in proj["pages"]:
        for s in pg["slots"]:
            chk(s)
    if proj.get("cover"):
        chk(proj["cover"])


# ------------------------------------------------------------------ filters (junk, duplicates, best N)
def apply_filters(proj: dict, junk_level=None, best_n="keep", min_stars="keep", keep_duplicates=None):
    """Decide which photos are left out and why. Never touches files. User choices (override) always win."""
    st = proj["settings"]
    if junk_level is not None:
        st["junk_level"] = junk_level
    if best_n != "keep":
        st["best_n"] = best_n or None
    if min_stars != "keep":
        st["min_stars"] = min_stars or None
    if keep_duplicates is not None:
        st["keep_duplicates"] = bool(keep_duplicates)
    lv = junk.LEVELS.get(st.get("junk_level", "normal"), 2)
    byid = {p["id"]: p for p in proj["photos"]}
    for p in proj["photos"]:
        ov, reason = p.get("override"), ""
        if ov == "out":
            reason = "left out by you"
        elif ov != "keep":
            if p.get("dupe_of") and not st.get("keep_duplicates"):
                d = byid.get(p["dupe_of"])
                reason = "near-duplicate of " + (os.path.basename(d["path"]) if d else "a better photo")
            elif p.get("junk") and lv and junk.LEVELS[p["junk"]["level"]] <= lv:
                reason = p["junk"]["reason"]
        p["excluded"], p["excluded_reason"] = bool(reason), reason
    kept = [p for p in proj["photos"] if not p["excluded"]]
    for p, s in zip(kept, rating.stars_from_scores([p.get("score") or 0 for p in kept])):
        p["stars"] = s
    ms, bn = st.get("min_stars"), st.get("best_n")
    if ms:
        for p in kept:
            if p.get("override") != "keep" and (p.get("stars_user") or p["stars"]) < ms:
                p["excluded"], p["excluded_reason"] = True, f"below {ms} stars"
    kept = [p for p in kept if not p["excluded"]]
    if bn and len(kept) > bn:
        for p in sorted(kept, key=lambda p: -(p.get("score") or 0))[bn:]:
            if p.get("override") != "keep":
                p["excluded"], p["excluded_reason"] = True, f"outside your best {bn}"
    return proj


# ------------------------------------------------------------------ editing support
def adapt_slot(s: dict, t: Theme):
    """After a style change keep the user's frame (box) but re-derive the photo area from the new mat."""
    b = s["box"]
    inner = [b[0] + t.mat_pad, b[1] + t.mat_pad, b[2] - 2 * t.mat_pad, b[3] - 2 * t.mat_pad - t.mat_extra_bottom]
    if inner[2] >= 8 and inner[3] >= 8:
        s["inner"] = [round(v, 3) for v in inner]


def _scale(st, key, table, default=1.0):
    v = st.get(key, "normal")
    return table.get(v, default) if isinstance(v, str) else float(v or default)


def margin_scale(st):
    return _scale(st, "margin", {"tight": .75, "normal": 1.0, "loose": 1.35})


def gap_scale(st):
    return _scale(st, "gap", {"tight": .6, "normal": 1.0, "loose": 1.6})


def plan(pool, theme, st):
    """Plan pages for `pool` with the project's layout settings. Returns list of Page."""
    from . import paper as paper_mod
    W, H = st["w"], st["h"]
    if st.get("photo_size"):
        return layouts.plan_fixed_size(pool, W, H, paper_mod.parse_photo_size(st["photo_size"]), gap=theme.gap,
                                       mat=theme.mat_pad, margin_k=theme.margin_k, extra_bottom=theme.mat_extra_bottom)
    if st.get("layout_mode", "fill") == "classic":
        return layouts.plan_pages(pool, W, H, per_page_max=st.get("per_page", 4), pattern=st.get("pattern"),
                                  gap=theme.gap, mat=theme.mat_pad, extra_bottom=theme.mat_extra_bottom,
                                  margin_k=theme.margin_k)
    return fillplan.plan_fill(pool, W, H, theme, st.get("per_page", 4), st.get("pattern"),
                              theme.gap * .85 * gap_scale(st), margin_scale(st))


def replan(proj: dict, folder: str, changes: dict):
    """Apply settings changes and re-flow every page the user has not locked. Returns (proj, warnings)."""
    from . import paper as paper_mod, theme_picker
    st = proj["settings"]
    warnings = []
    paper_changed = False
    if "paper" in changes and changes["paper"] != st["paper"]:
        st["w"], st["h"] = paper_mod.parse_paper(changes["paper"])
        st["paper"] = changes["paper"]
        paper_changed = True
    for k in ("title", "subtitle", "layout_mode", "margin", "gap"):
        if k in changes:
            st[k] = changes[k]
    if "per_page" in changes:
        st["per_page"] = int(changes["per_page"])
    if "pattern" in changes:
        pt = changes["pattern"]
        st["pattern"] = [int(x) for x in pt.split(",")] if isinstance(pt, str) and pt.strip() else (pt or None)
    if "photo_size" in changes:
        st["photo_size"] = changes["photo_size"] or None
    if "style" in changes:
        st["style"] = changes["style"] or None
    if any(k in changes for k in ("junk", "best_n", "min_stars", "keep_duplicates")):
        apply_filters(proj, changes.get("junk"), changes.get("best_n", "keep"), changes.get("min_stars", "keep"),
                      changes.get("keep_duplicates"))
    photos, missing = photos_from_project(proj, os.path.join(folder, "cache"), st.get("heic_lossless", False),
                                          st.get("bitexact", False))
    for p in proj["photos"]:                      # stars may have changed with the filters
        if p["id"] in photos:
            photos[p["id"]].stars = p.get("stars")
            photos[p["id"]].excluded = p.get("excluded", False)
    kept = [p for p in photos.values() if not p.excluded]
    if "theme" in changes:
        key = changes["theme"]
        if key == "auto":
            th, _, _ = theme_picker.choose(kept, "any", True)
        else:
            th = THEMES[key]
            if changes.get("match_palette"):
                th = theme_picker.derive_custom(th, theme_picker.analyze(kept))
        st["theme"] = {"key": th.key, "overrides": theme_overrides(th)}
    theme = theme_from_settings(st)
    W, H = st["w"], st["h"]
    order = {p["id"]: n for n, p in enumerate(proj["photos"])}
    excluded = {p["id"] for p in proj["photos"] if p.get("excluded")}
    keep_pages = []
    if paper_changed:
        warnings.append("Paper size changed: all pages were re-flowed, your manual frames were dropped.")
    else:
        for pg in proj["pages"]:
            pg["slots"] = [s for s in pg["slots"] if s["photo"] not in excluded]
            if pg["slots"] and (pg.get("pinned") or any(s.get("locked") for s in pg["slots"])):
                keep_pages.append(pg)
        for pg in keep_pages:
            for s in pg["slots"]:
                adapt_slot(s, theme)
    cover_id = proj["cover"]["photo"] if proj.get("cover") else None
    used = {s["photo"] for pg in keep_pages for s in pg["slots"]} | ({cover_id} if cover_id else set())
    pool = [photos[p["id"]] for p in proj["photos"]
            if p["id"] in photos and not p.get("excluded") and p["id"] not in used]
    new = plan(pool, theme, st)
    new_pages = [{"id": "", "kind": "photos", "layout": getattr(pg, "layout", ""), "pinned": False,
                  "slots": [pl_to_dict(pl, pl.photo.id) for pl in pg]} for pg in new]
    allp = keep_pages + new_pages
    allp.sort(key=lambda pg: min((order[s["photo"]] for s in pg["slots"]), default=10 ** 9))
    for n, pg in enumerate(allp, 1):
        pg["id"] = f"pg{n:03d}"
    proj["pages"] = allp
    if cover_id and cover_id in photos:
        if paper_changed:
            proj["cover"] = pl_to_dict(layouts.place(photos[cover_id], layouts.cover_rect(W, H), theme.mat_pad,
                                                     theme.mat_extra_bottom), cover_id)
        else:
            adapt_slot(proj["cover"], theme)
    refresh_closing(proj)
    for pg in proj["pages"]:                          # new geometry needs fresh automatic tilts
        pass
    materialize_rotations(proj)
    if missing:
        warnings.append(f"{len(missing)} original file(s) are missing and were skipped.")
    return proj, warnings


def page_fill_pct(proj: dict) -> float:
    st = proj["settings"]
    t = theme_from_settings(st)
    cx, cy, cw, ch = fillplan.content_rect(st["w"], st["h"], t, margin_scale(st))
    vals = [sum(s["box"][2] * s["box"][3] for s in pg["slots"]) / (cw * ch) for pg in proj["pages"] if pg["slots"]]
    return 100 * sum(vals) / len(vals) if vals else 0.0


def all_slots(proj: dict):
    """([(slot, photo_dict)], {id: photo_dict}) for every placed photo, cover included."""
    byid = {p["id"]: p for p in proj["photos"]}
    sl = [(s, byid[s["photo"]]) for pg in proj["pages"] for s in pg["slots"]]
    if proj.get("cover"):
        sl.append((proj["cover"], byid[proj["cover"]["photo"]]))
    return sl, byid


def remap_paths(proj: dict, photos_dir: str) -> int:
    """Point a saved project at photos in a new folder (matched by file name). Returns how many are missing."""
    names = {n: os.path.join(photos_dir, n) for n in os.listdir(photos_dir)}
    missing = 0
    for p in proj["photos"]:
        np_ = names.get(os.path.basename(p["path"]))
        if np_:
            st = os.stat(np_)
            if st.st_size == p.get("size"):
                p["mtime_ns"] = st.st_mtime_ns              # same file, new copy: keep its saved rating
            p["path"] = np_
        else:
            missing += 1
    proj["settings"]["source"] = [photos_dir]
    return missing
