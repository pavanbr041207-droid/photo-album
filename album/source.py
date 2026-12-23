"""Photo records: folder or Facet-database input, optional face boxes for crops."""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, field

from PIL import Image, ImageOps

from .images import Prepared

Box = tuple  # (x1, y1, x2, y2) normalised 0..1 in the displayed (EXIF-rotated) frame


@dataclass
class Photo:
    prep: Prepared
    score: float | None = None        # 0-100
    fav: bool = False
    faces: list = field(default_factory=list)
    id: str = ""
    stars: int | None = None          # automatic 1-5
    stars_user: int | None = None     # set by the user, wins over automatic
    notes: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    dupe_of: str | None = None
    excluded: bool = False
    excluded_reason: str = ""
    override: str | None = None       # 'keep' (user restored) | 'out' (user left out) | None (automatic)
    junk: dict | None = None          # {'level': 'light|normal|strict', 'reason': str}
    dhash: int | None = None

    @property
    def w(self): return self.prep.width
    @property
    def h(self): return self.prep.height
    @property
    def aspect(self): return self.prep.width / self.prep.height


def detect_faces(path: str, max_side=900) -> list:
    """Face boxes (normalised) used to steer crops. [] when OpenCV cascades are unavailable."""
    from . import faces as faces_mod
    return [tuple(b) for b in faces_mod.analyze(path, max_side)["boxes"]]


def load_facet_album(db_path: str, album: str):
    """Read-only. Returns ordered [(path, score, fav, [pixel boxes], img_w, img_h)]."""
    con = sqlite3.connect(f"file:{os.path.abspath(db_path)}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT id,name FROM albums WHERE lower(name)=lower(?)", (album,)).fetchone()
        if row is None:
            names = [r["name"] for r in con.execute("SELECT name FROM albums ORDER BY name")]
            raise SystemExit(f"Album '{album}' not found. Available: {', '.join(names) or '(none)'}")
        rows = con.execute(
            "SELECT ap.photo_path AS path, p.aggregate AS score, p.is_favorite AS fav, "
            "p.image_width AS iw, p.image_height AS ih FROM album_photos ap "
            "LEFT JOIN photos p ON p.path=ap.photo_path WHERE ap.album_id=? ORDER BY ap.position",
            (row["id"],)).fetchall()
        out = []
        for r in rows:
            boxes = [tuple(b) for b in con.execute(
                "SELECT bbox_x1,bbox_y1,bbox_x2,bbox_y2 FROM faces WHERE photo_path=? "
                "AND bbox_x1 IS NOT NULL AND bbox_y2 IS NOT NULL", (r["path"],))]
            out.append((r["path"], r["score"], bool(r["fav"]), boxes, r["iw"], r["ih"]))
        return out
    finally:
        con.close()


def normalise_db_faces(boxes, iw, ih, disp_w, disp_h) -> list:
    """Pixel boxes -> normalised, only when the DB frame matches the displayed frame."""
    if not boxes or not iw or not ih:
        return []
    if (iw > ih) != (disp_w > disp_h):
        return []                       # orientation mismatch: ignore rather than mis-crop
    res = []
    for x1, y1, x2, y2 in boxes:
        b = (x1 / iw, y1 / ih, x2 / iw, y2 / ih)
        if 0 <= b[0] < b[2] <= 1.02 and 0 <= b[1] < b[3] <= 1.02:
            res.append(tuple(min(1.0, v) for v in b))
    return res
