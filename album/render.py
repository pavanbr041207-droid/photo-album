"""HTML -> PDF. Images are embedded as-is (no recompress, no downscale)."""
from __future__ import annotations

import hashlib
import html
from datetime import datetime
from pathlib import Path

import weasyprint

from .images import strip_jpeg_metadata
from .layouts import crop_geometry
from .themes import Theme

from .paper import PAPERS as SIZES  # noqa: E402,F401  (kept for backward compatibility)


def fmt_dates(dts):
    dts = [d for d in dts if d]
    if not dts:
        return ""
    a, b = min(dts), max(dts)
    if a.date() == b.date():
        return f"{a.day} {a:%B %Y}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}\u2013{b.day} {a:%B %Y}"
    if a.year == b.year:
        return f"{a.day} {a:%b} \u2013 {b.day} {b:%b %Y}"
    return f"{a.day} {a:%b %Y} \u2013 {b.day} {b:%b %Y}"


def _tilt(pl, t):
    if not t or not t.tilt:
        return 0.0
    h = int(hashlib.md5(pl.photo.prep.orig.encode()).hexdigest()[:6], 16) % 2000 / 1000 - 1   # -1..1, stable
    return round(h * t.tilt, 2)


def _stamp(pl):
    d = pl.photo.prep.taken
    return f"\u2019{d:%y} {d.month:>2} {d.day:>2}".replace(" ", "\u00a0") if d else ""


def _border(pl, t):
    """(width_mm, css_style, colour) of the photo border for this frame, honouring per-frame overrides."""
    bw, bs, col = ((t.border_w, t.border_style, t.border_color or t.gold) if t else (.35, "solid", "#B8913A"))
    st = pl.style or {}
    b = st.get("border")
    if b == "none":
        bw, bs = 0.0, "none"
    elif b == "thin":
        bw, bs = .25, "solid"
    elif b == "thick":
        bw, bs = 1.2, "solid"
    elif b == "double":
        bw, bs = 1.6, "double"
    if st.get("border_color"):
        col = st["border_color"]
    return bw, bs, col


def _img(pl, t=None):
    """One photo frame. Pixels are never touched: the PDF clips a sized, rotated copy of the original."""
    uri = Path(pl.photo.prep.src).resolve().as_uri()
    b, i = pl.box, pl.inner
    o = pl.photo.prep.orient
    rad = f"border-radius:{t.radius:.2f}mm;" if t and t.radius else ""
    irad = f"border-radius:{max(t.radius - t.mat_pad, 0.6):.2f}mm;" if t and t.radius else ""
    bw, bs, bcol = _border(pl, t)
    mat_pad = t.mat_pad if t else 2.2
    mat_on = mat_pad > 0 or (bw > 0 and bs != "none")
    mat_bg = t.mat if t else "#FFFFFF"
    border = f"border:{bw}mm {'double' if bs == 'double' else 'solid'} {bcol};" if bw > 0 and bs != "none" else ""
    mat = (f'<div style="position:absolute;left:0;top:0;width:{b.w:.3f}mm;height:{b.h:.3f}mm;box-sizing:border-box;'
           f'background:{mat_bg};{border}{rad}"></div>') if mat_on else ""
    left, top, W, H, _ = crop_geometry(pl.photo.w, pl.photo.h, i.w, i.h, pl.cx, pl.cy, pl.zoom)
    if o in (6, 8):                       # stored sideways: draw the stored frame, rotate it in the PDF
        sw, sh, il, it, rot = H, W, (W - H) / 2, (H - W) / 2, (90 if o == 6 else 270)
    elif o == 3:
        sw, sh, il, it, rot = W, H, 0.0, 0.0, 180
    else:
        sw, sh, il, it, rot = W, H, 0.0, 0.0, 0
    tf = f"transform:rotate({rot}deg);" if rot else ""
    img = (f'<img src="{uri}" style="position:absolute;display:block;left:{il:.3f}mm;top:{it:.3f}mm;'
           f'width:{sw:.3f}mm;height:{sh:.3f}mm;{tf}">')
    box = (f'<div style="position:absolute;left:{left:.3f}mm;top:{top:.3f}mm;width:{W:.3f}mm;height:{H:.3f}mm">{img}</div>')
    fx, fy = i.x - b.x, i.y - b.y
    frame = (f'<div style="position:absolute;left:{fx:.3f}mm;top:{fy:.3f}mm;width:{i.w:.3f}mm;'
             f'height:{i.h:.3f}mm;overflow:hidden;{irad}">{box}</div>')
    extra_deco = ""
    if t and t.keyline:
        extra_deco += (f'<div style="position:absolute;left:{fx - 1:.3f}mm;top:{fy - 1:.3f}mm;width:{i.w + 2:.3f}mm;'
                       f'height:{i.h + 2:.3f}mm;border:.2mm solid {bcol};box-sizing:border-box"></div>')
    if t and t.corner_mounts:
        m = min(6.0, i.w / 4, i.h / 4)
        pts = [f"0,0 {m},0 0,{m}", f"{i.w},0 {i.w - m},0 {i.w},{m}", f"0,{i.h} {m},{i.h} 0,{i.h - m}",
               f"{i.w},{i.h} {i.w - m},{i.h} {i.w},{i.h - m}"]
        poly = "".join(f'<polygon points="{p}" fill="{bcol}"/>' for p in pts)
        extra_deco += (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {i.w:.3f} {i.h:.3f}" '
                       f'style="position:absolute;left:{fx:.3f}mm;top:{fy:.3f}mm;width:{i.w:.3f}mm;height:{i.h:.3f}mm">{poly}</svg>')
    shadow = extra = ""
    if t and t.shadow:
        so = t.shadow_off
        shadow = (f'<div style="position:absolute;left:{so:.2f}mm;top:{so:.2f}mm;width:{b.w:.3f}mm;height:{b.h:.3f}mm;'
                  f'background:{t.shadow};{rad}"></div>')
    d = pl.photo.prep.taken
    if t and t.caption == "date" and d:
        ty = (i.y - b.y) + i.h
        extra = (f'<div class="cap" style="left:0;width:{b.w:.2f}mm;top:{ty + (b.h - (i.y - b.y) - i.h - t.mat_pad) / 2 - 1.9:.2f}mm">'
                 f'{d.day} {d:%b} {d:%Y}'.lower() + '</div>')
    elif t and t.caption == "stamp" and d:
        extra = (f'<div class="stamp" style="right:{b.w - (i.x - b.x + i.w) + 2.2:.2f}mm;top:{(i.y - b.y) + i.h - 6.2:.2f}mm">'
                 f'{_stamp(pl)}</div>')
    a = pl.rot if pl.rot is not None else _tilt(pl, t)
    rot_css = f"transform:rotate({a}deg);" if a else ""
    return (f'<div style="position:absolute;left:{b.x:.3f}mm;top:{b.y:.3f}mm;width:{b.w:.3f}mm;height:{b.h:.3f}mm;{rot_css}">'
            f'{shadow}{mat}{frame}{extra_deco}{extra}</div>')


def build_html(theme: Theme, W, H, bleed, pages, cover, title, subtitle, dates, closing, marks, attach=None):
    t = theme
    esc = html.escape
    tsize = (15 if len(title) <= 18 else 11 if len(title) <= 30 else 8.5) * (0.8 if t.style == "minimal" else 1)
    css = f"""
    @page {{ size:{W}mm {H}mm; margin:0; bleed:{bleed}mm; {'marks:crop;' if marks else ''} background:{t.bg_css or t.bg}; }}
    html,body{{margin:0;padding:0}}
    .page{{position:relative;width:{W}mm;height:{H}mm;overflow:hidden;page-break-after:always;
           font-family:{t.font_body};color:{t.ink}}}
    .page:last-child{{page-break-after:auto}}
    .mat{{position:absolute;background:{t.mat};{f"border:{t.border_w}mm solid {t.gold};" if t.border_w else ""}box-sizing:border-box}}
    .cap{{position:absolute;text-align:center;font-family:{t.font_title};font-size:3.4mm;color:{t.ink};letter-spacing:.2mm}}
    .stamp{{position:absolute;font-family:'Courier New',monospace;font-size:3.1mm;font-weight:bold;color:#FF8A1F;
            letter-spacing:.3mm;white-space:nowrap}}
    .hdr{{position:absolute;font-family:{t.font_title};font-size:2.9mm;letter-spacing:.8mm;color:{t.ink};text-transform:lowercase}}
    img{{position:absolute;display:block;image-orientation:none}}
    .pn{{position:absolute;left:0;width:100%;text-align:center;bottom:{t.frame_inset+8.5:.1f}mm;
         font-family:{t.font_title};font-size:3.6mm;letter-spacing:.6mm;color:{t.gold}}}
    .txt{{position:absolute;left:0;width:100%;text-align:center}}
    .ttl{{font-family:{t.font_title};font-size:{tsize*t.title_scale if hasattr(t,'title_scale') else tsize}mm;line-height:1.1;letter-spacing:{t.track}mm;color:{t.ink};
          text-transform:{t.title_case};font-weight:{t.title_weight}}}
    .sub{{font-family:{t.font_title};font-style:italic;font-size:5.2mm;color:{t.gold};letter-spacing:.4mm}}
    .dt{{font-family:{t.font_body};font-size:4.2mm;letter-spacing:1.2mm;text-transform:uppercase;color:{t.ink}}}
    """
    att = f'<link rel="attachment" href="{Path(attach).resolve().as_uri()}" title="album.json">' if attach else ""
    out = [f"<html><head><meta charset='utf-8'><title>{esc(title)}</title>{att}<style>{css}</style></head><body>"]

    # cover
    cp = cover
    out.append(f'<div class="page">{t.frame_svg(W, H, "cover")}')
    if cp:
        out.append(_img(cp, t))
    out.append(f'<div class="txt ttl" style="top:{H*.075:.1f}mm;height:{H*.11:.1f}mm;display:flex;'
               f'align-items:center;justify-content:center;padding:0 {W*.14:.1f}mm;box-sizing:border-box">{esc(title)}</div>')
    if subtitle:
        out.append(f'<div class="txt sub" style="top:{H*.81:.1f}mm">{esc(subtitle)}</div>')
    if dates:
        out.append(f'<div class="txt dt" style="top:{H*.86:.1f}mm">{esc(dates)}</div>')
    out.append("</div>")

    # photo pages
    for n, page in enumerate(pages, 1):
        out.append(f'<div class="page">{t.frame_svg(W, H, "page")}')
        out.extend(_img(pl, t) for pl in page)
        if t.pn_style == "corner":
            m = t.margin_k * min(W, H)
            out.append(f'<div class="hdr" style="left:{m:.1f}mm;top:{m*.62-5.2:.1f}mm">{esc(title)}</div>')
            out.append(f'<div class="hdr" style="right:{m:.1f}mm;top:{m*.62-5.2:.1f}mm">{n:02d} / {len(pages):02d}</div>')
        else:
            out.append(f'<div class="pn">{n}</div>')
        out.append("</div>")

    # closing / back cover
    out.append(f'<div class="page">{t.frame_svg(W, H, "closing")}')
    out.append(f'<div class="txt ttl" style="top:{H*.70:.1f}mm;font-size:9mm">{esc(closing[0])}</div>')
    out.append(f'<div class="txt sub" style="top:{H*.77:.1f}mm">{esc(closing[1])}</div>')
    out.append("</div></body></html>")
    return "".join(out)


def _local_jpeg_bytes(url: str):
    """Stripped bytes for a local .jpg/.jpeg URL, else None."""
    from urllib.parse import urlparse
    from urllib.request import url2pathname
    if url.startswith("file:") and url.lower().split("?")[0].endswith((".jpg", ".jpeg")):
        with open(url2pathname(urlparse(url).path), "rb") as f:
            return strip_jpeg_metadata(f.read())
    return None


def make_fetcher():
    """URL fetcher that serves local JPEGs without EXIF/XMP.

    WeasyPrint re-encodes (Pillow default quality 75) any JPEG that carries EXIF, which
    every phone photo does. Stripping APP1 in memory keeps the original JPEG stream.
    """
    try:                                            # WeasyPrint >= 68
        from weasyprint.urls import URLFetcher, URLFetcherResponse

        class StripFetcher(URLFetcher):
            def fetch(self, url, headers=None):
                data = _local_jpeg_bytes(url)
                if data is not None:
                    return URLFetcherResponse(url, body=data, headers={"Content-Type": "image/jpeg"})
                return super().fetch(url, headers)
        return StripFetcher()
    except ImportError:                             # older WeasyPrint: function fetchers
        from weasyprint import default_url_fetcher

        def fetch(url, *a, **k):
            data = _local_jpeg_bytes(url)
            if data is not None:
                return {"string": data, "mime_type": "image/jpeg"}
            return default_url_fetcher(url, *a, **k)
        return fetch


def write_pdf(html_str: str, out_path: str):
    # optimize_images=False and no dpi/jpeg_quality -> image streams embedded untouched
    weasyprint.HTML(string=html_str, url_fetcher=make_fetcher()).write_pdf(out_path, optimize_images=False)
