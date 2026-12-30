#!/usr/bin/env python3
"""Deterministic tests for Paradise Lost site builder (scripts/paradise_lost_page.py)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import paradise_lost_page as PL  # noqa: E402


def fake_layout(title: str, body: str, **kw) -> str:
    return f"<!doctype html><html lang='en'><head><title>{title}</title></head><body>{body}</body></html>"


def fake_write(path: Path, html: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")


class ParadiseLostPageTest(unittest.TestCase):
    def test_builds_all_14_pages_and_489_glossary_entries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dist = Path(td)
            res = PL.build(dist, fake_layout, fake_write, stage_dir=dist / "empty-stage")
            self.assertEqual(res["pages"], 14)
            self.assertEqual(res["books"], 12)
            self.assertEqual(res["glossary"], 489)
            self.assertEqual(res["live_videos"], 12)

            hub = (dist / "paradise-lost" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Paradise Lost", hub)
            self.assertIn("/paradise-lost/book-1/", hub)
            self.assertIn("/paradise-lost/book-12/", hub)
            self.assertIn("PLYzkGznBx9CU", hub)
            self.assertIn("Rorate Caeli", hub)
            self.assertIn("oJS8I3GO-MQ", hub)
            self.assertIn("Watch the complete poem", hub)
            self.assertNotIn("/book-13/", hub)

            b1 = (dist / "paradise-lost" / "book-1" / "index.html").read_text(encoding="utf-8")
            self.assertIn("gyCv8OAPp3I", b1)
            self.assertIn('data-term="beelzebub"', b1)
            self.assertIn("The Argument", b1)
            self.assertIn("Pandemonium", b1)

            # Book 7 live YouTube video ID (25 Nov 2026 re-upload)
            b7 = (dist / "paradise-lost" / "book-7" / "index.html").read_text(encoding="utf-8")
            self.assertIn("rEOuiMaWeGY", b7)

            # Glossary page + runtime JSON carry all 489 entries
            gjson = json.loads((dist / "data" / "paradise-lost" / "glossary.json").read_text(encoding="utf-8"))
            self.assertEqual(len(gjson), 489)
            self.assertIn("beelzebub", gjson)
            ghtml = (dist / "paradise-lost" / "glossary" / "index.html").read_text(encoding="utf-8")
            self.assertEqual(ghtml.count('class="pl-gentry"'), 489)

    def test_nov25_audio_name_goes_to_r2_with_audio_base(self) -> None:
        # Spark's Nov 25 MP3s are named paradise-lost-bookNN.mp3 and are ~60 MB: with AUDIO_BASE set the page
        # must point at R2 and list the file for upload, never copy it into dist (Pages file limit).
        import os
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stage = root / "stage"
            (stage / "audio").mkdir(parents=True)
            mp3 = stage / "audio" / "paradise-lost-book03.mp3"
            mp3.write_bytes(b"ID3fake")
            PL.AUDIO_PENDING.clear()
            import audio_r2
            old_sha = audio_r2._sha256
            audio_r2._sha256 = lambda src: "ab" * 32  # keep the real outputs/audio-key-cache.json untouched
            old = os.environ.get("AUDIO_BASE")
            os.environ["AUDIO_BASE"] = "https://audio.example.org"
            try:
                url = PL._find_and_stage_audio(3, [stage], root / "dist")
            finally:
                audio_r2._sha256 = old_sha
                if old is None:
                    os.environ.pop("AUDIO_BASE", None)
                else:
                    os.environ["AUDIO_BASE"] = old
            self.assertTrue(url.startswith("https://audio.example.org/paradise-lost/book-03."), url)
            self.assertFalse((root / "dist").exists())
            self.assertEqual(len(PL.AUDIO_PENDING), 1)
            self.assertEqual(PL.AUDIO_PENDING[0]["src"], str(mp3))
            out = root / "pending.jsonl"
            self.assertEqual(PL.write_pending(out), 1)
            self.assertIn('"key": "paradise-lost/book-03.', out.read_text())
            PL.AUDIO_PENDING.clear()

    def test_first_stage_with_timing_wins(self) -> None:
        # The MP3-time timing folder comes before Spark's video-time timing.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a, b = root / "a", root / "b"
            for d, start in ((a, 1.5), (b, 99.0)):
                (d / "timing" / "book2").mkdir(parents=True)
                (d / "timing" / "book2" / "manifest.json").write_text(json.dumps(
                    {"total_duration_s": 10.0, "sentences": [{"line_start": 1, "line_end": 2, "start": start, "end": 5.0}]}))
            url, dur, l2s, ends = PL._find_and_stage_timing(2, [a, b], root / "dist")
            data = json.loads((root / "dist" / url.lstrip("/")).read_text())
            self.assertEqual(data[0]["start"], 1.5)

    def test_auto_hydrates_staged_poem_text_art_and_audio(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dist = root / "dist"
            stage = root / "stage"
            (stage / "text").mkdir(parents=True)
            (stage / "timing" / "book1").mkdir(parents=True)
            (stage / "art" / "book1").mkdir(parents=True)
            (stage / "audio").mkdir(parents=True)

            lines = [f"Line {i} of Paradise Lost with Beelzebub and Pandemonium." for i in range(1, 26)]
            (stage / "text" / "book1-modernized.txt").write_text("\n".join(lines), encoding="utf-8")
            (stage / "timing" / "book1" / "manifest.json").write_text(
                json.dumps({
                    "total_duration_s": 2400.0,
                    "sentences": [
                        {"index": 0, "line_start": 1, "line_end": 12, "start": 0.0, "end": 30.0},
                        {"index": 1, "line_start": 13, "line_end": 25, "start": 30.25, "end": 62.5},
                    ],
                }),
                encoding="utf-8",
            )
            (stage / "art" / "book1" / "cover.png").write_bytes(b"PNGDATA")
            (stage / "art" / "book1" / "scene-01-burning-lake.png").write_bytes(b"SCENEDATA")
            (stage / "audio" / "book01.mp3").write_bytes(b"MP3DATA")

            with patch("audio_r2._sha256", return_value="ab" * 32):
                res = PL.build(dist, fake_layout, fake_write, stage_dir=stage)
            self.assertEqual(res["books_with_text"], 1)
            self.assertEqual(res["books_with_art"], 1)
            self.assertEqual(res["books_with_audio"], 1)
            self.assertEqual(res["books_with_timing"], 1)
            self.assertEqual(res["total_lines"], 25)
            self.assertEqual(res["total_images"], 2)

            b1 = (dist / "paradise-lost" / "book-1" / "index.html").read_text(encoding="utf-8")
            self.assertIn("data-pl-poem", b1)
            self.assertIn('id="l25"', b1)
            self.assertIn('id="plate-1"', b1)
            self.assertIn("pl-line-jump", b1)
            self.assertIn("pl-toggle-marks", b1)
            self.assertIn("/assets/paradise-lost/book-1/cover.png", b1)
            self.assertIn("/assets/paradise-lost/book-1/scene-01-burning-lake.png", b1)
            self.assertIn("/assets/paradise-lost/audio/book-01.ababababab.mp3", b1)
            self.assertIn('data-term="beelzebub"', b1)
            self.assertTrue((dist / "assets" / "paradise-lost" / "book-1" / "cover.png").is_file())
            self.assertEqual((dist / "assets" / "paradise-lost" / "audio" / "book-01.ababababab.mp3").read_bytes(), b"MP3DATA")
            tjson = json.loads((dist / "data" / "paradise-lost" / "book-01-timings.json").read_text(encoding="utf-8"))
            self.assertEqual(len(tjson), 2)
            self.assertEqual(tjson[1]["line_end"], 25)

    def test_app_work_carries_all_twelve_books_or_nothing(self) -> None:
        """The app export gets Paradise Lost (25 Nov 2026: the app showed no Milton) and never half of it."""
        with tempfile.TemporaryDirectory() as td:
            stage = Path(td)
            self.assertIsNone(PL.app_work(stage_dir=stage / "empty-stage"))  # no text staged: nothing exported
            (stage / "text").mkdir()
            for bn in range(1, 13):
                (stage / "text" / f"book{bn}-modernized.txt").write_text(
                    f"Line one of book {bn},\nends here.\nA second sentence.\n", encoding="utf-8")
            w = PL.app_work(stage_dir=stage)
            self.assertEqual(w["slug"], "paradise-lost")
            self.assertEqual(w["author_slug"], "john-milton")
            self.assertTrue(w["standalone"])
            secs = w["_export_sections"]
            self.assertEqual([s["id"] for s in secs], [str(n) for n in range(1, 13)])
            self.assertEqual(secs[0]["head"], "Book I: The Burning Lake and Pandemonium")
            self.assertEqual(secs[0]["p"], [{"t": "Line one of book 1,\nends here."}, {"t": "A second sentence."}])
            (stage / "text" / "book7-modernized.txt").unlink()
            self.assertIsNone(PL.app_work(stage_dir=stage))  # one book missing: nothing exported

    def test_works_catalog_feature_and_search_docs(self) -> None:
        cw = PL.catalog_work()
        self.assertEqual(cw["author"], "John Milton")
        self.assertEqual(cw["href"], "/paradise-lost/")
        self.assertEqual(cw["year"], 1674)
        self.assertEqual(cw["section_unit"], "book")

        feat = PL.works_feature_html()
        self.assertIn('href="/paradise-lost/"', feat)
        self.assertIn("/assets/paradise-lost/book-1/cover.webp", feat)

        docs = PL.search_docs()
        self.assertEqual(len(docs), 14)
        self.assertEqual(docs[0]["href"], "/paradise-lost/")
        self.assertTrue(any(d["href"] == "/paradise-lost/book-7/" for d in docs))
        self.assertTrue(any(d["href"] == "/paradise-lost/glossary/" for d in docs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
