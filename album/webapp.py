"""Online version: upload photos in the browser, build, edit, download the PDF. Built for free hosting.

python3 -m album web --host 0.0.0.0 --port 7860

Safety model (public server):
* every visitor gets a random session id (128-bit); its files live only in that session's folder
* uploads: type whitelist (jpg/jpeg/png/heic/heif + one album.json), real-image check, per-file / per-session /
  file-count caps, sanitised names (no paths), disk-space guard, per-IP session rate limit
* sessions and their photos are deleted automatically after ALBUM_TTL_HOURS (default 6) or on request
* optional ALBUM_ACCESS_CODE: nobody can start a session without it (use it to keep the app private)
* heavy work runs in a subprocess, one build at a time (ALBUM_MAX_BUILDS), limited concurrent PDF renders
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image

from . import editor, images, paper, project
from .themes import THEMES

ENV = os.environ.get
WEBDIR = editor.WEB
ALLOWED = images.PHOTO_EXT
SID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def limits():
    return {"max_file_mb": float(ENV("ALBUM_MAX_FILE_MB", "80")), "max_session_mb": float(ENV("ALBUM_MAX_SESSION_MB", "1800")),
            "max_files": int(ENV("ALBUM_MAX_FILES", "700")), "ttl_hours": float(ENV("ALBUM_TTL_HOURS", "6")),
            "max_sessions": int(ENV("ALBUM_MAX_SESSIONS", "12")), "needs_code": bool(ENV("ALBUM_ACCESS_CODE"))}


class Sessions:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)
        self.lock = threading.RLock()
        self.meta: dict = {}
        self.states: dict = {}
        self.ip_log: dict = {}
        self.build_slots = threading.BoundedSemaphore(int(ENV("ALBUM_MAX_BUILDS", "1")))
        for d in os.listdir(self.root):                      # leftovers from a previous run
            shutil.rmtree(os.path.join(self.root, d), ignore_errors=True)
        threading.Thread(target=self._janitor, daemon=True).start()

    # -- lifecycle
    def create(self, ip):
        L = limits()
        with self.lock:
            now = time.time()
            hist = [t for t in self.ip_log.get(ip, []) if now - t < 3600]
            if len(hist) >= 20:
                raise ValueError("Too many sessions from your address this hour. Try later.")
            if len(self.meta) >= L["max_sessions"]:
                raise ValueError("The server is full right now. Try again in a few minutes.")
            if shutil.disk_usage(self.root).free < float(ENV("ALBUM_MIN_FREE_MB", "2500")) * 1e6:
                raise ValueError("The server is low on disk space. Try again later.")
            sid = secrets.token_urlsafe(18)
            d = os.path.join(self.root, sid)
            os.makedirs(os.path.join(d, "photos"))
            self.meta[sid] = {"token": secrets.token_urlsafe(18), "created": now, "last": now, "bytes": 0, "files": 0,
                              "build": {"state": "idle", "message": "", "percent": 0}, "resume": False}
            self.ip_log[ip] = hist + [now]
            return sid, self.meta[sid]["token"]

    def dir(self, sid):
        return os.path.join(self.root, sid)

    def get(self, sid):
        with self.lock:
            m = self.meta.get(sid)
            if m:
                m["last"] = time.time()
            return m

    def project_dir(self, sid):
        return os.path.join(self.dir(sid), "Album.album")

    def state(self, sid):
        """Editor State for the session (None until the album is built)."""
        with self.lock:
            if not self.get(sid):
                return None
            if sid in self.states:
                return self.states[sid]
            pd = self.project_dir(sid)
            if not os.path.exists(os.path.join(pd, project.FILE)):
                return None
            st = editor.State(pd)
            st.token = self.meta[sid]["token"]              # one token for upload, build and editing
            self.states[sid] = st
            return st

    def delete(self, sid):
        with self.lock:
            self.meta.pop(sid, None)
            self.states.pop(sid, None)
        shutil.rmtree(self.dir(sid), ignore_errors=True)

    def _janitor(self):
        while True:
            time.sleep(float(ENV("ALBUM_JANITOR_SECONDS", "120")))
            ttl = limits()["ttl_hours"] * 3600
            now = time.time()
            with self.lock:
                old = [s for s, m in self.meta.items() if now - m["last"] > ttl or now - m["created"] > 24 * 3600]
            for s in old:
                if self.meta.get(s, {}).get("build", {}).get("state") in ("queued", "running"):
                    continue
                self.delete(s)

    # -- build
    def start_build(self, sid, opts):
        m = self.meta[sid]
        if m["build"]["state"] in ("queued", "running"):
            return
        m["build"] = {"state": "queued", "message": "Waiting for the server (another album is being built)...", "percent": 0}
        threading.Thread(target=self._build, args=(sid, opts), daemon=True).start()

    def _build(self, sid, o):
        m = self.meta.get(sid)
        if m is None:
            return
        d, pd, log = self.dir(sid), self.project_dir(sid), os.path.join(self.dir(sid), "build.log")
        photos = os.path.join(d, "photos")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with self.build_slots:
            m["build"].update(state="running", message="Starting...")
            if m.get("resume"):
                cmd = [sys.executable, "-m", "album", "resume", "--project-json", os.path.join(d, "resume.json"),
                       "--photos", photos, "-o", pd]
            else:
                cmd = [sys.executable, "-m", "album", "build", "--photos", photos, "-o", pd, "--title", o["title"],
                       "--paper", o["paper"], "--junk", o["junk"], "--theme", o["theme"]]
            try:
                with open(log, "wb") as lf:
                    rc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=root).wait(timeout=1500)
            except Exception as e:                    # timeout or crash
                rc = -1
                with open(log, "ab") as lf:
                    lf.write(f"\n{e.__class__.__name__}: {e}\n".encode())
        ok = rc == 0 and os.path.exists(os.path.join(pd, project.FILE))
        if ok:
            m["build"] = {"state": "done", "message": "Ready", "percent": 100, "url": f"/s/{sid}/"}
        else:
            tail = open(log, "rb").read()[-900:].decode("utf8", "ignore").replace("\r", "\n").strip().splitlines()[-6:]
            m["build"] = {"state": "error", "message": " | ".join(tail) or "build failed", "percent": 0}

    def status(self, sid):
        m = self.meta[sid]
        b = dict(m["build"])
        if b["state"] == "running":
            try:
                raw = open(os.path.join(self.dir(sid), "build.log"), "rb").read()[-1500:].decode("utf8", "ignore")
                hits = re.findall(r"(Preparing|Rating) (\d+)/(\d+)", raw)
                if hits:
                    kind, i, n = hits[-1]
                    frac = int(i) / max(1, int(n))
                    b["percent"] = round(50 * frac if kind == "Preparing" else 50 + 48 * frac)
                    b["message"] = f"{'Reading photos' if kind == 'Preparing' else 'Rating photos'} {i}/{n}"
                elif "Project saved" in raw:
                    b["percent"] = 99
            except OSError:
                pass
        return b


def clean_name(raw: str):
    base = os.path.basename(unquote(raw).replace("\\", "/"))
    base = re.sub(r"[\x00-\x1f<>:\"|?*]", "", base).strip(". ")[:120]
    return base


def make_web_handler(sessions: Sessions):
    Base = editor.make_handler(None, [0], sessions)

    class W(Base):
        # ---- shared
        def _auth_session(self, sid, q):
            m = sessions.get(sid) if SID_RE.match(sid) else None
            if m is None:
                self.close_connection = True          # an unread request body must not be parsed as a new request
                self._err(404, "session not found or expired")
                return None
            tok = self.headers.get("X-Album-Token") or (q.get("t") or [""])[0]
            if not secrets.compare_digest(tok, m["token"]):
                self.close_connection = True
                self._err(401, "bad token")
                return None
            return m

        def _ip(self):
            xf = self.headers.get("X-Forwarded-For", "")
            return (xf.split(",")[0].strip() or self.client_address[0])[:64]

        def _page(self, name, ctype="text/html; charset=utf-8"):
            with open(os.path.join(WEBDIR, name), encoding="utf-8") as f:
                b = f.read().encode()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b)

        # ---- GET
        def do_GET(self):
            u = urlparse(self.path)
            p, q = u.path, parse_qs(u.query)
            if p == "/":
                return self._page("landing.html")
            if p == "/healthz":
                return self._json({"ok": True})
            if p == "/api/limits":
                return self._json(limits())
            if p.startswith("/static/"):
                name = os.path.basename(p)
                if name in ("core.js", "app.js", "style.css", "landing.js"):
                    fp = os.path.join(WEBDIR, name)
                    return self._file(fp, "text/javascript" if name.endswith(".js") else "text/css")
                return self._err(404, "not found")
            m = re.match(r"^/api/s/([^/]+)/status$", p)
            if m:
                meta = self._auth_session(m.group(1), q)
                return self._json(sessions.status(m.group(1))) if meta else None
            if p.startswith("/s/"):
                return super().do_GET()
            return self._err(404, "not found")

        # ---- POST / PUT
        def do_PUT(self):
            if urlparse(self.path).path.startswith("/s/"):
                return super().do_PUT()
            return self._err(404, "not found")

        def do_POST(self):
            u = urlparse(self.path)
            p, q = u.path, parse_qs(u.query)
            if p.startswith("/s/"):
                return super().do_POST()
            try:
                if p == "/api/session":
                    code = os.environ.get("ALBUM_ACCESS_CODE")
                    if code and not secrets.compare_digest(self.headers.get("X-Access-Code", ""), code):
                        return self._err(403, "Wrong access code.")
                    sid, tok = sessions.create(self._ip())
                    return self._json({"ok": True, "sid": sid, "token": tok})
                m = re.match(r"^/api/s/([^/]+)/(upload|build|delete)$", p)
                if not m:
                    return self._err(404, "not found")
                sid, action = m.groups()
                meta = self._auth_session(sid, q)
                if meta is None:
                    return
                if action == "delete":
                    sessions.delete(sid)
                    return self._json({"ok": True})
                if action == "upload":
                    return self._upload(sid, meta, q)
                return self._start_build(sid, meta)
            except ValueError as e:
                self.close_connection = True
                return self._err(400, str(e))
            except Exception as e:
                self.close_connection = True
                return self._err(500, f"{e.__class__.__name__}")

        def _reject(self, code, msg):
            self.close_connection = True
            return self._err(code, msg)

        def _upload(self, sid, meta, q):
            L = limits()
            if meta["build"]["state"] != "idle":
                return self._reject(409, "Upload finished already. Start a new session to add more photos.")
            name = clean_name((q.get("name") or [""])[0])
            ext = os.path.splitext(name)[1].lower()
            is_json = name.lower() == "album.json"
            if not name or (ext not in ALLOWED and not is_json):
                return self._reject(400, "Only JPG, JPEG, PNG, HEIC/HEIF photos (and album.json to resume) are accepted.")
            n = self.headers.get("Content-Length")
            if n is None or not n.isdigit():
                return self._reject(411, "length required")
            n = int(n)
            if n <= 0 or n > L["max_file_mb"] * 1e6:
                return self._reject(413, f"File too large (limit {L['max_file_mb']:.0f} MB each).")
            if meta["bytes"] + n > L["max_session_mb"] * 1e6 or meta["files"] >= L["max_files"]:
                return self._reject(413, "Session limit reached (total size or number of photos).")
            d = sessions.dir(sid)
            dest = os.path.join(d, "resume.json" if is_json else os.path.join("photos", name))
            k = 1
            while not is_json and os.path.exists(dest):
                stem, e = os.path.splitext(name)
                dest = os.path.join(d, "photos", f"{stem}-{k}{e}")
                k += 1
            tmp = dest + ".part"
            got = 0
            with open(tmp, "wb") as f:
                while got < n:
                    chunk = self.rfile.read(min(1 << 20, n - got))
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
            if got != n:
                os.remove(tmp)
                return self._reject(400, "upload interrupted")
            try:
                if is_json:
                    data = json.load(open(tmp))
                    assert data.get("version") == project.VERSION and "photos" in data
                else:
                    with Image.open(tmp) as im:
                        im.verify()                        # a renamed text file or executable is refused
            except Exception:
                os.remove(tmp)
                return self._reject(400, f"{name} is not a valid {'album.json' if is_json else 'photo'}.")
            os.replace(tmp, dest)
            with sessions.lock:
                meta["bytes"] += n
                if is_json:
                    meta["resume"] = True
                else:
                    meta["files"] += 1
            return self._json({"ok": True, "name": os.path.basename(dest)})

        def _start_build(self, sid, meta):
            body = self._body()
            title = re.sub(r"[\x00-\x1f]", "", str(body.get("title") or "Our Trip"))[:80] or "Our Trip"
            pap = str(body.get("paper") or "A4")
            paper.parse_paper(pap)                         # ValueError -> 400
            junk = body.get("junk") or "normal"
            theme = body.get("theme") or "auto"
            if junk not in ("off", "light", "normal", "strict") or (theme != "auto" and theme not in THEMES):
                raise ValueError("bad option")
            if meta["files"] == 0 and not meta["resume"]:
                raise ValueError("Upload some photos first.")
            sessions.start_build(sid, {"title": title, "paper": pap, "junk": junk, "theme": theme})
            return self._json({"ok": True})

    return W


def serve(host="0.0.0.0", port=7860, data=None):
    sessions = Sessions(data or ENV("ALBUM_DATA", os.path.join(os.getcwd(), "album_data")))
    srv = ThreadingHTTPServer((host, port), make_web_handler(sessions))
    L = limits()
    print(f"Album web server on http://{host}:{port}/  data={sessions.root}  ttl={L['ttl_hours']}h  "
          f"access code {'ON' if L['needs_code'] else 'off'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return sessions, srv
