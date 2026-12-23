"""Local browser editor for album.json:  python3 -m album edit Trip.album

Security model: binds 127.0.0.1 only; every /api call needs a random per-run token and a localhost Host
header (stops other websites from reading your photos via DNS-rebinding); files are served only by
photo id from the project, never by path.
"""
from __future__ import annotations

import copy
import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps

from . import compress, fillplan, images, layouts, paper, project, render
from .themes import THEMES

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
MAX_BODY = 40 * 1024 * 1024
RENDER_SLOTS = threading.BoundedSemaphore(int(os.environ.get("ALBUM_MAX_RENDERS", "2")))


def copy_file_to_clipboard(path: str):
    """Put the real file on the OS clipboard so it can be pasted into Finder, Mail, WhatsApp. -> (ok, msg)"""
    path = os.path.abspath(path)
    try:
        if sys.platform == "darwin":
            esc = path.replace("\\", "\\\\").replace('"', '\\"')
            r = subprocess.run(["osascript", "-e", f'set the clipboard to (POSIX file "{esc}")'],
                               capture_output=True, text=True, timeout=20)
            return (r.returncode == 0, r.stderr.strip() or "copied")
        if sys.platform.startswith("win"):
            r = subprocess.run(["powershell", "-NoProfile", "-Command", f'Set-Clipboard -Path "{path}"'],
                               capture_output=True, text=True, timeout=20)
            return (r.returncode == 0, r.stderr.strip() or "copied")
        for cmd in (["wl-copy", "--type", "text/uri-list"], ["xclip", "-selection", "clipboard", "-t", "text/uri-list"]):
            try:
                r = subprocess.run(cmd, input=f"file://{path}\n", capture_output=True, text=True, timeout=20)
                if r.returncode == 0:
                    return True, "copied"
            except FileNotFoundError:
                continue
        return False, "no clipboard tool found (install xclip or wl-clipboard); use Download instead"
    except Exception as e:  # pragma: no cover - platform dependent
        return False, str(e)


class State:
    def __init__(self, folder: str):
        self.folder = os.path.abspath(folder)
        self.lock = threading.RLock()
        self.proj = project.load(self.folder)
        if project.materialize_rotations(self.proj):
            project.save(self.proj, self.folder)
        self.token = secrets.token_urlsafe(18)
        self.preps: dict = {}
        self.render = {"state": "idle", "message": "", "pdf": None}
        self.cache = os.path.join(self.folder, "cache")
        self.pdf_path = os.path.splitext(self.folder)[0] + ".pdf"

    # -- photos
    def photo(self, pid):
        for p in self.proj["photos"]:
            if p["id"] == pid:
                return p
        return None

    def prep(self, pid):
        with self.lock:
            if pid not in self.preps:
                d = self.photo(pid)
                if d is None or not os.path.exists(d["path"]):
                    return None
                st = self.proj["settings"]
                self.preps[pid] = images.prepare(d["path"], self.cache, st.get("heic_lossless", False),
                                                 st.get("bitexact", False))
            return self.preps[pid]

    def thumb(self, pid, w):
        pr = self.prep(pid)
        if pr is None:
            return None
        w = max(64, min(2000, int(w)))
        tdir = os.path.join(self.cache, "thumbs")
        os.makedirs(tdir, exist_ok=True)
        out = os.path.join(tdir, f"{pid}_{w}_{pr.mtime_ns}.jpg")
        if not os.path.exists(out):
            if w <= images.PROXY_SIDE and pr.proxy and os.path.exists(pr.proxy):
                im = Image.open(pr.proxy)
                im.load()
            else:
                im = images.open_upright(pr)
            im = im.convert("RGB")
            im.thumbnail((w, w), Image.LANCZOS)
            tmp = out + f".{secrets.token_hex(3)}.tmp"
            im.save(tmp, "JPEG", quality=86)
            os.replace(tmp, out)
        return out

    # -- theme + config for the client
    def theme(self):
        return project.theme_from_settings(self.proj["settings"])

    def state_json(self):
        t = self.theme()
        keys = ("key", "title", "bg", "bg_css", "ink", "gold", "accent", "mat", "font_title", "mat_pad",
                "mat_extra_bottom", "radius", "border_w", "tilt", "shadow", "shadow_off", "margin_k", "gap", "style",
                "caption", "vibe", "border_style", "border_color", "keyline", "corner_mounts", "deco")
        return {"project": self.proj, "theme": {k: getattr(t, k) for k in keys},
                "layouts": layouts.layout_names(), "papers": {k: list(v) for k, v in paper.PAPERS.items()},
                "photo_sizes": list(paper.PHOTO_PRESETS), "themes": {k: [v.title, v.vibe] for k, v in THEMES.items()},
                "pdf_name": os.path.basename(self.pdf_path), "pdf_modes": list(compress.MODES),
                "junk_levels": ["off", "light", "normal", "strict"]}

    # -- mutations
    def put_project(self, proj):
        project.validate(proj)
        with self.lock:
            project.refresh_closing(proj)
            self.proj = proj
            project.save(proj, self.folder)

    def make_layout(self, name, photo_ids):
        with self.lock:
            st = self.proj["settings"]
            t = self.theme()
            ph = {}
            for pid in photo_ids:
                d = self.photo(pid)
                if d is None:
                    raise ValueError(f"unknown photo {pid}")
                prep = images.Prepared(d["path"], d["path"], d["w"], d["h"], False, "", None)
                ph[pid] = project.Photo(prep, d.get("score"), False, [tuple(b) for b in d.get("faces", [])], pid,
                                        d.get("stars"), d.get("stars_user"))
            if name == "fill":
                pg = fillplan.fill_page([ph[i] for i in photo_ids], st["w"], st["h"], t,
                                        t.gap * .85 * project.gap_scale(st), project.margin_scale(st))
            else:
                pg = layouts.fill_layout([ph[i] for i in photo_ids], st["w"], st["h"], name, t.gap, t.mat_pad,
                                         t.mat_extra_bottom, t.margin_k)
            slots = [project.pl_to_dict(pl, pl.photo.id) for pl in pg]
            path = {p["id"]: p["path"] for p in self.proj["photos"]}
            for s in slots:
                if t.tilt:
                    s["rot"] = project.tilt_for(path[s["photo"]], t)
            return slots

    def do_replan(self, changes):
        with self.lock:
            proj = copy.deepcopy(self.proj)
            proj, warnings = project.replan(proj, self.folder, changes)
            project.validate(proj)
            self.proj = proj
            project.save(proj, self.folder)
            return warnings

    def estimates(self, target_mb=None):
        with self.lock:
            slots, byid = project.all_slots(self.proj)
            out = {m: compress.estimate(slots, byid, compress.cfg(m)) for m in compress.MODES}
            out["input"] = sum(p.get("size", 0) for p in {sl["photo"]: p for sl, p in slots}.values())
            if target_mb:
                ppi, est, ok = compress.solve_target_mb(slots, byid, float(target_mb))
                out["target"] = {"ppi": round(ppi), "bytes": est, "reachable": ok}
            return out

    def start_render(self, opts=None):
        opts = opts or {}
        with self.lock:
            if self.render["state"] == "running":
                return
            if not RENDER_SLOTS.acquire(blocking=False):
                self.render = {"state": "error", "message": "The server is busy making another PDF. Try again in a minute.", "pdf": None}
                return
            self.render = {"state": "running", "message": "Preparing images and rendering the PDF...", "pdf": None}
            snap = copy.deepcopy(self.proj)
        mode = opts.get("mode") or "print"
        ppi = opts.get("ppi")
        if opts.get("target_mb"):
            slots, byid = project.all_slots(snap)
            ppi, _, _ = compress.solve_target_mb(slots, byid, float(opts["target_mb"]))
            mode = "custom"

        def work():
            t0 = time.time()
            try:
                def prog(i, n):
                    self.render["message"] = f"Preparing images {i}/{n}..."
                pages, rows, missing, skipped, stats = project.render_project(snap, self.pdf_path, self.folder, False,
                                                                              mode, ppi, None, prog)
                low = sum(1 for r in rows if r[3] in ("soft", "LOW"))
                msg = (f"PDF ready: {len(pages)} pages, {stats['pdf_bytes'] / 1e6:.0f} MB "
                       f"(your originals: {stats['input_bytes'] / 1e6:.0f} MB), {time.time() - t0:.0f}s")
                if opts.get("also_share"):
                    sp = os.path.splitext(self.pdf_path)[0] + " (share).pdf"
                    _, _, _, _, s2 = project.render_project(snap, sp, self.folder, False, "share", None, None)
                    msg += f"; share copy {s2['pdf_bytes'] / 1e6:.0f} MB"
                if low:
                    msg += f", {low} photo(s) below 200 ppi"
                if missing:
                    msg += f", {len(missing)} missing original(s)"
                self.render = {"state": "done", "message": msg, "pdf": self.pdf_path}
            except Exception as e:
                self.render = {"state": "error", "message": f"{e.__class__.__name__}: {e}", "pdf": None}
            finally:
                RENDER_SLOTS.release()

        threading.Thread(target=work, daemon=True).start()


def make_handler(st: State, port_holder, sessions=None):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "AlbumEditor"

        web = sessions is not None            # True = public multi-user server, False = local single project

        def log_message(self, *a):
            pass

        def _bind(self):
            """Pick the project for this request. Locally there is one; on the web each URL /s/<id>/... has its own."""
            if not self.web:
                self.st, self.base = st, ""
                return True
            import re as _re
            u = urlparse(self.path)
            m = _re.match(r"^/s/([A-Za-z0-9_-]{16,64})(/.*)?$", u.path)
            if not m:
                self._err(404, "not found")
                return None
            state = sessions.state(m.group(1))
            if state is None:
                self._err(404, "session not found, expired, or not built yet")
                return None
            self.st, self.base = state, "/s/" + m.group(1)
            self.path = (m.group(2) or "/") + ("?" + u.query if u.query else "")
            return True

        # -- helpers
        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def _err(self, code, msg):
            self._json({"ok": False, "error": msg}, code)

        def _file(self, path, ctype, name=None, inline=True, cache=False):
            size = os.path.getsize(path)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "private, max-age=3600" if cache else "no-store")
            if name:
                q = name.replace('"', "")
                self.send_header("Content-Disposition", f'{"inline" if inline else "attachment"}; filename="{q}"')
            self.end_headers()
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(1 << 20)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def _host_ok(self):
            if self.web:
                return True                    # behind the host's proxy; the session id and token protect data
            host = (self.headers.get("Host") or "").lower()
            port = port_holder[0]
            return host in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _origin_ok(self):
            o = self.headers.get("Origin")
            if not o:
                return True
            if self.web:
                host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").lower()
                return o.lower().split("://", 1)[-1] == host
            port = port_holder[0]
            return o.lower() in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

        def _authed(self, q):
            tok = self.headers.get("X-Album-Token") or (q.get("t") or [""])[0]
            return secrets.compare_digest(tok, self.st.token)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("body too large")
            return json.loads(self.rfile.read(n) or b"{}")

        # -- routing
        def do_GET(self):
            if self._bind() is None:
                return
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._host_ok():
                return self._err(403, "bad host")
            path = u.path
            if path == "/":
                with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
                    html = (f.read().replace("__TOKEN__", self.st.token).replace("__BASE__", self.base)
                            .replace("__WEB__", "1" if self.web else ""))
                b = html.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b)
                return
            if path.startswith("/static/"):
                name = os.path.basename(path)
                fp = os.path.join(WEB, name)
                if name in ("core.js", "app.js", "style.css", "landing.js") and os.path.exists(fp):
                    return self._file(fp, mimetypes.guess_type(fp)[0] or "text/plain")
                return self._err(404, "not found")
            if not self._authed(q):
                return self._err(401, "bad token")
            if path == "/api/state":
                with self.st.lock:
                    return self._json(self.st.state_json())
            if path.startswith("/api/thumb/"):
                pid = path.rsplit("/", 1)[1]
                try:
                    fp = self.st.thumb(pid, (q.get("w") or ["480"])[0])
                except Exception as e:
                    return self._err(500, str(e))
                return self._file(fp, "image/jpeg", cache=True) if fp else self._err(404, "missing photo")
            if path.startswith("/api/original/"):
                d = self.st.photo(path.rsplit("/", 1)[1])
                if d is None or not os.path.exists(d["path"]):
                    return self._err(404, "missing photo")
                return self._file(d["path"], mimetypes.guess_type(d["path"])[0] or "application/octet-stream",
                                  os.path.basename(d["path"]), inline=False)
            if path == "/api/deco":
                kind = (q.get("kind") or ["page"])[0]
                if kind not in ("page", "cover", "closing"):
                    return self._err(400, "bad kind")
                s = self.st.proj["settings"]
                svg = self.st.theme().frame_svg(s["w"], s["h"], kind).encode()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(svg)))
                self.send_header("Cache-Control", "private, max-age=3600")
                self.end_headers()
                self.wfile.write(svg)
                return
            if path == "/api/estimate":
                tm = (q.get("target") or [""])[0]
                return self._json(self.st.estimates(float(tm) if tm else None))
            if path == "/api/project.json":
                return self._file(os.path.join(self.st.folder, project.FILE), "application/json", "album.json", inline=False)
            if path == "/api/render/status":
                return self._json(self.st.render)
            if path == "/api/pdf":
                if self.st.render.get("pdf") and os.path.exists(self.st.render["pdf"]):
                    return self._file(self.st.render["pdf"], "application/pdf", os.path.basename(self.st.render["pdf"]))
                return self._err(404, "no PDF yet")
            return self._err(404, "not found")

        def _mutating(self):
            if self._bind() is None:
                return None
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._host_ok() or not self._origin_ok():
                self._err(403, "bad origin")
                return None
            if not self._authed(q):
                self._err(401, "bad token")
                return None
            return u.path

        def do_PUT(self):
            path = self._mutating()
            if path is None:
                return
            try:
                body = self._body()
                if path == "/api/project":
                    self.st.put_project(body)
                    return self._json({"ok": True})
            except (ValueError, KeyError, TypeError) as e:
                return self._err(400, f"{e.__class__.__name__}: {e}")
            return self._err(404, "not found")

        def do_POST(self):
            path = self._mutating()
            if path is None:
                return
            try:
                if path.startswith("/api/copy/") and self.web:
                    return self._err(400, "Copy is only available in the local version. Use Download original.")
                if path.startswith("/api/copy/"):
                    d = self.st.photo(path.rsplit("/", 1)[1])
                    if d is None or not os.path.exists(d["path"]):
                        return self._err(404, "missing photo")
                    ok, msg = copy_file_to_clipboard(d["path"])
                    return self._json({"ok": ok, "message": msg, "file": os.path.basename(d["path"])})
                body = self._body()
                if path == "/api/layout":
                    return self._json({"ok": True, "slots": self.st.make_layout(body["layout"], body["photos"])})
                if path == "/api/replan":
                    warnings = self.st.do_replan(body)
                    with self.st.lock:
                        return self._json({"ok": True, "warnings": warnings, "project": self.st.proj})
                if path == "/api/render":
                    self.st.start_render(body)
                    return self._json({"ok": True})
            except (ValueError, KeyError, TypeError) as e:
                return self._err(400, f"{e.__class__.__name__}: {e}")
            except Exception as e:
                return self._err(500, f"{e.__class__.__name__}: {e}")
            return self._err(404, "not found")

    return H


def serve(folder: str, port=8765, open_browser=True, block=True):
    st = State(folder)
    holder = [port]
    srv = None
    for p in range(port, port + 30):
        try:
            holder[0] = p
            srv = ThreadingHTTPServer(("127.0.0.1", p), make_handler(st, holder))
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit("no free port found")
    url = f"http://127.0.0.1:{holder[0]}/"
    print(f"Album editor running at {url}   (Ctrl+C to stop)\nProject: {st.folder}")
    if open_browser:
        threading.Timer(.6, lambda: webbrowser.open(url)).start()
    if not block:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return st, srv, url
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return st, srv, url
