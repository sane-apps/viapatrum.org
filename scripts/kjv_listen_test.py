#!/usr/bin/env python3
"""Listen bar (KJV read aloud): timing loader, word alignment and fallbacks.

python3 scripts/kjv_listen_test.py
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path

import kjv_listen as kl

ROOT = Path(__file__).resolve().parents[1]
JOHN_1_1 = "In the beginning was the Word, and the Word was with God, and the Word was God."


def words(text: str, t0: float = 1.0, step: float = 0.5) -> list[dict]:
    return [{"t": round(t0 + i * step, 2), "w": w} for i, w in enumerate(text.split())]


class LoadTimingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())

    def put(self, data) -> Path:
        p = self.dir / "1.json"
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return p

    def test_missing_file_is_none(self) -> None:
        self.assertIsNone(kl.load_timings(self.dir / "nope.json"))

    def test_bad_json_and_wrong_shape_are_none(self) -> None:
        for bad in ("{not json", "[]", {"verses": "x"}, {"verses": []}, {"other": 1}):
            self.assertIsNone(kl.load_timings(self.put(bad)), bad)

    def test_all_bad_verses_is_none(self) -> None:
        self.assertIsNone(kl.load_timings(self.put({"verses": [{"start": 5, "end": 2}, {"start": "a", "end": 3}]})))

    def test_a_bad_verse_keeps_later_numbers(self) -> None:
        got = kl.load_timings(self.put({"verses": [
            {"start": 1, "end": 2, "words": [{"t": 1, "w": "a"}]},
            {"start": True, "end": 4},                      # bool is not a time
            {"start": 4, "end": 6, "words": [{"t": 4.5, "w": "c"}]},
        ]}))
        self.assertEqual(len(got), 3)
        self.assertIsNone(got[1])
        self.assertEqual(got[2]["words"], [(4.5, "c")])

    def test_bad_and_stray_word_rows_are_dropped(self) -> None:
        got = kl.load_timings(self.put({"verses": [{"start": 10, "end": 12, "words": [
            {"t": 11, "w": "b"}, {"t": 10, "w": "a"}, {"t": 99, "w": "far"}, {"t": "x", "w": "y"},
            {"t": 10.5}, "junk", {"t": -1, "w": "neg"}, {"t": True, "w": "bool"},
        ]}]}))
        self.assertEqual(got[0]["words"], [(10.0, "a"), (11.0, "b")])  # sorted, strays gone

    def test_align_kjv_shape(self) -> None:
        # scripts/kjv_audio/align_kjv.py: display words with punctuation, "verse" rows
        # without words, a null start when a verse got no time at all.
        got = kl.load_timings(self.put({"verses": [
            {"start": 2.6, "end": 6.66, "mode": "words", "matched": 1.0,
             "words": [{"t": 2.6, "w": "In"}, {"t": 6.1, "w": "earth."}]},
            {"start": 6.66, "end": 17.28, "mode": "verse", "matched": 0.6},
            {"start": None, "end": 20.0, "mode": "verse", "matched": 0.0},
            {"start": 20.0, "end": 22.0, "mode": "verse", "words": [{"t": 20.5, "w": "stray"}]},
        ], "check": {"ok": True}}))
        self.assertEqual(got[0]["words"], [(2.6, "In"), (6.1, "earth.")])
        self.assertEqual(got[1], {"s": 6.66, "e": 17.28, "words": []})
        self.assertIsNone(got[2])
        self.assertEqual(got[3]["words"], [], "a verse row lights as a whole even if words came along")
        chapter = kl.chapter_listen([[1, "In earth."], [2, "x"], [3, "y"], [4, "z"]], got)
        self.assertEqual(chapter["verses"][0]["w"], [2.6, 6.1])
        self.assertEqual([r["v"] for r in chapter["verses"]], [1, 2, 4])
        self.assertNotIn("w", chapter["verses"][1])

    def test_verse_without_words_keeps_its_times(self) -> None:
        got = kl.load_timings(self.put({"verses": [{"start": 1.5, "end": 3}]}))
        self.assertEqual(got, [{"s": 1.5, "e": 3.0, "words": []}])


class AlignTest(unittest.TestCase):
    def test_exact_words_take_their_times(self) -> None:
        ws = [(i + 1.0, w["w"]) for i, w in enumerate(words(JOHN_1_1.lower().replace(",", "").replace(".", "")))]
        self.assertEqual(kl.align(JOHN_1_1.split(), ws), [float(i + 1) for i in range(17)])

    def test_case_punctuation_and_apostrophes_are_ignored(self) -> None:
        self.assertEqual(kl.align("the LORD’s house.".split(), [(1, "the"), (2, "lord's"), (3, "house")]), [1, 2, 3])

    def test_hyphenated_word_heard_as_two(self) -> None:
        self.assertEqual(kl.align("a burnt-offering unto".split(), [(1, "a"), (2, "burnt"), (2.4, "offering"), (3, "unto")]),
                         [1, 2, 3])

    def test_extra_and_missing_words_fill_between_neighbours(self) -> None:
        got = kl.align("In the beginning was the Word".split(),
                       [(1, "in"), (2, "beginning"), (3, "was"), (3.5, "um"), (4, "the"), (5, "word")])
        self.assertEqual(got, [1, 1.5, 2, 3, 4, 5])

    def test_times_never_run_backwards(self) -> None:
        got = kl.align("a b c d".split(), [(5, "a"), (4, "b"), (6, "c"), (7, "d")])
        self.assertEqual(got, sorted(got))

    def test_too_few_matches_is_none(self) -> None:
        self.assertIsNone(kl.align("one two three four five".split(), [(1, "six"), (2, "seven")]))
        self.assertIsNone(kl.align([], [(1, "a")]))
        self.assertIsNone(kl.align(["a"], []))


class ChapterTest(unittest.TestCase):
    TEXT = [[1, JOHN_1_1], [2, "The same was in the beginning with God."], [3, "All things were made by him."]]

    def test_verse_i_is_verse_number_i_plus_1(self) -> None:
        t = [{"s": 1, "e": 9, "words": [(w["t"], w["w"]) for w in words(JOHN_1_1)]},
             {"s": 9, "e": 12, "words": [(w["t"], w["w"]) for w in words(self.TEXT[1][1], 9, 0.3)]},
             {"s": 12, "e": 15, "words": []}]
        got = kl.chapter_listen(self.TEXT, t)
        self.assertEqual([r["v"] for r in got["verses"]], [1, 2, 3])
        self.assertEqual(len(got["verses"][0]["w"]), len(JOHN_1_1.split()))
        self.assertEqual(got["verses"][1]["s"], 9)
        self.assertNotIn("w", got["verses"][2])  # no words: the verse lights as a whole
        self.assertEqual(got["dur"], 15)

    def test_unaligned_words_fall_back_to_the_verse(self) -> None:
        got = kl.chapter_listen(self.TEXT[:1], [{"s": 1, "e": 4, "words": [(1, "quite"), (2, "different")]}])
        self.assertEqual(got["verses"], [{"v": 1, "s": 1, "e": 4}])

    def test_missing_verse_times_are_skipped(self) -> None:
        got = kl.chapter_listen(self.TEXT, [None, {"s": 9, "e": 12, "words": []}])
        self.assertEqual([r["v"] for r in got["verses"]], [2])

    def test_no_timings_means_no_verses(self) -> None:
        self.assertEqual(kl.chapter_listen(self.TEXT, None), {"verses": []})


class ListenBuildTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.audio = self.tmp / "audio"
        self.dist = self.tmp / "dist"
        (self.audio / "JHN").mkdir(parents=True)
        (self.audio / "timings" / "JHN").mkdir(parents=True)
        (self.audio / "JHN" / "1.mp3").write_bytes(b"ID3fake")
        (self.audio / "JHN" / "2.mp3").write_bytes(b"ID3fake2")   # no timings for chapter 2
        (self.audio / "timings" / "JHN" / "1.json").write_text(json.dumps(
            {"verses": [{"start": 2.5, "end": 9.4, "words": words(JOHN_1_1, 2.5, 0.4)}]}))
        (self.audio / "timings" / "JHN" / "3.json").write_text(json.dumps({"verses": [{"start": 1, "end": 2}]}))
        self.keys = lambda src, site, name: f"{site}/{name}.abc123.mp3"

    def make(self, audio=True) -> kl.Listen:
        return kl.Listen(self.dist, self.audio if audio else None, self.audio / "timings",
                         base="https://audio.example/", key_fn=self.keys)

    def test_off_without_a_folder(self) -> None:
        listen = self.make(audio=False)
        self.assertEqual(listen.chapter("JHN", "john", 1, [[1, JOHN_1_1]]), "")
        self.assertIn("off", listen.summary())
        self.assertFalse(self.dist.exists())

    def test_folders_reads_the_environment(self) -> None:
        import os
        old = {k: os.environ.get(k) for k in ("KJV_AUDIO_DIR", "KJV_TIMINGS_DIR")}
        try:
            os.environ.pop("KJV_TIMINGS_DIR", None)
            os.environ["KJV_AUDIO_DIR"] = str(self.audio)
            self.assertEqual(kl.folders(), (self.audio, self.audio / "timings"))
            os.environ["KJV_AUDIO_DIR"] = str(self.tmp / "missing")
            self.assertEqual(kl.folders(), (None, None))
            os.environ.pop("KJV_AUDIO_DIR")
            self.assertEqual(kl.folders(), (None, None))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_a_chapter_with_mp3_and_timings_gets_a_bar(self) -> None:
        listen = self.make()
        html = listen.chapter("JHN", "john", 1, [[1, JOHN_1_1]])
        self.assertIn('data-listen="/data/listen/kjv/john/1.json"', html)
        self.assertIn('data-audio="https://audio.example/kjv/JHN/1.abc123.mp3"', html)
        self.assertIn('data-dur="9.40"', html)
        self.assertIn("0:00 / 0:09", html)
        data = json.loads((self.dist / "data/listen/kjv/john/1.json").read_text())
        self.assertEqual(data["verses"][0]["w"][:2], [2.5, 2.9])
        self.assertEqual(listen.pending, [{"src": str(self.audio / "JHN" / "1.mp3"), "key": "kjv/JHN/1.abc123.mp3"}])

    def test_missing_mp3_or_timings_skips_the_chapter(self) -> None:
        listen = self.make()
        self.assertEqual(listen.chapter("JHN", "john", 2, [[1, "x"]]), "")   # mp3, no timings
        self.assertEqual(listen.chapter("JHN", "john", 3, [[1, "x"]]), "")   # timings, no mp3
        self.assertEqual(listen.chapter("JHN", "john", 1, None), "")         # no KJV text
        self.assertEqual(listen.pending, [])
        self.assertIn("skipped 1 without an mp3, 1 without timings", listen.summary())

    def test_unusable_timings_skip_the_chapter(self) -> None:
        (self.audio / "JHN" / "3.mp3").write_bytes(b"ID3")
        (self.audio / "timings" / "JHN" / "3.json").write_text("{broken")
        listen = self.make()
        self.assertEqual(listen.chapter("JHN", "john", 3, [[1, "x"]]), "")
        self.assertEqual(listen.skipped["no_verse_times"], 1)

    def test_deep_dive_bible_folders(self) -> None:
        # "<dir>/mp3/KJV read aloud/43 John/John 01.mp3", Psalms padded to 3 digits.
        dl = self.tmp / "ddb"
        root = dl / "mp3" / "KJV read aloud"
        for rel in ("43 John/John 01.mp3", "43 John/John 21.mp3", "19 Psalms/Psalm 119.mp3",
                    "19 Psalms/Psalm 001.mp3", "62 1 John/1 John 01.mp3", "65 Jude/Jude 01.mp3"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"ID3")
        (root / "README.txt").write_text("x")
        self.assertEqual(kl.find_mp3(dl, "JHN", 1), root / "43 John/John 01.mp3")
        self.assertEqual(kl.find_mp3(dl, "JHN", 21), root / "43 John/John 21.mp3")
        self.assertEqual(kl.find_mp3(dl, "PSA", 119), root / "19 Psalms/Psalm 119.mp3")
        self.assertEqual(kl.find_mp3(dl, "PSA", 1), root / "19 Psalms/Psalm 001.mp3")
        self.assertEqual(kl.find_mp3(dl, "1JN", 1), root / "62 1 John/1 John 01.mp3")  # not "43 John"
        self.assertEqual(kl.find_mp3(dl, "JUD", 1), root / "65 Jude/Jude 01.mp3")
        self.assertIsNone(kl.find_mp3(dl, "JHN", 2))
        self.assertIsNone(kl.find_mp3(dl, "GEN", 1))
        self.assertIsNone(kl.find_mp3(dl, "XYZ", 1))

    def test_book_order_matches_the_builder(self) -> None:
        src = (ROOT / "scripts" / "build_site.py").read_text(encoding="utf-8")
        block = re.search(r"USFM_ORDER = \((.*?)\)\.split\(\)", src, re.S).group(1)
        self.assertEqual(kl.USFM, "".join(re.findall(r'"([^"]*)"', block)).split())

    def test_pending_rows_append(self) -> None:
        listen = self.make()
        listen.chapter("JHN", "john", 1, [[1, JOHN_1_1]])
        pending = self.tmp / "out" / "audio-r2-pending.jsonl"
        pending.parent.mkdir()
        pending.write_text('{"src": "/x.mp3", "key": "site/x.1.mp3"}\n')
        self.assertEqual(listen.write_pending(pending), 1)
        lines = pending.read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[1])["key"], "kjv/JHN/1.abc123.mp3")

    def test_real_key_scheme(self) -> None:
        import audio_r2
        old = audio_r2.KEY_CACHE, audio_r2._KEY_CACHE
        audio_r2.KEY_CACHE, audio_r2._KEY_CACHE = self.tmp / "key-cache.json", None  # never the real cache
        try:
            listen = kl.Listen(self.dist, self.audio, self.audio / "timings", base="https://a.example")
            key = listen.key(self.audio / "JHN" / "1.mp3", "JHN", 1)
            self.assertRegex(key, r"^kjv/JHN/1\.[0-9a-f]{10}\.mp3$")
            audio_r2._save_key_cache()
        finally:
            audio_r2.KEY_CACHE, audio_r2._KEY_CACHE = old


class CopyAndGuardTest(unittest.TestCase):
    def test_credit_names_the_source_and_the_licence(self) -> None:
        c = kl.credit_html()
        self.assertIn("King James Version read aloud", c)
        self.assertIn("Larry Sanger", c)
        self.assertIn("(public domain)", c)

    def test_bar_is_keyboard_ready(self) -> None:
        html = kl.bar_html("/l.json", "https://a/x.mp3", 400.85)
        self.assertIn('<button class="rdl-play bx-listen-play" type="button">', html)
        self.assertIn('role="slider" tabindex="0"', html)
        self.assertIn("0:00 / 6:40", html)
        self.assertIn('class="bx-listen-rate" type="button"', html)

    def test_listen_script_plays_only_recorded_versions(self) -> None:
        js = (ROOT / "assets" / "bx-listen.js").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"\bSRC(?: = \{ |\.)(\w+)", js), ["kjv", "web"])
        self.assertIn('use(SRC[shown] ? shown : "kjv")', js)
        self.assertNotRegex(js, r"youversion|data-yv|niv|nasb|bolls", "the Listen bar touches no licensed text")
        self.assertIn("vt.textContent !== shipped[", js)  # a verse lights only while it is the recorded text

    def test_builder_feeds_only_the_kjv_and_web(self) -> None:
        src = (ROOT / "scripts" / "build_site.py").read_text(encoding="utf-8")
        calls = [part[:260] for part in src.split("listen.chapter(")[1:]]
        self.assertEqual(len(calls), 2)  # John 1 first, for the painted reader links, then every other chapter
        for call in calls:
            self.assertIn("kjv_books", call)
            self.assertIn("web_books", call)


class WebReadingTest(unittest.TestCase):
    """Our own World English Bible readings (data/listen-web)."""
    TEXT = [[1, "The third day,"], [2, "Jesus also \u201d"]]

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.good = {"size": 9, "audio": "a" * 64, "dur": 3.0,
                     "text": hashlib.sha256(json.dumps(self.TEXT, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest(),
                     "verses": [{"v": 1, "s": 0.1, "e": 1.5, "w": [0.1, 0.4, 0.9]}, {"v": 2, "s": 1.5, "e": 3.0, "w": [1.5, 2.0, 2.1]}]}

    def read(self, text=None, **change):
        (self.dir / "2.json").write_text(json.dumps({**self.good, **change}))
        return kl.web_reading(self.dir / "2.json", text or self.TEXT)

    def test_a_matching_record_loads_and_a_missing_one_is_none(self) -> None:
        self.assertEqual(self.read()["dur"], 3.0)
        self.assertIsNone(kl.web_reading(self.dir / "3.json", self.TEXT))

    def test_changed_text_or_times_stop_the_build(self) -> None:
        v = self.good["verses"]
        for text, change in ((
            [[1, "The third day."], self.TEXT[1]], {}), (None, {"verses": v[:1]}),
            (None, {"verses": [v[0], {**v[1], "w": [1.5, 2.0]}]}), (None, {"verses": [v[0], {**v[1], "w": [1.5, 1.2, 2.1]}]})):
            with self.assertRaises(AssertionError):
                self.read(text, **change)

    def test_the_bar_carries_both_recordings_and_credits(self) -> None:
        (self.dir / "john").mkdir()
        (self.dir / "john/2.json").write_text(json.dumps(self.good))
        listen = kl.Listen(self.dir / "dist", None, None, base="https://a", web_dir=self.dir)
        bar = kl.bar_html("/k.json", "https://a/k.mp3", 9, listen.web("JHN", "john", 2, self.TEXT))
        self.assertIn('data-audio="https://a/k.mp3"', bar)
        self.assertIn('data-web-audio="https://a/web/JHN/2.aaaaaaaaaa.mp3" data-web-dur="3.00"', bar)
        self.assertEqual(listen.pending, [{"key": "web/JHN/2.aaaaaaaaaa.mp3", "size": 9}])
        self.assertEqual(json.loads((self.dir / "dist/data/listen/web/john/2.json").read_text())["verses"], self.good["verses"])
        self.assertIn("Amazon Polly", kl.credit_html(bar))
        self.assertNotIn("Amazon Polly", kl.credit_html(kl.bar_html("/k.json", "k", 9)))
        self.assertEqual(listen.web("JHN", "john", 3, self.TEXT), "")

    def test_john_1_reuses_the_painted_readers_recording(self) -> None:
        text = json.loads(gzip.decompress((ROOT / "data/bibles/web.json.gz").read_bytes()))["books"]["John"]["1"]
        listen = kl.Listen(self.dir / "dist", None, None, base="https://a", web_dir=self.dir)
        audio = ROOT / "data/john-1/john1-web-spencer.mp3"
        digest = hashlib.sha256(audio.read_bytes()).hexdigest()[:10]
        self.assertIn(f'data-web-audio="https://a/web/JHN/1.{digest}.mp3"', listen.web("JHN", "john", 1, text))
        self.assertEqual(listen.pending, [])  # john_page already lists it for R2

    def test_every_shipped_record_matches_the_web_text(self) -> None:
        from build_site import BIBLE_PUBLIC, slugify
        books = json.loads(gzip.decompress((ROOT / "data/bibles/web.json.gz").read_bytes()))["books"]
        by_slug = {slugify(BIBLE_PUBLIC.get(b, b)): chapters for b, chapters in books.items()}
        paths = sorted(p for p in kl.WEB_DATA.rglob("*") if p.is_file())
        self.assertTrue(paths)
        for path in paths:
            rel = path.relative_to(kl.WEB_DATA).as_posix()
            with self.subTest(rel):  # a folder or chapter the site has no page for fails here
                self.assertRegex(rel, r"^[a-z0-9-]+/[1-9]\d*\.json$")
                self.assertTrue(kl.web_reading(path, by_slug[path.parent.name][path.stem]))


if __name__ == "__main__":
    unittest.main()
