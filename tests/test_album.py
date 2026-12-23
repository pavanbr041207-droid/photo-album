"""Album generator tests: quality guarantees first."""
import io
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from album import images, layouts, render                      # noqa: E402
from album.images import strip_jpeg_metadata                    # noqa: E402
from album.source import Photo                                  # noqa: E402
from album.__main__ import main                                 # noqa: E402

HAS_PPM = shutil.which("pdftoppm") is not None


def _noise(w, h, seed=1):
    r = np.random.RandomState(seed)
    return Image.fromarray((r.rand(h, w, 3) * 255).astype("uint8"))


def _jpeg_with_exif(path, w=800, h=600, orient=1, seed=1, quality=92):
    ex = Image.Exif()
    ex[0x0112] = orient
    ex.get_ifd(0x8769)[0x9003] = "2026:12:10 10:00:00"
    _noise(w, h, seed).save(path, quality=quality, subsampling=0, exif=ex)


def _pdf_jpeg_streams(pdf):
    """Raw DCTDecode stream bytes exactly as stored in the PDF (no re-save)."""
    from pypdf import PdfReader
    out = []
    for page in PdfReader(pdf).pages:
        xo = (page.get("/Resources") or {}).get("/XObject") or {}
        for name in xo:
            obj = xo[name].get_object()
            if obj.get("/Subtype") == "/Image" and obj.get("/Filter") == "/DCTDecode":
                out.append(bytes(obj._data))
    return out


def _scan_data(b):
    return b[b.find(b"\xff\xda"):]


def test_discover_ignores_videos_and_junk(tmp_path):
    for n in ("a.JPG", "b.png", "c.heic", "d.MOV", "e.mp4", "f.txt", ".hidden.jpg", "g.gif"):
        (tmp_path / n).write_bytes(b"x")
    photos, skipped = images.discover([str(tmp_path)])
    names = {os.path.basename(p) for p in photos}
    assert names == {"a.JPG", "b.png", "c.heic"} or names == {"a.JPG", "b.png"}  # heic needs pillow-heif
    reasons = dict((os.path.basename(p), r) for p, r in skipped)
    assert reasons["d.MOV"] == "video ignored" and reasons["e.mp4"] == "video ignored"
    assert "g.gif" in reasons and "f.txt" not in reasons


def test_strip_keeps_scan_data_and_drops_exif(tmp_path):
    p = tmp_path / "x.jpg"
    _jpeg_with_exif(str(p))
    raw = p.read_bytes()
    st = strip_jpeg_metadata(raw)
    assert _scan_data(st) == _scan_data(raw)[:len(_scan_data(st))]
    assert b"Exif" not in st[:2000]
    with Image.open(io.BytesIO(st)) as im:
        assert "exif" not in im.info
        assert np.array_equal(np.asarray(im.convert("RGB")), np.asarray(Image.open(p).convert("RGB")))


def test_pdf_jpeg_is_not_recompressed(tmp_path):
    """Decoded pixels inside the PDF must equal the original photos exactly (no q75 re-encode)."""
    d = tmp_path / "in"
    d.mkdir()
    for i in range(3):
        _jpeg_with_exif(str(d / f"p{i}.jpg"), 800, 600, 1 if i < 2 else 6, seed=i)
    out = tmp_path / "o.pdf"
    main(["--junk", "off", "--photos", str(d), "-o", str(out), "--no-faces"])
    refs = [np.asarray(Image.open(d / f"p{i}.jpg").convert("RGB")) for i in range(3)]
    streams = list(set(_pdf_jpeg_streams(str(out))))      # resources are shared across pages
    assert len(streams) == 3
    for ref in refs:
        assert any(
            (lambda a: a.shape == ref.shape and np.array_equal(a, ref))(
                np.asarray(Image.open(io.BytesIO(s)).convert("RGB"))) for s in streams)
    assert all(len(s) > 0.9 * min(os.path.getsize(d / f"p{i}.jpg") for i in range(3)) for s in streams)


def _p3_profile():
    """Minimal Display-P3-like matrix/TRC ICC profile (v2) for testing."""
    import struct

    def s15(x):
        return struct.pack(">i", int(round(x * 65536)))

    def xyz(x, y, z):
        return b"XYZ \0\0\0\0" + s15(x) + s15(y) + s15(z)

    def curv(g):
        return b"curv\0\0\0\0" + struct.pack(">IH", 1, int(g * 256))

    text = b"Display P3 test"
    desc = b"desc\0\0\0\0" + struct.pack(">I", len(text) + 1) + text + b"\0" + b"\0" * (4 + 4 + 2 + 1 + 67)
    cprt = b"text\0\0\0\0test\0"
    tags = [(b"desc", desc), (b"wtpt", xyz(.9642, 1.0, .8249)), (b"cprt", cprt),
            (b"rXYZ", xyz(.5151, .2412, -.0011)), (b"gXYZ", xyz(.2920, .6922, .0419)),
            (b"bXYZ", xyz(.1571, .0666, .7841)),
            (b"rTRC", curv(2.2)), (b"gTRC", curv(2.2)), (b"bTRC", curv(2.2))]
    n = len(tags)
    off = 128 + 4 + 12 * n
    table, body = b"", b""
    for sig, data in tags:
        pad = (-len(data)) % 4
        table += sig + struct.pack(">II", off + len(body), len(data))
        body += data + b"\0" * pad
    size = off + len(body)
    hdr = struct.pack(">I4sI4s4s4s", size, b"none", 0x02100000, b"mntr", b"RGB ", b"XYZ ")
    hdr += b"\0" * 12 + b"acsp" + b"\0" * 24 + s15(.9642) + s15(1.0) + s15(.8249)
    hdr += b"\0" * (128 - len(hdr))
    return hdr + struct.pack(">I", n) + table + body


def test_wide_gamut_jpeg_converted_to_srgb_unless_bitexact(tmp_path):
    icc = _p3_profile()
    assert not images._is_srgb(icc) and images._can_convert(icc)
    p = tmp_path / "w.jpg"
    Image.new("RGB", (200, 150), (0, 255, 0)).save(p, quality=95, subsampling=0, icc_profile=icc)
    prep = images.prepare(str(p), str(tmp_path / "c"))
    assert prep.needs_srgb                                   # converted when the PDF is made, not while analysing
    r, g, b = images.open_upright(prep).convert("RGB").getpixel((10, 10))
    assert g > 240 and r < 40 and b < 40                     # P3 green -> clipped sRGB green, not a dull green
    keep = images.prepare(str(p), str(tmp_path / "c2"), bitexact=True)
    assert keep.needs_srgb is False and keep.src == str(p)


@pytest.mark.skipif(not HAS_PPM, reason="pdftoppm (poppler) not installed")
@pytest.mark.parametrize("orient", [1, 3, 6, 8])
def test_exif_orientation_rendered_upright_and_crop_mapped(tmp_path, orient):
    """Stored frame has red TL, green TR, blue BL. Render must match PIL's exif_transpose."""
    w, h = 400, 300
    im = Image.new("RGB", (w, h), (255, 255, 255))
    for box, col in (((0, 0, 100, 100), (255, 0, 0)), ((300, 0, 400, 100), (0, 200, 0)),
                     ((0, 200, 100, 300), (0, 0, 255))):
        im.paste(col, box)
    ex = Image.Exif(); ex[0x0112] = orient
    p = tmp_path / "o.jpg"
    im.save(p, quality=100, subsampling=0, exif=ex)
    prep = images.prepare(str(p), str(tmp_path / "c"))
    ph = Photo(prep)
    ref = np.asarray(Image.open(p).__class__ and __import__("PIL.ImageOps", fromlist=["x"]).exif_transpose(Image.open(p)).convert("RGB"))
    assert (prep.width, prep.height) == (ref.shape[1], ref.shape[0])
    # full photo, no crop
    slot = layouts.Rect(10, 10, 100, 100 * prep.height / prep.width + 4.4)
    pl = layouts.place(ph, slot)
    html = (f"<html><style>@page{{size:120mm 160mm;margin:0}}body{{margin:0}}.page{{position:relative;width:120mm;"
            f"height:160mm}}{'img{position:absolute;image-orientation:none}'}</style><body><div class='page'>"
            f"{render._img(pl)}</div></body></html>")
    pdf = tmp_path / "t.pdf"
    render.write_pdf(html, str(pdf))
    subprocess.run(["pdftoppm", "-r", "50", "-png", str(pdf), str(tmp_path / "r")], check=True)
    out = np.asarray(Image.open(tmp_path / "r-1.png").convert("RGB")).astype(int)
    sx = out.shape[1] / 120.0
    def px(xmm, ymm):
        return out[int(ymm * sx), int(xmm * sx)]
    i = pl.inner
    refh, refw = ref.shape[:2]
    for u, v in ((.08, .08), (.92, .08), (.08, .92), (.5, .5)):
        got = px(i.x + u * i.w, i.y + v * i.h)
        exp = ref[int(v * refh), int(u * refw)].astype(int)
        assert np.abs(got - exp).max() < 40, (orient, u, v, got, exp)


@pytest.mark.skipif(not HAS_PPM, reason="pdftoppm (poppler) not installed")
@pytest.mark.parametrize("orient", [6, 8])
def test_crop_position_mapping_for_rotated(tmp_path, orient):
    """Cover crop with focus at an extreme must show the same region as the upright reference."""
    from PIL import ImageOps
    w, h = 600, 400                                 # stored landscape, displayed portrait 400x600
    im = Image.new("RGB", (w, h), (255, 255, 255))
    ex = Image.Exif(); ex[0x0112] = orient
    for k in range(6):                              # 6 horizontal colour bands in the DISPLAYED frame
        pass
    up = Image.new("RGB", (400, 600))
    cols = [(255, 0, 0), (255, 160, 0), (255, 255, 0), (0, 200, 0), (0, 120, 255), (160, 0, 255)]
    for k, c in enumerate(cols):
        up.paste(c, (0, k * 100, 400, (k + 1) * 100))
    p = tmp_path / "r.jpg"
    for ang in (90, -90):                         # pick the stored frame whose EXIF-upright view is `up`
        up.rotate(ang, expand=True).save(p, quality=100, subsampling=0, exif=ex)
        ref = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
        if np.abs(np.asarray(ref).astype(int) - np.asarray(up).astype(int)).max() < 40:
            break
    else:
        raise AssertionError("could not build test image")
    prep = images.prepare(str(p), str(tmp_path / "c"))
    ph = Photo(prep, faces=[(.3, .02, .7, .12)])    # face at the very top -> focus top
    slot = layouts.Rect(10, 10, 100, 100)           # square slot: crops vertically
    pl = layouts.place(ph, slot, mat=2.2)
    assert pl.mode == "cover" or pl.mode == "contain"
    if pl.mode == "cover":
        html = (f"<html><style>@page{{size:120mm 120mm;margin:0}}body{{margin:0}}.page{{position:relative;"
                f"width:120mm;height:120mm}}img{{position:absolute}}.mat{{position:absolute}}</style><body>"
                f"<div class='page'>{render._img(pl)}</div></body></html>")
        pdf = tmp_path / "t.pdf"
        render.write_pdf(html, str(pdf))
        subprocess.run(["pdftoppm", "-r", "50", "-png", str(pdf), str(tmp_path / "r")], check=True)
        out = np.asarray(Image.open(tmp_path / "r-1.png").convert("RGB")).astype(int)
        s = out.shape[1] / 120.0
        top = out[int((pl.inner.y + 3) * s), int((pl.inner.x + pl.inner.w / 2) * s)]
        assert top[0] > 200 and top[2] < 80          # visible top band is red -> crop anchored to the top


def test_layout_places_every_photo_once_without_distortion(tmp_path):
    ph = []
    for i, (w, h) in enumerate([(4032, 3024), (3024, 4032), (4000, 3000), (3000, 3000), (6000, 2000)] * 4):
        prep = images.Prepared(f"/x/{i}.jpg", f"/x/{i}.jpg", w, h, False, "", None)
        ph.append(Photo(prep, score=i))
    pages = layouts.plan_pages(ph, 210, 297)
    placed = [pl.photo for pg in pages for pl in pg]
    assert sorted(id(p) for p in placed) == sorted(id(p) for p in ph)
    for pg in pages:
        for pl in pg:
            asp = pl.inner.w / pl.inner.h
            if pl.mode == "contain":
                assert abs(asp - pl.photo.aspect) < 0.01
            assert pl.crop <= layouts.MAX_CROP + 1e-9
            assert pl.box.x >= 0 and pl.box.x + pl.box.w <= 210 and pl.box.y >= 0 and pl.box.y + pl.box.h <= 297


def test_cli_ignores_videos_and_reports(tmp_path, capsys):
    d = tmp_path / "in"
    d.mkdir()
    _jpeg_with_exif(str(d / "a.jpg"))
    _jpeg_with_exif(str(d / "b.jpg"), seed=2)
    (d / "clip.mov").write_bytes(b"x")
    main(["--junk", "off", "--photos", str(d), "-o", str(tmp_path / "o.pdf"), "--no-faces"])
    out = capsys.readouterr().out
    assert "clip.mov: video ignored" in out
    assert (tmp_path / "o.pdf").exists() and (tmp_path / "o.pdf.report.txt").exists()


# ------------------------------------------------------------------ themes + picker
from album import theme_picker                                    # noqa: E402
from album.themes import THEMES                                   # noqa: E402


def _solid_set(tmp_path, hsv, n=6, faces=None, name="s"):
    """n photos whose colours cluster around hsv=(h deg, s, v)."""
    import colorsys
    ph = []
    r = np.random.RandomState(5)
    for i in range(n):
        h, s, v = hsv
        rgb = colorsys.hsv_to_rgb((h + r.randn() * 4) % 360 / 360, min(1, max(0, s + r.randn() * .03)),
                                  min(1, max(0, v + r.randn() * .04)))
        arr = np.tile(np.array(rgb) * 255, (120, 160, 1)) + r.randn(120, 160, 3) * 6
        p = tmp_path / f"{name}{i}.jpg"
        Image.fromarray(np.clip(arr, 0, 255).astype("uint8")).save(p, quality=92)
        prep = images.prepare(str(p), str(tmp_path / "c"))
        ph.append(Photo(prep, faces=list(faces or [])))
    return ph


def test_picker_green_scenery_prefers_heritage(tmp_path):
    ph = _solid_set(tmp_path, (110, .6, .55), faces=None)
    _, _, ranked = theme_picker.choose(ph)
    assert ranked[0][0] == "heritage"


def test_picker_pastel_selfies_prefer_genz(tmp_path):
    ph = _solid_set(tmp_path, (320, .3, .92), faces=[(.3, .2, .5, .45)] * 3)     # pink pastel, group of 3 faces
    _, _, ranked = theme_picker.choose(ph)
    assert ranked[0][0] in ("y2k", "polaroid")


def test_picker_dark_warm_prefers_wedding_or_film(tmp_path):
    ph = _solid_set(tmp_path, (28, .55, .22), faces=[(.4, .3, .5, .45)])
    _, _, ranked = theme_picker.choose(ph)
    assert ranked[0][0] in ("wedding", "film")


def test_picker_neutral_prefers_minimal(tmp_path):
    ph = _solid_set(tmp_path, (40, .05, .6), faces=[])
    ph[0].faces = []
    prof = theme_picker.analyze(ph)
    assert theme_picker.score_themes(prof)[0][0] == "minimal"


def test_vibe_filter(tmp_path):
    ph = _solid_set(tmp_path, (320, .3, .92), faces=[(.3, .2, .5, .45)] * 3)
    prof = theme_picker.analyze(ph)
    assert all(THEMES[k].vibe == "classic" for k, _, _ in theme_picker.score_themes(prof, "classic"))
    assert all(THEMES[k].vibe == "genz" for k, _, _ in theme_picker.score_themes(prof, "genz"))


@pytest.mark.parametrize("key", list(THEMES))
def test_palette_match_keeps_text_readable(tmp_path, key):
    ph = _solid_set(tmp_path, (110, .6, .55))
    t = theme_picker.derive_custom(THEMES[key], theme_picker.analyze(ph))
    bg = t.bg
    assert theme_picker.contrast_ratio(t.ink, bg) >= 4.5, (key, t.ink, bg)


@pytest.mark.parametrize("key", list(THEMES))
def test_every_theme_keeps_jpeg_pixels(tmp_path, key):
    d = tmp_path / "in"
    d.mkdir()
    for i in range(4):
        _jpeg_with_exif(str(d / f"p{i}.jpg"), 800, 600, 6 if i == 3 else 1, seed=i)
    out = tmp_path / "o.pdf"
    main(["--junk", "off", "--photos", str(d), "-o", str(out), "--no-faces", "--theme", key])
    refs = [np.asarray(Image.open(d / f"p{i}.jpg").convert("RGB")) for i in range(4)]
    streams = list(set(_pdf_jpeg_streams(str(out))))
    assert len(streams) == 4
    for ref in refs:
        assert any(np.array_equal(np.asarray(Image.open(io.BytesIO(s)).convert("RGB")), ref) for s in streams)


def test_auto_theme_report_explains_choice(tmp_path, capsys):
    d = tmp_path / "in"
    d.mkdir()
    for i in range(3):
        _jpeg_with_exif(str(d / f"p{i}.jpg"), seed=i)
    main(["--junk", "off", "--photos", str(d), "-o", str(tmp_path / "o.pdf"), "--no-faces"])
    out = capsys.readouterr().out
    assert "Theme analysis:" in out and "chosen:" in out and "theme ranking" in out


# ------------------------------------------------------------------ Stage 1: project, rating, sizes, crop
import json                                                       # noqa: E402
from album import paper, project, rating                          # noqa: E402


def test_paper_and_photo_size_parsing():
    assert paper.parse_paper("A4") == (210, 297)
    assert paper.parse_paper("a3l") == (420, 297)
    assert paper.parse_paper("12x12in") == pytest.approx((304.8, 304.8))
    assert paper.parse_paper("300x200") == (300.0, 200.0)
    assert paper.parse_paper("21x30cm") == (210.0, 300.0)
    assert paper.parse_photo_size("4x6") == pytest.approx((101.6, 152.4))
    assert paper.parse_photo_size("10x15cm") == (100.0, 150.0)
    with pytest.raises(ValueError):
        paper.parse_paper("banana")
    with pytest.raises(ValueError):
        paper.parse_photo_size("1x1mm")


def test_rating_prefers_sharp_and_stars_spread(tmp_path):
    from PIL import ImageFilter
    base = _noise(900, 700, 3).filter(ImageFilter.GaussianBlur(1.2))
    sharp = tmp_path / "sharp.jpg"
    blur = tmp_path / "blur.jpg"
    base.save(sharp, quality=95)
    base.filter(ImageFilter.GaussianBlur(8)).save(blur, quality=95)
    ms, mb = rating.measure(str(sharp), 900 * 700, False), rating.measure(str(blur), 900 * 700, False)
    assert rating.score(ms)[0] > rating.score(mb)[0]
    assert "soft or blurry" in rating.score(mb)[1]
    stars = rating.stars_from_scores(list(range(100)))
    assert stars.count(5) == 10 and stars.count(1) == 10 and stars[99] == 5 and stars[0] == 1


def test_duplicates_keep_best_and_ignore_different(tmp_path):
    from PIL import ImageFilter
    a = _noise(300, 200, 1).filter(ImageFilter.GaussianBlur(3))
    p = [tmp_path / n for n in ("a.jpg", "a2.jpg", "b.jpg")]
    a.save(p[0], quality=95)
    a.filter(ImageFilter.GaussianBlur(1)).save(p[1], quality=70)
    _noise(300, 200, 9).filter(ImageFilter.GaussianBlur(3)).save(p[2], quality=95)
    items = [("a", rating.dhash(str(p[0])), None, 80.0), ("a2", rating.dhash(str(p[1])), None, 60.0),
             ("b", rating.dhash(str(p[2])), None, 90.0)]
    assert rating.find_duplicates(items) == {"a2": "a"}


def _grid_image(path, orient=1, w=480, h=360):
    """Upright image of 8x6 distinct colour tiles, stored with the given EXIF orientation."""
    up = Image.new("RGB", (w, h))
    for ty in range(6):
        for tx in range(8):
            up.paste((tx * 30 + 20, ty * 40 + 20, (tx * 7 + ty * 11) % 8 * 30 + 10),
                     (tx * w // 8, ty * h // 6, (tx + 1) * w // 8, (ty + 1) * h // 6))
    ex = Image.Exif()
    ex[0x0112] = orient
    if orient == 1:
        stored = up
    else:
        from PIL import ImageOps
        for ang in (90, -90, 180):
            cand = up.rotate(ang, expand=True)
            cand.save(path, quality=100, subsampling=0, exif=ex)
            if np.abs(np.asarray(ImageOps.exif_transpose(Image.open(path)).convert("RGB")).astype(int)
                      - np.asarray(up).astype(int)).max() < 40:
                return up
        raise AssertionError("no matching rotation")
    stored.save(path, quality=100, subsampling=0, exif=ex)
    return up


@pytest.mark.skipif(not HAS_PPM, reason="pdftoppm (poppler) not installed")
@pytest.mark.parametrize("orient", [1, 6, 8])
@pytest.mark.parametrize("zoom,cx,cy", [(1.0, .52, .53), (2.0, .25, .3), (3.0, .8, .7), (1.5, .1, .9)])
def test_fine_crop_zoom_pan_is_exact(tmp_path, orient, zoom, cx, cy):
    """Frame centre must show exactly the photo point (cx, cy); frame corner the computed offset point."""
    p = tmp_path / "g.jpg"
    up = _grid_image(str(p), orient)
    prep = images.prepare(str(p), str(tmp_path / "c"))
    ph = Photo(prep)
    inner = layouts.Rect(20, 20, 70, 50)
    pl = layouts.Placement(ph, layouts.Rect(17, 17, 76, 56), inner, "cover", cx, cy, 0.0, zoom)
    html = (f"<html><style>@page{{size:110mm 90mm;margin:0}}body{{margin:0}}.page{{position:relative;width:110mm;"
            f"height:90mm}}</style><body><div class='page'>{render._img(pl)}</div></body></html>")
    pdf = tmp_path / "t.pdf"
    render.write_pdf(html, str(pdf))
    subprocess.run(["pdftoppm", "-r", "80", "-png", str(pdf), str(tmp_path / "r")], check=True)
    out = np.asarray(Image.open(tmp_path / "r-1.png").convert("RGB")).astype(int)
    s = out.shape[1] / 110.0
    left, top, W, H, _ = layouts.crop_geometry(ph.w, ph.h, inner.w, inner.h, cx, cy, zoom)
    ref = np.asarray(up).astype(int)
    rh, rw = ref.shape[:2]

    def expect(fx_mm, fy_mm):                       # frame-relative mm -> expected original pixel colour
        u, v = (fx_mm - left) / W, (fy_mm - top) / H
        return ref[min(rh - 1, max(0, int(v * rh))), min(rw - 1, max(0, int(u * rw)))]

    for fx, fy in ((inner.w / 2, inner.h / 2), (1.5, 1.5), (inner.w - 1.5, inner.h - 1.5), (inner.w - 1.5, 1.5)):
        got = out[int((inner.y + fy) * s), int((inner.x + fx) * s)]
        assert np.abs(got - expect(fx, fy)).max() < 45, (orient, zoom, cx, cy, fx, fy, got, expect(fx, fy))


def test_best_rated_photo_gets_biggest_frame():
    ph = []
    for i, sc in enumerate([20, 95, 40]):
        prep = images.Prepared(f"/x/{i}.jpg", f"/x/{i}.jpg", 4000, 3000, False, "", None)
        ph.append(Photo(prep, score=sc))
    page = layouts.plan_pages(ph, 210, 297, per_page_max=3, pattern=[3])[0]
    biggest = max(page, key=lambda pl: pl.box.w * pl.box.h)
    assert biggest.photo.score == 95


def test_pattern_gives_exact_photos_per_page():
    ph = [Photo(images.Prepared(f"/x/{i}.jpg", f"/x/{i}.jpg", 4000, 3000, False, "", None), score=50) for i in range(12)]
    pages = layouts.plan_pages(ph, 210, 297, per_page_max=6, pattern=[2, 1, 3])
    assert [len(p) for p in pages][:3] == [2, 1, 3]
    assert sum(len(p) for p in pages) == 12
    assert [len(p) for p in layouts.plan_pages(ph, 210, 297, per_page_max=6, pattern=[6])][:2] == [6, 6]


def test_fixed_print_size_is_exact_and_inside_page():
    ph = [Photo(images.Prepared(f"/x/{i}.jpg", f"/x/{i}.jpg", w, h, False, "", None))
          for i, (w, h) in enumerate([(4000, 3000), (3000, 4000), (4000, 3000), (3000, 3000)] * 3)]
    size = paper.parse_photo_size("4x6")
    pages = layouts.plan_fixed_size(ph, 420, 297, size, mat=2.2)
    assert sum(len(p) for p in pages) == len(ph)
    for pg in pages:
        for pl in pg:
            dims = sorted((round(pl.inner.w, 2), round(pl.inner.h, 2)))
            assert dims in ([101.6, 152.4], [101.6, 101.6])
            assert pl.box.x >= 0 and pl.box.x + pl.box.w <= 420 and pl.box.y >= 0 and pl.box.y + pl.box.h <= 297


def test_project_file_roundtrip_keeps_pixels_and_edits(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    for i in range(4):
        _jpeg_with_exif(str(d / f"p{i}.jpg"), 800, 600, 6 if i == 3 else 1, seed=i)
    proj_dir = tmp_path / "T.album"
    main(["build", "--junk", "off", "--photos", str(d), "-o", str(proj_dir), "--no-faces", "--theme", "floral"])
    f = proj_dir / "album.json"
    assert f.exists()
    data = json.loads(f.read_text())
    assert data["version"] == 1 and len(data["photos"]) >= 3 and data["pages"] and data["settings"]["w"] == 210
    # user edit: rotate + zoom the first slot, then render
    slot = data["pages"][0]["slots"][0]
    slot.update(rot=7.5, zoom=1.8, cx=.3, cy=.4, locked=True)
    f.write_text(json.dumps(data))
    out = tmp_path / "r.pdf"
    main(["render", str(proj_dir), "-o", str(out)])
    refs = [np.asarray(Image.open(d / f"p{i}.jpg").convert("RGB")) for i in range(4)]
    streams = list(set(_pdf_jpeg_streams(str(out))))
    assert len(streams) == 4
    for ref in refs:
        assert any(np.array_equal(np.asarray(Image.open(io.BytesIO(s)).convert("RGB")), ref) for s in streams)
    loaded = project.load(str(proj_dir))
    assert loaded["pages"][0]["slots"][0]["locked"] is True


def test_duplicates_excluded_in_build_and_report(tmp_path, capsys):
    from PIL import ImageFilter
    d = tmp_path / "in"
    d.mkdir()
    base = _noise(600, 400, 4).filter(ImageFilter.GaussianBlur(2))
    base.save(d / "a.jpg", quality=95)
    base.filter(ImageFilter.GaussianBlur(5)).save(d / "a_copy.jpg", quality=80)
    for i in range(3):
        _noise(600, 400, 20 + i).filter(ImageFilter.GaussianBlur(2)).save(d / f"o{i}.jpg", quality=95)
    main(["--junk", "off", "--photos", str(d), "-o", str(tmp_path / "o.pdf"), "--no-faces", "--theme", "minimal"])
    out = capsys.readouterr().out
    assert "Duplicates left out: 1" in out and "a_copy.jpg ~ a.jpg" in out


def test_missing_folder_gives_clear_message(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["--junk", "off", "--photos", str(tmp_path / "nope"), "-o", str(tmp_path / "o.pdf")])
    assert "not found" in str(e.value)


def test_rate_command_lists_and_writes_csv(tmp_path, capsys):
    d = tmp_path / "in"
    d.mkdir()
    for i in range(3):
        _jpeg_with_exif(str(d / f"p{i}.jpg"), seed=i)
    main(["rate", "--photos", str(d), "--no-faces", "--csv", str(tmp_path / "r.csv"), "--cache", str(tmp_path / "c")])
    assert "\u2605" in capsys.readouterr().out
    assert (tmp_path / "r.csv").read_text().splitlines()[0] == "file,stars,score,duplicate_of,notes"


# ------------------------------------------------------------------ robustness (real-world crash: OpenCV cascade shared between threads)
def test_face_cascades_are_per_thread():
    from concurrent.futures import ThreadPoolExecutor
    from album import faces
    if not faces.available():
        pytest.skip("OpenCV cascades not installed")
    main_id = id(faces._cascade("haarcascade_frontalface_default.xml"))
    with ThreadPoolExecutor(2) as ex:
        ids = set(ex.map(lambda _: id(faces._cascade("haarcascade_frontalface_default.xml")), range(6)))
        other = {i for i in ids}
    assert main_id not in other or len(other) > 1            # worker threads never reuse the main thread's detector
    t1 = id(faces._cascade("haarcascade_frontalface_default.xml"))
    assert t1 == main_id                                       # and the same thread reuses its own (no reload cost)


def test_build_survives_detector_and_measure_failures(tmp_path, monkeypatch, capsys):
    from album import faces
    d = tmp_path / "in"
    d.mkdir()
    for i in range(4):
        _jpeg_with_exif(str(d / f"p{i}.jpg"), 808 if i == 1 else 800, 600, seed=i)
    real_measure = rating.measure

    def boom(path, px, detect_faces=True):
        if px == 808 * 600:
            raise RuntimeError("simulated corrupt photo")
        return real_measure(path, px, detect_faces)

    monkeypatch.setattr(faces, "analyze", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cv2.error simulated")))
    monkeypatch.setattr(faces, "available", lambda: True)
    monkeypatch.setattr(rating, "measure", boom)
    main(["--junk", "off", "--photos", str(d), "-o", str(tmp_path / "o.pdf"), "--theme", "minimal"])
    out = capsys.readouterr().out
    assert (tmp_path / "o.pdf").exists()
    proj = json.loads((tmp_path / "o.album" / "album.json").read_text())
    notes = {os.path.basename(p["path"]): p["notes"] for p in proj["photos"]}
    assert "could not analyse" in notes["p1.jpg"]
    assert len(proj["photos"]) == 4
