"""Exercise the generated XML and Shakespeare links without building the corpus."""
import json
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import shakespeare_page as sh
from sitemaps import write_sitemaps

ORIGIN = "https://viapatrum.org"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def entries(path):
    return [(e.findtext("{*}loc").removeprefix(ORIGIN), e.findtext("{*}lastmod"))
            for e in ET.parse(path).getroot()]


class SitemapTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dist = Path(temp.name) / "dist"
        self.data = Path(temp.name) / "data"
        self.enterContext(patch.object(sh, "DATA", self.data))

    def generate(self, items):
        write_sitemaps(self.dist, ORIGIN, {"/duplicate/"},
                       work_day=lambda slug: "2025-01-02" if slug == "example" else "",
                       page_days=sh.source_days(items))
        return entries(self.dist / "sitemap.xml")

    def test_only_published_sonnets_and_stable_dates(self):
        source = self.data / "sonnets.json"
        write(source, json.dumps([dict(n=n, title=str(n), intro="Intro", lines=["Verse"])
                                  for n in (20, 18)]))
        stamp = datetime(2025, 4, 3, 12).timestamp()
        os.utime(source, (stamp, stamp))
        items = sh.load()
        card = sh.shelf_item(items)
        self.assertIn('href="/shakespeare/"', card)
        self.assertIn("2 sonnets", card)
        sh.build(self.dist, lambda title, body, **kw: body, write, items)
        hub = (self.dist / "shakespeare/index.html").read_text()
        self.assertEqual(re.findall(r'href="(/shakespeare/\d+/)"', hub),
                         ["/shakespeare/18/", "/shakespeare/20/"])
        for _ in range(2):
            self.assertEqual(self.generate(items), [("/sitemap-pages.xml", "2025-04-03")])
            self.assertEqual(entries(self.dist / "sitemap-pages.xml"),
                             [(p, "2025-04-03") for p in ("/shakespeare/", "/shakespeare/18/", "/shakespeare/20/")])

    def test_only_complete_recordings_affect_dates(self):
        write(self.data / "sonnets.json", '[{"n":18},{"n":20}]')
        for name, day in [("sonnets.json", 1), ("audio/sonnet-018.mp3", 2),
                          ("audio/sonnet-018.timings.json", 3), ("audio/sonnet-020.mp3", 4)]:
            path = self.data / name
            if not path.exists():
                write(path, "")
            stamp = datetime(2025, 4, day, 12).timestamp()
            os.utime(path, (stamp, stamp))
        self.assertEqual(sh.source_days(sh.load()), {
            "/shakespeare/": "2025-04-03", "/shakespeare/18/": "2025-04-03", "/shakespeare/20/": "2025-04-01",
        })

    def test_public_routes_and_exclusions_without_sonnets(self):
        for path in ("index.html", "paradise-lost/index.html", "works/example/1/index.html",
                     "scripture/a/index.html", "e/a/index.html", "topics/a/index.html",
                     "authors/a/index.html", "404.html", "assets/a.html", "duplicate/index.html"):
            write(self.dist / path, "")
        write(self.dist / "hidden/index.html", '<meta name="robots" content="noindex,follow">')
        index = self.generate(sh.load())
        self.assertEqual([path for path, _ in index], [
            f"/sitemap-{name}.xml" for name in ("authors", "pages", "passages", "scripture", "topics", "works")
        ])
        self.assertEqual(entries(self.dist / "sitemap-pages.xml"), [("/", None), ("/paradise-lost/", None)])
        self.assertEqual(entries(self.dist / "sitemap-works.xml"), [("/works/example/1/", "2025-01-02")])


if __name__ == "__main__":
    unittest.main()
