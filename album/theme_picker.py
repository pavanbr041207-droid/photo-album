"""Pick the album theme from the photos themselves (colour statistics + people count).

Heuristic, not scene understanding: it measures brightness, saturation, warmth, greenery,
pastel/pink-purple tones, contrast and how many photos contain faces, then scores every theme.
`derive_custom` then tints the chosen theme with the trip's own dominant colours.
"""
from __future__ import annotations

import colorsys
from dataclasses import dataclass, field, replace

import numpy as np
from PIL import Image, ImageOps

from .themes import THEMES, Theme


def _clip(x, lo=0.0, hi=1.0):
    return float(min(hi, max(lo, x)))


@dataclass
class Profile:
    n: int = 0
    v_mean: float = 0.5
    s_mean: float = 0.3
    v_std: float = 0.2
    warm: float = 0.0
    green: float = 0.0
    blue: float = 0.0
    pinkpurple: float = 0.0
    pastel: float = 0.0
    neutral: float = 0.0
    dark_share: float = 0.0
    people: float | None = None     # share of photos with >=1 face (None = unknown)
    group: float | None = None      # share with >=3 faces
    palette: list = field(default_factory=list)   # [(r,g,b, share)] most common first

    def lines(self):
        p = lambda x: "n/a" if x is None else f"{x*100:.0f}%"
        return [f"analysed {self.n} photos: brightness {self.v_mean:.2f}, saturation {self.s_mean:.2f}, "
                f"contrast {self.v_std:.2f}, warmth {self.warm:+.2f}",
                f"green {p(self.green)}, blue {p(self.blue)}, pink/purple {p(self.pinkpurple)}, pastel {p(self.pastel)}, "
                f"neutral {p(self.neutral)}, dark photos {p(self.dark_share)}",
                f"photos with people {p(self.people)}, group shots {p(self.group)}"]


def analyze(photos, sample=48) -> Profile:
    if not photos:
        return Profile()
    idx = np.linspace(0, len(photos) - 1, min(sample, len(photos))).astype(int)
    rows, pix = [], []
    rng = np.random.RandomState(0)
    for k in idx:
        ph = photos[int(k)]
        try:
            with Image.open(ph.prep.proxy or ph.prep.src) as im:
                im.draft("RGB", (320, 320))
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((192, 192))
                hsv = np.asarray(im.convert("HSV")).reshape(-1, 3).astype(float) / 255.0
                rgb = np.asarray(im).reshape(-1, 3).astype(float) / 255.0
        except Exception:
            continue
        h, s, v = hsv[:, 0] * 360, hsv[:, 1], hsv[:, 2]
        colourful = (s > .25) & (v > .2)
        rows.append([v.mean(), s.mean(), v.std(), rgb[:, 0].mean() - rgb[:, 2].mean(),
                     (colourful & (h >= 60) & (h <= 170)).mean(), (colourful & (h >= 190) & (h <= 250)).mean(),
                     ((s > .2) & (v > .3) & (h >= 270) & (h <= 345)).mean(),
                     ((s >= .15) & (s <= .5) & (v > .78)).mean(), (s < .15).mean(), float(v.mean() < .32)])
        pix.append((rgb[rng.choice(len(rgb), min(400, len(rgb)), replace=False)] * 255).astype("uint8"))
    if not rows:
        return Profile()
    m = np.mean(rows, axis=0)
    faces_known = any(p.faces for p in photos)
    pr = Profile(n=len(rows), v_mean=m[0], s_mean=m[1], v_std=m[2], warm=m[3], green=m[4], blue=m[5],
                 pinkpurple=m[6], pastel=m[7], neutral=m[8], dark_share=m[9])
    if faces_known:
        pr.people = float(np.mean([bool(p.faces) for p in photos]))
        pr.group = float(np.mean([len(p.faces) >= 3 for p in photos]))
    allpix = np.concatenate(pix)
    q = Image.fromarray(allpix.reshape(-1, 1, 3)).quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:24]
    counts = sorted(q.getcolors(), reverse=True)
    tot = sum(c for c, _ in counts)
    pr.palette = [(pal[i * 3], pal[i * 3 + 1], pal[i * 3 + 2], c / tot) for c, i in counts]
    return pr


def score_themes(p: Profile, vibe="any"):
    """Return [(key, score, [reasons])] best first."""
    people = .35 if p.people is None else p.people
    group = .15 if p.group is None else p.group
    warm = _clip((p.warm + .02) / .18)
    bright = _clip((p.v_mean - .35) / .45)
    dark = _clip((.55 - p.v_mean) / .3)
    sat_hi = _clip((p.s_mean - .35) / .3)
    sat_low = _clip((.28 - p.s_mean) / .2)
    contrast = _clip((p.v_std - .18) / .15)
    green, blue = _clip(p.green / .35), _clip(p.blue / .35)
    pp, pastel, neutral = _clip(p.pinkpurple / .15), _clip(p.pastel / .25), _clip(p.neutral / .4)
    mid = _clip(1 - abs(p.s_mean - .4) * 2)
    S = {
        "floral": (.20, [(.30, warm, "warm tones"), (.25, people, "many people photos"),
                         (.15, _clip(1 - abs(bright - .6) * 1.5), "balanced daylight"), (.10, 1 - sat_hi, "soft colours")]),
        "wedding": (.10, [(.30, dark, "dark / evening light"), (.25, warm, "warm golden tones"),
                          (.20, contrast, "rich contrast"), (.15, people, "people photos"), (.10, mid, "deep colour")]),
        "heritage": (.10, [(.50, green, "lots of greenery"), (.20, blue, "sky / water blues"),
                           (.10, 1 - people, "scenery over people"), (.10, mid, "natural colour")]),
        "polaroid": (.15, [(.30, people, "many people photos"), (.20, group, "group shots"),
                           (.20, bright, "bright and casual"), (.15, _clip((p.s_mean - .25) / .3), "colourful")]),
        "y2k": (.05, [(.35, pastel, "pastel tones"), (.30, pp, "pink / purple tones"),
                      (.20, sat_hi, "very colourful"), (.10, bright, "bright")]),
        "film": (.05, [(.30, dark, "moody / low light"), (.25, contrast, "high contrast"),
                       (.20, warm, "warm film-like tones"), (.20, sat_low, "muted colour")]),
        "minimal": (.05, [(.40, neutral, "neutral / low-colour photos"), (.25, 1 - people, "few people"),
                          (.20, sat_low, "muted colour"), (.10, contrast, "clean contrast")]),
    }
    out = []
    for key, (base, parts) in S.items():
        if vibe != "any" and THEMES[key].vibe != vibe:
            continue
        score = base + sum(w * v for w, v, _ in parts)
        why = [f"{name}" for w, v, name in sorted(parts, key=lambda t: -t[0] * t[1])[:2] if w * v > .06]
        out.append((key, round(score, 3), why))
    return sorted(out, key=lambda t: -t[1])


# ---------------------------------------------------------------- palette matching
def _hex(r, g, b):
    return "#%02X%02X%02X" % (int(round(r)), int(round(g)), int(round(b)))


def _hls(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)


def _from_hls(h, l, s):
    r, g, b = colorsys.hls_to_rgb(h % 1, _clip(l), _clip(s))
    return _hex(r * 255, g * 255, b * 255)


def _lum(hexc):
    h = hexc.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast_ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + .05) / (lb + .05)


def _ensure_contrast(fg, bg, ratio=4.5):
    h, l, s = _hls(fg)
    dark_bg = _lum(bg) < .3
    for _ in range(30):
        if contrast_ratio(fg, bg) >= ratio:
            break
        l = _clip(l + (.04 if dark_bg else -.04))
        fg = _from_hls(h, l, s)
    return fg


def _vivid(profile, n=4):
    """Most common saturated colours of the trip, adjusted to look good as decoration."""
    cols = []
    for r, g, b, share in profile.palette:
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if s > .25 and .12 < l < .9 and share > .03:
            cols.append((share * (.5 + s), h, s))
    cols.sort(reverse=True)
    out, seen = [], []
    for _, h, s in cols:
        if all(min(abs(h - x), 1 - abs(h - x)) > .06 for x in seen):
            seen.append(h)
            out.append(_from_hls(h, .55, max(.6, s)))
        if len(out) == n:
            break
    return out


def derive_custom(theme: Theme, p: Profile) -> Theme:
    """Tint `theme` with the trip's own colours. Returns the theme unchanged if not applicable."""
    vivid = _vivid(p)
    if not vivid:
        return theme
    h0, _, s0 = _hls(vivid[0])
    title = f"{theme.title} + trip palette"
    if theme.key in ("floral", "heritage"):
        accent = _from_hls(h0, .33, .55)
        ink = _ensure_contrast(_from_hls(h0, .22, .55), theme.bg)
        light = max(p.palette, key=lambda c: colorsys.rgb_to_hls(c[0]/255, c[1]/255, c[2]/255)[1], default=None)
        bg = theme.bg
        if light:
            r, g, b = (int(round(255 - (255 - v) * .10)) for v in light[:3])
            bg = _hex(r, g, b)
        return replace(theme, title=title, accent=accent, ink=_ensure_contrast(ink, bg), bg=bg)
    if theme.key == "wedding":
        bg = _from_hls(h0, .16, .55)
        return replace(theme, title=title, bg=bg, accent=_from_hls(h0, .27, .6), ink=_ensure_contrast(theme.ink, bg))
    if theme.key == "polaroid":
        pal = (vivid + list(theme.palette))[:4]
        return replace(theme, title=title, palette=tuple(pal), gold=pal[0], accent=pal[min(1, len(pal) - 1)])
    if theme.key == "y2k":
        pal = (vivid + list(theme.palette))[:4]
        tints = [_from_hls(_hls(c)[0], .88, .9) for c in pal[:3]]
        while len(tints) < 3:
            tints.append(tints[-1])
        grad = f"linear-gradient(160deg,{tints[0]} 0%,{tints[1]} 52%,{tints[2]} 100%)"
        ink = _ensure_contrast(_from_hls(_hls(pal[0])[0], .24, .6), tints[1])
        return replace(theme, title=title, palette=tuple(pal), bg_css=grad, bg=tints[1], ink=ink, gold=pal[0], accent=pal[1 % len(pal)])
    return theme


def choose(photos, vibe="any", match_palette=True):
    prof = analyze(photos)
    ranked = score_themes(prof, vibe)
    key = ranked[0][0]
    theme = THEMES[key]
    if match_palette:
        theme = derive_custom(theme, prof)
    return theme, prof, ranked
