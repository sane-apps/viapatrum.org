#!/usr/bin/env python3
"""Narration drain: failures, deferral, batching, work-sources map, reports
(audit 2026-10-06, audio-pipeline-05/07/08/09/10). No network: cf_tts is mocked.

Run: python3 scripts/build_audio_drain_test.py
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_audio as B
import cf_tts
import sys as _sys  # noqa: E402
_sys.path.insert(0, os.path.expanduser("~/SaneApps/clients/translations/scripts"))
import spend_guard as _spend_guard  # noqa: E402
# Offline: the gate itself is tested in test_spend_gate.py.
_spend_guard.reserve = lambda caller, usd, now=None: (True, "test stub")

B._gate_dir_on_path()
import certification_gate as gate  # noqa: E402

REAL_VOICE_NAME = B._voice_name  # before any test patches it


def _book(books: Path, name: str, files: dict) -> None:
    tr = books / name / "translations"
    tr.mkdir(parents=True, exist_ok=True)
    for stem, sentences in files.items():
        (tr / (stem + ".json")).write_text(json.dumps(
            [{"section": "1", "english": [" ".join(sentences)]}]))


class Env:
    """A temp site root, book store and audio folder with the module patched."""

    def __init__(self, engine: str = ""):
        self.engine = engine

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        t = Path(self._tmp.name)
        self.root, self.books, self.out = t / "site", t / "books", t / "site" / "outputs" / "audio"
        (self.root / "dist" / "works").mkdir(parents=True)
        self.books.mkdir()
        self.out.mkdir(parents=True)
        lock = self.root / "lock"
        self.patches = [
            mock.patch.object(gate, "BLOCK_LOG", t / "blocks.jsonl"),
            mock.patch.object(gate, "TRANSLATIONS", t),
            mock.patch.object(B, "ROOT", self.root),
            mock.patch.object(B, "BOOKS", self.books),
            mock.patch.object(B, "OUT", self.out),
            mock.patch.object(B, "QUEUE", t / "queue.json"),
            mock.patch.object(B, "_SLUGS", None),
            mock.patch.object(B, "_pressure_level", lambda: 0),
            mock.patch.object(B, "_memory_heat", lambda: 0),
            mock.patch.object(B, "_ship_busy", lambda: False),
            mock.patch.object(B, "_audit", lambda *a: None),
            mock.patch.object(B, "_voice_name", lambda: "aura-2-orion"),
            mock.patch.object(B, "_hold_next_lock", lambda: os.open(str(lock), os.O_CREAT | os.O_RDWR)),
            mock.patch.dict(os.environ, {"KOKORO_ENGINE": self.engine, "CF_TTS_QUOTE_VOICE": "", "DRAIN_NEW_WORKS_CLOUD": "1"}),
            mock.patch.object(cf_tts, "require_llm_receipt", lambda *a, **k: True),
        ]
        if self.engine == "cf-worker":
            # These tests exercise the simulated worker after approval. Only
            # fixture books qualify. Never consult or log to the live queue.
            def fixture_status(slug):
                ok = (self.books / slug / "translations").is_dir()
                return (True, []) if ok else (False, ["missing fixture book"])
            self.patches.append(mock.patch.object(gate, "check_certified", fixture_status))
        for p in self.patches:
            p.start()
        return self

    def publish(self, slug: str) -> None:
        (self.root / "dist" / "works" / slug).mkdir(parents=True, exist_ok=True)

    def __exit__(self, *exc):
        for p in reversed(self.patches):
            p.stop()
        self._tmp.cleanup()


class ShipProbeTests(unittest.TestCase):
    def test_concurrent_shelf_checks_do_not_look_like_a_ship(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(B, 'ROOT', Path(tmp)):
            lock = Path(tmp) / 'outputs' / 'ship.lock'
            lock.parent.mkdir()
            self.assertFalse(B._ship_busy())
            with lock.open('w') as other:
                # An overlapping read-only check by another encoder.
                fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
                self.assertFalse(B._ship_busy())
                # The actual deployment takes an exclusive lock.
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertTrue(B._ship_busy())
            self.assertFalse(B._ship_busy())


class DrainFailureTests(unittest.TestCase):

    def test_raising_item_is_set_aside_and_next_runs(self):
        with Env() as env:
            for name, n in (("a-book", 10), ("b-book", 12)):
                _book(env.books, name, {name + "_english": ["Word %d here." % i for i in range(n)]})
                env.publish(name)
            calls = []

            def render_book(work):
                calls.append(work)
                if work == "a-book":
                    raise RuntimeError("narrator job jX failed: boom")

            with mock.patch.object(B, "render_book", render_book), \
                 mock.patch.object(B, "_work_words", lambda w: (100 if w == "a-book" else 200, False)):
                # A failed item makes the run exit 1 (launchd shows it), after the rest ran.
                self.assertEqual(B.drain(budget_s=60), 1)
                self.assertEqual(calls, ["a-book", "b-book"], "the failing book must not block the next one")
                fails = json.loads((env.out / ".failures.json").read_text())
                self.assertEqual(fails["book:a-book"]["count"], 1)
                self.assertIn("boom", fails["book:a-book"]["error"])
                # A second run fails it again: now it is set aside for 6 h.
                calls.clear()
                B.drain(budget_s=60)
                self.assertEqual(calls, ["a-book", "b-book"])
                fails = json.loads((env.out / ".failures.json").read_text())
                self.assertEqual(fails["book:a-book"]["count"], 2)
                calls.clear()
                B.drain(budget_s=60)
                self.assertEqual(calls, ["b-book"], "set aside after 2 failures")
                status = json.loads((env.out / "drain-status.json").read_text())
                self.assertEqual(status["counts"]["failures"], 1)
                self.assertIn("book:a-book", status["failing"])
                # After 6 h it is tried again.
                fails["book:a-book"]["at"] -= B.FAIL_SKIP_S + 1
                (env.out / ".failures.json").write_text(json.dumps(fails))
                calls.clear()
                B.drain(budget_s=60)
                self.assertEqual(calls, ["a-book", "b-book"])

    def test_system_exit_inside_an_item_is_caught(self):
        with Env() as env:
            _book(env.books, "c-book", {"c_english": ["One."] * 50})
            env.publish("c-book")

            def render_book(work):
                raise SystemExit("no English passages for %s" % work)

            with mock.patch.object(B, "render_book", render_book):
                self.assertEqual(B.drain(budget_s=60), 1)
            self.assertIn("book:c-book", json.loads((env.out / ".failures.json").read_text()))

    def test_success_clears_an_old_failure(self):
        with Env() as env:
            _book(env.books, "d-book", {"d_english": ["One."] * 50})
            env.publish("d-book")
            (env.out / ".failures.json").write_text(json.dumps(
                {"book:d-book": {"count": 1, "at": 0, "error": "x"}}))
            with mock.patch.object(B, "render_book", lambda w: None):
                B.drain(budget_s=60)
            self.assertEqual(json.loads((env.out / ".failures.json").read_text()), {})


class NarrationBudgetTests(unittest.TestCase):
    """Owner 9 Nov 2026: cost before speed. NARRATION_USD_PER_DAY stops the drain once today's spend reaches it."""

    def test_spend_is_counted_and_the_drain_stops_at_the_cap(self):
        with Env() as env, mock.patch.dict(os.environ, {"NARRATION_USD_PER_DAY": "0.05"}):
            for name in ("a-book", "b-book", "c-book"):
                _book(env.books, name, {name + "_english": ["Word %d here." % i for i in range(10)]})
                env.publish(name)
            calls = []

            def render_book(work):  # each book "speaks" 1,000 characters = $0.03
                calls.append(work)
                B._RUN["spoken_chars"] = B._RUN.get("spoken_chars", 0) + 1000

            words = mock.patch.object(B, "_work_words", lambda w: (100, False))
            with mock.patch.object(B, "render_book", render_book), words:
                self.assertEqual(B.drain(budget_s=60), 0)
            self.assertEqual(len(calls), 2, "stops before the third book once $0.06 >= $0.05")
            self.assertAlmostEqual(B._narration_spent(), 0.06, places=4)
            calls.clear()
            with mock.patch.object(B, "render_book", render_book), mock.patch.object(B, "_work_words", lambda w: (100, False)):
                B.drain(budget_s=60)
            self.assertEqual(calls, [], "nothing more today")

    def test_no_cap_set_means_no_stop(self):
        with Env() as env, mock.patch.dict(os.environ, {"NARRATION_USD_PER_DAY": ""}):
            for name in ("a-book", "b-book"):
                _book(env.books, name, {name + "_english": ["Word %d here." % i for i in range(10)]})
                env.publish(name)
            calls = []
            with mock.patch.object(B, "render_book", lambda w: calls.append(w)), \
                 mock.patch.object(B, "_work_words", lambda w: (100, False)):
                B.drain(budget_s=60)
            self.assertEqual(len(calls), 2)


class DrainExitTests(unittest.TestCase):
    """P7 2026-10-06: the drain waits for a ship and says when it did not run clean."""

    def test_clean_run_exits_0(self):
        with Env() as env:
            _book(env.books, "d-book", {"d_english": ["One."] * 5})
            env.publish("d-book")
            with mock.patch.object(B, "render_book", lambda w: None):
                self.assertEqual(B.drain(budget_s=60), 0)

    def test_busy_lock_exits_75(self):
        with Env(), mock.patch.object(B, "_hold_next_lock", lambda: None):
            self.assertEqual(B.drain(budget_s=60), B.DRAIN_BUSY)
            self.assertEqual(B.DRAIN_BUSY, 75)

    def test_cloudflare_drain_waits_for_a_ship_even_with_pages_built(self):
        with Env("cf-worker") as env:
            _book(env.books, "a", {"a1_english": ["A one."]})
            env.publish("a")  # dist/works exists: the old exception skipped the wait
            said, naps = [], []
            with mock.patch.object(B, "_ship_busy", lambda: True), \
                 mock.patch.object(B, "_next_item", side_effect=AssertionError("narrated during a ship")), \
                 mock.patch.object(B, "_say", lambda m, err=False: said.append(m)), \
                 mock.patch("time.sleep", lambda s: naps.append(s)), \
                 mock.patch("time.time", side_effect=[0, 0, 61, 61, 61, 61]):
                self.assertEqual(B.drain(budget_s=60), 0)
            self.assertTrue(any("waiting" in m and "ship True" in m for m in said), said)
            self.assertEqual(naps, [60])


class DeferralTests(unittest.TestCase):

    def setUp(self):
        # dummy work "w" is not in the certification queue; the gate has its own tests
        p = mock.patch.object(B, "_require_certified", lambda work: None)
        p.start()
        self.addCleanup(p.stop)

    def test_uncertified_work_is_refused(self):
        with self.assertRaises(SystemExit) as cm:
            mock.patch.stopall()
            with Env():
                B._require_certified("definitely-not-a-real-work")
        self.assertIn("not certified", str(cm.exception))

    def test_render_stems_returns_75_when_deferred(self):
        with Env():
            with mock.patch.object(B, "_ship_busy", lambda: True):
                self.assertEqual(B.render_stems("w", ["w_english"]), 75)
            with mock.patch.object(B, "_hold_next_lock", lambda: None):
                self.assertEqual(B.render_stems("w", ["w_english"]), 75)

    def test_render_next_returns_75_when_deferred(self):
        with Env():
            with mock.patch.object(B, "_pressure_level", lambda: 2):
                self.assertEqual(B.render_next(), 75)
            with mock.patch.object(B, "_ship_busy", lambda: True):
                self.assertEqual(B.render_next(), 75)

    def test_main_passes_75_through(self):
        with Env():
            with mock.patch.object(B, "_ship_busy", lambda: True):
                self.assertEqual(B.main(["build_audio.py", "--stems", "w", "w_english"]), 75)


class FakeWorker:
    """Stands in for the narrator Worker's R2 results/errors."""

    def __init__(self, fail_stems=(), submit_fail=()):
        self.fail_stems, self.submit_fail = set(fail_stems), set(submit_fail)
        self.submitted, self.polls = [], 0

    def submit(self, work, stem, sentences, voice, quote_voice):
        if stem in self.submit_fail:
            raise RuntimeError("cf PUT: HTTP 500")
        self.submitted.append(stem)
        return {"id": "j" + stem, "n": len(sentences), "stem": stem}

    def collect(self, handles, sleep=None):
        # Results arrive out of order, all after one shared wait.
        self.polls += 1
        for h in reversed(handles):
            if h["stem"] in self.fail_stems:
                yield h, RuntimeError("narrator job %s failed: Aura 500" % h["id"])
            else:
                yield h, {"key": "narration/x/%s.mp3" % h["stem"], "bytes": 10, "units": h["n"],
                          "spoken": h["n"], "sentences": [{"s": i, "e": i + 1} for i in range(h["n"])]}


class BatchTests(unittest.TestCase):

    def _run(self, env, worker, new_works=True):
        flag = {"DRAIN_NEW_WORKS_CLOUD": "1" if new_works else ""}
        with mock.patch.object(cf_tts, "submit_passage", worker.submit), \
             mock.patch.object(cf_tts, "collect_passages", worker.collect), \
             mock.patch.dict(os.environ, flag):
            return B.drain(budget_s=60)

    def test_cloud_drain_starts_no_new_work_by_default(self):
        # Owner 9 Nov 2026: "Kokoro for all new work." Without the override the cloud drain reads no new book.
        with Env("cf-worker") as env:
            _book(env.books, "fresh", {"f1_english": ["New one."]})
            env.publish("fresh")
            worker = FakeWorker()
            with mock.patch.object(B, "_work_words", lambda w: (100, False)):
                self._run(env, worker, new_works=False)
            self.assertEqual(worker.submitted, [])
            self.assertFalse((env.out / "fresh" / "manifest.json").exists())

    def test_new_books_go_out_together_and_a_failed_passage_spares_the_rest(self):
        with Env("cf-worker") as env:
            _book(env.books, "good", {"g1_english": ["A one.", "A two."], "g2_english": ["B one."]})
            _book(env.books, "bad", {"b1_english": ["C one."], "b2_english": ["D one."]})
            for name in ("good", "bad"):
                env.publish(name)
            worker = FakeWorker(fail_stems={"b2_english"})
            with mock.patch.object(B, "_work_words", lambda w: (100, False)):
                self._run(env, worker)
            self.assertEqual(sorted(worker.submitted), ["b1_english", "b2_english", "g1_english", "g2_english"])
            self.assertEqual(worker.polls, 1, "all passages collected in one loop")
            good = json.loads((env.out / "good" / "manifest.json").read_text())
            self.assertEqual(sorted(good["passages"]), ["g1_english", "g2_english"])
            self.assertEqual([s["t"] for s in good["passages"]["g1_english"]["sentences"]], ["A one.", "A two."])
            self.assertFalse((env.out / "bad" / "manifest.json").exists(), "half a book is not published")
            self.assertEqual(json.loads((env.out / ".failures.json").read_text())["book:bad"]["count"], 1)
            self.assertEqual(list(env.out.glob("*/manifest.json.tmp*")), [])

    def test_batch_size_caps_passages_per_round(self):
        with Env("cf-worker") as env:
            for i in range(3):
                _book(env.books, "w%d" % i, {"w%d_english" % i: ["One."]})
                env.publish("w%d" % i)
            worker = FakeWorker()
            with mock.patch.object(B, "NARRATOR_BATCH", 2), \
                 mock.patch.object(B, "_work_words", lambda w: (100, False)):
                self._run(env, worker)
            self.assertEqual(worker.polls, 2)
            self.assertEqual(len(list(env.out.glob("*/manifest.json"))), 3)

    def test_stale_files_merge_into_the_existing_manifest(self):
        with Env("cf-worker") as env:
            _book(env.books, "s", {"s1_english": ["New text."], "s2_english": ["Kept."]})
            env.publish("s")
            (env.out / "s").mkdir()
            (env.out / "s" / "manifest.json").write_text(json.dumps({
                "work": "s", "voice": "aura-2-orion",
                "passages": {"s1_english": {"sentences": [{"t": "Old text.", "s": 0, "e": 1}]},
                             "s2_english": {"sentences": [{"t": "Kept.", "s": 0, "e": 1}]}}}))
            worker = FakeWorker()
            stale = {"s": ["s1_english"]}
            with mock.patch.object(B, "stale_stems", lambda w: stale.pop(w, [])):
                self._run(env, worker)
            m = json.loads((env.out / "s" / "manifest.json").read_text())
            self.assertEqual(worker.submitted, ["s1_english"])
            self.assertEqual(m["passages"]["s1_english"]["sentences"][0]["t"], "New text.")
            self.assertEqual(m["passages"]["s2_english"]["sentences"][0]["t"], "Kept.")


class CfTtsTests(unittest.TestCase):
    """narrate_passage / collect_passages against a fake R2 store."""

    def _store(self, objects, deletable=True):
        calls = []

        def work_object(key):
            calls.append(("GET", key))
            hit = objects.get(key)
            return hit() if callable(hit) else hit

        def cf_api(method, path, data=None, ctype="", missing_ok=False):
            calls.append((method, path))
            if method == "DELETE":
                if not deletable:
                    raise RuntimeError("cf DELETE: HTTP 405")
                objects.pop(path.split("/objects/", 1)[1], None)
            return b"{}"
        return calls, work_object, cf_api

    def _patches(self, work_object, cf_api):
        return [mock.patch.object(cf_tts, "_work_object", work_object),
                mock.patch.object(cf_tts, "_cf_api", cf_api),
                mock.patch.object(cf_tts, "_queue_id", lambda: "q1"),
                mock.patch.object(cf_tts, "require_llm_receipt", lambda *a, **k: None),
                mock.patch.object(cf_tts.time, "sleep", lambda s: None)]

    def _job_id(self):
        h = None
        objects = {}
        _calls, wo, api = self._store(objects)
        ps = self._patches(wo, api)
        for p in ps:
            p.start()
        try:
            h = cf_tts.submit_passage("w", "st", [{"text": "Hi."}], "orion", "")
        finally:
            for p in ps:
                p.stop()
        return h["id"]

    def test_wait_scales_with_sentences(self):
        self.assertEqual(cf_tts.passage_wait(0), 1800)
        self.assertEqual(cf_tts.passage_wait(751), 1800 + 1502)

    def test_stale_error_is_deleted_before_resubmit(self):
        jid = self._job_id()
        result = {"key": "k", "bytes": 1, "sentences": [{"s": 0, "e": 1}]}
        polls = {"n": 0}

        def later():
            polls["n"] += 1
            return result if polls["n"] >= 2 else None
        objects = {"errors/%s.json" % jid: {"error": "old failure"}, "results/%s.json" % jid: later}
        calls, wo, api = self._store(objects)
        ps = self._patches(wo, api)
        for p in ps:
            p.start()
        try:
            got = cf_tts.narrate_passage("w", "st", [{"text": "Hi."}], "orion", "")
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(got["key"], "k")
        methods = [c[0] for c in calls if c[0] != "GET"]
        self.assertEqual(methods[:3], ["DELETE", "PUT", "POST"], "old error removed before the job goes out")

    def test_stale_error_ignored_when_delete_is_refused(self):
        jid = self._job_id()
        result = {"key": "k", "bytes": 1, "sentences": [{"s": 0, "e": 1}]}
        polls = {"n": 0}

        def later():
            polls["n"] += 1
            return result if polls["n"] >= 3 else None
        objects = {"errors/%s.json" % jid: {"error": "old failure"}, "results/%s.json" % jid: later}
        _calls, wo, api = self._store(objects, deletable=False)
        ps = self._patches(wo, api)
        for p in ps:
            p.start()
        try:
            got = cf_tts.narrate_passage("w", "st", [{"text": "Hi."}], "orion", "")
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(got["key"], "k")

    def test_new_error_still_fails(self):
        jid = self._job_id()
        objects = {"errors/%s.json" % jid: lambda: (
            {"error": "Aura 500"} if objects.setdefault("_sent", False) else None)}
        calls, wo, api = self._store(objects)

        def api2(method, path, data=None, ctype="", missing_ok=False):
            if method == "POST":
                objects["_sent"] = True
            return api(method, path, data, ctype, missing_ok)
        ps = self._patches(wo, api2)
        for p in ps:
            p.start()
        try:
            with self.assertRaisesRegex(RuntimeError, "Aura 500"):
                cf_tts.narrate_passage("w", "st", [{"text": "Hi."}], "orion", "")
        finally:
            for p in ps:
                p.stop()

    def test_lost_job_times_out_instead_of_waiting_4_hours(self):
        clock = {"t": 1000.0}
        _calls, wo, api = self._store({})
        ps = self._patches(wo, api) + [mock.patch.object(cf_tts.time, "time", lambda: clock["t"])]

        def tick(_s):
            clock["t"] += 600
        ps[-2] = mock.patch.object(cf_tts.time, "sleep", tick)
        for p in ps:
            p.start()
        try:
            with self.assertRaisesRegex(RuntimeError, "no result after 1802 s"):
                cf_tts.narrate_passage("w", "st", [{"text": "Hi."}], "orion", "")
        finally:
            for p in ps:
                p.stop()
        self.assertLess(clock["t"] - 1000, 1802 + 700)


class ManifestWriteTests(unittest.TestCase):

    def test_write_is_atomic(self):
        with Env() as env:
            (env.out / "w").mkdir()
            seen = []
            real = os.replace

            def spy(src, dst):
                seen.append((Path(src).name, Path(dst).name))
                return real(src, dst)
            with mock.patch.object(B.os, "replace", spy):
                B._write_manifest("w", {"work": "w", "passages": {"a": {}}}, 3)
            self.assertEqual(seen, [("manifest.json.tmp%d" % os.getpid(), "manifest.json")])
            self.assertEqual(json.loads((env.out / "w" / "manifest.json").read_text())["passages"], {"a": {}})


class WorkSourcesTests(unittest.TestCase):
    """build_site's dist/data/work-sources.json (P3 contract) comes first."""

    def _sources(self, env, data):
        (env.root / "dist" / "data").mkdir(parents=True, exist_ok=True)
        (env.root / "dist" / "data" / "work-sources.json").write_text(json.dumps(data))

    def test_hand_packed_slugs_resolve(self):
        with Env() as env:
            _book(env.books, "origen-prayer-martyrdom", {"gebet_english": ["Pray."], "martyrium_english": ["Die."]})
            for slug in ("origen-on-prayer", "origen-exhortation-to-martyrdom", "origen-index"):
                env.publish(slug)
            self._sources(env, {"works": {
                "origen-on-prayer": {"book": "origen-prayer-martyrdom", "stems": ["gebet_english"]},
                "origen-exhortation-to-martyrdom": {"book": "origen-prayer-martyrdom", "stems": ["martyrium_english"]},
                "origen-index": {"book": None}}})
            self.assertEqual(B.book_for_site("origen-on-prayer"), "origen-prayer-martyrdom")
            self.assertIsNone(B.book_for_site("origen-index"), "listed as having no source")
            self.assertEqual([d.name for d in B.site_dirs_for("origen-prayer-martyrdom")],
                             ["origen-exhortation-to-martyrdom", "origen-on-prayer"])
            self.assertEqual(B._site_stems("origen-prayer-martyrdom", "origen-on-prayer"), {"gebet_english"})
            self.assertEqual(B.unmapped_sites(), [])

    def test_bare_map_and_meta_fallback(self):
        with Env() as env:
            _book(env.books, "cyril-alexandria-ad-xystum", {"ax_english": ["Hi."]})
            (env.books / "cyril-alexandria-ad-xystum" / "translations" / "ax_meta.json").write_text(
                json.dumps({"slug": "cyril-ad-xystum"}))
            _book(env.books, "julian-of-eclanum", {"ad_florum_1_english": ["Hi."]})
            for slug in ("cyril-ad-xystum", "julian-to-florus", "lost-work"):
                env.publish(slug)
            self._sources(env, {"stamp": "x", "julian-to-florus": {"book": "julian-of-eclanum",
                                                                    "stems": ["ad_florum_1_english"]}})
            self.assertEqual(B.book_for_site("julian-to-florus"), "julian-of-eclanum")
            self.assertEqual(B.book_for_site("cyril-ad-xystum"), "cyril-alexandria-ad-xystum")
            self.assertEqual(B.unmapped_sites(), ["lost-work"])

    def test_build_site_unresolved_list_counts_as_no_source(self):
        # build_site.write_work_sources writes {"works": ..., "unresolved": [...]}.
        with Env() as env:
            _book(env.books, "origen-prayer-martyrdom", {"gebet_english": ["Pray."]})
            for slug in ("origen-on-prayer", "lost-work"):
                env.publish(slug)
            self._sources(env, {"works": {"origen-on-prayer": {"book": "origen-prayer-martyrdom",
                                                               "stems": ["gebet_english"]}},
                                "unresolved": ["lost-work"]})
            self.assertEqual(B.book_for_site("origen-on-prayer"), "origen-prayer-martyrdom")
            self.assertEqual(B.unmapped_sites(), [])

    def test_map_reloads_when_the_file_changes(self):
        with Env() as env:
            _book(env.books, "b1", {"x_english": ["Hi."]})
            _book(env.books, "b2", {"y_english": ["Hi."]})
            self._sources(env, {"works": {"s": {"book": "b1"}}})
            self.assertEqual(B.book_for_site("s"), "b1")
            path = env.root / "dist" / "data" / "work-sources.json"
            self._sources(env, {"works": {"s": {"book": "b2"}}})
            os.utime(path, ns=(path.stat().st_mtime_ns + 10**9,) * 2)
            self.assertEqual(B.book_for_site("s"), "b2")

    @unittest.skipUnless((B.ROOT / "dist" / "data" / "work-sources.json").is_file(),
                         "dist/data/work-sources.json not built yet (P3)")
    def test_every_published_work_resolves_or_has_no_source(self):
        self.assertEqual(B.unmapped_sites(), [], "published works with no English book and no no-source entry")


class ReportTests(unittest.TestCase):

    def test_old_voice_report_and_status(self):
        with Env() as env:
            for name in ("plain-old", "cert-old", "start-old", "cur"):
                _book(env.books, name, {name + "_english": ["One.", "Two."]})
                env.publish(name)
                (env.out / name).mkdir()
                (env.out / name / "manifest.json").write_text(json.dumps({
                    "voice": "aura-2-orion" if name == "cur" else "bm_daniel",
                    "passages": {name + "_english": {}}}))
            (env.root / "scripts").mkdir()
            (env.root / "scripts" / "build_site.py").write_text('START_HERE = {"x": "start-old"}\n')
            B.QUEUE.write_text(json.dumps({"cert-old": {"result": "certified"}}))
            (env.root / "outputs" / "ship-1.log").write_text(
                "  + audio: a\nskip a u1: sentence drift in x para 0\nskip a u1: sentence drift in x para 2\n"
                "skip b u2: sentence drift in y para 0\n"
                "skip c u3: audio does not match the page\n")
            stale = {n: [n + "_english"] for n in ("plain-old", "cert-old", "start-old", "cur")}
            with mock.patch.object(B, "stale_stems", lambda w: list(stale.get(w, []))), \
                 mock.patch.object(B, "_stale_batch", lambda ready: "stale"), \
                 mock.patch.dict(os.environ, {"KOKORO_ENGINE": "cf-worker"}):
                status = B.write_reports()
            report = json.loads((env.out / "stale-old-voice.json").read_text())
            self.assertEqual([r["work"] for r in report["works"]], ["start-old", "cert-old", "plain-old"])
            self.assertTrue(report["works"][0]["start_here"])
            self.assertEqual(report["files"], 3)
            on_disk = json.loads((env.out / "drain-status.json").read_text())
            self.assertEqual(on_disk["counts"], status["counts"])
            self.assertEqual(status["waiting"]["stale_old_voice"], 3)
            self.assertEqual(status["counts"]["stale_current_voice"], 1)
            self.assertEqual(status["waiting"]["sentence_drift"], 3)
            self.assertEqual(status["backlog"], 1)
            for key in ("page_not_english", "unmapped_works", "retrying"):
                self.assertIsInstance(status["waiting"][key], int)
            for key in ("works_without_audio", "failures"):
                self.assertIsInstance(status["counts"][key], int)

    def test_held_work_waits_even_in_a_voice_the_engine_can_speak(self):
        # 20 Nov 2026: Origen, Against Celsus waits for a Gemini reading; the cloud drain must not re-read it.
        with Env() as env:
            for name in ("held-cur", "free-cur"):
                _book(env.books, name, {name + "_english": ["One.", "Two."]})
                env.publish(name)
                (env.out / name).mkdir()
                (env.out / name / "manifest.json").write_text(json.dumps({
                    "voice": "aura-2-orion", "passages": {name + "_english": {}}}))
            (env.out / "narration-hold.json").write_text(json.dumps({"held-cur": "waits for a Gemini reading"}))
            stale = {n: [n + "_english"] for n in ("held-cur", "free-cur")}
            with mock.patch.object(B, "stale_stems", lambda w: list(stale.get(w, []))), \
                 mock.patch.dict(os.environ, {"KOKORO_ENGINE": "cf-worker"}):
                scan = B._scan_stale({}, {})
                queue = B.revoice_queue({}, {}, scan)
            self.assertEqual([r[2] for r in scan["ready"]], ["free-cur"])
            self.assertEqual([(r["work"], r.get("hold")) for r in scan["old_voice"]],
                             [("held-cur", "waits for a Gemini reading")])
            self.assertEqual(scan["counts"]["stale_current_voice"], 1)
            self.assertNotIn("held-cur", queue)

    def test_missing_or_broken_hold_file_holds_nothing(self):
        with Env() as env:
            self.assertEqual(B._held_works(), {})
            (env.out / "narration-hold.json").write_text("not json")
            self.assertEqual(B._held_works(), {})
            (env.out / "narration-hold.json").write_text("[1, 2]")
            self.assertEqual(B._held_works(), {})

    def test_old_voice_gate_still_holds(self):
        with Env("cf-worker") as env:
            _book(env.books, "old", {"old_english": ["One."]})
            env.publish("old")
            (env.out / "old").mkdir()
            (env.out / "old" / "manifest.json").write_text(json.dumps(
                {"voice": "bm_daniel", "passages": {"old_english": {}}}))
            sent = []
            with mock.patch.object(B, "stale_stems", lambda w: ["old_english"]), \
                 mock.patch.object(B, "_narrate_batch", lambda groups: sent.append(groups)):
                self.assertEqual(B._next_item(), "idle")
            self.assertEqual(sent, [])

class RevoiceTests(unittest.TestCase):
    """Re-voice runs whole works at a time under a daily dollar cap. Voice
    rule (owner 2026-10-09): a work is re-voiced only when it is not in one
    voice of its own (mixed narrators) or its book chose another voice
    (book.yml audio_voice), never just for differing from the default."""

    def _old(self, env, name, voice="bm_daniel", stems=("x_english",), choose="aura-2-orion"):
        _book(env.books, name, {st: ["One here.", "Two here."] for st in stems})
        if choose:
            (env.books / name / "book.yml").write_text("slug: %s\naudio_voice: %s\n" % (name, choose))
        env.publish(name)
        (env.out / name).mkdir()
        (env.out / name / "manifest.json").write_text(json.dumps(
            {"work": name, "sites": [name], "voice": voice,
             "passages": {st: {"voice": voice, "sentences": []} for st in stems}}))

    def _run(self, env, worker, **extra):
        e = {"AUDIO_REVOICE": "1", "KOKORO_ENGINE": "cf-worker"}
        e.update(extra)
        with mock.patch.dict(os.environ, e), \
             mock.patch.object(cf_tts, "submit_passage", worker.submit), \
             mock.patch.object(cf_tts, "collect_passages", worker.collect), \
             mock.patch.object(B, "stale_stems", lambda w: []):
            return B.drain(budget_s=60)

    def test_old_voice_work_is_reread_whole_and_spend_is_recorded(self):
        with Env("cf-worker") as env:
            self._old(env, "old", stems=("a_english", "b_english"))
            self._old(env, "cur", voice="aura-2-orion", choose=None)
            worker = FakeWorker()
            self.assertEqual(self._run(env, worker), 0)
            self.assertEqual(sorted(worker.submitted), ["a_english", "b_english"])
            m = json.loads((env.out / "old" / "manifest.json").read_text())
            self.assertEqual({p["voice"] for p in m["passages"].values()}, {"aura-2-orion"})
            self.assertEqual(m["sites"], ["old"], "ship labels survive the re-read")
            spend = json.loads((env.out / ".revoice-spend.json").read_text())
            self.assertGreater(sum(spend.values()), 0)

    def test_work_in_its_own_non_default_voice_is_not_revoiced(self):
        with Env("cf-worker") as env:
            self._old(env, "apollo", voice="aura-2-apollo", choose=None)
            self._old(env, "daniel", voice="bm_daniel", choose=None)
            worker = FakeWorker()
            self.assertEqual(self._run(env, worker), 0)
            self.assertEqual(worker.submitted, [])
            with mock.patch.dict(os.environ, {"AUDIO_REVOICE": "1"}):
                self.assertEqual(B.revoice_queue({}, {}, None), [])

    def test_mixed_narrators_are_reread_whole_in_the_works_main_voice(self):
        with Env("cf-worker") as env:
            _book(env.books, "mix", {st: ["One here."] for st in ("a_english", "b_english", "c_english")})
            env.publish("mix")
            (env.out / "mix").mkdir()
            (env.out / "mix" / "manifest.json").write_text(json.dumps(
                {"work": "mix", "voice": "aura-2-apollo", "passages": {
                    "a_english": {"voice": "aura-2-apollo"}, "b_english": {"voice": "aura-2-apollo"},
                    "c_english": {"voice": "aura-2-orion"}}}))
            seen = []
            worker = FakeWorker()
            real = worker.submit
            worker.submit = lambda w, st, sents, voice, qv: (seen.append(voice), real(w, st, sents, voice, qv))[1]
            self._run(env, worker)
            self.assertEqual(sorted(worker.submitted), ["a_english", "b_english", "c_english"])
            self.assertEqual(set(seen), {"apollo"}, "re-read in the work's own voice, not the default")
            m = json.loads((env.out / "mix" / "manifest.json").read_text())
            self.assertEqual({p["voice"] for p in m["passages"].values()}, {"aura-2-apollo"})

    def test_cap_stops_revoice(self):
        with Env("cf-worker") as env:
            self._old(env, "old")
            import time
            (env.out / ".revoice-spend.json").write_text(json.dumps({time.strftime("%Y-%m-%d"): 150.0}))
            worker = FakeWorker()
            self._run(env, worker)
            self.assertEqual(worker.submitted, [])
            self._run(env, worker, REVOICE_USD_PER_DAY="200")
            self.assertEqual(worker.submitted, ["x_english"])

    def test_off_by_default(self):
        with Env("cf-worker") as env:
            self._old(env, "old")
            worker = FakeWorker()
            self._run(env, worker, AUDIO_REVOICE="0")
            self.assertEqual(worker.submitted, [])

    def test_failed_passage_keeps_the_old_audio(self):
        with Env("cf-worker") as env:
            self._old(env, "old", stems=("a_english", "b_english"))
            before = (env.out / "old" / "manifest.json").read_text()
            self.assertEqual(self._run(env, FakeWorker(fail_stems={"b_english"})), 1)
            self.assertEqual((env.out / "old" / "manifest.json").read_text(), before)

    def test_missing_play_works_go_first(self):
        with Env("cf-worker") as env:
            for n in ("aaa", "zzz"):
                self._old(env, n)
            with mock.patch.dict(os.environ, {"AUDIO_REVOICE": "1"}):
                q = B.revoice_queue({}, {}, {"old_voice": [{"work": "zzz"}]})
            self.assertEqual(q, ["zzz", "aaa"])


class RecordingWorker(FakeWorker):
    """FakeWorker that also records the voices each passage was sent with."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.voices = {}

    def submit(self, work, stem, sentences, voice, quote_voice):
        self.voices[stem] = (voice, quote_voice)
        return super().submit(work, stem, sentences, voice, quote_voice)


def _manifest(env, name, voice, quote_voice, stems):
    (env.out / name).mkdir(parents=True, exist_ok=True)
    (env.out / name / "manifest.json").write_text(json.dumps(
        {"work": name, "voice": voice,
         "passages": {st: {"voice": voice, "quote_voice": quote_voice,
                           "sentences": [{"t": "Old.", "s": 0, "e": 1}]} for st in stems}}))


class PerWorkVoiceTests(unittest.TestCase):
    """Audiobook voice rule (owner 2026-10-09): each work keeps ONE narrator
    voice and ONE Scripture-quotation voice of its own; different works may
    differ; nothing is locked to the site-wide default."""

    CF = {"KOKORO_ENGINE": "cf-worker", "CF_TTS_QUOTE_VOICE": "arcas"}

    def _drain(self, worker, stale=None):
        stale = dict(stale or {})
        with mock.patch.object(cf_tts, "submit_passage", worker.submit), \
             mock.patch.object(cf_tts, "collect_passages", worker.collect), \
             mock.patch.object(B, "stale_stems", lambda w: stale.pop(w, [])), \
             mock.patch.object(B, "_work_words", lambda w: (100, False)):
            return B.drain(budget_s=60)

    # --- resolution -------------------------------------------------------
    def test_new_work_gets_the_defaults(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            self.assertEqual(B.work_voices("fresh", None), ("aura-2-orion", "arcas"))

    def test_book_yml_chooses_both_voices_for_a_new_work(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            (env.books / "w").mkdir()
            (env.books / "w" / "book.yml").write_text(
                'slug: w\naudio_voice: "aura-2-apollo"  # warmer\naudio_quote_voice: luna\n')
            self.assertEqual(B.work_voices("w", None), ("aura-2-apollo", "luna"))
            (env.books / "w" / "book.yml").write_text("slug: w\naudio_quote_voice: none\n")
            self.assertEqual(B.work_voices("w", None), ("aura-2-orion", None))

    def test_recorded_work_keeps_its_own_voices_not_the_default(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            m = {"voice": "aura-2-apollo", "passages": {
                "a": {"voice": "aura-2-apollo", "quote_voice": "luna"},
                "b": {"voice": "aura-2-apollo", "quote_voice": "luna"}}}
            self.assertEqual(B.work_voices("w", m), ("aura-2-apollo", "luna"))
            self.assertEqual(B.restem_voices(m), ("aura-2-apollo", "luna"))

    def test_explicit_choice_wins_and_must_be_speakable(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            m = {"voice": "aura-2-apollo", "passages": {"a": {"quote_voice": "luna"}}}
            self.assertEqual(B.work_voices("w", m, "aura-2-odysseus", None), ("aura-2-odysseus", None))
            with self.assertRaises(SystemExit):
                B.work_voices("w", m, "bm_daniel")

    def test_kokoro_voice_is_kept_under_kokoro(self):
        with Env("") as env:
            m = {"voice": "af_heart", "passages": {"a": {}}}
            self.assertEqual(B.work_voices("w", m), ("af_heart", None))

    def test_cli_flags(self):
        rest, opts = B._voice_flags(["x", "w", "--voice", "aura-2-apollo", "--quote-voice", "none"])
        self.assertEqual((rest, opts), (["x", "w"], {"voice": "aura-2-apollo", "quote_voice": None}))

    # --- behind -----------------------------------------------------------
    def test_differing_from_the_defaults_is_not_behind(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            for v, q in (("aura-2-apollo", "luna"), ("bm_daniel", None), ("aura-2-orion", None)):
                m = {"voice": v, "passages": {"a": {"voice": v, "quote_voice": q},
                                              "b": {"voice": v, "quote_voice": q}}}
                self.assertFalse(B._behind(m, "w"), (v, q))

    def test_mixed_quote_voices_or_narrators_are_behind(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            self.assertTrue(B._behind({"passages": {"a": {"voice": "aura-2-orion", "quote_voice": "arcas"},
                                                    "b": {"voice": "aura-2-orion", "quote_voice": None}}}))
            self.assertTrue(B._behind({"passages": {"a": {"voice": "aura-2-orion", "quote_voice": "arcas"},
                                                    "b": {"voice": "aura-2-apollo", "quote_voice": "arcas"}}}))

    def test_book_choosing_another_quote_voice_is_behind(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            (env.books / "w").mkdir()
            (env.books / "w" / "book.yml").write_text("audio_quote_voice: luna\n")
            m = {"passages": {"a": {"voice": "aura-2-orion", "quote_voice": "arcas"}}}
            self.assertTrue(B._behind(m, "w"))
            m["passages"]["a"]["quote_voice"] = "luna"
            self.assertFalse(B._behind(m, "w"))

    # --- the drain --------------------------------------------------------
    def test_changed_text_is_reread_in_the_works_own_voices(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            _book(env.books, "ap", {"a_english": ["New text."], "b_english": ["Kept."]})
            env.publish("ap")
            _manifest(env, "ap", "aura-2-apollo", "luna", ("a_english", "b_english"))
            worker = RecordingWorker()
            self._drain(worker, {"ap": ["a_english"]})
            self.assertEqual(worker.voices, {"a_english": ("apollo", "luna")})
            m = json.loads((env.out / "ap" / "manifest.json").read_text())
            self.assertEqual((m["voice"], m["quote_voice"]), ("aura-2-apollo", "luna"))
            self.assertEqual({(p["voice"], p["quote_voice"]) for p in m["passages"].values()},
                             {("aura-2-apollo", "luna")})

    def test_work_without_a_quote_voice_is_not_patched_with_one(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            _book(env.books, "nq", {"a_english": ["New text."], "b_english": ["Kept."]})
            env.publish("nq")
            _manifest(env, "nq", "aura-2-orion", None, ("a_english", "b_english"))
            worker = RecordingWorker()
            self._drain(worker, {"nq": ["a_english"]})
            self.assertEqual(worker.voices, {"a_english": ("orion", "")})
            m = json.loads((env.out / "nq" / "manifest.json").read_text())
            self.assertEqual({p["quote_voice"] for p in m["passages"].values()}, {None})

    def test_unspeakable_own_voice_waits_instead_of_mixing(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            _book(env.books, "kd", {"a_english": ["New text."]})
            env.publish("kd")
            _manifest(env, "kd", "bm_daniel", None, ("a_english",))
            worker = RecordingWorker()
            self._drain(worker, {"kd": ["a_english"]})
            self.assertEqual(worker.submitted, [])

    def test_new_book_records_its_chosen_voices(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            _book(env.books, "nb", {"n1_english": ["One."], "n2_english": ["Two."]})
            (env.books / "nb" / "book.yml").write_text("audio_voice: aura-2-odysseus\naudio_quote_voice: luna\n")
            env.publish("nb")
            worker = RecordingWorker()
            self._drain(worker)
            self.assertEqual(set(worker.voices.values()), {("odysseus", "luna")})
            m = json.loads((env.out / "nb" / "manifest.json").read_text())
            self.assertEqual((m["voice"], m["quote_voice"]), ("aura-2-odysseus", "luna"))
            self.assertEqual({(p["voice"], p["quote_voice"]) for p in m["passages"].values()},
                             {("aura-2-odysseus", "luna")})

    def test_new_book_without_a_choice_gets_the_defaults(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            _book(env.books, "nd", {"n1_english": ["One."]})
            env.publish("nd")
            worker = RecordingWorker()
            self._drain(worker)
            self.assertEqual(worker.voices, {"n1_english": ("orion", "arcas")})

    def test_revoice_stays_off_by_default(self):
        with Env("cf-worker") as env, mock.patch.dict(os.environ, self.CF):
            os.environ.pop("AUDIO_REVOICE", None)
            self.assertFalse(B._revoice_on())

    def test_kokoro_render_uses_the_works_voice(self):
        try:
            import numpy as np
            import soundfile  # noqa: F401
        except ImportError:
            self.skipTest("needs the Kokoro venv (numpy, soundfile)")
        used = []

        class FakeVoice:
            def generate(self, text, voice=None, **_kw):
                used.append(voice)
                yield mock.Mock(audio=np.zeros(2400))
        with Env("") as env:
            eng = env.books / "k_english.json"
            eng.write_text(json.dumps([{"section": "1", "english": ["One here. Two here."]}]))
            (env.out / "kw").mkdir()
            manifest = {"work": "kw", "voice": "af_heart", "passages": {}}
            B._render_english_file(eng, None, None, FakeVoice(), env.root, "kw", manifest)
            self.assertEqual(set(used), {"af_heart"})
            self.assertEqual(manifest["passages"]["k_english"]["voice"], "af_heart")


class NewWorkDefaultTests(unittest.TestCase):
    """Owner 2026-10-09: NEW works default to Aura-2 arcas narrating and Aura-2
    mars reading Scripture quotations. Recorded works keep their own voices and
    are never marked behind or re-voiced for differing from the defaults."""

    def _env(self):
        e = mock.patch.dict(os.environ, {"KOKORO_ENGINE": "cf-worker"})
        e.start()
        self.addCleanup(e.stop)
        for k in ("CF_TTS_SPEAKER", "CF_TTS_QUOTE_VOICE", "AUDIO_REVOICE"):
            os.environ.pop(k, None)
        v = mock.patch.object(B, "_voice_name", REAL_VOICE_NAME)
        v.start()
        self.addCleanup(v.stop)

    def test_defaults_are_arcas_and_mars(self):
        with Env("cf-worker"):
            self._env()
            self.assertEqual(B._voice_name(), "aura-2-arcas")
            self.assertEqual(B._default_quote_voice(), "mars")
            self.assertEqual(B.work_voices("fresh", None), ("aura-2-arcas", "mars"))
            self.assertIn('os.environ.get("CF_TTS_SPEAKER") or "arcas"', Path(cf_tts.__file__).read_text())

    def test_empty_quote_env_still_means_no_quote_voice(self):
        with Env("cf-worker"):
            self._env()
            os.environ["CF_TTS_QUOTE_VOICE"] = ""
            self.assertIsNone(B._default_quote_voice())

    def test_drain_script_sets_the_new_defaults_and_keeps_revoice_off(self):
        sh = (Path(B.__file__).resolve().parent / "run-audio-drain.sh").read_text()
        self.assertIn("CF_TTS_SPEAKER=arcas", sh)
        self.assertIn("CF_TTS_QUOTE_VOICE=mars", sh)
        self.assertIn("AUDIO_REVOICE=0", sh)
        self.assertNotIn("AUDIO_REVOICE=1", sh.replace("Set to 1", ""))

    def test_recorded_orion_arcas_work_keeps_its_voices(self):
        with Env("cf-worker") as env:
            self._env()
            m = {"voice": "aura-2-orion", "passages": {
                "a": {"voice": "aura-2-orion", "quote_voice": "arcas"},
                "b": {"voice": "aura-2-orion", "quote_voice": "arcas"}}}
            self.assertEqual(B.restem_voices(m), ("aura-2-orion", "arcas"))
            self.assertEqual(B.work_voices("w", m), ("aura-2-orion", "arcas"))
            self.assertFalse(B._behind(m, "w"))
            for v in ("aura-2-apollo", "aura-2-odysseus"):
                self.assertFalse(B._behind({"passages": {"a": {"voice": v, "quote_voice": None}}}, "w"))

    def test_new_book_goes_to_the_worker_as_arcas_and_mars(self):
        with Env("cf-worker") as env:
            self._env()
            _book(env.books, "nd", {"n1_english": ["One."]})
            env.publish("nd")
            worker = RecordingWorker()
            with mock.patch.object(cf_tts, "submit_passage", worker.submit), \
                 mock.patch.object(cf_tts, "collect_passages", worker.collect), \
                 mock.patch.object(B, "stale_stems", lambda w: []), \
                 mock.patch.object(B, "_work_words", lambda w: (100, False)):
                B.drain(budget_s=60)
            self.assertEqual(worker.voices, {"n1_english": ("arcas", "mars")})
            m = json.loads((env.out / "nd" / "manifest.json").read_text())
            self.assertEqual((m["voice"], m["quote_voice"]), ("aura-2-arcas", "mars"))

    def test_changed_text_in_an_orion_work_stays_orion_arcas(self):
        with Env("cf-worker") as env:
            self._env()
            _book(env.books, "old", {"a_english": ["New text."], "b_english": ["Kept."]})
            env.publish("old")
            _manifest(env, "old", "aura-2-orion", "arcas", ("a_english", "b_english"))
            worker = RecordingWorker()
            stale = {"old": ["a_english"]}
            with mock.patch.object(cf_tts, "submit_passage", worker.submit), \
                 mock.patch.object(cf_tts, "collect_passages", worker.collect), \
                 mock.patch.object(B, "stale_stems", lambda w: stale.pop(w, [])), \
                 mock.patch.object(B, "_work_words", lambda w: (100, False)):
                B.drain(budget_s=60)
            self.assertEqual(worker.voices, {"a_english": ("orion", "arcas")})


class DriftAndExitTests(unittest.TestCase):

    def test_drift_count_reads_the_last_injection(self):
        with Env() as env:
            (env.root / "outputs" / "ship-1.log").write_text("  + audio: a\nskip a u1: audio does not match the page\n")
            self.assertEqual(B._ship_drift(), 1)
            (env.out / "last-inject.json").write_text(json.dumps({"audio_mismatch": 7}))
            self.assertEqual(B._ship_drift(), 7)

    def test_failed_status_report_exits_1(self):
        with Env() as env:
            with mock.patch.object(B, "_next_item", lambda: "idle"), \
                 mock.patch.object(B, "write_reports", side_effect=OSError(28, "No space left on device")):
                self.assertEqual(B.drain(budget_s=60), 1)

    def test_failed_failure_save_exits_1(self):
        with Env() as env:
            (env.out / ".failures.json").write_text(json.dumps({"book:x": {"count": 1, "at": 0}}))
            with mock.patch.object(B, "_next_item", lambda: "idle"), \
                 mock.patch.object(B, "_save_failures", side_effect=OSError(28, "No space left on device")):
                self.assertEqual(B.drain(budget_s=60), 1)

    def test_silent_sentence_gets_a_width(self):
        rows = B.min_width([{"s": 1.0, "e": 2.0}, {"s": 2.0, "e": 2.0}, {"s": 2.0, "e": 3.0}])
        self.assertEqual([(r["s"], r["e"]) for r in rows], [(1.0, 2.0), (2.0, 2.12), (2.12, 3.0)])
        self.assertGreater(B.min_width([{"s": 5.0, "e": 5.0}])[0]["e"], 5.0)


class BadResultWorker(FakeWorker):
    """b1_english comes back without sentence end times (a bad Worker result)."""

    def collect(self, handles, sleep=None):
        self.polls += 1
        for h in handles:
            if h["stem"] == "b1_english":
                yield h, {"key": "k", "bytes": 1, "sentences": [{"s": 0}]}
            else:
                yield h, {"key": "narration/%s.mp3" % h["stem"], "bytes": 10, "units": 1, "spoken": 1,
                          "sentences": [{"s": i, "e": i + 1} for i in range(h["n"])]}


class BatchRobustnessTests(unittest.TestCase):
    """Review 2026-10-06: one bad item must not stop the cf-worker drain."""

    def _drain(self, worker, **patches):
        with mock.patch.object(cf_tts, "submit_passage", worker.submit), \
             mock.patch.object(cf_tts, "collect_passages", worker.collect), \
             mock.patch.object(B, "_work_words", lambda w: (100, False)):
            ctx = [mock.patch.object(B, k, v) for k, v in patches.items()]
            for c in ctx:
                c.start()
            try:
                return B.drain(budget_s=60)
            finally:
                for c in ctx:
                    c.stop()

    def _fails(self, env):
        f = env.out / ".failures.json"
        return json.loads(f.read_text()) if f.exists() else {}

    def test_bad_result_fails_its_book_only(self):
        with Env("cf-worker") as env:
            _book(env.books, "a", {"a1_english": ["A one."]})
            _book(env.books, "b", {"b1_english": ["B one."]})
            for n in "ab":
                env.publish(n)
            self.assertEqual(self._drain(BadResultWorker()), 1)
            self.assertTrue((env.out / "a" / "manifest.json").is_file(), "the good book is published")
            self.assertFalse((env.out / "b" / "manifest.json").exists())
            fails = self._fails(env)
            self.assertEqual(list(fails), ["book:b"])
            self.assertIn("KeyError", fails["book:b"]["error"])

    def test_failed_manifest_write_fails_its_book_only(self):
        with Env("cf-worker") as env:
            _book(env.books, "a", {"a1_english": ["A one."]})
            _book(env.books, "b", {"b1_english": ["B one."]})
            for n in "ab":
                env.publish(n)
            real = B._write_manifest

            def write(work, manifest, total):
                if work == "b":
                    raise OSError(28, "No space left on device")
                return real(work, manifest, total)
            self._drain(FakeWorker(), _write_manifest=write)
            self.assertTrue((env.out / "a" / "manifest.json").is_file())
            self.assertIn("No space left", self._fails(env)["book:b"]["error"])

    def test_failed_restem_write_fails_that_work_only(self):
        with Env("cf-worker") as env:
            for w in ("s", "t"):
                _book(env.books, w, {w + "1_english": ["New."]})
                env.publish(w)
                (env.out / w).mkdir()
                (env.out / w / "manifest.json").write_text(json.dumps(
                    {"voice": "aura-2-orion", "passages": {w + "1_english": {}}}))
            real = B._write_manifest
            stale = {"s": ["s1_english"], "t": ["t1_english"]}

            def write(work, manifest, total):
                if work == "s":
                    raise OSError(28, "No space left on device")
                return real(work, manifest, total)
            self._drain(FakeWorker(), _write_manifest=write,
                        stale_stems=lambda w: stale.pop(w, []))
            m = json.loads((env.out / "t" / "manifest.json").read_text())
            self.assertIn("r2_key", m["passages"]["t1_english"])
            self.assertEqual(list(self._fails(env)), ["stems:s"])

    def test_missing_receipt_stops_without_blaming_items(self):
        with Env("cf-worker") as env:
            _book(env.books, "a", {"a1_english": ["A one."]})
            env.publish("a")
            worker = FakeWorker()

            def gate(*a, **k):
                raise SystemExit(2)
            err = []
            with mock.patch.object(cf_tts, "require_llm_receipt", gate), \
                 mock.patch.object(B, "_say", lambda m, err_=False, **k: err.append(m)):
                self.assertEqual(self._drain(worker), 1, "a blocked narrator is not a clean run")
            self.assertEqual(worker.submitted, [])
            self.assertEqual(self._fails(env), {})
            self.assertTrue(any("narrator blocked: LLM receipt missing" in m for m in err), err)
            self.assertFalse(any("scan failed" in m for m in err))

    def test_crash_mid_batch_fails_unfinished_items(self):
        with Env("cf-worker") as env:
            _book(env.books, "a", {"a1_english": ["A one."]})
            _book(env.books, "b", {"b1_english": ["B one."]})
            for n in "ab":
                env.publish(n)

            class Crash(FakeWorker):
                def collect(self, handles, sleep=None):
                    raise MemoryError("boom")
                    yield
            self._drain(Crash())
            fails = self._fails(env)
            self.assertEqual(sorted(fails), ["book:a", "book:b"])
            self.assertIn("MemoryError", fails["book:a"]["error"])
            self.assertEqual(list(env.out.glob("*/manifest.json")), [])

    def test_scan_crash_is_logged_with_its_type_and_place(self):
        with Env("cf-worker") as env:
            env.publish("x")
            said = []

            def boom(*a):
                raise SystemExit(2)
            with mock.patch.object(B, "_book_candidates", boom), \
                 mock.patch.object(B, "_say", lambda m, err=False: said.append(m)):
                B.drain(budget_s=60)
            line = next(m for m in said if "stopped" in m)
            self.assertIn("stopped outside an item: SystemExit(2)", line)
            self.assertIn("receipt gate?", line)

    def test_big_book_goes_out_in_waves_and_publishes_once(self):
        with Env("cf-worker") as env:
            _book(env.books, "big", {"p%d_english" % i: ["Line %d." % i] for i in range(5)})
            env.publish("big")
            worker = FakeWorker()
            writes = []
            real = B._write_manifest

            def write(work, manifest, total):
                writes.append(len(manifest["passages"]))
                return real(work, manifest, total)
            self._drain(worker, NARRATOR_BATCH=2, _write_manifest=write)
            self.assertEqual(worker.polls, 3, "5 passages in waves of 2")
            self.assertEqual(writes, [5], "a new book is written once, whole")

    def test_new_book_stops_spending_after_a_failed_wave(self):
        with Env("cf-worker") as env:
            _book(env.books, "big", {"p%d_english" % i: ["Line %d." % i] for i in range(4)})
            env.publish("big")
            worker = FakeWorker(fail_stems={"p0_english"})
            self._drain(worker, NARRATOR_BATCH=2)
            self.assertEqual(sorted(worker.submitted), ["p0_english", "p1_english"])
            self.assertFalse((env.out / "big" / "manifest.json").exists())


class StatusContractTests(unittest.TestCase):
    """drain-status.json must not raise a standing alarm in fathers_watch."""

    @staticmethod
    def _watch_backlog(d):  # fathers_watch.check_audio as of 2026-10-06
        counts = d.get("counts") if isinstance(d.get("counts"), dict) else d
        counts = {k: v for k, v in counts.items() if isinstance(v, int) and not isinstance(v, bool)}
        return (sum(v for k, v in counts.items() if "fail" not in k),
                sum(v for k, v in counts.items() if "fail" in k))

    def test_only_renderable_work_is_backlog_and_only_set_aside_is_failing(self):
        import time
        with Env("cf-worker") as env:
            for name in ("old", "cur", "new", "aside"):
                _book(env.books, name, {name + "_english": ["One.", "Two."]})
                env.publish(name)
            for name in ("old", "cur"):
                (env.out / name).mkdir()
                (env.out / name / "manifest.json").write_text(json.dumps({
                    "voice": "aura-2-orion" if name == "cur" else "bm_daniel", "passages": {name + "_english": {}}}))
            now = time.time()
            B._save_failures({
                "book:aside": {"count": 2, "at": now},       # set aside: counts as failing
                "book:new": {"count": 1, "at": now},         # will retry: not an alarm
                "book:gone": {"count": 3, "at": now},        # no longer published: dropped
                "book:cur": {"count": 1, "at": now},         # has audio now: dropped
                "stems:nowork": {"count": 2, "at": now},     # no recording: dropped
                "stems:old": {"count": 2, "at": now - 8 * 86400}})  # stale record: dropped
            stale = {"old": ["old_english"], "cur": ["cur_english"]}
            with mock.patch.object(B, "stale_stems", lambda w: list(stale.get(w, []))), \
                 mock.patch.object(B, "_work_words", lambda w: (100, False)):
                st = B.write_reports()
            self.assertEqual(st["counts"], {"works_without_audio": 1, "stale_current_voice": 1, "failures": 1})
            self.assertEqual(st["backlog"], 2)
            self.assertEqual(st["waiting"]["stale_old_voice"], 1)
            self.assertEqual(st["waiting"]["retrying"], 1)
            self.assertEqual(sorted(B._load_failures()), ["book:aside", "book:new"])
            self.assertEqual(self._watch_backlog(st), (2, 1), "today's fathers_watch sums agree")

    def test_nothing_waits_means_zero_backlog(self):
        with Env("cf-worker") as env:
            _book(env.books, "old", {"old_english": ["One."]})
            env.publish("old")
            (env.out / "old").mkdir()
            (env.out / "old" / "manifest.json").write_text(json.dumps(
                {"voice": "bm_daniel", "passages": {"old_english": {}}}))
            with mock.patch.object(B, "stale_stems", lambda w: ["old_english"]):
                st = B.write_reports()
            self.assertEqual(self._watch_backlog(st), (0, 0), "old-voice files alone raise no alarm")


class StartHereTests(unittest.TestCase):

    def test_multi_line_start_here(self):
        with Env() as env:
            _book(env.books, "b1", {"x_english": ["Hi."]})
            (env.root / "scripts").mkdir()
            (env.root / "scripts" / "build_site.py").write_text(
                'START_HERE = {\n    "origen": "b1",\n    "x": "nope",\n}\nOTHER = {"a": 1}\n')
            self.assertEqual(B._start_here_books(), {"b1", "nope"})

    def test_work_sources_flag_wins(self):
        with Env() as env:
            _book(env.books, "origen-prayer-martyrdom", {"gebet_english": ["Pray."]})
            (env.root / "dist" / "data").mkdir(parents=True)
            (env.root / "dist" / "data" / "work-sources.json").write_text(json.dumps({"works": {
                "origen-on-prayer": {"book": "origen-prayer-martyrdom", "stems": ["gebet_english"],
                                     "start_here": True}}, "no_source": []}))
            self.assertEqual(B._start_here_books(), {"origen-prayer-martyrdom"})


class CfPollingTests(unittest.TestCase):

    def test_errors_read_every_third_round(self):
        gets = []
        polls = {"n": 0}

        def work_object(key):
            gets.append(key.split("/")[0])
            if key.startswith("results/"):
                polls["n"] += 1
                return {"key": "k", "bytes": 1, "sentences": [{"s": 0, "e": 1}]} if polls["n"] > 6 else None
            return None
        h = {"id": "j1", "n": 1, "result": None, "t0": 0, "deadline": 10 ** 12}
        with mock.patch.object(cf_tts, "_work_object", work_object):
            out = list(cf_tts.collect_passages([h], sleep=lambda s: None))
        self.assertEqual(out[0][1]["key"], "k")
        self.assertEqual(gets.count("results"), 7)
        self.assertEqual(gets.count("errors"), 2, "rounds 3 and 6 only")

    def test_rest_calls_are_paced_under_the_budget(self):
        clock = {"t": 0.0}
        slept = []

        def sleep(s):
            slept.append(s)
            clock["t"] += s
        with mock.patch.object(cf_tts, "CF_API_BUDGET", 3), \
             mock.patch.object(cf_tts, "_CALLS", []), \
             mock.patch.object(cf_tts.time, "time", lambda: clock["t"]), \
             mock.patch.object(cf_tts.time, "sleep", sleep):
            for _ in range(4):
                cf_tts._pace()
                clock["t"] += 1
        self.assertEqual(len(slept), 1)
        self.assertGreaterEqual(slept[0], 296)



class RefusalWaitsTests(unittest.TestCase):
    """2026-11-20 audit: a spend-guard refusal is a wait for the next run, not a failure. Before,
    Cyril and Origen were refused every run, counted among 12 failures and set aside for 6 h."""

    REFUSAL = ("spend guard refused (cf_tts.passage): hourly ceiling: $0.00 this hour + $11.36 reserved "
               "+ $3.510 this call reaches $12.50")

    def _stale_env(self, env):
        # Two recorded works with changed text (re-reads), as in the live drain.
        for work, stem in (("ok-work", "ok1_english"), ("big-work", "big1_english")):
            _book(env.books, work, {stem: ["New words here."]})
            env.publish(work)
        refused = {"big1_english"}

        class Worker(FakeWorker):
            def submit(self, work, stem, sentences, voice, quote_voice):
                if stem in refused:
                    raise _spend_guard.SpendRefused(RefusalWaitsTests.REFUSAL)
                return FakeWorker.submit(self, work, stem, sentences, voice, quote_voice)
        return Worker(), refused

    def _drain(self, worker, items):
        groups = [{"key": "stems:" + w, "work": w, "stems": [s], "fresh": False} for w, s in items]

        def next_item():
            B._RUN["items"] = len(groups)
            todo = [g for g in groups if g["key"] not in B._RUN["done"]]
            if not todo:
                return "idle"
            B._narrate_batch([dict(g) for g in todo])
            return "stale"
        with mock.patch.object(cf_tts, "submit_passage", worker.submit), \
             mock.patch.object(cf_tts, "collect_passages", worker.collect), \
             mock.patch.object(B, "_next_item", next_item), \
             mock.patch.object(B, "_stems_manifest", lambda w: {"work": w, "voice": "aura-2-orion",
                                                                "quote_voice": None, "passages": {}}), \
             mock.patch.object(B, "write_reports", lambda *a, **k: {}):
            return B.drain(budget_s=60)

    def test_refused_passage_is_not_a_failure_and_run_exits_0(self):
        with Env("cf-worker") as env:
            worker, _ = self._stale_env(env)
            rc = self._drain(worker, [("ok-work", "ok1_english"), ("big-work", "big1_english")])
            self.assertEqual(rc, 0, "a refusal alone must not make launchd see a failure")
            self.assertEqual(worker.submitted, ["ok1_english"])
            fails = json.loads((env.out / ".failures.json").read_text()) if (env.out / ".failures.json").exists() else {}
            self.assertNotIn("stems:big-work", fails, "a refusal must not count toward the 6 h set-aside")
            self.assertEqual(B._RUN["deferred"], 1)
            self.assertEqual(B._RUN["failed"], 0)
            # The next run tries it again (not set aside), and a refusal-only old record is dropped.
            (env.out / ".failures.json").write_text(json.dumps({"stems:big-work": {
                "count": 10, "error": "big1_english: " + self.REFUSAL, "at": 1.0, "when": "old"}}))
            worker.submitted.clear()
            self._drain(worker, [("big-work", "big1_english")])
            self.assertNotIn("stems:big-work", json.loads((env.out / ".failures.json").read_text()))

    def test_real_failure_still_counts_beside_a_refusal(self):
        with Env("cf-worker") as env:
            worker, _ = self._stale_env(env)
            worker.fail_stems = {"ok1_english"}
            rc = self._drain(worker, [("ok-work", "ok1_english"), ("big-work", "big1_english")])
            self.assertEqual(rc, 1)
            fails = json.loads((env.out / ".failures.json").read_text())
            self.assertEqual(fails["stems:ok-work"]["count"], 1)
            self.assertNotIn("stems:big-work", fails)

    def test_refused_new_book_is_not_published_half(self):
        with Env("cf-worker") as env:
            _book(env.books, "nb", {"n1_english": ["One."], "n2_english": ["Two."]})
            g = {"key": "book:nb", "work": "nb", "files": sorted((env.books / "nb" / "translations").glob("*.json")),
                 "fresh": True}

            class Worker(FakeWorker):
                def submit(self, work, stem, sentences, voice, quote_voice):
                    if stem == "n2_english":
                        raise _spend_guard.SpendRefused(RefusalWaitsTests.REFUSAL)
                    return FakeWorker.submit(self, work, stem, sentences, voice, quote_voice)
            w = Worker()
            B._RUN["done"], B._RUN["deferred"], B._RUN["failed"] = set(), 0, 0
            with mock.patch.object(cf_tts, "submit_passage", w.submit), \
                 mock.patch.object(cf_tts, "collect_passages", w.collect):
                B._narrate_batch([g])
            self.assertFalse((env.out / "nb" / "manifest.json").exists(), "half a book is not published")
            self.assertEqual(B._RUN["deferred"], 1)
            self.assertEqual(B._RUN["failed"], 0)


class ReservationReleaseTests(unittest.TestCase):
    """cf_tts gives a passage's spend hold back when the Worker reports a final error, when the
    result shows nothing was spoken, or when queueing failed; a timeout keeps it. Offline."""

    def setUp(self):
        self.released = []
        self.p = [mock.patch.object(_spend_guard, "release", lambda t: self.released.append(t) or True),
                  mock.patch.object(cf_tts, "_spend_gate", lambda caller, usd: ("ticket", usd)),
                  mock.patch.object(cf_tts, "require_llm_receipt", lambda *a, **k: None),
                  mock.patch.object(cf_tts, "_queue_id", lambda: "q1"),
                  mock.patch.object(cf_tts.time, "sleep", lambda s: None)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in reversed(self.p):
            p.stop()

    def _submit(self, objects, api=None):
        def work_object(key):
            v = objects.get(key)
            return v() if callable(v) else v
        with mock.patch.object(cf_tts, "_work_object", work_object), \
             mock.patch.object(cf_tts, "_cf_api", api or (lambda *a, **k: b"{}")):
            return cf_tts.submit_passage("w", "st", [{"text": "Hi."}], "orion", ""), work_object

    def _collect(self, h, work_object):
        with mock.patch.object(cf_tts, "_work_object", work_object):
            return list(cf_tts.collect_passages([h], sleep=lambda s: None))

    def test_worker_error_releases(self):
        objects = {}
        h, wo = self._submit(objects)
        self.assertEqual(h["reservation"][0], "ticket")
        objects["errors/%s.json" % h["id"]] = {"error": "Deepgram HTTP 402: no credit"}
        got = self._collect(h, wo)
        self.assertIsInstance(got[0][1], RuntimeError)
        self.assertEqual(len(self.released), 1)

    def test_nothing_spoken_releases_and_spoken_result_keeps(self):
        objects = {}
        h, wo = self._submit(objects)
        objects["results/%s.json" % h["id"]] = {"key": "k", "spoken": 0, "sentences": [{"s": 0, "e": 1}]}
        self.assertNotIsInstance(self._collect(h, wo)[0][1], Exception)
        self.assertEqual(len(self.released), 1)
        self.released.clear()
        objects2 = {}
        h2, wo2 = self._submit(objects2)
        objects2["results/%s.json" % h2["id"]] = {"key": "k", "spoken": 1, "sentences": [{"s": 0, "e": 1}]}
        self._collect(h2, wo2)
        self.assertEqual(self.released, [], "a job that spoke keeps its hold until it expires")

    def test_queue_failure_releases(self):
        def api(method, path, *a, **k):
            if method == "POST":
                raise RuntimeError("cf POST: HTTP 500")
            return b"{}"
        with self.assertRaises(RuntimeError):
            self._submit({}, api)
        self.assertEqual(len(self.released), 1)

    def test_timeout_keeps_the_hold(self):
        objects = {}
        h, wo = self._submit(objects)
        h["deadline"] = 0  # already late: the job may still be speaking
        got = self._collect(h, wo)
        self.assertIn("no result after", str(got[0][1]))
        self.assertEqual(self.released, [])

    def test_already_finished_job_holds_nothing(self):
        def done(key):
            return {"key": "k", "spoken": 5, "sentences": [{"s": 0, "e": 1}]} if key.startswith("results/") else None
        with mock.patch.object(cf_tts, "_work_object", done), \
             mock.patch.object(cf_tts, "_spend_gate", side_effect=AssertionError("gated a finished job")):
            h = cf_tts.submit_passage("w", "st", [{"text": "Hi."}], "orion", "")
        self.assertNotIn("reservation", h)


if __name__ == "__main__":
    unittest.main()
