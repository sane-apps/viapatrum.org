#!/usr/bin/env python3
"""Known-answer tests for adopt_recording.py. No network: the R2 upload is a stand-in.
Needs ffmpeg/ffprobe. Run with the Kokoro venv python, like the other audio tests."""
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import adopt_recording as A  # noqa: E402

NOTE = ["This is a listening version of John Wesley's sermon, Test.", "It is the sermon as printed.",
        "Rendered in modern English."]
BODY = ["God is love.", "We love because He first loved us.", "Abide in Him."]


def tone(path: Path, seconds: float) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "sine=frequency=220:duration=%s" % seconds, "-ac", "1", "-b:a", "64k", str(path)],
                   check=True, stdin=subprocess.DEVNULL)


class AdoptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.books, self.out = self.tmp / "books", self.tmp / "outputs" / "audio"
        self.saved = (A.ba.BOOKS, A.ba.OUT, A.audio_r2.sync)
        A.ba.BOOKS, A.ba.OUT = self.books, self.out
        self.synced = []
        self.sync_rc = 0

        def fake_sync(pending):
            self.synced.append([json.loads(x) for x in Path(pending).read_text().splitlines()])
            return self.sync_rc
        A.audio_r2.sync = fake_sync
        import os
        os.environ["AUDIO_PARTIAL_DIR"] = str(self.tmp / "partial")

    def tearDown(self):
        A.ba.BOOKS, A.ba.OUT, A.audio_r2.sync = self.saved

    def book(self, work, stem, paras):
        d = self.books / work / "translations"
        d.mkdir(parents=True, exist_ok=True)
        (d / (stem + ".json")).write_text(json.dumps([{"section": "1", "english": paras}]))

    def package(self, name, texts, seconds=3.0, shift=0.0):
        d = self.tmp / "pkg" / name
        d.mkdir(parents=True)
        tone(d / (name + ".mp3"), seconds)
        step = seconds / len(texts)
        rows = [{"t": t, "s": round(i * step + (0.35 if i else 0.0), 3), "e": round((i + 1) * step + shift, 3),
                 "section": 1} for i, t in enumerate(texts)]
        rows[-1]["e"] = round(seconds + shift, 3)
        (d / "site_audio_manifest.json").write_text(json.dumps({"slug": name, "voice": "am_michael",
                                                                "engine": "kokoro-onnx-fp32", "sentences": rows}))
        return d

    def live(self, work, passages, voice="aura-2-orion"):
        d = self.out / work
        d.mkdir(parents=True, exist_ok=True)
        (d / "manifest.json").write_text(json.dumps({"work": work, "voice": voice, "quote_voice": "arcas",
                                                     "sites": ["site-a"], "passages": passages}))

    def run_tool(self, work, pkgs, dry=False):
        a = types.SimpleNamespace(work=work, package=[str(p) for p in pkgs], voice="am_michael",
                                  engine="kokoro-onnx-fp32", backup_dir=str(self.tmp / "backup"), dry_run=dry)
        return A.run(a)

    def manifest(self, work):
        return json.loads((self.out / work / "manifest.json").read_text())

    def test_exact_match_replaces_the_passage_after_upload(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.live("w", {"p1_english": {"voice": "aura-2-orion", "sentences": [{"t": t, "s": 0, "e": 1} for t in BODY]}})
        pkg = self.package("w-pkg", BODY)
        got = self.run_tool("w", [pkg])
        m = self.manifest("w")
        p = m["passages"]["p1_english"]
        self.assertEqual(got["matched"], 1)
        self.assertEqual(m["voice"], "am_michael")
        self.assertEqual(m["sites"], ["site-a"])                   # the ship's label is kept
        self.assertEqual([r["t"] for r in p["sentences"]], BODY)
        self.assertTrue(p["r2_key"].startswith("narration/w/p1_english.") and p["audio"].endswith(p["r2_key"]))
        self.assertEqual(self.synced[0][0]["src"], str(pkg / "w-pkg.mp3"))
        self.assertTrue(list((self.tmp / "backup" / "w").glob("manifest.before-*.json")))

    def test_listening_note_gets_silent_rows_and_spoken_timings_are_untouched(self):
        self.book("ws", "sermon_01_english", [" ".join(NOTE), " ".join(BODY)])
        self.live("ws", {})
        pkg = self.package("sermon-pkg", BODY)
        self.run_tool("ws", [pkg])
        rows = self.manifest("ws")["passages"]["sermon_01_english"]["sentences"]
        want = json.loads((pkg / "site_audio_manifest.json").read_text())["sentences"]
        self.assertEqual([r["t"] for r in rows], NOTE + BODY)        # sentence numbers line up with the book
        self.assertEqual([(r["s"], r["e"]) for r in rows[:3]], [(0.0, 0.0)] * 3)
        self.assertEqual([(r["s"], r["e"]) for r in rows[3:]], [(w["s"], w["e"]) for w in want])

    def test_changed_text_is_refused_and_nothing_changes(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.live("w", {"p1_english": {"voice": "aura-2-orion", "sentences": []}})
        before = (self.out / "w" / "manifest.json").read_text()
        pkg = self.package("w-pkg", ["God is love.", "We love because He loved us first.", "Abide in Him."])
        with self.assertRaises(A.Stop):
            self.run_tool("w", [pkg])
        self.assertEqual((self.out / "w" / "manifest.json").read_text(), before)
        self.assertEqual(self.synced, [])

    def test_other_leading_text_is_not_taken_for_the_note(self):
        self.book("w", "p1_english", ["An extra opening line. " + " ".join(BODY)])
        self.live("w", {})
        with self.assertRaises(A.Stop):
            self.run_tool("w", [self.package("w-pkg", BODY)])

    def test_failed_upload_leaves_the_manifest(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.live("w", {"p1_english": {"voice": "aura-2-orion", "sentences": []}})
        before = (self.out / "w" / "manifest.json").read_text()
        self.sync_rc = 2
        with self.assertRaises(A.Stop):
            self.run_tool("w", [self.package("w-pkg", BODY)])
        self.assertEqual((self.out / "w" / "manifest.json").read_text(), before)

    def test_timings_longer_than_the_mp3_are_refused(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.live("w", {})
        with self.assertRaises(A.Stop):
            self.run_tool("w", [self.package("w-pkg", BODY, shift=2.0)])

    def test_wrong_sha256_file_is_refused(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.live("w", {})
        pkg = self.package("w-pkg", BODY)
        (pkg / "w-pkg.mp3.sha256").write_text("0" * 64 + "  w-pkg.mp3\n")
        with self.assertRaises(A.Stop):
            self.run_tool("w", [pkg])

    def test_partial_swap_keeps_other_passages_and_the_work_voice(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.book("w", "p2_english", ["Another passage here."])
        old2 = {"voice": "aura-2-orion", "sentences": [{"t": "Another passage here.", "s": 0, "e": 1}]}
        self.live("w", {"p1_english": {"voice": "aura-2-orion", "sentences": []}, "p2_english": old2})
        old_mp3 = self.out / "w" / "p1_english.mp3"
        old_mp3.write_bytes(b"old")
        self.run_tool("w", [self.package("w-pkg", BODY)])
        m = self.manifest("w")
        self.assertEqual(m["passages"]["p2_english"], old2)
        self.assertEqual(m["voice"], "aura-2-orion")                 # not every passage is the new voice yet
        self.assertFalse(old_mp3.exists())                           # a stale local copy never shadows the new one
        self.assertTrue((self.tmp / "backup" / "w" / "p1_english.mp3").is_file())

    def test_dry_run_uploads_and_writes_nothing(self):
        self.book("w", "p1_english", [" ".join(BODY)])
        self.live("w", {})
        before = (self.out / "w" / "manifest.json").read_text()
        got = self.run_tool("w", [self.package("w-pkg", BODY)], dry=True)
        self.assertTrue(got["dry_run"])
        self.assertEqual(self.synced, [])
        self.assertEqual((self.out / "w" / "manifest.json").read_text(), before)


if __name__ == "__main__":
    unittest.main()
