"""Local web server: http://127.0.0.1:5193 (only reachable from this computer)."""
import csv
import io
import json
import os
import re
import socket
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from . import lang as L
from . import topics as T
from . import youtube as Y
from .db import DB

APP_ID = "outlier-radar"
ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
KEEP_RATIO = 2.0            # videos below 2x their channel's median are not stored
RESCAN_DAYS = 7             # a channel scanned less than a week ago is skipped by searches
SCAN_THREADS = 8
QUOTA_RESERVE = 50          # stop a scan this many units before the daily limit


def data_dir():
    """data/ next to the code when run from a download or git clone; ~/.outlier-radar when installed with pip."""
    if os.environ.get("OUTLIER_RADAR_DATA"):
        return os.environ["OUTLIER_RADAR_DATA"]
    if re.search(r"[\\/](site|dist)-packages[\\/]", ROOT):
        return os.path.join(os.path.expanduser("~"), ".outlier-radar")
    return os.path.join(os.path.dirname(ROOT), "data")


DEFAULTS = {"apiKey": "", "langs": [], "minSubs": 1000, "hiddenTopics": ["short", "ads"], "dailyQuota": 10000}

db = None
jlock = threading.Lock()
job = {"running": False, "stop": False, "kind": "", "query": "", "done": 0, "total": 0, "found": 0,
       "units": 0, "log": [], "error": ""}


def settings():
    s = dict(DEFAULTS)
    s.update(db.get("settings", {}))
    if not s["apiKey"] and os.environ.get("YOUTUBE_API_KEY"):
        s["apiKey"] = os.environ["YOUTUBE_API_KEY"]
    return s


def bump(k, n=1):
    with jlock:
        job[k] += n


def log(msg):
    with jlock:
        job["log"] = (job["log"] + [time.strftime("%H:%M:%S ") + msg])[-60:]
    try:
        print(msg, flush=True)
    except (UnicodeEncodeError, OSError):      # a console that cannot show emoji must not stop a scan
        try:
            print(msg.encode("ascii", "replace").decode(), flush=True)
        except Exception:
            pass


# ---------- scanning ----------

def client():
    def cost(n):
        db.add_units(n)
        bump("units", n)
    return Y.Client(settings()["apiKey"], on_cost=cost)


def budget_left():
    return settings()["dailyQuota"] - QUOTA_RESERVE - db.units_today()


def scan_ids(c, ids, source):
    blocked = {r["ch"] for r in db.q("SELECT ch FROM blocked")}
    ids = [i for i in dict.fromkeys(ids) if i not in blocked]
    bump("total", len(ids))
    if not ids:
        return
    chans = c.channels(ids)

    def one(ch):
        if job["stop"] or budget_left() <= 0:
            return
        try:
            vids = c.scan_channel(ch)
            med, rows = Y.score(vids)
            for v in rows:
                v["topics"] = T.video_topics(v["title"], v["seconds"])
                if Y.looks_like_ad(v["views"], v["likes"]):
                    v["topics"].append("ads")
            lang = Y.channel_language(ch, vids) if vids else "?"
            tps = T.channel_topics(ch["name"], [v["title"] for v in vids])
            db.save_channel(ch, lang, med, tps, source, rows, KEEP_RATIO)
            n = sum(1 for v in rows if v["ratio"] >= KEEP_RATIO)
            bump("found", n)
            if n:
                best = max(rows, key=lambda v: v["ratio"])
                log(f"{ch['name']}: {n} outliers, best x{best['ratio']:g}")
        except Y.QuotaExceeded:
            job["stop"] = True
            raise
        except Exception as e:                  # one broken channel must not stop the whole scan
            log(f"{ch.get('name') or ch['id']}: {e}")
        finally:
            bump("done")

    with ThreadPoolExecutor(SCAN_THREADS) as ex:
        for f in [ex.submit(one, ch) for ch in chans.values()]:
            f.result()
    bump("done", len(ids) - len(chans))        # IDs that YouTube did not return (deleted, terminated)


def run_job(kind, p):
    t0, u0 = int(time.time()), db.units_today()
    err = ""
    try:
        try:
            c = client()
            if kind == "search":
                q = p["query"].strip()
                days = int(p.get("days") or 0)
                log(f"Searching YouTube for “{q}” ({'any time' if not days else f'last {days} days'})")
                order = p.get("order") if p.get("order") in ("viewCount", "relevance", "date") else "viewCount"
                found = c.search_channels(q, days=days, order=order,
                                          pages=max(1, min(int(p.get("pages") or 1), 5)))
                fresh = db.recently_scanned(found, RESCAN_DAYS)
                log(f"{len(found)} channels found, {len(fresh)} scanned recently and skipped")
                scan_ids(c, [i for i in found if i not in fresh], q)
            elif kind == "channels":
                items = [x for x in re.split(r"[\s,]+", p.get("list", "")) if x]
                ids = []
                for s in items[:200]:
                    cid = c.resolve(s)
                    if cid:
                        ids.append(cid)
                    else:
                        log(f"Channel not found: {s}")
                scan_ids(c, ids, "manual")
            elif kind == "rescan":
                limit = max(1, budget_left() // 3)
                ids = [r["id"] for r in db.q("SELECT id FROM channels WHERE median IS NOT NULL ORDER BY scanned "
                                             "LIMIT ?", (limit,))]
                log(f"Rescanning {len(ids)} channels, oldest first")
                scan_ids(c, ids, "rescan")
            if job["stop"] and budget_left() <= 0:
                err = "Stopped: daily quota limit reached."
            elif job["stop"]:
                err = "Stopped."
        except Y.ApiError as e:
            err = str(e)
        except Exception as e:
            traceback.print_exc()
            err = f"Unexpected error: {e}"
        if err:
            log(err)
        used = db.units_today() - u0
        log(f"Done: {job['done']} channels scanned, {job['found']} outliers, {used} quota units")
        what = p.get("query") if kind == "search" else p.get("list", "") if kind == "channels" else ""
        db.x("INSERT INTO scans(t,kind,query,channels,outliers,units,error) VALUES(?,?,?,?,?,?,?)",
             (t0, kind, str(what)[:200], job["done"], job["found"], used, err))
        db.purge_stale()
    except Exception:
        traceback.print_exc()
    finally:                                    # never leave the app stuck in "scan running"
        job.update(running=False, error=err)


def start_job(kind, p):
    if kind not in ("search", "channels", "rescan"):
        return {"error": "Unknown scan type."}
    if not isinstance(p.get("query", ""), str) or not isinstance(p.get("list", ""), str):
        return {"error": "Bad request."}
    if kind == "search" and not p.get("query", "").strip():
        return {"error": "Type a topic to search."}
    if not settings()["apiKey"]:
        return {"error": "Add your YouTube Data API key in Settings first."}
    with jlock:
        if job["running"]:
            return {"error": "A scan is already running."}
        job.update(running=True, stop=False, kind=kind, query=p.get("query", "")[:200], done=0, total=0, found=0,
                   units=0, error="")
    threading.Thread(target=run_job, args=(kind, p), daemon=True).start()
    return {"ok": True}


# ---------- queries ----------

SORTS = {"ratio": "v.ratio DESC", "views": "v.views DESC", "new": "v.published DESC",
         "subs": "CAST(v.views AS REAL) / MAX(COALESCE(c.subs, 1), 1) DESC", "small": "c.subs ASC"}
BIG = 10 ** 12


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def video_query(p, limit=60):
    s = settings()
    w = ["1=1"]
    a = []
    fav = p.get("fav") == "1"
    if p.get("ch"):
        w.append("v.ch=?"); a.append(p["ch"])
    elif fav:
        w.append("v.id IN (SELECT vid FROM favorites)")
    else:
        w.append("v.ch NOT IN (SELECT ch FROM blocked)")
        for t in s["hiddenTopics"]:
            w.append("instr(v.topics, ?)=0 AND instr(c.topics, ?)=0"); a += [f",{t},", f",{t},"]
        if s["langs"]:
            w.append(f"c.lang IN ({','.join('?' * len(s['langs']))},'?')"); a += s["langs"]
        if s["minSubs"]:
            w.append("COALESCE(c.subs, 0) >= ?"); a.append(s["minSubs"])

    def num(k, sql, f=float):
        if p.get(k) not in (None, ""):
            w.append(sql)
            a.append(clamp(f(p[k]), 0, BIG))
    num("minRatio", "v.ratio >= ?")
    num("minViews", "v.views >= ?", int)
    num("maxSubs", "COALESCE(c.subs, 0) <= ?", int)
    if p.get("maxAge"):
        w.append("v.published >= ?"); a.append(int(time.time()) - clamp(int(p["maxAge"]), 0, 36500) * 86400)
    if p.get("minLen"):
        w.append("v.seconds >= ?"); a.append(clamp(int(p["minLen"]), 0, 100000) * 60)
    if p.get("lang"):
        w.append("c.lang = ?"); a.append(p["lang"])
    if p.get("q"):
        for word in p["q"].lower().split()[:10]:
            w.append("(lower(v.title) LIKE ? OR lower(c.name) LIKE ?)"); a += [f"%{word}%"] * 2
    order = SORTS.get(p.get("sort"), SORTS["ratio"])
    base = f"FROM videos v JOIN channels c ON c.id=v.ch WHERE {' AND '.join(w)}"
    total = db.q(f"SELECT COUNT(*) n {base}", a)[0]["n"]
    rows = db.q(f"SELECT v.*, c.name chName, c.handle chHandle, c.subs, c.avatar, c.lang, c.country, c.joined, "
                f"(v.id IN (SELECT vid FROM favorites)) fav {base} ORDER BY {order} "
                f"LIMIT ? OFFSET ?", a + [limit, clamp(int(p.get("offset") or 0), 0, BIG)])
    return total, rows


def state():
    s = settings()
    key = s.pop("apiKey")
    return {
        "app": APP_ID, "version": __version__, "settings": s, "hasKey": bool(key),
        "keyHint": ("…" + key[-4:]) if key else "", "quotaUsed": db.units_today(), "job": job,
        "counts": db.q("SELECT (SELECT COUNT(*) FROM channels) channels, (SELECT COUNT(*) FROM videos) videos, "
                       "(SELECT COUNT(*) FROM favorites) favorites, (SELECT COUNT(*) FROM blocked) blocked")[0],
        "topics": T.LABELS,
        "langs": [{"code": r["lang"], "name": L.NAMES.get(r["lang"], r["lang"]), "n": r["n"]}
                  for r in db.q("SELECT lang, COUNT(*) n FROM channels WHERE lang IS NOT NULL GROUP BY lang "
                                "ORDER BY n DESC")],
        "allLangs": L.NAMES,
        "scans": db.q("SELECT * FROM scans ORDER BY id DESC LIMIT 10"),
    }


def save_settings(p):
    s = db.get("settings", {})
    if isinstance(p.get("apiKey"), str):
        s["apiKey"] = p["apiKey"].strip()[:200]
    if isinstance(p.get("langs"), list):
        s["langs"] = [x for x in p["langs"] if x in L.NAMES]
    if isinstance(p.get("hiddenTopics"), list):
        s["hiddenTopics"] = [x for x in p["hiddenTopics"] if x in T.LABELS]
    if "minSubs" in p:
        s["minSubs"] = clamp(int(p["minSubs"] or 0), 0, 10 ** 10)
    if "dailyQuota" in p:
        s["dailyQuota"] = clamp(int(p["dailyQuota"] or 0), 0, 10 ** 8)
    db.set("settings", s)
    return {"ok": True}


def csv_cell(x):
    """Excel/Sheets run cells that start with = + - @ as formulas. Titles come from strangers: neutralize them."""
    if isinstance(x, str) and x[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + x
    return x


def export_csv(rows):
    out = io.StringIO()
    cols = ["id", "title", "chName", "chHandle", "subs", "views", "median", "ratio", "likes", "comments",
            "seconds", "published", "lang", "country"]
    # every text field is quoted, so spreadsheet apps that split on ";" (many European locales) cannot cut a
    # title into a new cell that starts with "="
    wr = csv.writer(out, quoting=csv.QUOTE_NONNUMERIC)
    wr.writerow(cols + ["url"])
    for r in rows:
        r["published"] = time.strftime("%Y-%m-%d", time.gmtime(r["published"])) if r["published"] else ""
        wr.writerow([csv_cell("" if r.get(c) is None else r.get(c)) for c in cols]
                    + [f"https://www.youtube.com/watch?v={r['id']}"])
    return out.getvalue().encode("utf-8-sig")


# ---------- HTTP ----------

# no inline scripts, no framing by other sites, data only from this server; images from YouTube's CDN
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
STATIC_REAL = os.path.realpath(STATIC)


def static_file(url_path):
    """Path of a file inside static/, or None. Blocks ../, absolute paths, other drives, symlinks out."""
    rel = urllib.parse.unquote(url_path).lstrip("/\\")
    if rel.startswith("static/"):
        rel = rel[len("static/"):]
    f = os.path.realpath(os.path.join(STATIC_REAL, rel or "index.html"))
    try:
        inside = os.path.commonpath([f, STATIC_REAL]) == STATIC_REAL
    except ValueError:                       # different drive on Windows
        return None
    return f if inside and os.path.isfile(f) else None


MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


class BadRequest(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, api):
        """Only this computer, only this app's own page. Refuses other websites and other local apps' pages
        (cross-site requests, DNS rebinding, pages on other localhost ports)."""
        port = self.server.server_port
        own = (f"127.0.0.1:{port}", f"localhost:{port}")
        if self.client_address[0] not in LOOPBACK:
            return False
        if (self.headers.get("Host") or "") not in own:
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin not in tuple("http://" + h for h in own):
            return False
        site = self.headers.get("Sec-Fetch-Site")
        if site not in (None, "same-origin", "none"):
            # opening the app from a link elsewhere is fine; anything else from another site is not
            navigate = self.headers.get("Sec-Fetch-Mode") == "navigate" and self.headers.get("Sec-Fetch-Dest") == "document"
            if api or self.command != "GET" or not navigate:
                return False
        return True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if not self.allowed(api=u.path.startswith("/api/")):
            return self.send(403, {"error": "Forbidden"})
        p = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/api/state":
                return self.send(200, state())
            if u.path == "/api/videos":
                total, rows = video_query(p, limit=clamp(int(p.get("limit") or 60), 1, 500))
                return self.send(200, {"total": total, "rows": rows})
            if u.path == "/api/blocked":
                return self.send(200, db.q("SELECT b.ch id, c.name, c.handle, c.subs, c.avatar FROM blocked b "
                                           "LEFT JOIN channels c ON c.id=b.ch ORDER BY b.t DESC"))
            if u.path == "/api/export.csv":
                _, rows = video_query(p, limit=10000)
                return self.send(200, export_csv(rows), "text/csv; charset=utf-8",
                                 {"Content-Disposition": 'attachment; filename="outliers.csv"'})
            f = static_file(u.path)
            if f:
                with open(f, "rb") as fh:
                    return self.send(200, fh.read(), MIME.get(os.path.splitext(f)[1], "application/octet-stream"))
            self.send(404, {"error": "Not found"})
        except (ValueError, TypeError):
            self.send(400, {"error": "Bad request"})
        except Exception as e:
            traceback.print_exc()
            self.send(500, {"error": str(e)})

    def do_POST(self):
        if not self.allowed(api=True):
            return self.send(403, {"error": "Forbidden"})
        # a JSON content type makes browsers ask permission first (CORS preflight), which this server never grants
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self.send(415, {"error": "Use Content-Type: application/json"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0:
                raise BadRequest
            if n > 1_000_000:
                return self.send(413, {"error": "Request too large"})
            p = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if not isinstance(p, dict):
                raise BadRequest
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/settings":
                return self.send(200, save_settings(p))
            if path == "/api/scan":
                return self.send(200, start_job(p.get("kind", "search"), p))
            if path == "/api/stop":
                job["stop"] = True
                return self.send(200, {"ok": True})
            if path in ("/api/favorite", "/api/block"):
                key = "vid" if path == "/api/favorite" else "ch"
                val = p.get(key)
                if not isinstance(val, str) or not re.fullmatch(r"[\w-]{1,64}", val):
                    raise BadRequest
                table, col = ("favorites", "vid") if key == "vid" else ("blocked", "ch")
                if p.get("on"):
                    db.x(f"INSERT OR IGNORE INTO {table} VALUES(?,?)", (val, int(time.time())))
                else:
                    db.x(f"DELETE FROM {table} WHERE {col}=?", (val,))
                return self.send(200, {"ok": True})
            self.send(404, {"error": "Not found"})
        except (BadRequest, ValueError, TypeError):
            self.send(400, {"error": "Bad request"})
        except Exception as e:
            traceback.print_exc()
            self.send(500, {"error": str(e)})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second program bind a port that is already in use.
    # Use an exclusive bind there instead, so a busy port really looks busy.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def running_radar(port):
    """True if Outlier Radar already answers on this port."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", headers={"Host": f"127.0.0.1:{port}"})
        with urllib.request.urlopen(req, timeout=1.5) as r:
            return json.loads(r.read()).get("app") == APP_ID
    except Exception:
        return False


def main(port=5193, open_browser=True):
    global db
    srv, url = None, None
    for p in range(port, port + 20):         # the default port may be taken by another app
        if running_radar(p):                 # already running (second double-click): just show it
            url = f"http://127.0.0.1:{p}"
            print(f"Outlier Radar is already running at {url}", flush=True)
            if open_browser:
                import webbrowser
                webbrowser.open(url)
            return
        try:
            srv = Server(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    if srv is None:
        sys.exit(f"Ports {port}-{port + 19} are all busy. Start with --port <another number>.")
    db = DB(os.path.join(data_dir(), "radar.sqlite"))
    n = db.purge_stale()
    if n:
        print(f"Removed {n} outliers not refreshed for 30 days (YouTube API policy). Rescan to keep data fresh.")
    url = f"http://127.0.0.1:{srv.server_port}"
    print(f"Outlier Radar {__version__} is running at {url}  (Ctrl+C to stop)", flush=True)
    print(f"Data folder: {os.path.dirname(db.path)}", flush=True)
    if open_browser:
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
