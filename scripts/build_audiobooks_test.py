"""Read-only planning and per-title audiobook assembly regressions."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_audiobooks as ab


class SharedVerse(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dist = Path(tmp.name)
        self.app = self.dist / "app" / "v1"
        self.rows = [{"t": "The same opening verse.", "s": 0, "e": 2}]
        self.passages = {stem: {"r2_key": "narration/sermons/" + stem + ".mp3",
                                "voice": "one", "sentences": self.rows}
                         for stem in ("a", "b")}
        self.options = [("a", 0, 0), ("b", 0, 0)]
        self.sources = {}
        works = []
        for slug, stem in (("first", "a"), ("second", "b")):
            works.append({"slug": slug, "audio": True})
            self.sources[slug] = {"book": "sermons", "stems": [stem + ".json"]}
            self.put(self.app / "works" / (slug + ".json"), {"sections": [{"id": "1"}]})
            self.put(self.dist / "works" / slug / "1/index.html", "text")
            self.point(slug, stem)
        self.put(self.app / "catalog.json", {"works": works})

    def put(self, path, obj):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj))

    def point(self, slug, stem):
        self.put(self.dist / "assets" / "audio" / slug / "1.json", {
            "audio": ab.AUDIO_PUBLIC + "/" + self.passages[stem]["r2_key"],
            "sentences": self.rows})

    def plans(self, sec="1"):
        self.put(self.dist / "data/work-sources.json", {"works": self.sources})
        with patch.object(ab, "pending_sources", return_value={}), \
             patch.object(ab, "candidate_books", return_value=["sermons"]), \
             patch.object(ab.ia, "_cached_plain", return_value=self.rows[0]["t"]), \
             patch.object(ab, "book_data", return_value=(self.passages, {sec: self.options})):
            return ab.plan_all(self.app)

    def test_unique_mapped_verse_in_both_discourses(self):
        for sec in ("1", "other-id"):  # id match and text-first fallback
            with self.subTest(sec=sec):
                plans, stats = self.plans(sec)
                self.assertEqual([[c["stem"] for c in p["chapters"]] for p in plans], [["a"], ["b"]])
                self.assertEqual(stats["dropped_shared"], 0)

    def test_duplicate_window_still_dropped(self):
        self.sources["second"]["stems"] = ["a"]
        self.point("second", "a")
        plans, stats = self.plans()
        self.assertEqual([p["narrated"] for p in plans], [0, 0])
        self.assertEqual(stats["dropped_shared"], 2)

    def test_mapped_but_stale_sidecar_cannot_select_narration(self):
        self.point("second", "a")
        self.assertEqual(self.plans()[0][1]["narrated"], 0)
        self.point("second", "b")
        self.passages["b"]["sentences"] = [dict(self.rows[0], e=3)]
        self.assertEqual(self.plans()[0][1]["narrated"], 0)

    def test_missing_timing_file_or_wrong_source_never_resolves_collision(self):
        (self.dist / "assets/audio/second/1.json").unlink()
        self.assertEqual(self.plans()[0][1]["narrated"], 0)
        self.point("second", "b")
        self.sources["second"]["stems"] = ["unrelated"]
        self.assertEqual(self.plans()[0][1]["narrated"], 0)

    def test_stale_words_do_not_pass(self):
        self.rows[0]["t"] = "Updated words."
        self.assertEqual([p["narrated"] for p in self.plans()[0]], [0, 0])


class NarrowRun(unittest.TestCase):
    def test_plan_does_not_take_lock_or_touch_scratch(self):
        with TemporaryDirectory() as tmp, patch.object(ab.ba, "_ship_busy", return_value=False), \
                patch.object(ab, "take_lock") as lock, patch.object(ab.shutil, "rmtree") as clean, \
                patch.object(ab, "plan_all", return_value=([], {"dropped_shared": 0})), \
                patch.object(ab.os, "nice"), patch.object(ab, "log"):
            self.assertEqual(ab.main(["--out", tmp + "/audio", "--app-dir", tmp, "--plan"]), 0)
            lock.assert_not_called()
            clean.assert_not_called()

    def test_targeted_build_preserves_unrelated_failures_and_covers(self):
        with TemporaryDirectory() as tmp, patch.object(ab.ba, "_ship_busy", return_value=False), \
                patch.object(ab, "take_lock"), patch.object(ab.shutil, "rmtree"), \
                patch.object(ab, "plan_all", return_value=([], {"dropped_shared": 0})), \
                patch.object(ab.os, "nice"), patch.object(ab, "log"), \
                patch.object(ab, "cover_for") as cover:
            path = Path(tmp) / "manifest-audio.json"
            old = {"failed": {"untouched": "failed verification"},
                   "works": {"untouched": {"file": "audio/x.m4b", "bytes": 1, "duration_s": 2}}}
            path.write_text(json.dumps(old))
            ab.main(["--out", tmp + "/audio", "--app-dir", tmp, "--only", "other"])
            self.assertEqual(json.loads(path.read_text())["failed"], old["failed"])
            cover.assert_not_called()


if __name__ == "__main__":
    unittest.main()
