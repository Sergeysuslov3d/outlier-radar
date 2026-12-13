import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from outlier_radar import lang as L  # noqa: E402
from outlier_radar import topics as T  # noqa: E402
from outlier_radar import youtube as Y  # noqa: E402
from tests import fake_api  # noqa: E402


class Parsing(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(Y.duration_sec("PT1H2M3S"), 3723)
        self.assertEqual(Y.duration_sec("PT45S"), 45)
        self.assertEqual(Y.duration_sec("P1DT2H"), 93600)
        self.assertEqual(Y.duration_sec(""), 0)

    def test_score_needs_enough_long_videos(self):
        vids = [{"views": 1000, "seconds": 600}] * 5
        self.assertEqual(Y.score(vids), (None, []))

    def test_score_ratio_ignores_shorts_in_median(self):
        vids = [{"views": 1000, "seconds": 600} for _ in range(6)]
        vids += [{"views": 900_000, "seconds": 30}, {"views": 20_000, "seconds": 600}]
        med, rows = Y.score(vids)
        self.assertEqual(med, 1000)
        self.assertEqual(max(r["ratio"] for r in rows), 900.0)

    def test_ads(self):
        self.assertTrue(Y.looks_like_ad(2_000_000, 500))
        self.assertFalse(Y.looks_like_ad(2_000_000, 40_000))
        self.assertFalse(Y.looks_like_ad(50_000, 1))        # too small to judge

    def test_language(self):
        self.assertEqual(L.detect(["How I survived 100 days in the jungle", "The truth about the ocean"]), "en")
        self.assertEqual(L.detect(["Как я выжил 100 дней", "Правда об океане"]), "ru")
        self.assertEqual(L.normalize("pt-BR"), "pt")
        self.assertEqual(L.normalize("iw"), "he")

    def test_topics(self):
        self.assertIn("music", T.video_topics("Artist - Song (Official Music Video)", 200))
        self.assertIn("short", T.video_topics("Quick tip", 50))
        self.assertEqual(T.video_topics("The fall of the Roman Empire", 1800), [])


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv, base = fake_api.start()
        Y.API_BASE = base
        cls.tmp = tempfile.TemporaryDirectory()
        from outlier_radar import server as S
        from outlier_radar.db import DB
        S.db = DB(os.path.join(cls.tmp.name, "radar.sqlite"))
        cls.S = S

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.S.db.con.close()
        cls.tmp.cleanup()

    def test_search_scan_finds_outliers(self):
        S = self.S
        S.save_settings({"apiKey": "test", "minSubs": 0, "hiddenTopics": []})
        S.job.update(running=True, stop=False, done=0, total=0, found=0, units=0, log=[])
        S.run_job("search", {"query": "castles", "days": 30})
        self.assertEqual(S.job["error"], "")
        self.assertEqual(S.job["done"], 5)
        total, rows = S.video_query({"minRatio": "2"})
        self.assertEqual(total, 5)                       # one hit per channel
        self.assertEqual(rows[0]["chName"], "Test Channel 4")
        self.assertGreater(rows[0]["ratio"], 5)
        # 1 search (100) + 1 channels + 5 playlistItems + 5 videos
        self.assertEqual(S.job["units"], 111)

        # a second search skips channels scanned less than a week ago
        S.job.update(running=True, stop=False, done=0, total=0, found=0, units=0)
        S.run_job("search", {"query": "castles", "days": 30})
        self.assertEqual(S.job["total"], 0)

        # blocking hides the channel
        S.db.x("INSERT INTO blocked VALUES(?, 0)", (rows[0]["ch"],))
        self.assertEqual(S.video_query({"minRatio": "2"})[0], 4)

    def test_bad_key_reports_error(self):
        S = self.S
        S.save_settings({"apiKey": "bad"})
        S.job.update(running=True, stop=False, done=0, total=0, found=0, units=0)
        S.run_job("search", {"query": "x"})
        self.assertIn("not valid", S.job["error"])
        S.save_settings({"apiKey": "test"})


class Security(unittest.TestCase):
    """The local server must refuse other websites and never leak the key or files."""

    @classmethod
    def setUpClass(cls):
        import threading
        from outlier_radar import server as S
        from outlier_radar.db import DB
        cls.tmp = tempfile.TemporaryDirectory()
        S.db = DB(os.path.join(cls.tmp.name, "radar.sqlite"))
        S.save_settings({"apiKey": "AIzaSECRETKEY1234"})
        cls.S = S
        cls.http = S.Server(("127.0.0.1", 0), S.Handler)
        cls.port = cls.http.server_port
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.S.db.con.close()
        cls.tmp.cleanup()

    def req(self, method, path, headers=None, body=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def test_state_does_not_leak_key(self):
        r, data = self.req("GET", "/api/state")
        self.assertEqual(r.status, 200)
        self.assertNotIn(b"SECRETKEY", data)
        self.assertIn(b"1234", data)                     # only the last 4 characters as a hint

    def test_security_headers(self):
        r, _ = self.req("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

    def test_other_websites_are_refused(self):
        r, _ = self.req("POST", "/api/settings", {"Origin": "https://evil.example", "Content-Type": "text/plain"},
                        b'{"apiKey": "stolen"}')
        self.assertEqual(r.status, 403)
        r, _ = self.req("GET", "/api/state", {"Host": "evil.example"})          # DNS rebinding
        self.assertEqual(r.status, 403)
        r, _ = self.req("GET", "/api/state", {"Origin": "null"})
        self.assertEqual(r.status, 403)
        self.assertIn("SECRETKEY", self.S.settings()["apiKey"])                  # unchanged

    def test_no_files_outside_static(self):
        for path in ["/../server.py", "/static/../server.py", "/..%2fserver.py", "/%2e%2e/server.py",
                     "/..\\server.py", "/C:/Windows/win.ini", "/C:\\Windows\\win.ini", "//etc/passwd"]:
            r, data = self.req("GET", path)
            self.assertEqual(r.status, 404, path)
            self.assertNotIn(b"import", data, path)

    def test_large_body_refused(self):
        r, _ = self.req("POST", "/api/settings", {"Content-Length": "5000000", "Content-Type": "application/json"},
                        b"{}")
        self.assertEqual(r.status, 413)

    def test_other_local_apps_are_refused(self):
        json_h = {"Content-Type": "application/json"}
        # a page served by another app on another localhost port
        r, _ = self.req("POST", "/api/scan", {**json_h, "Origin": "http://127.0.0.1:8888"}, b'{"kind":"rescan"}')
        self.assertEqual(r.status, 403)
        r, _ = self.req("POST", "/api/scan", {**json_h, "Sec-Fetch-Site": "same-site"}, b'{"kind":"rescan"}')
        self.assertEqual(r.status, 403)
        r, _ = self.req("GET", "/api/videos?limit=-1", {"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status, 403)
        # a "simple" cross-site form/no-cors POST cannot use the JSON content type without a preflight
        r, _ = self.req("POST", "/api/stop", {"Content-Type": "text/plain"}, b"{}")
        self.assertEqual(r.status, 415)
        # opening the app from a link on another site is fine
        r, _ = self.req("GET", "/", {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                     "Sec-Fetch-Dest": "document"})
        self.assertEqual(r.status, 200)
        # the app's own page works
        r, _ = self.req("POST", "/api/stop", {**json_h, "Origin": f"http://127.0.0.1:{self.port}",
                                              "Sec-Fetch-Site": "same-origin"}, b"{}")
        self.assertEqual(r.status, 200)

    def test_bad_input_is_rejected_not_crashing(self):
        json_h = {"Content-Type": "application/json"}
        r, _ = self.req("POST", "/api/favorite", json_h, b'{"vid": "<script>", "on": true}')
        self.assertEqual(r.status, 400)
        r, _ = self.req("POST", "/api/settings", json_h, b'[1, 2]')
        self.assertEqual(r.status, 400)
        r, _ = self.req("POST", "/api/settings", {**json_h, "Content-Length": "-5"}, b"")
        self.assertEqual(r.status, 400)
        r, _ = self.req("GET", "/api/videos?minViews=abc")
        self.assertEqual(r.status, 400)
        r, data = self.req("GET", "/api/videos?limit=-1&offset=-9")
        self.assertEqual(r.status, 200)
        self.assertIn("SECRETKEY", self.S.settings()["apiKey"])
        r, _ = self.req("POST", "/api/settings", json_h, b'{"minSubs": 100000000000000000000}')
        self.assertEqual(r.status, 200)
        self.assertEqual(self.S.settings()["minSubs"], 10 ** 10)
        r, _ = self.req("GET", "/api/videos")
        self.assertEqual(r.status, 200)
        self.S.save_settings({"minSubs": 1000})
        self.assertIn("error", self.S.start_job("search", {"query": ["not", "a", "string"]}))
        self.assertIn("error", self.S.start_job("drop tables", {}))

    def test_csv_fields_quoted(self):
        out = self.S.export_csv([{"id": "a", "title": "x;=cmd|' /C calc'!A0;", "published": 0, "views": 5}])
        self.assertIn(b'"x;=cmd', out)

    def test_quota_counter_is_atomic(self):
        before = self.S.db.units_today()
        import threading
        ts = [threading.Thread(target=self.S.db.add_units, args=(1,)) for _ in range(50)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(self.S.db.units_today(), before + 50)

    def test_second_copy_cannot_take_the_port(self):
        with self.assertRaises(OSError):
            self.S.Server(("127.0.0.1", self.port), self.S.Handler)

    def test_detects_running_copy(self):
        self.assertTrue(self.S.running_radar(self.port))

    def test_data_dir(self):
        from unittest import mock
        env = {k: v for k, v in os.environ.items() if k != "OUTLIER_RADAR_DATA"}
        pip_root = os.path.join(os.sep, "py", "Lib", "site-packages", "outlier_radar")
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(self.S, "ROOT", pip_root):
            self.assertTrue(self.S.data_dir().endswith(".outlier-radar"))      # installed with pip: home folder
        with mock.patch.dict(os.environ, {"OUTLIER_RADAR_DATA": "/tmp/x"}):
            self.assertEqual(self.S.data_dir(), "/tmp/x")                       # explicit choice wins

    def test_csv_formulas_neutralized(self):
        self.assertEqual(self.S.csv_cell('=HYPERLINK("http://x")'), '\'=HYPERLINK("http://x")')
        self.assertEqual(self.S.csv_cell("+1"), "'+1")
        self.assertEqual(self.S.csv_cell("@cmd"), "'@cmd")
        self.assertEqual(self.S.csv_cell("Normal title"), "Normal title")
        self.assertEqual(self.S.csv_cell(1500), 1500)

    def test_image_urls_https_only(self):
        self.assertEqual(Y._https("javascript:alert(1)"), "")
        self.assertEqual(Y._https("https://i.ytimg.com/vi/x/hq.jpg"), "https://i.ytimg.com/vi/x/hq.jpg")


if __name__ == "__main__":
    unittest.main()
