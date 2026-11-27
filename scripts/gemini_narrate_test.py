#!/usr/bin/env python3
"""Known-answer tests for gemini_narrate.py. No network: Google and the guard's ledger are stand-ins, but replies
are judged by the provider guard's real Gemini classifier. Run with the Kokoro venv python (needs soundfile)."""
import base64
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path.home() / "SaneApps/infra/SaneProcess/scripts"))
import gemini_narrate as G  # noqa: E402
from provider_guard import Denied  # noqa: E402
from provider_guard import adapters as A  # noqa: E402

PCM = base64.b64encode(b"\x01\x02" * 12000).decode()   # half a second of 24 kHz 16-bit mono
USE = {"promptTokenCount": 10, "candidatesTokenCount": 13, "totalTokenCount": 23,
       "candidatesTokensDetails": [{"modality": "AUDIO", "tokenCount": 13}]}
GOOD = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
    {"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": PCM}}]}}], "usageMetadata": USE}
BLOCKED = {"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}}


class FakeGate:
    """Counts what a caller does; judges replies with the real classifier."""

    def __init__(self, deny_open=None, deny_reserve=None, done_settings=()):
        self.opened, self.reserved, self.settled = [], [], []
        self.deny_open, self.deny_reserve = deny_open, deny_reserve
        self.done_settings = set(done_settings)      # settings the guard already holds a good reply for

    def open_batch(self, run, planned, max_parallel=1):
        if self.deny_open:
            raise Denied(self.deny_open, "test")
        self.opened.append((run, planned, max_parallel))

    def reserve(self, data, input_id, **kw):
        if self.deny_reserve:
            raise Denied(self.deny_reserve, "test")
        if kw.get("setting") in self.done_settings or "*" in self.done_settings:
            raise Denied("already_done", "test")
        self.reserved.append((data.decode(), input_id, kw))
        return types.SimpleNamespace(expect_min_bytes=kw.get("expect_min_bytes"))

    def settle(self, ticket, reply):
        v = A.classify("gemini", reply, ticket.expect_min_bytes)
        self.settled.append(v.cls)
        return types.SimpleNamespace(cls=v.cls, cause=v.cause, detail=v.detail, may_retry=v.cls == "technical",
                                     retry_after=0, run_stopped=False, account_stopped=False)


def poster(*bodies):
    """Each call returns the next (status, body); the list of sent texts is on .sent."""
    queue, sent = list(bodies), []

    def post(body, key, timeout=0):
        sent.append(body["contents"][0]["parts"][0]["text"])
        status, parsed = queue.pop(0)
        return status, parsed, {}, 0.01, "" if status else "URLError: down"
    post.sent = sent
    return post


def speaker(gate, post, screen=lambda s: None):
    return G.Speaker("Sadaltager", "vp-tts-test", 3, gate=gate, post=post, screen=screen, key="k", sleep=lambda s: None)


class SpeakTests(unittest.TestCase):
    def setUp(self):
        try:
            import soundfile  # noqa: F401
        except Exception:
            self.skipTest("needs the Kokoro venv (soundfile)")
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        G._remember_refusal = lambda say, why: self.remembered.append((say, why))
        self.remembered = []

    def test_good_reply_becomes_a_wav_and_counts_tokens(self):
        gate, post = FakeGate(), poster((200, GOOD))
        sp = speaker(gate, post)
        info = sp.speak("One sentence.", self.dir / "a.wav")
        import soundfile as sf
        got = sf.info(str(self.dir / "a.wav"))
        self.assertEqual((got.samplerate, got.channels, got.frames), (24000, 1, 12000))
        self.assertEqual((info["audio_tokens"], info["text_tokens"], sp.audio_tokens), (13, 10, 13))
        self.assertEqual(gate.opened, [("vp-tts-test", 3, 1)])
        self.assertEqual(gate.reserved[0][2]["run"], "vp-tts-test")
        self.assertAlmostEqual(G.cost_usd(1_000_000, 1_000_000), 9.5)

    def test_refusal_stops_the_run_and_is_never_sent_twice(self):
        gate, post = FakeGate(), poster((200, BLOCKED), (200, GOOD))
        with self.assertRaises(G.Stop) as cm:
            speaker(gate, post).speak("A hard sentence.", self.dir / "a.wav")
        self.assertIn("will not be sent again", str(cm.exception))
        self.assertEqual(post.sent, ["A hard sentence."])       # one send, no retry
        self.assertFalse((self.dir / "a.wav").exists())
        self.assertEqual(self.remembered[0][0], "A hard sentence.")

    def test_audio_free_reply_is_not_accepted(self):
        blank = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ""}]}}], "usageMetadata": USE}
        gate, post = FakeGate(), poster((200, blank))
        with self.assertRaises(G.Stop):
            speaker(gate, post).speak("Quiet.", self.dir / "a.wav")
        self.assertEqual(gate.settled, ["silent_blank"])

    def test_screened_sentence_never_reaches_the_guard_or_google(self):
        gate, post = FakeGate(), poster((200, GOOD))
        with self.assertRaises(G.Stop) as cm:
            speaker(gate, post, screen=lambda s: "refused by agy/gemini on 2026-11-12").speak("Text.", self.dir / "a.wav")
        self.assertIn("not sent to Gemini", str(cm.exception))
        self.assertEqual((gate.reserved, post.sent), ([], []))

    def test_guard_denials_stop_cleanly(self):
        with self.assertRaises(G.Stop):
            speaker(FakeGate(deny_open="needs_owner_yes"), poster())
        gate, post = FakeGate(deny_reserve="quarantined"), poster((200, GOOD))
        with self.assertRaises(G.Stop):
            speaker(gate, post).speak("Text.", self.dir / "a.wav")
        self.assertEqual(post.sent, [])

    def test_a_network_fault_is_retried_a_bounded_number_of_times(self):
        gate, post = FakeGate(), poster((None, None), (200, GOOD))
        speaker(gate, post).speak("Text.", self.dir / "a.wav")
        self.assertEqual(gate.settled, ["technical", "ok"])
        gate, post = FakeGate(), poster((None, None), (None, None), (None, None), (200, GOOD))
        with self.assertRaises(G.Stop):
            speaker(gate, post).speak("Text.", self.dir / "b.wav")
        self.assertEqual(len(post.sent), G.TECH_TRIES)

    def test_cache_means_a_second_run_speaks_only_what_is_new(self):
        import build_audio as ba
        cache = ba.PartialCache("w", "s_english", G.voice_label("Sadaltager"), {"engine": "gemini", "model": G.MODEL},
                                root=self.dir / "partial")
        gate, post = FakeGate(), poster((200, GOOD), (200, GOOD))
        wavs, stats = G.speak_all(speaker(gate, post), cache, ["One.", "Two."], 1.0)
        self.assertEqual((stats["spoken"], stats["reused"], len(wavs)), (2, 0, 2))
        gate2, post2 = FakeGate(), poster((200, GOOD))
        wavs2, stats2 = G.speak_all(speaker(gate2, post2), cache, ["One.", "Two changed.", "Two."], 1.0)
        self.assertEqual((stats2["spoken"], stats2["reused"]), (1, 2))
        self.assertEqual(post2.sent, ["Two changed."])
        other = ba.PartialCache("w", "s_english", G.voice_label("Kore"), {"engine": "gemini", "model": G.MODEL},
                                root=self.dir / "partial")
        self.assertIsNone(other.get("One."))                    # another voice reuses nothing

    def test_adopt_takes_a_file_only_when_its_length_matches_the_row(self):
        import build_audio as ba
        import subprocess
        old = self.dir / "old"
        old.mkdir()
        for i, secs in enumerate((1.0, 2.0, 0.5)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", str(secs),
                            "-c:a", "pcm_s16le", str(old / ("s_english_%04d.wav" % i))], check=True)
        rows = [{"t": "One.", "s": 0.0, "e": 1.0}, {"t": "Two.", "s": 1.0, "e": 2.0},   # file 1 is 2 s, row says 1 s
                {"t": "Three.", "s": 2.0, "e": 2.5}, {"t": "Four.", "s": 2.5, "e": 3.0}]  # row 3 has no file
        cache = ba.PartialCache("w", "s_english", G.voice_label("Sadaltager"), G.SETTINGS, root=self.dir / "partial")
        got = G.adopt(cache, rows, old, "s_english", lambda x: x)
        self.assertEqual((got["adopted"], got["length_differs"], got["missing"]), (2, 1, 1))
        self.assertIsNotNone(cache.get("One."))
        self.assertIsNone(cache.get("Two."))
        self.assertEqual(G.adopt(cache, rows, old, "s_english", lambda x: x)["already"], 2)

    def test_no_converter_call_can_read_the_keyboard(self):
        # 26 Nov 2026: started from a tmux session, ffmpeg read the terminal and the whole run was frozen.
        import re
        src = (HERE / "gemini_narrate.py").read_text()
        calls = re.findall(r'\["ffmpeg",[^\]]*\]', src)
        self.assertGreaterEqual(len(calls), 3)
        for c in calls:
            self.assertIn('"-nostdin"', c, c)
        self.assertEqual(src.count("subprocess.run("), src.count("stdin=subprocess.DEVNULL"))

    def test_each_sentence_is_its_own_job_for_the_guard(self):
        gate, post = FakeGate(), poster((200, GOOD), (200, GOOD))
        sp = speaker(gate, post)
        sp.speak("And he said this.", self.dir / "a.wav")
        sp.speak("And he said that.", self.dir / "b.wav")
        a, b = gate.reserved[0][2]["setting"], gate.reserved[1][2]["setting"]
        self.assertTrue(a.startswith("viapatrum-tts/%s/Sadaltager/s-" % G.MODEL))
        self.assertNotEqual(a, b)

    def test_audio_lost_after_a_good_reply_is_asked_again_once(self):
        # 26 Nov 2026: a frozen run lost the audio of a sentence the guard had already answered.
        first = FakeGate()
        speaker(first, poster((200, GOOD))).speak("Lost sentence.", self.dir / "a.wav")
        done = first.reserved[0][2]["setting"]
        gate, post = FakeGate(done_settings=[done]), poster((200, GOOD))
        sp = speaker(gate, post)
        sp.speak("Lost sentence.", self.dir / "b.wav")
        self.assertEqual(gate.reserved[0][2]["setting"], done + "/retake-1")
        self.assertEqual((sp.retakes, post.sent), (1, ["Lost sentence."]))
        with self.assertRaises(G.Stop):      # the retake is refused too: stop, never a third label
            speaker(FakeGate(done_settings=["*"]), poster((200, GOOD))).speak("Lost sentence.", self.dir / "c.wav")

    def test_a_screened_sentence_is_held_back_and_the_rest_is_read(self):
        # 26 Nov 2026: one screened sentence of 6,426 stopped a nine-hour reading in its first hour.
        import build_audio as ba
        cache = ba.PartialCache("w", "s_english", G.voice_label("Sadaltager"), {"engine": "gemini", "model": G.MODEL},
                                root=self.dir / "partial")
        screen = lambda s: "input looks like harm_to_children content" if "Herod" in s else None
        gate, post = FakeGate(), poster((200, GOOD), (200, GOOD))
        held = []
        wavs, stats = G.speak_all(speaker(gate, post, screen=screen), cache, ["One.", "Herod did it.", "Three."], 1.0, held)
        self.assertEqual(post.sent, ["One.", "Three."])                  # the held sentence never left the Mac
        self.assertEqual((stats["spoken"], stats["held"], wavs[1]), (2, 1, None))
        self.assertEqual([h["say"] for h in held], ["Herod did it."])
        self.assertIsNone(cache.get("Herod did it."))
        with self.assertRaises(G.Screened):                              # with no list to hold it, it stops as before
            G.speak_all(speaker(FakeGate(), poster(), screen=screen), cache, ["Herod did it."], 1.0)
        src = (HERE / "gemini_narrate.py").read_text()                   # publish refuses while anything is held
        self.assertLess(src.index("if held:"), src.index("_join_mp3(wavs, mp3)"))

    def test_stand_in_only_for_held_sentences_at_the_loudness_of_its_neighbours(self):
        # 27 Nov 2026: Google refused one sentence of Origen and the screen holds one more; neither may go to Gemini.
        import numpy as np
        import soundfile as sf
        import build_audio as ba
        cache = ba.PartialCache("w", "s_english", G.voice_label("Sadaltager"), G.SETTINGS, root=self.dir / "partial")

        def tone(path, amp):
            sf.write(str(path), (amp * np.sin(np.arange(12000) / 10.0)).astype("float32"), 24000, format="WAV", subtype="PCM_16")

        def rms(path):
            data, _ = sf.read(str(path), dtype="float32")
            return float(np.sqrt(np.mean(data ** 2)))
        says = ["One.", "Herod did it.", "Three.", "Not spoken yet."]
        for say in ("One.", "Three."):                      # Gemini's own recordings, quiet
            final = cache.target(say)
            scratch = cache.scratch(final)
            tone(scratch, 0.1)
            cache.commit(scratch, final, say)
        spoken = []

        def local(say, wav, voice):
            spoken.append((say, voice))
            tone(wav, 0.6)                                  # the local voice comes out much louder
        screen = lambda s: "input looks like harm_to_children content" if "Herod" in s else None
        rows = G.stand_in(cache, says, screen, local)
        self.assertEqual(spoken, [("Herod did it.", G.STANDIN_VOICE)])       # the unscreened gap is Gemini's to speak
        self.assertEqual([(r["sentence"], r["voice"]) for r in rows], [(2, "bm_daniel")])
        self.assertIsNone(cache.get("Not spoken yet."))
        self.assertAlmostEqual(rms(cache.get("Herod did it.")), rms(cache.get("One.")), delta=0.005)
        self.assertEqual(G.stand_in(cache, says, screen, local), [])         # a second pass does nothing

    def test_money_limit_stops_before_the_next_call(self):
        import build_audio as ba
        cache = ba.PartialCache("w", "s_english", G.voice_label("Sadaltager"), {"engine": "gemini", "model": G.MODEL},
                                root=self.dir / "partial")
        gate, post = FakeGate(), poster((200, GOOD), (200, GOOD))
        with self.assertRaises(G.Stop) as cm:
            G.speak_all(speaker(gate, post), cache, ["One.", "Two."], 0.0001)
        self.assertIn("reached the limit", str(cm.exception))
        self.assertEqual(post.sent, ["One."])


if __name__ == "__main__":
    unittest.main()
