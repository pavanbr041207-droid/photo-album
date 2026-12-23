"""End-to-end tests for the browser editor (headless Chromium via Playwright) and its server."""
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from album import editor                                         # noqa: E402
from album.__main__ import main                                  # noqa: E402

sync_api = pytest.importorskip("playwright.sync_api")
HAS_PPM = shutil.which("pdftoppm") is not None
_PORT = [8900]


def _photo(path, w, h, seed):
    """Distinct, structured test photo: a random 10x8 colour field smoothly upscaled."""
    r = np.random.RandomState(seed * 101)
    small = Image.fromarray((r.rand(8, 10, 3) * 255).astype("uint8"))
    im = small.resize((w, h), Image.BICUBIC)
    ex = Image.Exif()
    ex.get_ifd(0x8769)[0x9003] = f"2026:12:1{seed % 9} 10:{seed:02d}:00"
    im.save(path, quality=92, subsampling=0, exif=ex)


@pytest.fixture
def proj(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    for i, (w, h) in enumerate([(1600, 1200), (1200, 1600), (1600, 1200), (1600, 1200), (1200, 1600),
                                (1600, 1200), (1600, 1200), (1200, 1600)]):
        _photo(str(d / f"p{i}.jpg"), w, h, i + 1)
    folder = tmp_path / "T.album"
    main(["build", "--junk", "off", "--photos", str(d), "-o", str(folder), "--no-faces", "--theme", "minimal", "--bleed", "0",
          "--pattern", "3,2,3"])
    return str(folder), d


@pytest.fixture
def app(proj):
    folder, d = proj
    _PORT[0] += 1
    st, srv, url = editor.serve(folder, port=_PORT[0], open_browser=False, block=False)
    yield st, url, d
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:                                    # pragma: no cover
            pytest.skip(f"no headless chromium: {e}")
        yield b
        b.close()


def _open(browser, url, page_index=None):
    pg = browser.new_page(viewport={"width": 1500, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.goto(url)
    pg.wait_for_selector(".page .fr", timeout=15000)
    if page_index is not None:
        pg.click(f"#pages .pitem:nth-child({page_index + 2})")
        pg.wait_for_selector("#pagewrap .fr")
    pg.wait_for_function("[...document.images].every(i => i.complete)")
    return pg, errors


def _saved(pg):
    pg.wait_for_function("document.querySelector('#save').textContent === 'Saved'", timeout=8000)


def _center(loc):
    b = loc.bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def _slot(st, page=0, i=0):
    return st.proj["pages"][page]["slots"][i]


def test_editor_loads_without_errors(app, browser):
    st, url, _ = app
    pg, errors = _open(browser, url, 0)
    assert pg.locator("#pagewrap .fr").count() == len(st.proj["pages"][0]["slots"])
    assert pg.locator("#pages .pitem").count() == len(st.proj["pages"]) + 1
    assert errors == []


def test_drag_move_is_saved_and_undoable(app, browser):
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    before = list(_slot(st)["box"])
    fr = pg.locator("#pagewrap .fr").first
    x, y = _center(fr)
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + 20, y + 30, steps=6); pg.mouse.move(x + 60, y + 40, steps=6); pg.mouse.up()
    _saved(pg)
    s = _slot(st)
    sc = pg.evaluate("window.__album.sc")
    assert s["box"][0] == pytest.approx(before[0] + 60 / sc, abs=3.0)       # snapping may shift a couple of mm
    assert s["locked"] is True
    on_disk = json.load(open(os.path.join(st.folder, "album.json")))
    assert on_disk["pages"][0]["slots"][0]["box"] == s["box"]
    pg.keyboard.press("Control+z")
    _saved(pg)
    assert _slot(st)["box"] == before


def test_resize_corner_and_inner_follow_box(app, browser):
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    pg.locator("#pagewrap .fr").first.click()
    w0 = _slot(st)["box"][2]
    hd = pg.locator("#pagewrap .fr.sel .hd.se")
    x, y = _center(hd)
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x - 40, y - 30, steps=8); pg.mouse.up()
    _saved(pg)
    s = _slot(st)
    assert s["box"][2] < w0 - 5
    mat = st.theme().mat_pad
    assert s["inner"][2] == pytest.approx(s["box"][2] - 2 * mat, abs=0.01)
    assert s["inner"][0] == pytest.approx(s["box"][0] + mat, abs=0.01)


def test_rotation_and_zoom_fields(app, browser):
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    pg.locator("#pagewrap .fr").first.click()
    nums = pg.locator("#insp input[type=number]")
    nums.nth(0).fill("12"); nums.nth(0).press("Tab")
    nums.nth(1).fill("1.8"); nums.nth(1).press("Tab")
    _saved(pg)
    s = _slot(st)
    assert s["rot"] == pytest.approx(12.0) and s["zoom"] == pytest.approx(1.8, abs=0.01) and s["locked"]
    assert "rotate(12deg)" in pg.locator("#pagewrap .fr").first.get_attribute("style")


def test_crop_mode_wheel_zoom_and_pan(app, browser):
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    fr = pg.locator("#pagewrap .fr").first
    fr.click()
    pg.keyboard.press("c")
    x, y = _center(fr)
    pg.mouse.move(x, y)
    pg.mouse.wheel(0, -500)
    time.sleep(.6)
    z = pg.evaluate("window.__album.proj.pages[0].slots[0].zoom")
    assert z > 1.5
    cx0 = pg.evaluate("window.__album.proj.pages[0].slots[0].cx")
    pg.mouse.down(); pg.mouse.move(x - 40, y, steps=6); pg.mouse.up()
    _saved(pg)
    s = _slot(st)
    assert s["cx"] > cx0 + 0.01 and 0 <= s["cx"] <= 1 and s["zoom"] == pytest.approx(z, abs=0.01)


def test_layout_change_and_library_replace(app, browser):
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    n0 = len(_slot(st, 0, 0) and st.proj["pages"][0]["slots"])
    pg.select_option("#pbar select", "two_stack")
    pg.wait_for_function("window.__album.proj.pages[0].layout === 'two_stack'")
    _saved(pg)
    assert len(st.proj["pages"][0]["slots"]) == 2 and st.proj["pages"][0]["pinned"] is True
    # replace the first frame with a photo that is not on this page
    on_page = {s["photo"] for s in st.proj["pages"][0]["slots"]}
    other = next(p["id"] for p in st.proj["photos"] if p["id"] not in on_page and not p.get("excluded"))
    pg.locator("#pagewrap .fr").first.click()
    pg.evaluate(f"document.querySelectorAll('#lib .li')[{[p['id'] for p in st.proj['photos'] if not p.get('excluded')].index(other)}].click()")
    pg.get_by_text("Replace selected").click()
    _saved(pg)
    assert st.proj["pages"][0]["slots"][0]["photo"] == other


def test_reflow_keeps_edited_pages(app, browser):
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    pg.locator("#pagewrap .fr").first.click()
    nums = pg.locator("#insp input[type=number]")
    nums.nth(0).fill("7"); nums.nth(0).press("Tab")
    _saved(pg)
    kept = json.loads(json.dumps(st.proj["pages"][0]))
    pg.select_option("#f-per", "2")
    pg.fill("#f-pat", "")
    pg.click("#b-reflow")
    pg.wait_for_function("document.querySelector('#save').textContent === 'Saved'", timeout=15000)
    time.sleep(.5)
    assert st.proj["pages"][0]["slots"] == kept["slots"]
    others = st.proj["pages"][1:]
    assert others and all(len(p["slots"]) <= 2 for p in others)
    used = [s["photo"] for p in st.proj["pages"] for s in p["slots"]] + [st.proj["cover"]["photo"]]
    assert len(used) == len(set(used))                                # no photo twice, none lost
    assert len(used) == len([p for p in st.proj["photos"] if not p.get("excluded")])


def test_download_original_is_byte_identical_and_copy_uses_original(app, monkeypatch):
    st, url, d = app
    tok = st.token
    pid = st.proj["photos"][0]["id"]
    orig = st.proj["photos"][0]["path"]
    with urllib.request.urlopen(f"{url}api/original/{pid}?t={tok}") as r:
        data = r.read()
        assert "attachment" in r.headers["Content-Disposition"]
    assert data == open(orig, "rb").read()
    seen = []
    monkeypatch.setattr(editor, "copy_file_to_clipboard", lambda p: (seen.append(p) or (True, "copied")))
    req = urllib.request.Request(f"{url}api/copy/{pid}?t={tok}", data=b"{}", method="POST",
                                 headers={"X-Album-Token": tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        assert json.loads(r.read())["ok"] is True
    assert seen == [orig]


def test_security_token_host_origin_and_path_safety(app):
    st, url, _ = app
    port = int(url.rsplit(":", 1)[1].strip("/"))
    pid = st.proj["photos"][0]["id"]

    def get(path, headers=None, method="GET", body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse(); r.read(); c.close()
        return r.status
    assert get("/api/state") == 401
    assert get(f"/api/original/{pid}") == 401
    assert get("/api/state?t=wrong") == 401
    assert get(f"/api/state?t={st.token}", {"Host": "evil.example.com"}) == 403
    assert get(f"/api/thumb/..%2F..%2Fetc%2Fpasswd?t={st.token}") == 404
    assert get(f"/api/original/not-a-photo?t={st.token}") == 404
    assert get(f"/api/project?t={st.token}", {"Origin": "http://evil.example.com", "Content-Type": "application/json"},
               "PUT", b"{}") == 403
    assert get(f"/api/project?t={st.token}", {"Content-Type": "application/json"}, "PUT", b'{"version":1}') == 400
    assert get("/static/../editor.py") == 404


@pytest.mark.skipif(not HAS_PPM, reason="pdftoppm (poppler) not installed")
def test_what_you_see_is_what_you_print(app, browser, tmp_path):
    """Edit in the browser (rotate, zoom, pan), render the PDF, compare the PDF page to the editor view."""
    st, url, _ = app
    pg, _e = _open(browser, url, 0)
    pg.locator("#pagewrap .fr").first.click()
    nums = pg.locator("#insp input[type=number]")
    nums.nth(0).fill("14"); nums.nth(0).press("Tab")
    nums.nth(1).fill("1.6"); nums.nth(1).press("Tab")
    _saved(pg)
    pg.evaluate("window.__album.proj.pages[0].slots[0].cx")           # keep state alive
    page_el = pg.locator("#pagewrap .page")
    pg.wait_for_function("[...document.images].every(i => i.complete)")
    time.sleep(.5)
    shot = tmp_path / "editor.png"
    page_el.screenshot(path=str(shot))
    pg.click("#b-pdf")
    pg.wait_for_selector("#a-pdf", state="visible", timeout=60000)
    pdf = st.pdf_path
    ed = Image.open(shot).convert("L")
    subprocess.run(["pdftoppm", "-f", "2", "-l", "2", "-scale-to-x", str(ed.width), "-scale-to-y", str(ed.height),
                    "-png", pdf, str(tmp_path / "pdfpg")], check=True)
    pdfimg = Image.open([str(tmp_path / f) for f in sorted(os.listdir(tmp_path)) if f.startswith("pdfpg")][0]).convert("L")
    a = np.asarray(ed.resize((240, int(240 * ed.height / ed.width)))).astype(float)
    b = np.asarray(pdfimg.resize(a.shape[::-1])).astype(float)
    mad = np.abs(a - b).mean()
    assert mad < 14, f"editor and PDF differ too much (mean abs diff {mad:.1f}/255)"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_core_js_matches_python_geometry():
    """The editor previews with core.js, the PDF uses layouts.py: they must agree to 1e-9."""
    import random
    from album import layouts
    from album.source import Photo
    from album import images
    rnd = random.Random(7)
    cases = []
    for _ in range(300):
        pw, ph = rnd.choice([(4032, 3024), (3024, 4032), (3000, 3000), (6000, 2000), (1200, 900)])
        iw, ih = rnd.uniform(15, 180), rnd.uniform(15, 250)
        cases.append({"pw": pw, "ph": ph, "iw": iw, "ih": ih, "cx": rnd.random(), "cy": rnd.random(),
                      "zoom": rnd.uniform(.3, 8),
                      "faces": [[rnd.uniform(0, .4), rnd.uniform(0, .4), rnd.uniform(.5, .9), rnd.uniform(.5, .9)]
                                for _ in range(rnd.choice([0, 1, 2]))]})
    js = ("const C=require(process.argv[1]);const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));"
          "console.log(JSON.stringify(cases.map(c=>({g:C.cropGeometry(c.pw,c.ph,c.iw,c.ih,c.cx,c.cy,c.zoom),"
          "f:C.focusCenter(c.faces,c.pw/c.ph,c.iw/c.ih)}))));")
    core = os.path.join(os.path.dirname(editor.__file__), "web", "core.js")
    out = subprocess.run(["node", "-e", js, core], input=json.dumps(cases), capture_output=True, text=True, check=True)
    for c, r in zip(cases, json.loads(out.stdout)):
        left, top, W, H, s = layouts.crop_geometry(c["pw"], c["ph"], c["iw"], c["ih"], c["cx"], c["cy"], c["zoom"])
        for got, exp in zip((r["g"]["left"], r["g"]["top"], r["g"]["W"], r["g"]["H"], r["g"]["s"]), (left, top, W, H, s)):
            assert got == pytest.approx(exp, abs=1e-9, rel=1e-9)
        photo = Photo(images.Prepared("/x.jpg", "/x.jpg", c["pw"], c["ph"], False, "", None),
                      faces=[tuple(f) for f in c["faces"]])
        ok, cx, cy, _crop = layouts._focus_window(photo, c["iw"] / c["ih"])
        assert r["f"]["cx"] == pytest.approx(cx, abs=1e-9) and r["f"]["cy"] == pytest.approx(cy, abs=1e-9)
