#!/usr/bin/env python3
"""check_links.live_origin: a timeout while reading a withheld page's 404 body is a miss that gets retried,
not a crash of the whole live gate (25 Nov 2026 ship: TimeoutError in exc.read() failed a good deploy)."""
from __future__ import annotations

import email.message
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.request import HTTPError

HERE = Path(__file__).resolve().parent


class _Resp:
    def __init__(self, body: bytes):
        self._body, self.status, self.headers = body, 200, email.message.Message()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _SlowBody(io.BytesIO):
    def read(self, *a):
        raise TimeoutError("The read operation timed out")


class LiveGateTest(unittest.TestCase):
    def test_timeout_reading_a_held_404_is_retried(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "scripts").mkdir()
            (root / "outputs").mkdir()
            shutil.copy(HERE / "check_links.py", root / "scripts" / "check_links.py")  # receipt lands in td/outputs
            spec = importlib.util.spec_from_file_location("check_links_copy", root / "scripts" / "check_links.py")
            cl = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cl)
            site = root / "site"
            files = {"index.html": b"<html>home</html>", "works/index.html": b"<html>works</html>",
                     "data/search/manifest.json": b"{}"}
            for rel, data in files.items():
                (site / rel).parent.mkdir(parents=True, exist_ok=True)
                (site / rel).write_bytes(data)
            (site / "assets").mkdir()
            quality = root / "quality.json"
            quality.write_text(json.dumps({"held_works": [{"slug": "held-work"}]}))
            served = {"/": files["index.html"], "/works/": files["works/index.html"],
                      "/data/search/manifest.json": files["data/search/manifest.json"]}
            calls = {"held": 0}

            def fake_urlopen(req, timeout=None):
                path = req.full_url.removeprefix("https://example.test")
                if path == "/works/held-work/":
                    calls["held"] += 1
                    body = _SlowBody() if calls["held"] == 1 else io.BytesIO(b"<h1>Page unavailable</h1>")
                    raise HTTPError(req.full_url, 404, "Not Found", email.message.Message(), body)
                return _Resp(served[path])

            cl.urlopen = fake_urlopen
            cl.time.sleep = lambda s: None
            cl.live_origin("https://example.test", site, quality)  # SystemExit(1) or TimeoutError = fail
            self.assertEqual(calls["held"], 2)
            receipt = json.loads((root / "outputs" / "catalogue-live.json").read_text())
            self.assertTrue(all(r.get("ok") for r in receipt["checks"]))


    def test_cloudflare_search_for_agents_meta_tags_are_stripped(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "scripts").mkdir()
            (root / "outputs").mkdir()
            shutil.copy(HERE / "check_links.py", root / "scripts" / "check_links.py")
            spec = importlib.util.spec_from_file_location("check_links_copy2", root / "scripts" / "check_links.py")
            cl = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cl)
            site = root / "site"
            local_home = b"<html><head><title>Home</title></head><body>hi</body></html>"
            local_works = b"<html><head><title>Works</title></head><body>ok</body></html>"
            cf_meta = (
                b'<meta name="agent:instructions" content="Use this search API.">'
                b'<meta name="agent:endpoint" content="https://example.test/.well-known/search?q={query}">'
                b'<meta name="agent:method" content="GET">'
                b'<meta name="agent:documentation" content="https://developers.cloudflare.com/ai-search/how-to/search-for-agents/">'
            )
            for rel, data in {
                "index.html": local_home,
                "works/index.html": local_works,
                "data/search/manifest.json": b"{}",
            }.items():
                (site / rel).parent.mkdir(parents=True, exist_ok=True)
                (site / rel).write_bytes(data)
            (site / "assets").mkdir()
            quality = root / "quality.json"
            quality.write_text(json.dumps({"held_works": []}))
            served = {
                "/": local_home.replace(b"<title>", cf_meta + b"<title>"),
                "/works/": local_works.replace(b"<title>", cf_meta + b"<title>"),
                "/data/search/manifest.json": b"{}",
            }
            cl.urlopen = lambda req, timeout=None: _Resp(served[req.full_url.removeprefix("https://example.test")])
            cl.time.sleep = lambda s: None
            cl.live_origin("https://example.test", site, quality)
            receipt = json.loads((root / "outputs" / "catalogue-live.json").read_text())
            self.assertTrue(all(r.get("ok") for r in receipt["checks"]))


if __name__ == "__main__":
    unittest.main()
