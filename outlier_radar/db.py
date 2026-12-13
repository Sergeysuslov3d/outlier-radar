"""SQLite storage. Everything stays in data/radar.sqlite on your own computer."""
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels(
  id TEXT PRIMARY KEY, name TEXT, handle TEXT, avatar TEXT, subs INTEGER, country TEXT, lang TEXT,
  joined INTEGER, totalViews INTEGER, videoCount INTEGER, median INTEGER, topics TEXT DEFAULT ',',
  scanned INTEGER, source TEXT);
CREATE TABLE IF NOT EXISTS videos(
  id TEXT PRIMARY KEY, ch TEXT, title TEXT, thumb TEXT, views INTEGER, likes INTEGER, comments INTEGER,
  seconds INTEGER, published INTEGER, median INTEGER, ratio REAL, topics TEXT DEFAULT ',', seen INTEGER);
CREATE INDEX IF NOT EXISTS v_ratio ON videos(ratio);
CREATE INDEX IF NOT EXISTS v_ch ON videos(ch);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS favorites(vid TEXT PRIMARY KEY, t INTEGER);
CREATE TABLE IF NOT EXISTS blocked(ch TEXT PRIMARY KEY, t INTEGER);
CREATE TABLE IF NOT EXISTS quota(day TEXT PRIMARY KEY, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER, kind TEXT, query TEXT,
  channels INTEGER, outliers INTEGER, units INTEGER, error TEXT);
"""


def tagstr(lst):
    return "," + ",".join(sorted(set(lst))) + ("," if lst else "")


def quota_day():
    """YouTube quota resets at midnight Pacific time (UTC-8; close enough during daylight saving too)."""
    return (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


class DB:
    def __init__(self, path):
        self.path = path
        # the database holds your API key: on macOS/Linux only your user may read it
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        self.con = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=15)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(SCHEMA)
        if os.name != "nt":
            for f in (path, path + "-wal", path + "-shm"):
                if os.path.exists(f):
                    os.chmod(f, 0o600)

    def q(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, params).fetchall()]

    def x(self, sql, params=()):
        with self.lock:
            self.con.execute(sql, params)

    # ---------- key/value settings ----------

    def get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0]["v"]) if r else default

    def set(self, k, v):
        self.x("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, json.dumps(v, ensure_ascii=False)))

    # ---------- quota ----------

    def add_units(self, n):
        # one atomic statement: correct even if two copies of the app share the database
        self.x("INSERT INTO quota(day, used) VALUES(?, ?) ON CONFLICT(day) DO UPDATE SET used = used + excluded.used",
               (quota_day(), n))

    def units_today(self):
        r = self.q("SELECT used FROM quota WHERE day=?", (quota_day(),))
        return r[0]["used"] if r else 0

    # ---------- writes ----------

    def save_channel(self, ch, lang, median, topics, source, rows, keep_ratio):
        now = int(time.time())
        with self.lock:
            self.con.execute("BEGIN")
            try:
                self.con.execute(
                    "INSERT OR REPLACE INTO channels(id,name,handle,avatar,subs,country,lang,joined,totalViews,"
                    "videoCount,median,topics,scanned,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ch["id"], ch["name"], ch["handle"], ch["avatar"], ch["subs"], ch["country"], lang,
                     ch["joined"], ch["totalViews"], ch["videoCount"], median, tagstr(topics), now, source))
                # keep only outliers; a rescan replaces the channel's old rows (views changed)
                self.con.execute("DELETE FROM videos WHERE ch=? AND id NOT IN (SELECT vid FROM favorites)", (ch["id"],))
                for v in rows:
                    if v["ratio"] < keep_ratio:
                        continue
                    self.con.execute(
                        "INSERT OR REPLACE INTO videos(id,ch,title,thumb,views,likes,comments,seconds,published,"
                        "median,ratio,topics,seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (v["id"], ch["id"], v["title"], v["thumb"], v["views"], v["likes"], v["comments"],
                         v["seconds"], v["published"], v["median"], v["ratio"], tagstr(v["topics"]), now))
                self.con.execute("COMMIT")
            except Exception:
                self.con.execute("ROLLBACK")
                raise

    def purge_stale(self, days=30):
        """YouTube API policy: stored API data has to be refreshed or deleted within 30 days.
        Outliers not refreshed by a rescan in that time are removed (favorites are kept)."""
        t = int(time.time()) - days * 86400
        with self.lock:
            n = self.con.execute("DELETE FROM videos WHERE seen<? AND id NOT IN (SELECT vid FROM favorites)", (t,)).rowcount
        return n

    def recently_scanned(self, ids, days):
        if not ids:
            return set()
        t = int(time.time()) - days * 86400
        out = set()
        ids = list(ids)
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            out |= {r["id"] for r in self.q(
                f"SELECT id FROM channels WHERE scanned>? AND id IN ({','.join('?' * len(part))})", [t, *part])}
        return out
