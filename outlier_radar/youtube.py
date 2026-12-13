"""Minimal client for the official YouTube Data API v3 (stdlib only).

Quota costs (default daily quota is 10,000 units per Google Cloud project):
  search.list          100 units  (one page of up to 50 videos)
  channels.list          1 unit   (up to 50 channels)
  playlistItems.list     1 unit   (up to 50 uploads)
  videos.list            1 unit   (up to 50 videos)
Scanning one channel costs about 2 units; one topic search about 100 units plus the channels it finds.
"""
import http.client
import json
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from . import lang as L

API_BASE = "https://www.googleapis.com/youtube/v3"   # tests point this at a local fake API
LONG_MIN_SEC = 181          # Shorts can be up to 3 minutes: only longer videos count toward the median
MIN_LONG_VIDEOS = 6         # fewer long videos than this: no reliable median, no outliers for the channel
UPLOADS_TO_READ = 50        # most recent uploads read per channel (one page = 1 unit)


GUIDE = "https://github.com/Sergeysuslov3d/outlier-radar/blob/main/docs/api-key.md"


def friendly(reason, msg):
    """Plain-language text for the key problems people actually hit, with a pointer to the guide."""
    low = (msg or "").lower()
    if reason == "keyInvalid" or "api key not valid" in low:
        return ("The API key is not valid. Copy it again from Google Cloud Console (no spaces). "
                "A brand new key can take a minute to start working. Guide: " + GUIDE)
    if reason == "accessNotConfigured" or "has not been used in project" in low or "it is disabled" in low:
        return ("YouTube Data API v3 is not enabled in the project this key belongs to. Enable it and wait "
                "a few minutes. Guide: " + GUIDE)
    if "are blocked" in low or "api_key_service_blocked" in low or reason == "ipRefererBlocked":
        return ("Google blocked this request because of the key's restrictions. Set API restrictions to "
                "YouTube Data API v3 and Application restrictions to None. Guide: " + GUIDE)
    return msg


class ApiError(Exception):
    def __init__(self, message, reason=""):
        super().__init__(message)
        self.reason = reason


class QuotaExceeded(ApiError):
    pass


class Client:
    def __init__(self, key, on_cost=None):
        if not key:
            raise ApiError("No YouTube Data API key. Add one in Settings. Guide: " + GUIDE, "noKey")
        self.key = key
        self.on_cost = on_cost or (lambda units: None)

    def get(self, endpoint, cost, **params):
        params = {k: v for k, v in params.items() if v is not None}
        params["key"] = self.key
        url = f"{API_BASE}/{endpoint}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "outlier-radar"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read())
                self.on_cost(cost)
                return data
            except urllib.error.HTTPError as e:
                self.on_cost(cost)            # failed calls still use quota
                try:
                    err = json.loads(e.read()).get("error", {})
                except Exception:
                    err = {}
                reason = ((err.get("errors") or [{}])[0]).get("reason", "")
                msg = err.get("message") or str(e)
                if reason in ("quotaExceeded", "dailyLimitExceeded"):
                    raise QuotaExceeded("Daily YouTube API quota is used up. It resets at midnight Pacific time.",
                                        reason)
                if e.code >= 500 and attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise ApiError(friendly(reason, re.sub(r"<[^>]+>", "", msg)), reason)
            except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as e:
                # no connection, timeout, dropped connection, or an HTML page from a proxy / Wi-Fi portal
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise ApiError(f"Network error: {getattr(e, 'reason', None) or e.__class__.__name__}", "network")

    # ---------- lookups ----------

    def resolve(self, s):
        """Channel ID from a URL, @handle, or ID. None if not found."""
        s = (s or "").strip()
        m = re.search(r"(UC[\w-]{22})", s)
        if m:
            return m.group(1)
        m = re.search(r"youtube\.com/(@[\w.\-]+)", s)
        handle = m.group(1) if m else (s if s.startswith("@") else "@" + s.split("/")[-1])
        r = self.get("channels", 1, part="id", forHandle=handle)
        items = r.get("items") or []
        return items[0]["id"] if items else None

    def search_channels(self, query, days=30, order="viewCount", pages=1, language=None):
        """Channel IDs that own videos found by a search. Each page costs 100 units."""
        after = None
        if days:
            after = datetime.fromtimestamp(time.time() - days * 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        found, token = {}, None
        for _ in range(pages):
            r = self.get("search", 100, part="snippet", type="video", q=query, order=order, maxResults=50,
                         publishedAfter=after, relevanceLanguage=language, pageToken=token)
            for it in r.get("items", []):
                sn = it.get("snippet", {})
                if sn.get("channelId"):
                    found.setdefault(sn["channelId"], sn.get("channelTitle", ""))
            token = r.get("nextPageToken")
            if not token:
                break
        return found

    def channels(self, ids):
        """Channel details for up to any number of IDs (50 per call, 1 unit each)."""
        out = {}
        ids = list(dict.fromkeys(ids))
        for i in range(0, len(ids), 50):
            r = self.get("channels", 1, part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]),
                         maxResults=50)
            for it in r.get("items", []):
                out[it["id"]] = parse_channel(it)
        return out

    def uploads(self, playlist_id, n=UPLOADS_TO_READ):
        ids, token = [], None
        while len(ids) < n:
            try:
                r = self.get("playlistItems", 1, part="contentDetails", playlistId=playlist_id,
                             maxResults=min(50, n - len(ids)), pageToken=token)
            except ApiError as e:
                if e.reason == "playlistNotFound":     # channel without public uploads
                    return []
                raise
            ids += [it["contentDetails"]["videoId"] for it in r.get("items", [])]
            token = r.get("nextPageToken")
            if not token:
                break
        return ids

    def videos(self, ids):
        out = []
        for i in range(0, len(ids), 50):
            r = self.get("videos", 1, part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]),
                         maxResults=50)
            out += [parse_video(it) for it in r.get("items", [])]
        return out

    def scan_channel(self, ch):
        """Recent uploads of one channel (as returned by channels()), with views, likes and length."""
        if not ch.get("uploads"):
            return []
        return [v for v in self.videos(self.uploads(ch["uploads"])) if v["live"] != "upcoming"]


# ---------- parsing ----------

def iso_ts(s):
    if not s:
        return None
    try:
        return int(datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def duration_sec(iso):
    """'PT1H2M3S' -> 3723. 'P1DT2H' -> 93600."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def _https(url):
    """Only plain https image URLs reach the page."""
    return url if isinstance(url, str) and url.startswith("https://") else ""


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def parse_channel(it):
    sn, st, cd = it.get("snippet", {}), it.get("statistics", {}), it.get("contentDetails", {})
    thumbs = sn.get("thumbnails", {})
    avatar = (thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
    return {
        "id": it["id"], "name": sn.get("title", ""), "handle": sn.get("customUrl", ""),
        "country": sn.get("country", ""), "joined": iso_ts(sn.get("publishedAt")), "avatar": _https(avatar),
        "subs": None if st.get("hiddenSubscriberCount") else _int(st.get("subscriberCount")),
        "totalViews": _int(st.get("viewCount")), "videoCount": _int(st.get("videoCount")),
        "uploads": cd.get("relatedPlaylists", {}).get("uploads", ""), "desc": sn.get("description", ""),
    }


def parse_video(it):
    sn, st, cd = it.get("snippet", {}), it.get("statistics", {}), it.get("contentDetails", {})
    thumbs = sn.get("thumbnails", {})
    thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
    return {
        "id": it["id"], "title": sn.get("title", ""), "published": iso_ts(sn.get("publishedAt")),
        "views": _int(st.get("viewCount")), "likes": _int(st.get("likeCount")),
        "comments": _int(st.get("commentCount")), "seconds": duration_sec(cd.get("duration")), "thumb": _https(thumb),
        "lang": L.normalize(sn.get("defaultAudioLanguage") or sn.get("defaultLanguage")),
        "live": sn.get("liveBroadcastContent", "none"),
    }


# ---------- outlier math ----------

def channel_language(ch, vids):
    """Most common declared audio language of the uploads, else detected from titles."""
    declared = [v["lang"] for v in vids if v.get("lang")]
    if len(declared) >= max(3, len(vids) // 3):
        return statistics.mode(declared)
    return L.detect([v["title"] for v in vids], ch.get("name", ""))


def score(vids):
    """Median views of the channel's recent long videos and each video's multiplier against it.
    Returns (median, [video + ratio]) or (None, []) when there are too few long videos."""
    long_views = [v["views"] for v in vids if v.get("views") is not None and v["seconds"] >= LONG_MIN_SEC]
    if len(long_views) < MIN_LONG_VIDEOS:
        return None, []
    med = max(statistics.median(long_views), 1)
    out = []
    for v in vids:
        if v.get("views") is None:
            continue
        out.append({**v, "median": int(med), "ratio": round(v["views"] / med, 2)})
    return int(med), out


def looks_like_ad(views, likes):
    """Paid promotion: almost nobody likes it. Real hits usually get 0.3-4% likes per view."""
    return bool(views and likes is not None and views >= 100_000 and likes / views < 0.0015)
