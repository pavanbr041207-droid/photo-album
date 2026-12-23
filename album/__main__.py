"""python3 -m album open FOLDER|PROJECT|PDF     (the easy way: builds, or reopens where you stopped)
   python3 -m album build|render|rate|edit ...  (step by step)
   python3 -m album --photos DIR -o album.pdf   (one shot)"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from . import compress, faces as faces_mod
from . import images, junk, layouts, paper, preflight, project, rating, render, source, theme_picker
from .layouts import Rect
from .themes import THEMES, apply_style


# ------------------------------------------------------------------ argument parsing
def _inputs(ap):
    ap.add_argument("--photos", nargs="+", help="folder(s) or files (JPEG/JPG/PNG/HEIC; videos are ignored)")
    ap.add_argument("--db", help="Facet database (read-only), use with --album")
    ap.add_argument("--album", help="Facet album name")
    ap.add_argument("--no-recursive", action="store_true")
    ap.add_argument("--no-faces", action="store_true", help="skip face detection (faster, no smile/eyes rating)")
    ap.add_argument("--no-rate", action="store_true", help="skip automatic rating and duplicate detection")
    ap.add_argument("--fresh", action="store_true", help="ignore saved ratings and analyse every photo again")
    ap.add_argument("--junk", choices=list(junk.LEVELS), default="normal",
                    help="leave out screenshots, blurry, tiny, document-like photos (light|normal|strict|off)")
    ap.add_argument("--best", type=int, default=None, metavar="N", help="use only the best N photos")
    ap.add_argument("--min-stars", type=int, default=None, choices=range(1, 6), help="leave out photos below this rating")
    ap.add_argument("--keep-duplicates", action="store_true", help="do not exclude near-duplicate photos")
    ap.add_argument("--heic-lossless", action="store_true", help="HEIC -> PNG (bigger, no extra loss)")
    ap.add_argument("--bitexact", action="store_true", help="never colour-convert JPEG/PNG (keep raw bytes)")
    ap.add_argument("--cache", default=None, help="folder for working copies (default: inside the project)")


def _layout(ap):
    ap.add_argument("--title", default="Our Trip")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--theme", choices=["auto"] + list(THEMES), default="auto",
                    help="auto = analyse the photos and pick (classic or Gen Z)")
    ap.add_argument("--vibe", choices=["any", "classic", "genz"], default="any")
    ap.add_argument("--match-palette", action="store_true", help="tint an explicit theme with the photos' colours")
    ap.add_argument("--no-palette", action="store_true", help="with --theme auto: keep the theme's own colours")
    ap.add_argument("--border", choices=["none", "thin", "thick", "double", "keyline", "corners"], default=None,
                    help="photo border style")
    ap.add_argument("--shadow", action="store_true", help="soft shadow under every photo")
    ap.add_argument("--no-page-frame", action="store_true", help="no ornamental page frame")
    ap.add_argument("--layout", choices=["fill", "classic"], default="fill",
                    help="fill = frames sized to the photos, pages filled edge to edge; classic = fixed templates")
    ap.add_argument("--margin", choices=["tight", "normal", "loose"], default="normal")
    ap.add_argument("--gap", choices=["tight", "normal", "loose"], default="normal")
    ap.add_argument("--paper", "--size", dest="paper", default="A4",
                    help="A5 A4 A3 A4L A3L SQ20 SQ25 SQ30 12x12in ... or custom WxH[mm|cm|in], e.g. 300x200")
    ap.add_argument("--bleed", type=float, default=3.0, help="mm (0 for none)")
    ap.add_argument("--crop-marks", action="store_true")
    ap.add_argument("--cover", help="photo for the cover (default: best rated)")
    ap.add_argument("--per-page", type=int, default=4, choices=range(1, 7), help="max photos per page")
    ap.add_argument("--pattern", help="exact photos per page, repeated, e.g. 4,3,1,2")
    ap.add_argument("--photo-size", help="real print size for every photo, e.g. 4x6 5x7 8x10 10x15cm")
    ap.add_argument("--dry-run", action="store_true", help="plan + report only, nothing written")


def _pdf(ap):
    ap.add_argument("--pdf-size", default="print",
                    help="original | print (300 ppi, default) | compact (220) | share (150) | 200mb (target size) | 250ppi")
    ap.add_argument("--also-share", action="store_true", help="also write a small 'share' copy of the PDF")


def parser_for(cmd):
    ap = argparse.ArgumentParser(prog="album" + ("" if cmd == "go" else " " + cmd),
                                 description="Print-quality photo albums with an editable project file")
    if cmd == "edit":
        ap.add_argument("project", help="folder containing album.json")
        ap.add_argument("--port", type=int, default=8765)
        ap.add_argument("--no-open", action="store_true", help="do not open the browser")
        return ap
    if cmd == "web":
        ap.add_argument("--host", default="0.0.0.0")
        ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "7860")))
        ap.add_argument("--data", default=None, help="folder for visitors' temporary sessions")
        return ap
    if cmd == "resume":
        ap.add_argument("--project-json", required=True)
        ap.add_argument("--photos", required=True)
        ap.add_argument("-o", "--out", required=True)
        return ap
    if cmd == "open":
        ap.add_argument("target", help="photo folder, project folder (*.album) or a PDF made by this tool")
        ap.add_argument("--title", default=None)
        ap.add_argument("--port", type=int, default=8765)
        ap.add_argument("--no-open", action="store_true")
        ap.add_argument("--rebuild", action="store_true", help="start over: analyse and lay out everything again")
        ap.add_argument("--no-faces", action="store_true")
        return ap
    if cmd == "render":
        ap.add_argument("project", help="folder containing album.json")
        ap.add_argument("-o", "--out", help="PDF path (default: next to the project folder)")
        ap.add_argument("--dry-run", action="store_true")
        _pdf(ap)
        return ap
    _inputs(ap)
    if cmd == "rate":
        ap.add_argument("--csv", help="write the ratings to a CSV file")
        return ap
    _layout(ap)
    _pdf(ap)
    ap.add_argument("-o", "--out", default=None,
                    help="PDF path (one-shot) or project folder (build). Default: inside your photo folder")
    return ap


# ------------------------------------------------------------------ helpers
def parse_pdf_size(text):
    """-> (mode, ppi, target_mb)"""
    t = (text or "print").strip().lower()
    if t in compress.MODES:
        return t, None, None
    m = re.match(r"^(\d+(?:\.\d+)?)\s*mb$", t)
    if m:
        return "custom", None, float(m.group(1))
    m = re.match(r"^(\d+(?:\.\d+)?)\s*ppi$", t)
    if m:
        return "custom", float(m.group(1)), None
    sys.exit(f"unknown --pdf-size '{text}'. Use original, print, compact, share, 200mb or 250ppi")


def safe_name(title):
    return re.sub(r"[\\/:*?\"<>|]+", "-", title).strip() or "Album"


def base_folder(a):
    for p in (getattr(a, "photos", None) or []):
        p = os.path.abspath(os.path.expanduser(p))
        if os.path.isdir(p):
            return p
        if os.path.isfile(p):
            return os.path.dirname(p)
    return os.getcwd()


def mb(n):
    return f"{n / 1e6:,.0f} MB" if n >= 1e7 else f"{n / 1e6:,.1f} MB"


def progress(label):
    def cb(i, n):
        print(f"\r{label} {i}/{n}", end="" if i < n else "\n", flush=True)
    return cb


# ------------------------------------------------------------------ pipeline pieces
def prepare_many(paths, cache, a):
    """Decode each photo once into a small working copy, in parallel."""
    out, errs, done = [None] * len(paths), [], [0]

    def work(k):
        try:
            out[k] = images.prepare(paths[k], cache, a.heic_lossless, a.bitexact)
        except Exception as e:
            errs.append((paths[k], f"unreadable: {e.__class__.__name__}"))
        done[0] += 1
        print(f"\rPreparing {done[0]}/{len(paths)}", end="", flush=True)
    with ThreadPoolExecutor(max_workers=images.workers(6)) as ex:
        list(ex.map(work, range(len(paths))))
    print()
    return [p for p in out if p is not None], errs


def load_photos(a, cache):
    db_info = {}
    if a.db:
        if not a.album:
            sys.exit("--db needs --album")
        rows = source.load_facet_album(a.db, a.album)
        db_info = {r[0]: r for r in rows}
        found, skipped = images.discover([r[0] for r in rows])
    elif a.photos:
        found, skipped = images.discover([os.path.expanduser(p) for p in a.photos], recursive=not a.no_recursive)
    else:
        sys.exit("give --photos FOLDER (or --db FILE --album NAME)")
    if not found:
        sys.exit("No usable photos found. " + "; ".join(f"{p}: {r}" for p, r in skipped[:3]))
    preps, errs = prepare_many(found, cache, a)
    skipped += errs
    photos = []
    for prep in preps:
        ph = source.Photo(prep)
        if prep.orig in db_info:
            _, sc, fav, boxes, iw, ih = db_info[prep.orig]
            ph.score = None if sc is None else min(100.0, float(sc) * 10)
            ph.fav = fav
            ph.faces = source.normalise_db_faces(boxes, iw, ih, prep.width, prep.height)
        photos.append(ph)
    if not photos:
        sys.exit("Nothing could be read.")
    if not db_info:
        photos.sort(key=lambda p: (p.prep.taken is None, p.prep.taken, p.prep.orig))
    return photos, skipped, bool(db_info)


def number_photos(photos, start=1):
    for n, p in enumerate(photos, start):
        p.id = f"p{n:04d}"


def rate_all(photos, a, prior=None):
    """Score, flag junk, find duplicates. Reuses saved results for files that did not change."""
    prior = prior or {}
    use_faces = not a.no_faces and faces_mod.available()
    if not a.no_faces and not use_faces:
        print("Note: face detection unavailable. Run: pip install 'opencv-python-headless<5'", file=sys.stderr)
    done, reused = [0], [0]

    def old(p):
        r = prior.get(p.prep.orig)
        if r and r.get("size") == p.prep.size and r.get("mtime_ns") == p.prep.mtime_ns and r.get("metrics") and r.get("dhash"):
            return r
        return None

    def work(p):
        r = old(p)
        if r:
            m = dict(r["metrics"])
            m["faces"] = r.get("faces") or []
            dh = int(r["dhash"], 16)
            reused[0] += 1
        else:
            src = p.prep.proxy or p.prep.src
            m = rating.measure_safe(src, p.w * p.h, use_faces and not p.faces)
            dh = rating.dhash_safe(src)
        done[0] += 1
        print(f"\rRating {done[0]}/{len(photos)}", end="", flush=True)
        return m, dh, r

    with ThreadPoolExecutor(max_workers=images.workers(4)) as ex:
        res = list(ex.map(work, photos))
    print(f" ({reused[0]} reused from the saved project)" if reused[0] else "")
    items = []
    for p, (m, dh, r) in zip(photos, res):
        sc, notes = rating.score(m)
        if p.score is None:
            p.score = sc
        p.notes, p.metrics, p.dhash = notes, m, dh
        if not p.faces and m.get("faces"):
            p.faces = [tuple(b) for b in m["faces"]]
        p.junk = junk.classify(p.prep, m, p.score or 0)
        if r:
            p.stars_user, p.override = r.get("stars_user"), r.get("override")
        items.append((p.id, dh, p.prep.taken, p.score or 0.0))
    dup = rating.find_duplicates(items)
    for p in photos:
        p.dupe_of = dup.get(p.id)


def choose_theme(kept, a):
    analysis = []
    if a.theme == "auto":
        theme, prof, ranked = theme_picker.choose(kept, a.vibe, match_palette=not a.no_palette)
        analysis = prof.lines()
        analysis.append("theme ranking (score): " + ", ".join(f"{k} {s:.2f}" for k, s, _ in ranked[:4]))
        analysis.append(f"chosen: {theme.title}  because: " + (", ".join(ranked[0][2]) or "best overall fit"))
        best = {}
        for k, s, _ in ranked:
            best.setdefault(THEMES[k].vibe, k)
        if len(best) > 1:
            analysis.append("also try: " + "  |  ".join(f"--theme {k} ({v})" for v, k in best.items() if k != ranked[0][0]))
    else:
        theme = THEMES[a.theme]
        if a.match_palette:
            theme = theme_picker.derive_custom(theme, theme_picker.analyze(kept))
    return theme, analysis


def style_from_args(a):
    st = {}
    if getattr(a, "border", None):
        st["border"] = a.border
    if getattr(a, "shadow", False):
        st["shadow"] = True
    if getattr(a, "no_page_frame", False):
        st["page_frame"] = False
    return st or None


def build(a, folder):
    t0 = time.time()
    cache = a.cache or os.path.join(folder, "cache")
    prior = {}
    if not a.fresh and os.path.exists(os.path.join(folder, project.FILE)):
        try:
            prior = {p["path"]: p for p in project.load(folder)["photos"]}
        except Exception:
            prior = {}
    photos, skipped, from_db = load_photos(a, cache)
    number_photos(photos)
    reenc = [(p.prep.orig, p.prep.note) for p in photos if p.prep.reencoded]
    if not a.no_rate:
        rate_all(photos, a, prior)
    try:
        W, H = paper.parse_paper(a.paper)
        pattern = [int(x) for x in a.pattern.split(",")] if a.pattern else None
        if a.photo_size:
            paper.parse_photo_size(a.photo_size)
    except ValueError as e:
        sys.exit(str(e))
    settings = {"title": a.title, "subtitle": a.subtitle, "paper": a.paper, "w": W, "h": H, "bleed": a.bleed,
                "crop_marks": a.crop_marks, "per_page": a.per_page, "pattern": pattern, "photo_size": a.photo_size,
                "heic_lossless": a.heic_lossless, "bitexact": a.bitexact, "layout_mode": a.layout, "margin": a.margin,
                "gap": a.gap, "junk_level": a.junk if not a.no_rate else "off", "best_n": a.best, "min_stars": a.min_stars,
                "keep_duplicates": a.keep_duplicates, "style": style_from_args(a),
                "source": [os.path.abspath(os.path.expanduser(p)) for p in (a.photos or [])],
                "pdf_size": getattr(a, "pdf_size", "print")}
    draft = {"settings": settings, "photos": [project.photo_to_dict(p) for p in photos]}
    project.apply_filters(draft)
    for p, d in zip(photos, draft["photos"]):
        p.excluded, p.excluded_reason, p.stars = d["excluded"], d["excluded_reason"], d["stars"]
    kept = [p for p in photos if not p.excluded]
    if not kept:
        sys.exit("Every photo was left out by the filters. Try --junk light or --junk off.")
    if a.cover:
        cover = next((p for p in kept if os.path.abspath(p.prep.orig) == os.path.abspath(a.cover)), None)
        if cover is None:
            sys.exit(f"--cover {a.cover} is not among the photos")
    else:
        sc = [p for p in kept if p.score is not None]
        cover = max(sc, key=lambda p: p.score) if sc else kept[0]
    pool = [p for p in kept if p is not cover] or [cover]
    theme0, analysis = choose_theme(kept, a)                       # theme + palette tint (stored as overrides)
    theme = apply_style(theme0, settings["style"])                 # user style layered on top (stored separately)
    pages = project.plan(pool, theme, settings)
    cover_pl = layouts.place(cover, layouts.cover_rect(W, H), theme.mat_pad, theme.mat_extra_bottom)
    dates = render.fmt_dates([p.prep.taken for p in photos])
    settings["dates"] = dates
    settings["closing"] = ["Thank You", f"{len(kept)} photographs \u00b7 {dates}".strip(" \u00b7")]
    proj = project.build_project(photos, pages, cover_pl, settings, theme0, analysis)
    return proj, pages, photos, reenc, skipped, analysis, t0


def report(proj, pages, photos, reenc, skipped, analysis, rows, t0, missing=()):
    st = proj["settings"]
    kept = [p for p in photos if not p.excluded]
    low = [r for r in rows if r[3] in ("soft", "LOW")]
    L = [f"Album: {st['title']}  |  theme {st['theme']['key']}  |  {st['paper']} ({st['w']:.0f}x{st['h']:.0f} mm)  |  bleed {st['bleed']}mm",
         f"Photos used: {len(kept)} (cover 1 + {sum(len(p) for p in pages)} on {len(pages)} pages)",
         f"Page fill: {project.page_fill_pct(proj):.0f}% of the usable page area covered by photos",
         f"HEIC or special files converted when the PDF is made: {len(reenc)}  |  used as they are: {len(photos) - len(reenc)}",
         f"Print check: {sum(r[3]=='excellent' for r in rows)} excellent, {sum(r[3]=='good' for r in rows)} good, "
         f"{sum(r[3]=='soft' for r in rows)} soft, {sum(r[3]=='LOW' for r in rows)} LOW"]
    if any(p.score is not None for p in photos):
        hist = {k: sum(p.stars == k for p in kept) for k in (5, 4, 3, 2, 1)}
        L.append("Rating: " + ", ".join(f"{k}\u2605 {v}" for k, v in hist.items()))
        top = sorted(kept, key=lambda p: -(p.score or 0))[:5]
        L.append("  best: " + ", ".join(f"{os.path.basename(p.prep.orig)} ({p.score:.0f})" for p in top))
        out = [p for p in photos if p.excluded]
        dups = [p for p in out if p.dupe_of and p.excluded_reason.startswith("near-duplicate")]
        others = [p for p in out if p not in dups]
        if dups:
            L.append(f"Duplicates left out: {len(dups)} (best of each group kept)")
            L += [f"  {p.excluded_reason.replace('near-duplicate of ', os.path.basename(p.prep.orig) + ' ~ ')}" for p in dups[:20]]
        if others:
            from collections import Counter
            L.append(f"Left out automatically: {len(others)} (restore any of them in the editor)")
            L += [f"  {n} x {why}" for why, n in Counter(p.excluded_reason for p in others).most_common()]
            L += [f"    {os.path.basename(p.prep.orig)}: {p.excluded_reason}" for p in others[:25]]
    if analysis:
        L += ["Theme analysis:"] + ["  " + x for x in analysis]
    L += [f"  page {n}: {os.path.basename(p)} ~{ppi:.0f} ppi ({g})" for n, p, ppi, g, _ in low]
    if skipped:
        L.append(f"Skipped: {len(skipped)}")
        L += [f"  {os.path.basename(p)}: {why}" for p, why in skipped[:50]]
    if missing:
        L.append(f"Missing originals: {len(missing)}")
        L += [f"  {p}" for p in missing[:20]]
    L.append(f"Time: {time.time() - t0:.1f}s")
    return L


def do_pdf(proj, folder, pdf, size_text, also_share=False):
    """Render with a size mode; returns report lines."""
    mode, ppi, target = parse_pdf_size(size_text)
    lines = []
    if target:
        slots, byid = project.all_slots(proj)
        ppi, est, ok = compress.solve_target_mb(slots, byid, target)
        lines.append(f"Target {target:.0f} MB: using {ppi:.0f} ppi (estimate {mb(est)})" + ("" if ok else "  [cannot reach it above 150 ppi]"))
    t0 = time.time()
    pages, rows, missing, skipped, stats = project.render_project(proj, pdf, folder, False, mode, ppi, None,
                                                                  progress("Preparing images for the PDF"))
    lines.append(f"Wrote {pdf} ({mb(stats['pdf_bytes'])}) in {time.time() - t0:.0f}s  [{stats['mode']}]")
    lines.append(f"  originals used {mb(stats['input_bytes'])} -> images in PDF {mb(stats['embedded_bytes'])}: "
                 f"{stats['resample']} resized to the print resolution, {stats['strip']} kept unchanged (extra data stripped), "
                 f"{stats['pass']} untouched, {stats['convert']} converted")
    for n, p, pp, g, _ in rows:
        if g in ("soft", "LOW"):
            lines.append(f"  page {n}: {os.path.basename(p)} ~{pp:.0f} ppi ({g})")
    for p in missing:
        lines.append(f"  missing original: {p}")
    if also_share:
        sp = os.path.splitext(pdf)[0] + " (share).pdf"
        _, _, _, _, s2 = project.render_project(proj, sp, folder, False, "share", None, None,
                                                progress("Preparing share copy"))
        lines.append(f"Wrote {sp} ({mb(s2['pdf_bytes'])})  [share, 150 ppi]")
    return lines


# ------------------------------------------------------------------ commands
def cmd_go_or_build(a, cmd):
    base, name = base_folder(a), safe_name(a.title)
    if cmd == "go":
        pdf = os.path.abspath(os.path.expanduser(a.out)) if a.out else os.path.join(base, name + ".pdf")
        folder = os.path.splitext(pdf)[0] + ".album"
    else:
        folder = os.path.abspath(os.path.expanduser(a.out)) if a.out else os.path.join(base, name + ".album")
        pdf = os.path.splitext(folder)[0] + ".pdf"
    proj, pages, photos, reenc, skipped, analysis, t0 = build(a, folder)
    rows = preflight.summarize(pages)
    rep_lines = report(proj, pages, photos, reenc, skipped, analysis, rows, t0)
    print("\n".join(rep_lines))
    if a.dry_run:
        return
    project.save(proj, folder)
    print(f"\nProject saved: {folder}/album.json  (the editable file)")
    if cmd == "go":
        pl = do_pdf(proj, folder, pdf, a.pdf_size, a.also_share)
        print("\n".join(pl))
        with open(pdf + ".report.txt", "w") as f:
            f.write("\n".join(rep_lines + pl) + "\n")


def cmd_render(a):
    folder = os.path.abspath(a.project)
    proj = project.load(folder)
    pdf = os.path.abspath(a.out) if a.out else os.path.splitext(folder)[0] + ".pdf"
    if a.dry_run:
        pages, rows, missing, skipped, stats = project.render_project(proj, pdf, folder, True)
        print(f"{len(pages)} pages, {sum(len(p) for p in pages)} photos")
        return
    print("\n".join(do_pdf(proj, folder, pdf, a.pdf_size, a.also_share)))


def cmd_rate(a):
    cache = a.cache or os.path.join(os.path.expanduser("~"), ".album_cache")
    photos, skipped, from_db = load_photos(a, cache)
    number_photos(photos)
    a.no_rate = False
    rate_all(photos, a)
    kept = sorted(photos, key=lambda p: -(p.score or 0))
    for p in kept:
        tag = f"dup of {p.dupe_of}" if p.dupe_of else (f"junk: {p.junk['reason']}" if p.junk else "")
        print(f"{p.stars or '-'}\u2605 {p.score:5.1f}  {os.path.basename(p.prep.orig):28s} {tag:34s} {', '.join(p.notes)}")
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["file", "stars", "score", "duplicate_of", "notes"])
            for p in kept:
                w.writerow([p.prep.orig, p.stars or "", p.score, p.dupe_of or "", "; ".join(p.notes)])
        print(f"Wrote {a.csv}")


def sync_new_photos(proj, folder, nofaces=False):
    """Add photos that appeared in the source folders since the project was made. Returns how many."""
    src = [s for s in proj["settings"].get("source", []) if os.path.isdir(s)]
    if not src:
        return 0
    found, _ = images.discover(src)
    known = {p["path"] for p in proj["photos"]}
    new = [f for f in found if f not in known]
    if not new:
        return 0
    st = proj["settings"]
    ns = SimpleNamespace(heic_lossless=st.get("heic_lossless", False), bitexact=st.get("bitexact", False),
                         no_faces=nofaces, no_rate=False)
    preps, _ = prepare_many(new, os.path.join(folder, "cache"), ns)
    fresh = [source.Photo(p) for p in preps]
    fresh.sort(key=lambda p: (p.prep.taken is None, p.prep.taken, p.prep.orig))
    start = 1 + max((int(p["id"][1:]) for p in proj["photos"]), default=0)
    number_photos(fresh, start)
    rate_all(fresh, ns)
    proj["photos"] += [project.photo_to_dict(p) for p in fresh]
    proj["photos"].sort(key=lambda p: (p["taken"] is None, p["taken"] or "", p["path"]))
    project.apply_filters(proj)
    project.replan(proj, folder, {})
    project.save(proj, folder)
    return len(fresh)


def resolve_target(target):
    """-> (project_folder or None, photo_folder or None)."""
    t = os.path.abspath(os.path.expanduser(target.strip()))
    if os.path.isfile(t) and t.lower().endswith(".pdf"):
        dest = os.path.splitext(t)[0] + ".album"
        if not os.path.exists(os.path.join(dest, project.FILE)):
            project.extract_project_from_pdf(t, dest)
            print(f"Recovered the editable project from the PDF: {dest}")
        return dest, None
    if os.path.isdir(t):
        if os.path.exists(os.path.join(t, project.FILE)):
            return t, None
        cands = [os.path.join(t, d) for d in os.listdir(t) if d.endswith(".album") and os.path.exists(os.path.join(t, d, project.FILE))]
        if cands:
            cands.sort(key=lambda p: os.path.getmtime(os.path.join(p, project.FILE)), reverse=True)
            if len(cands) > 1:
                print("Several albums found, opening the most recently edited one:")
                for c in cands:
                    print("  ", os.path.basename(c))
            return cands[0], None
        return None, t
    sys.exit(f"Not found: {t}")


def cmd_open(a):
    from . import editor
    folder, photos = resolve_target(a.target)
    if folder is None or a.rebuild:
        photos = photos or os.path.dirname(folder)
        title = a.title or os.path.basename(photos.rstrip("/")) or "Our Trip"
        extra = list(getattr(a, "extra", []) or []) + (["--no-faces"] if a.no_faces else [])
        ba = parser_for("build").parse_args(["--photos", photos, "--title", title] + extra)
        folder = os.path.join(photos, safe_name(title) + ".album") if folder is None else folder
        ba.out = folder
        ba.fresh = False
        proj, pages, ph, reenc, skipped, analysis, t0 = build(ba, folder)
        rows = preflight.summarize(pages)
        print("\n".join(report(proj, pages, ph, reenc, skipped, analysis, rows, t0)))
        project.save(proj, folder)
        print(f"\nProject saved inside your photo folder: {folder}")
    else:
        n = sync_new_photos(project.load(folder), folder, a.no_faces)
        print(f"Opened {folder}" + (f"  ({n} new photo(s) found and added)" if n else "  (nothing re-rated)"))
    editor.serve(folder, a.port, not a.no_open)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv and argv[0] in ("build", "render", "rate", "edit", "open", "web", "resume") else "go"
    if cmd != "go":
        argv = argv[1:]
    if cmd == "open":
        a, extra = parser_for(cmd).parse_known_args(argv)      # unknown options are passed on to the build step
        a.extra = extra
    else:
        a = parser_for(cmd).parse_args(argv)
    if cmd == "web":
        from . import webapp
        webapp.serve(a.host, a.port, a.data)
    elif cmd == "resume":
        import json
        proj = json.load(open(a.project_json))
        miss = project.remap_paths(proj, a.photos)
        project.save(proj, a.out)
        n = sync_new_photos(project.load(a.out), a.out)
        print(f"Resumed: {miss} original(s) missing, {n} new photo(s) added")
        print("Project saved")
    elif cmd == "edit":
        from . import editor
        editor.serve(a.project, a.port, not a.no_open)
    elif cmd == "open":
        cmd_open(a)
    elif cmd == "render":
        cmd_render(a)
    elif cmd == "rate":
        cmd_rate(a)
    else:
        a.fresh = getattr(a, "fresh", False)
        cmd_go_or_build(a, cmd)


if __name__ == "__main__":
    main()
