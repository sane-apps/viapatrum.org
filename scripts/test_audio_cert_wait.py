"""Offline regression tests for the audiobook certification wait."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import build_audio as a


def refusal(book, result="held", age=0):
    return {"count": 9, "at": time.time() - age,
            "error": f"BLOCKED: {book} is not certified; no audio. queue result is '{result}', not 'certified'"}


class CertificationWait(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.works = root / "dist/works"
        self.works.mkdir(parents=True)
        scope = patch.multiple(a, ROOT=root, BOOKS=root / "books", OUT=root / "audio",
                               QUEUE=root / "queue.json", _RUN={"done": set()},
                               book_for_site=lambda slug: slug.removeprefix("alias-"),
                               _work_words=lambda slug: (500 if slug == "long" else 80, False),
                               _start_here_books=set, unmapped_sites=list,
                               _ship_drift=lambda: 0, _revoice_on=lambda: False)
        scope.start()
        self.addCleanup(scope.stop)
        self.scan = {"old_voice": [], "ready": [], "counts": dict(stale_current_voice=0,
                     stale_old_voice=0, page_not_english=0, scan_errors=0)}
        self.book = "tiny"
        (self.works / "alias-tiny").mkdir()
        self.failure = {"book:tiny": refusal("tiny", age=8 * 86400)}
        a._save_failures(self.failure)

    def queue(self, **rows):
        a.QUEUE.write_text(json.dumps({k: {"result": v} for k, v in rows.items()}))

    def candidates(self):
        return a._book_candidates(a._queue_tiers(), a._load_failures())[0]

    def test_held_crashed_missing_and_corrupt_queue(self):
        for result in ("held", "crash", "running", "checked"):
            self.queue(tiny=result, **{"alias-tiny": "certified"})
            self.assertEqual(self.candidates(), [])
        a.QUEUE.write_text("{")
        self.assertEqual(self.candidates(), [])
        a.QUEUE.unlink()
        self.assertEqual(self.candidates(), [])

    def test_keeps_evidence_without_inflating_backlog(self):
        self.queue(tiny="crash")
        before = a._failures_path().read_bytes()
        report = a.write_reports(self.scan)
        self.assertEqual(report["waiting"]["certification"], 1)
        self.assertEqual(report["waiting_for_certification"], ["book:tiny"])
        self.assertEqual(report["backlog"], 0)
        self.assertEqual(report["counts"]["failures"], 0)
        self.assertEqual(report["retrying"], [])
        self.assertEqual(a._failures_path().read_bytes(), before)

    def test_recovery_still_requires_real_gate(self):
        a._save_failures({"book:tiny": refusal("tiny", "crash")})
        self.queue(tiny="certified")
        self.assertEqual(self.candidates(), [(0, 80, "tiny")])
        with patch.dict(a.os.environ, KOKORO_ENGINE="local"), patch.object(
                a, "_require_certified", side_effect=SystemExit("receipt missing")) as gate:
            with self.assertRaisesRegex(SystemExit, "receipt missing"):
                a._next_item()
            gate.assert_called_once_with("tiny")
        self.assertTrue(a._failures_path().is_file())
        self.assertFalse((a.OUT / "tiny").exists())
        a._RUN["done"].add("book:tiny")
        self.assertEqual(self.candidates(), [])

    def test_long_works_need_local_route_matching_receipt_and_no_hold(self):
        import hashlib
        self.queue(tiny="certified")
        receipt = a.BOOKS / "tiny/reviews/work_receipt.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_bytes(b"reviewed")
        a.OUT.mkdir(exist_ok=True)
        route = a.OUT / "local-long-work.json"
        row = dict(words=25943, receipt=hashlib.sha256(receipt.read_bytes()).hexdigest(),
                   colab_unavailable="no attached runtime")
        with patch.object(a, "_work_words", return_value=(25943, False)), patch.dict(
                a.os.environ, KOKORO_ENGINE="sane-local"):
            self.assertEqual(self.candidates(), [])
            route.write_text(json.dumps({"tiny": row}))
            self.assertEqual(self.candidates(), [(0, 25943, "tiny")])
            with patch.dict(a.os.environ, KOKORO_ENGINE="cf-worker"):
                self.assertEqual(self.candidates(), [])
            with patch.object(a, "_held_works", return_value={"tiny": "hold"}):
                self.assertEqual(self.candidates(), [])
            self.queue(tiny="held")
            self.assertEqual(self.candidates(), [])
            self.queue(tiny="certified")
            receipt.write_text("changed")
            self.assertEqual(self.candidates(), [])

    def test_ready_book_not_starved(self):
        (self.works / "long").mkdir()
        self.queue(tiny="held", long="certified")
        self.assertEqual(self.candidates(), [(0, 500, "long")])
        with patch.dict(a.os.environ, KOKORO_ENGINE="local"), patch.object(a, "render_book") as render:
            self.assertEqual(a._next_item(), "book")
            render.assert_called_once_with("long")

    def test_other_failures_still_respect_cooldown(self):
        self.queue(tiny="certified")
        for error in ("decoder failed", refusal("other")["error"],
                      "BLOCKED: tiny is not certified; no audio. receipt missing"):
            a._save_failures({"book:tiny": dict(refusal("tiny"), error=error)})
            self.assertEqual(self.candidates(), [])
            report = a.write_reports(self.scan)
            self.assertEqual(report["failing"], ["book:tiny"])
            self.assertEqual(report["waiting"]["certification"], 0)

    def test_five_waiting_books_and_one_certified_transition(self):
        names = ["tiny", "b", "c", "d", "e"]
        for book in names[1:]:
            (self.works / book).mkdir()
        rows = {book: ("crash" if n < 2 else "held") for n, book in enumerate(names)}
        entries = {"book:" + book: refusal(book, result, 8 * 86400) for book, result in rows.items()}
        a._save_failures(entries)
        self.queue(**rows)
        self.assertEqual(a.write_reports(self.scan)["waiting"]["certification"], 5)
        self.assertEqual(a._load_failures(), entries)
        self.queue(**dict(rows, b="certified"))
        report = a.write_reports(self.scan)
        self.assertEqual(report["backlog"], 1)
        self.assertEqual(report["waiting"]["certification"], 4)
        self.assertEqual(report["retrying"], ["book:b"])
        self.assertEqual(a._load_failures(), entries)
        self.assertEqual(self.candidates(), [(0, 80, "b")])

    def test_batch_checks_before_submission(self):
        fake = Mock()
        group = dict(key="book:tiny", work="tiny", fresh=True, files=[Path("passage")])
        with patch.dict(a.sys.modules, cf_tts=fake), patch.object(
                a, "_require_certified", side_effect=SystemExit("gate refused")) as gate, patch.object(
                a, "_record_failure") as fail:
            self.assertEqual(a._narrate_batch([group]), 0)
            gate.assert_called_once_with("tiny")
            fake.submit_passage.assert_not_called()
            fail.assert_called_once_with("book:tiny", "gate refused")

    def test_success_and_unpublication_still_prune(self):
        self.queue(tiny="held")
        (a.OUT / "tiny").mkdir()
        (a.OUT / "tiny/manifest.json").write_text("{}")
        self.assertEqual(a._prune_failures(self.failure), {})
        (self.works / "alias-tiny").rmdir()
        self.assertEqual(a._prune_failures(self.failure), {})


if __name__ == "__main__":
    unittest.main()
