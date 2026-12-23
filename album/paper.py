"""Paper sizes and photo-print sizes (predefined + custom)."""
from __future__ import annotations

import re

IN = 25.4
PAPERS = {
    "A5": (148, 210), "A4": (210, 297), "A3": (297, 420), "A2": (420, 594), "B5": (176, 250),
    "LETTER": (215.9, 279.4), "A4L": (297, 210), "A3L": (420, 297), "A5L": (210, 148),
    "SQ20": (200, 200), "SQ25": (250, 250), "SQ30": (305, 305),
    "8X8IN": (203.2, 203.2), "10X10IN": (254, 254), "12X12IN": (304.8, 304.8),
    "8X10IN": (203.2, 254), "10X8IN": (254, 203.2), "11X14IN": (279.4, 355.6), "14X11IN": (355.6, 279.4),
}
PHOTO_PRESETS = {  # inches (short x long), the sizes labs print
    "3.5X5": (3.5, 5), "4X6": (4, 6), "5X7": (5, 7), "6X8": (6, 8), "8X10": (8, 10), "8X12": (8, 12),
    "4X4": (4, 4), "5X5": (5, 5), "6X6": (6, 6), "PASSPORT": (35 / IN, 45 / IN),
}
_RX = re.compile(r"^\s*([\d.]+)\s*[x\u00d7]\s*([\d.]+)\s*(mm|cm|in)?\s*$", re.I)


def _dims(text, default_unit):
    m = _RX.match(text)
    if not m:
        return None
    a, b, unit = float(m.group(1)), float(m.group(2)), (m.group(3) or default_unit).lower()
    k = {"mm": 1.0, "cm": 10.0, "in": IN}[unit]
    return a * k, b * k


def parse_paper(text: str):
    """'A4', 'A3L', '12x12in', '300x200' (mm), '21x30cm' -> (w_mm, h_mm)."""
    key = text.strip().upper().replace(" ", "")
    if key in PAPERS:
        return PAPERS[key]
    d = _dims(text, "mm")
    if d and min(d) >= 50:
        return d
    raise ValueError(f"unknown paper '{text}'. Presets: {', '.join(PAPERS)}; or WxH[mm|cm|in], e.g. 300x200 or 12x12in")


def parse_photo_size(text: str):
    """'4x6' (inches), '6x4in', '10x15cm' -> (short_mm, long_mm)."""
    key = text.strip().upper().replace(" ", "")
    if key in PHOTO_PRESETS:
        a, b = PHOTO_PRESETS[key]
        return a * IN, b * IN
    d = _dims(text, "in")
    if d and min(d) >= 15:
        return tuple(sorted(d))
    raise ValueError(f"unknown photo size '{text}'. Presets: {', '.join(PHOTO_PRESETS)}; or WxH[in|cm|mm]")
