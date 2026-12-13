"""A tiny stand-in for the YouTube Data API, so tests run offline and use no quota.

Channel N has 20 long videos with ~10K views each and one hit with 10K * (N + 3) views.
"""
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHANNELS = [f"UC{'x' * 20}{i:02d}" for i in range(5)]
calls = []


def channel_item(cid):
    i = CHANNELS.index(cid)
    return {"id": cid, "snippet": {"title": f"Test Channel {i}", "customUrl": f"@test{i}", "country": "US",
                                   "publishedAt": "2020-01-01T00:00:00Z", "thumbnails": {"default": {"url": ""}}},
            "statistics": {"subscriberCount": str(5000 * (i + 1)), "viewCount": "1000000", "videoCount": "21"},
            "contentDetails": {"relatedPlaylists": {"uploads": "UU" + cid[2:]}}}


def video_item(vid):
    cid_i, n = int(vid[1:3]), int(vid[4:])
    views = 10_000 * (cid_i + 3) if n == 0 else 9_000 + n * 100
    return {"id": vid, "snippet": {"title": f"How to build a castle part {n}", "publishedAt": "2026-11-01T00:00:00Z",
                                   "defaultAudioLanguage": "en", "liveBroadcastContent": "none",
                                   "thumbnails": {"high": {"url": ""}}},
            "statistics": {"viewCount": str(views), "likeCount": str(views // 30), "commentCount": "10"},
            "contentDetails": {"duration": "PT12M5S"}}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        ep = u.path.rsplit("/", 1)[-1]
        calls.append(ep)
        if p.get("key") == "bad":
            return self.reply(400, {"error": {"message": "API key not valid.", "errors": [{"reason": "keyInvalid"}]}})
        if ep == "search":
            items = [{"snippet": {"channelId": c, "channelTitle": c}} for c in CHANNELS]
            return self.reply(200, {"items": items})
        if ep == "channels":
            if "forHandle" in p:
                i = int(p["forHandle"].lstrip("@test") or 0)
                return self.reply(200, {"items": [{"id": CHANNELS[i]}]})
            return self.reply(200, {"items": [channel_item(c) for c in p["id"].split(",") if c in CHANNELS]})
        if ep == "playlistItems":
            i = CHANNELS.index("UC" + p["playlistId"][2:])
            return self.reply(200, {"items": [{"contentDetails": {"videoId": f"v{i:02d}_{n}"}} for n in range(21)]})
        if ep == "videos":
            return self.reply(200, {"items": [video_item(v) for v in p["id"].split(",")]})
        self.reply(404, {"error": {"message": "not found"}})

    def reply(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def start():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"
