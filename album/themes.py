"""Album themes. All ornaments are generated as vector SVG (stay sharp in print)."""
from __future__ import annotations

import math
from dataclasses import dataclass


def _f(x):
    return f"{x:.2f}"


def _petal(length, width):
    return (f"M0,0 C{_f(width)},{_f(-length*.35)} {_f(width)},{_f(-length*.75)} 0,{_f(-length)} "
            f"C{_f(-width)},{_f(-length*.75)} {_f(-width)},{_f(-length*.35)} 0,0Z")


def lotus(cx, cy, size, gold, accent, rot=0, n=7):
    """Fan of petals. rot=0 points up."""
    parts = [f'<g transform="translate({_f(cx)},{_f(cy)}) rotate({rot})">']
    spread = 150
    for i in range(n):
        a = -spread / 2 + spread * i / (n - 1)
        mid = abs(i - (n - 1) / 2) < .1
        fill = accent if i % 2 == 0 else "none"
        length = size * (1 if mid else .82)
        parts.append(f'<path transform="rotate({_f(a)})" d="{_petal(length, size*.16)}" '
                     f'fill="{fill}" stroke="{gold}" stroke-width=".25"/>')
    parts.append(f'<circle r="{_f(size*.1)}" fill="{gold}"/></g>')
    return "".join(parts)


def mandala(cx, cy, r, gold, accent, bg, opacity=1.0):
    p = [f'<g transform="translate({_f(cx)},{_f(cy)})" opacity="{opacity}">']
    p.append(f'<circle r="{_f(r)}" fill="none" stroke="{gold}" stroke-width=".5"/>')
    p.append(f'<circle r="{_f(r*.965)}" fill="none" stroke="{gold}" stroke-width="1.1" '
             f'stroke-dasharray="0.01 2.6" stroke-linecap="round"/>')
    for i in range(24):
        p.append(f'<path transform="rotate({i*15})" d="{_petal(r*.9, r*.075)}" fill="none" '
                 f'stroke="{gold}" stroke-width=".3"/>')
    for i in range(16):
        p.append(f'<path transform="rotate({i*22.5+11.25})" d="{_petal(r*.74, r*.1)}" fill="none" '
                 f'stroke="{accent}" stroke-width=".4"/>')
    for i in range(12):
        p.append(f'<path transform="rotate({i*30})" d="{_petal(r*.58, r*.12)}" fill="{accent}" '
                 f'fill-opacity=".85" stroke="{gold}" stroke-width=".3"/>')
    p.append(f'<circle r="{_f(r*.3)}" fill="{bg}" stroke="{gold}" stroke-width=".4"/>')
    for i in range(8):
        p.append(f'<path transform="rotate({i*45})" d="{_petal(r*.27, r*.07)}" fill="{gold}"/>')
    p.append(f'<circle r="{_f(r*.06)}" fill="{bg}" stroke="{gold}" stroke-width=".3"/></g>')
    return "".join(p)


def corner_fan(s, gold, accent):
    """Top-left corner flourish at origin, extends to +x,+y."""
    p = []
    for rad, w in ((s*.38, .5), (s*.58, .3), (s*.78, .5)):
        p.append(f'<path d="M0,{_f(rad)} A{_f(rad)} {_f(rad)} 0 0 0 {_f(rad)},0" '
                 f'fill="none" stroke="{gold}" stroke-width="{w}"/>')
    for k, a in enumerate(range(0, 91, 15)):
        fill = accent if k % 2 == 0 else "none"
        p.append(f'<path transform="rotate({a+90})" d="{_petal(s*.52, s*.085)}" '
                 f'fill="{fill}" stroke="{gold}" stroke-width=".25"/>')
    for a in range(8, 90, 11):
        x, y = s*.86*math.cos(math.radians(a)), s*.86*math.sin(math.radians(a))
        p.append(f'<circle cx="{_f(x)}" cy="{_f(y)}" r=".45" fill="{gold}"/>')
    p.append(f'<circle r="{_f(s*.07)}" fill="{gold}"/>')
    return "".join(p)


def corner_steps(s, gold, accent):
    """Stepped temple-style corner with diamond (Karnataka heritage)."""
    p = []
    for k in range(4):
        o = s * (.22 + .17 * k)
        col = gold if k % 2 == 0 else accent
        p.append(f'<path d="M0,{_f(o)} H{_f(o)} V0" fill="none" stroke="{col}" stroke-width="{.7 if k%2==0 else .5}"/>')
    d = s * .1
    p.append(f'<path d="M{_f(s*.11)},{_f(s*.11-d)} l{_f(d)},{_f(d)} l{_f(-d)},{_f(d)} l{_f(-d)},{_f(-d)}Z" fill="{gold}"/>')
    p.append(lotus(s*.5, s*.5, s*.2, gold, accent, rot=135, n=5))
    return "".join(p)


def _corners(W, H, i, s, fn, gold, accent):
    out = []
    for tx, ty, sx, sy in ((i, i, 1, 1), (W-i, i, -1, 1), (i, H-i, 1, -1), (W-i, H-i, -1, -1)):
        out.append(f'<g transform="translate({_f(tx)},{_f(ty)}) scale({sx},{sy})">{fn(s, gold, accent)}</g>')
    return "".join(out)


def _dotted_rect(x, y, w, h, color, width=.9, gap=2.4):
    return (f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-dasharray="0.01 {gap}" stroke-linecap="round"/>')


def _sawtooth(W, H, i, color, step=4.0, depth=1.8, skip=26):
    """Row of small triangles along the inside of the frame (temple border)."""
    pts = []
    x = i + skip
    while x + step < W - i - skip:
        for (y0, d) in ((i, 1), (H - i, -1)):
            pts.append(f'M{_f(x)},{_f(y0)} L{_f(x+step/2)},{_f(y0+d*depth)} L{_f(x+step)},{_f(y0)}Z')
        x += step
    y = i + skip
    while y + step < H - i - skip:
        for (x0, d) in ((i, 1), (W - i, -1)):
            pts.append(f'M{_f(x0)},{_f(y)} L{_f(x0+d*depth)},{_f(y+step/2)} L{_f(x0)},{_f(y+step)}Z')
        y += step
    return f'<path d="{"".join(pts)}" fill="{color}"/>'


@dataclass(frozen=True)
class Theme:
    key: str
    title: str
    bg: str
    ink: str          # text colour
    gold: str
    accent: str
    mat: str          # photo mat colour
    font_title: str
    font_body: str
    style: str        # 'fan' | 'steps' | 'polaroid' | 'y2k' | 'film' | 'minimal'
    frame_inset: float = 8.0
    vibe: str = "classic"            # 'classic' | 'genz'
    palette: tuple = ()              # extra decoration colours (Gen Z themes)
    bg_css: str = ""                 # page background override (gradients)
    mat_pad: float = 2.2             # mm
    mat_extra_bottom: float = 0.0    # mm (polaroid caption strip)
    radius: float = 0.0              # mm corner rounding
    border_w: float = 0.35           # mm
    tilt: float = 0.0                # max degrees of random rotation per photo
    shadow: str = ""                 # hard/soft shadow colour ('' = none)
    shadow_off: float = 1.2
    margin_k: float = 0.09           # page margin as fraction of the short side
    gap: float = 5.0
    caption: str = ""                # '' | 'date' (polaroid) | 'stamp' (film)
    title_case: str = "uppercase"
    title_weight: str = "normal"
    track: float = 0.8               # title letter-spacing, mm
    pn_style: str = "center"         # 'center' | 'corner'
    border_style: str = "solid"      # 'solid' | 'double' | 'none'
    border_color: str = ""           # '' = use `gold`
    keyline: bool = False            # thin line printed on the mat just outside the photo
    corner_mounts: bool = False      # photo-corner triangles like a classic album
    deco: bool = True                # ornamental page frame on/off

    def frame_svg(self, W, H, kind="page"):
        if not self.deco:
            return _svg(W, H, [])
        if self.style in GENZ_DECO:
            return GENZ_DECO[self.style](self, W, H, kind)
        i, g, a, bg = self.frame_inset, self.gold, self.accent, self.bg
        body = []
        body.append(f'<rect x="{_f(i)}" y="{_f(i)}" width="{_f(W-2*i)}" height="{_f(H-2*i)}" fill="none" stroke="{g}" stroke-width=".7"/>')
        body.append(f'<rect x="{_f(i+2)}" y="{_f(i+2)}" width="{_f(W-2*i-4)}" height="{_f(H-2*i-4)}" fill="none" stroke="{g}" stroke-width=".25"/>')
        if self.style == "steps":
            body.append(_sawtooth(W, H, i + 2, a))
            body.append(_corners(W, H, i, 30 if kind != "page" else 20, corner_steps, g, a))
        else:
            body.append(_dotted_rect(i + 1, i + 1, W - 2*i - 2, H - 2*i - 2, g, .8, 2.4))
            body.append(_corners(W, H, i, 34 if kind != "page" else 22, corner_fan, g, a))
        body.append(lotus(W/2, i + 2, 7, g, a, rot=180, n=7))
        body.append(lotus(W/2, H - i - 2, 4.5 if kind == "page" else 7, g, a, rot=0, n=7))
        if kind == "cover":
            body.append(mandala(W/2, H*.45, W*.40, g, a, bg))
        elif kind == "closing":
            body.append(mandala(W/2, H*.42, W*.30, g, a, bg))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_f(W)} {_f(H)}" '
                f'width="{_f(W)}mm" height="{_f(H)}mm" style="position:absolute;left:0;top:0">'
                + "".join(body) + "</svg>")


# ---------------------------------------------------------------- Gen Z decorations
def star4(cx, cy, r, fill, op=1):
    return (f'<path d="M{_f(cx)},{_f(cy-r)} Q{_f(cx)},{_f(cy)} {_f(cx+r)},{_f(cy)} Q{_f(cx)},{_f(cy)} {_f(cx)},{_f(cy+r)} '
            f'Q{_f(cx)},{_f(cy)} {_f(cx-r)},{_f(cy)} Q{_f(cx)},{_f(cy)} {_f(cx)},{_f(cy-r)}Z" fill="{fill}" opacity="{op}"/>')


def heart(cx, cy, s, fill="none", stroke="#000", sw=.5):
    return (f'<path transform="translate({_f(cx)},{_f(cy)}) scale({_f(s/10)})" '
            f'd="M0,4 C-9,-3 -4,-9 0,-4 C4,-9 9,-3 0,4Z" fill="{fill}" stroke="{stroke}" stroke-width="{_f(sw*10/s)}" '
            f'stroke-linejoin="round"/>')


def squiggle(x, y, w, color, amp=1.6, n=6, sw=.7):
    seg = w / n
    d = f"M{_f(x)},{_f(y)}"
    for k in range(n):
        d += f" q{_f(seg/4)},{_f(-amp if k % 2 == 0 else amp)} {_f(seg/2)},0 t{_f(seg/2)},0"
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>'


def bubble(cx, cy, r, color):
    return (f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="{color}" fill-opacity=".28" stroke="{color}" stroke-width=".4"/>'
            f'<path d="M{_f(cx-r*.55)},{_f(cy-r*.1)} A{_f(r*.6)} {_f(r*.6)} 0 0 1 {_f(cx-r*.1)},{_f(cy-r*.55)}" '
            f'fill="none" stroke="#fff" stroke-width=".6" stroke-linecap="round"/>')


def smiley(cx, cy, r, face="#FFE45E", ink="#3B1E6E"):
    return (f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="{face}" stroke="{ink}" stroke-width=".6"/>'
            f'<circle cx="{_f(cx-r*.35)}" cy="{_f(cy-r*.2)}" r="{_f(r*.1)}" fill="{ink}"/>'
            f'<circle cx="{_f(cx+r*.35)}" cy="{_f(cy-r*.2)}" r="{_f(r*.1)}" fill="{ink}"/>'
            f'<path d="M{_f(cx-r*.5)},{_f(cy+r*.2)} Q{_f(cx)},{_f(cy+r*.75)} {_f(cx+r*.5)},{_f(cy+r*.2)}" fill="none" '
            f'stroke="{ink}" stroke-width=".6" stroke-linecap="round"/>')


def tape(cx, cy, w, h, rot, color):
    return (f'<rect x="{_f(cx-w/2)}" y="{_f(cy-h/2)}" width="{_f(w)}" height="{_f(h)}" fill="{color}" fill-opacity=".75" '
            f'transform="rotate({rot} {_f(cx)} {_f(cy)})"/>')


def _svg(W, H, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_f(W)} {_f(H)}" width="{_f(W)}mm" height="{_f(H)}mm" '
            f'style="position:absolute;left:0;top:0"><defs>{defs}</defs>{"".join(body)}</svg>')


def _pal(t, k):
    return t.palette[k % len(t.palette)] if t.palette else t.accent


def deco_polaroid(t, W, H, kind):
    dots = (f'<pattern id="dg" width="6" height="6" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r=".32" '
            f'fill="{t.ink}" fill-opacity=".22"/></pattern>')
    b = [f'<rect x="0" y="0" width="{_f(W)}" height="{_f(H)}" fill="url(#dg)"/>']
    m = .06 * min(W, H)
    b += [star4(m * 1.1, m * 1.2, 4.2, _pal(t, 1)), star4(W - m * 1.3, m * 2.4, 2.6, _pal(t, 0)),
          heart(W - m * 1.2, H - m * 1.3, 7, "none", _pal(t, 0), .7),
          squiggle(m * .9, H - m * 1.0, 22, _pal(t, 3)), star4(m * 1.5, H - m * 2.4, 2.8, _pal(t, 2)),
          squiggle(W - m * 5.2, m * .9, 18, _pal(t, 2))]
    if kind != "page":
        b += [tape(W * .5, H * .45 - W * .36, 26, 7.5, -4, _pal(t, 1)),
              star4(W * .16, H * .30, 6, _pal(t, 0)), star4(W * .86, H * .62, 7, _pal(t, 3)),
              heart(W * .14, H * .70, 10, _pal(t, 0), _pal(t, 0), .4), squiggle(W * .62, H * .90, 34, _pal(t, 2), 2.2, 8, .9)]
    return _svg(W, H, b, dots)


def deco_y2k(t, W, H, kind):
    m = .06 * min(W, H)
    P = lambda k: _pal(t, k)
    b = [star4(m * 1.2, m * 1.3, 6, P(1)), star4(m * 2.5, m * 2.4, 2.8, P(0)),
         star4(W - m * 1.3, m * 1.6, 4.5, P(2)), star4(W - m * 2.4, m * 2.9, 2.2, P(3)),
         bubble(W - m * 1.4, H - m * 1.6, 5.2, P(2)), bubble(W - m * 2.9, H - m * 1.0, 2.8, P(1)),
         heart(m * 1.4, H - m * 1.5, 8, P(0), "#fff", .6), squiggle(m * 3.2, H - m * 1.0, 24, P(1), 1.5, 8, .8),
         star4(W * .5, H - m * .9, 2.4, P(3))]
    if kind != "page":
        b += [smiley(W * .83, H * .24, 9), star4(W * .13, H * .20, 8, P(0)), star4(W * .87, H * .72, 7, P(1)),
              bubble(W * .12, H * .67, 7.5, P(2)), heart(W * .86, H * .84, 11, P(0), "#fff", .7),
              squiggle(W * .2, H * .91, 40, P(1), 2.2, 10, 1.0)]
    return _svg(W, H, b)


def deco_film(t, W, H, kind):
    strip = 12.0
    b = []
    for x0 in (0, W - strip):
        b.append(f'<rect x="{_f(x0)}" y="0" width="{_f(strip)}" height="{_f(H)}" fill="#050505"/>')
        hx = x0 + (3.6 if x0 == 0 else strip - 7.6)
        y = 5.0
        while y + 5.5 < H:
            b.append(f'<rect x="{_f(hx)}" y="{_f(y)}" width="4" height="5.5" rx="1.1" fill="{t.ink}" fill-opacity=".92"/>')
            y += 9.0
    n = 1
    for k in range(0, int((H - 20) // 45)):
        y = 22 + k * 45
        b.append(f'<text transform="translate({_f(strip-1.6)},{_f(y)}) rotate(-90)" font-family="Courier New,monospace" '
                 f'font-size="2.5" fill="{t.gold}">&#9656; {n}{"A" if k % 2 else ""}</text>')
        n += 1
    b.append(f'<rect x="{_f(strip)}" y="0" width=".3" height="{_f(H)}" fill="{t.gold}" fill-opacity=".5"/>')
    b.append(f'<rect x="{_f(W-strip-.3)}" y="0" width=".3" height="{_f(H)}" fill="{t.gold}" fill-opacity=".5"/>')
    return _svg(W, H, b)


def deco_minimal(t, W, H, kind):
    m = t.margin_k * min(W, H)
    if kind != "page":
        return _svg(W, H, [f'<rect x="{_f(m*.7)}" y="{_f(m*.7)}" width="{_f(W-m*1.4)}" height="{_f(H-m*1.4)}" fill="none" '
                           f'stroke="{t.ink}" stroke-width=".25"/>'])
    return _svg(W, H, [f'<line x1="{_f(m)}" y1="{_f(m*.62)}" x2="{_f(W-m)}" y2="{_f(m*.62)}" stroke="{t.ink}" stroke-width=".2"/>',
                       f'<line x1="{_f(m)}" y1="{_f(H-m*.62)}" x2="{_f(W-m)}" y2="{_f(H-m*.62)}" stroke="{t.ink}" stroke-width=".2"/>'])


GENZ_DECO = {"polaroid": deco_polaroid, "y2k": deco_y2k, "film": deco_film, "minimal": deco_minimal}


THEMES = {
    "floral": Theme("floral", "Indian Floral (ivory, maroon, gold)", "#FBF6EA", "#6B1E2E",
                    "#B8913A", "#9E2A3F", "#FFFFFF",
                    "'Cormorant Garamond','Playfair Display',Palatino,'Palatino Linotype',Georgia,serif",
                    "'Cormorant Garamond',Palatino,Georgia,serif", "fan"),
    "wedding": Theme("wedding", "Traditional Wedding (deep maroon, gold)", "#5A1020", "#F3E3B3",
                     "#D4AF37", "#8E1B33", "#F7EEDB",
                     "'Playfair Display','Didot',Palatino,Georgia,serif",
                     "'Cormorant Garamond',Palatino,Georgia,serif", "fan", 8.0),
    "heritage": Theme("heritage", "Karnataka Heritage (cream, emerald, gold)", "#F4EBDD", "#0F4F3E",
                      "#B08A2E", "#0F5A47", "#FFFDF7",
                      "'Cormorant Garamond','Playfair Display',Palatino,Georgia,serif",
                      "'Cormorant Garamond',Palatino,Georgia,serif", "steps"),
    "polaroid": Theme("polaroid", "Polaroid Scrapbook (Gen Z)", "#F6F1E7", "#2B2B2B", "#E0645C", "#3E6FD8", "#FFFFFF",
                      "'Marker Felt','Bradley Hand','Chalkboard SE','Segoe Print',cursive",
                      "'Marker Felt','Bradley Hand','Chalkboard SE',cursive", "polaroid", 8.0, "genz",
                      ("#E0645C", "#F2C14E", "#5FB49C", "#6C8EF5"), "", 2.4, 9.5, 0.0, 0.2, 2.2,
                      "rgba(0,0,0,.18)", 1.1, .10, 7.0, "date", "lowercase", "bold", 1.2),
    "y2k": Theme("y2k", "Y2K Pastel Sticker (Gen Z)", "#F4D9F2", "#3B1E6E", "#FF4FA3", "#7C4DFF", "#FFFFFF",
                 "'Arial Rounded MT Bold','Trebuchet MS','Avenir Next',sans-serif",
                 "'Trebuchet MS','Avenir Next',sans-serif", "y2k", 8.0, "genz",
                 ("#FF4FA3", "#7C4DFF", "#2EC4FF", "#B6E32B"),
                 "linear-gradient(160deg,#FFD3EA 0%,#E4D2FF 52%,#CBEAFF 100%)", 2.8, 0.0, 4.5, 0.0, 0.0,
                 "#7C4DFF", 1.6, .10, 6.5, "", "lowercase", "bold", 1.0),
    "film": Theme("film", "35mm Film Roll (Gen Z)", "#0E0E0E", "#F1E9D8", "#E8892B", "#E8892B", "#F4EFE4",
                  "'Courier New',Courier,monospace", "'Courier New',Courier,monospace", "film", 8.0, "genz",
                  ("#E8892B",), "", 1.0, 0.0, 0.0, 0.0, 0.0, "", 0.0, .13, 4.5, "stamp", "uppercase", "normal", 1.6, "corner"),
    "minimal": Theme("minimal", "Minimal Editorial (Gen Z)", "#F7F5F0", "#1F1F1F", "#8A8A84", "#1F1F1F", "#F7F5F0",
                     "'Helvetica Neue','Avenir Next',Helvetica,Arial,sans-serif",
                     "'Helvetica Neue','Avenir Next',Helvetica,Arial,sans-serif", "minimal", 8.0, "genz",
                     ("#1F1F1F",), "", 0.0, 0.0, 0.0, 0.0, 0.0, "", 0.0, .11, 6.0, "", "lowercase", "normal", 1.4, "corner"),
}


def apply_style(t: Theme, st: dict | None) -> Theme:
    """User style choices (editor Style panel / --style) layered over a theme."""
    import dataclasses
    if not st:
        return t
    ch = {}
    b = st.get("border")
    if b == "none":
        ch.update(border_w=0.0, border_style="none", keyline=False, corner_mounts=False)
    elif b == "thin":
        ch.update(border_w=.25, border_style="solid")
    elif b == "thick":
        ch.update(border_w=1.2, border_style="solid")
    elif b == "double":
        ch.update(border_w=1.6, border_style="double")
    elif b == "keyline":
        ch.update(border_w=0.0, border_style="none", keyline=True)
    elif b == "corners":
        ch.update(border_w=0.0, border_style="none", corner_mounts=True)
    if st.get("border_color"):
        ch["border_color"] = st["border_color"]
    if st.get("mat_w") is not None:
        ch["mat_pad"] = float(st["mat_w"])
    if st.get("mat_color"):
        ch["mat"] = st["mat_color"]
    if st.get("radius") is not None:
        ch["radius"] = float(st["radius"])
    if "shadow" in st:
        ch["shadow"] = "rgba(0,0,0,.24)" if st["shadow"] else ""
        if st["shadow"]:
            ch["shadow_off"] = max(t.shadow_off, 1.2)
    if st.get("page_frame") is False:
        ch["deco"] = False
    if st.get("page_bg"):
        ch.update(bg=st["page_bg"], bg_css="")
    if "caption" in st:
        ch["caption"] = st["caption"] or ""
    if st.get("tilt") is not None:
        ch["tilt"] = float(st["tilt"])
    return dataclasses.replace(t, **ch)
