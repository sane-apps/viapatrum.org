#!/usr/bin/env python3
"""Read a work aloud in a Gemini voice, one sentence a call, through the provider guard.

Why (owner, 20 Nov 2026: "doesnt our included gemini credit give us the same voice", then "yes do it"): Google's
credit pays for Gemini speech, so a work that is new narration in substance (Origen, Against Celsus) is read
whole in one Gemini voice instead of the paid Aura-2 voice. Spark read the first such work on 15 Nov 2026
(Tertullian, On the Flesh of Christ, voice Sadaltager) with a one-off driver; this file is that driver made
general, and it adds what the fleet rules of 18 Nov require:

- every call goes through the provider guard (account gemini:owner): reserve, send, settle. A batch over 50 calls
  needs the owner's recorded yes there; a stop or a refusal ends the run.
- an input the provider refused, or that the topic screen flags, is never sent again. The run stops and says so.
- spoken sentences are kept in build_audio's resume cache, keyed by text + voice + model, so a stopped run
  continues and a changed sentence is spoken again.

usage (run with the Kokoro venv python, which has soundfile):  source ~/.config/nv/env first
  gemini_narrate.py smoke                              one invented sentence, no book text: proves key, guard, audio
  gemini_narrate.py pilot WORK --stem STEM --out DIR   first sentences of one passage as a sample mp3 with the
                     [--sentences 40] [--voice Sadaltager] [--max-usd 1.00]     measured cost; publishes nothing
  gemini_narrate.py publish WORK --max-usd N [--dry-run] [--voice Sadaltager] [--stems a_english,b_english]
                     [--adopt-dir DIR]      the whole work in one voice: every sentence spoken or taken from the
                     cache, one mp3 per passage, upload to R2 (audio_r2.sync), then ONE manifest write in its
                     final form, then check_audiobook.py. --dry-run prints the plan and what it would cost and
                     sends nothing. Nothing is published unless every passage is complete. --adopt-dir takes
                     sentence files of an earlier one-off run (STEM_0000.wav ...) into the cache, each one only
                     when its length matches the timing the live manifest records for that sentence.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MODEL = "gemini-3.8-flash-tts"
ACCOUNT = "gemini:owner"
URL = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % MODEL
USD_PER_1M_AUDIO = 9.0   # Google's price page, read 20 Nov 2026: $9 per 1M audio tokens through 31 Dec 2026, $18 after
USD_PER_1M_TEXT = 0.5
MIN_AUDIO_BYTES = 4800   # 0.1 s of 24 kHz 16-bit mono
TECH_TRIES = 3           # the guard's own limit of technical attempts on one input
SMOKE_TEXT = "This is a short test of the reading voice, with no book text in it."

HERE = Path(__file__).resolve().parent
TRANSLATIONS = Path.home() / "SaneApps/clients/translations/scripts"
PROCESS = Path.home() / "SaneApps/infra/SaneProcess/scripts"


class Stop(Exception):
    """The run must end here. The message says why in plain words."""


class Screened(Stop):
    """The local screen held this sentence back; nothing was sent. The rest of the work does not depend on it."""


def voice_label(voice: str) -> str:
    return "gemini-" + voice.lower()


def cost_usd(audio_tokens: int, text_tokens: int) -> float:
    return audio_tokens * USD_PER_1M_AUDIO / 1e6 + text_tokens * USD_PER_1M_TEXT / 1e6


def _http_post(body: dict, key: str, timeout: float = 180.0):
    """(status, parsed body or None, headers, seconds, error text). Never raises."""
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r), dict(r.headers), time.time() - t, ""
    except urllib.error.HTTPError as e:
        try:
            parsed = json.loads(e.read().decode() or "{}")
        except ValueError:
            parsed = None
        return e.code, parsed, dict(e.headers), time.time() - t, ""
    except Exception as e:  # noqa: BLE001  network or timeout: the guard records it as technical
        return None, None, {}, time.time() - t, "%s: %s" % (type(e).__name__, str(e)[:200])


def _screen(say: str) -> str | None:
    """Why this sentence must not go to Gemini (the plan router's screen and its never-resend list), or None."""
    sys.path.insert(0, str(TRANSLATIONS))
    import plan_calls
    return plan_calls._screen("gemini-api/" + MODEL, "", say)


def _remember_refusal(say: str, why: str) -> None:
    """Tell the plan router too, so no text lane sends the same words to Gemini."""
    try:
        sys.path.insert(0, str(TRANSLATIONS))
        import plan_calls
        model = "gemini-api/" + MODEL
        plan_calls._quarantine(plan_calls._family(model), plan_calls._input_hash("", say), model, why, say)
    except Exception:  # noqa: BLE001  the guard's own quarantine already holds it
        pass


def _write_wav(inline: dict, wav: Path) -> None:
    """Gemini's inline audio (raw 16-bit PCM, or a wav) as 24 kHz mono s16 at `wav`."""
    raw = base64.b64decode(inline["data"])
    mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
    tmp = wav.with_suffix(".raw%d" % os.getpid())
    tmp.write_bytes(raw)
    try:
        if "wav" in mime:
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(tmp)]
        else:  # audio/L16;codec=pcm;rate=24000
            rate = mime.split("rate=")[1].split(";")[0].strip() if "rate=" in mime else "24000"
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "s16le", "-ar", rate, "-ac", "1", "-i", str(tmp)]
        # -nostdin and stdin from nowhere (26 Nov 2026): started from a tmux session, ffmpeg tried to read the
        # keyboard, and the system froze it and this program after the first sentence.
        p = subprocess.run(cmd + ["-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", "-f", "wav", str(wav)],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if p.returncode:
            raise Stop("could not turn the reply into a wav file: %s" % p.stderr[-200:])
    finally:
        tmp.unlink(missing_ok=True)


class Speaker:
    """One open batch on the provider guard. speak() is one sentence: screen, reserve, send, settle, write."""

    def __init__(self, voice: str, run: str, planned: int, *, gate=None, post=None, screen=None, key: str | None = None,
                 sleep=time.sleep):
        self.voice, self.run = voice, run
        self.post = post or _http_post
        self.screen = screen or _screen
        self.sleep = sleep
        self.key = key if key is not None else os.environ.get("GEMINI_API_KEY", "")
        if not self.key:
            raise Stop("GEMINI_API_KEY is not loaded (source ~/.config/nv/env first)")
        sys.path.insert(0, str(PROCESS))
        from provider_guard import Denied, LedgerError, Reply, Wait
        self._Denied, self._Ledger, self._Reply, self._Wait = Denied, LedgerError, Reply, Wait
        if gate is None:
            from provider_guard import Gate
            gate = Gate(ACCOUNT)
        self.gate = gate
        try:
            self.gate.open_batch(run, planned=planned, max_parallel=1)
        except Denied as d:
            raise Stop("the provider guard will not open this batch (%s): %s" % (getattr(d, "code", ""), str(d)[:300]))
        self.audio_tokens = self.text_tokens = self.calls = self.retakes = 0

    def speak(self, say: str, wav: Path) -> dict:
        why = self.screen(say)
        if why:
            raise Screened("not sent to Gemini: %s. Sentence starts: %r" % (why, say[:80]))
        body = {"contents": [{"parts": [{"text": say}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}}}}
        digest = hashlib.sha256((self.voice + "\x00" + say).encode()).hexdigest()
        input_id = "vp-tts-" + digest[:16]
        # Each sentence is its own job, so its fingerprint is in the setting (the guard's guide: "A different
        # question about the same text is a different job: say so in setting"). Without it the guard takes a
        # sentence that is nearly the same as an earlier one for a repeat and refuses it (already_done).
        # speak() is called only when no audio for this exact sentence is in the cache, so "already_done" for the
        # same sentence means its audio was lost after a good reply (26 Nov 2026: a frozen run). It is asked again
        # once, labelled as a retake; a refused or blank input is never asked again, whatever the setting.
        setting = "viapatrum-tts/%s/%s/s-%s" % (MODEL, self.voice, digest[:12])
        last = ""
        for _ in range(TECH_TRIES):
            try:
                try:
                    ticket = self.gate.reserve(say.encode(), input_id, setting=setting,
                                               run=self.run, expect_min_bytes=MIN_AUDIO_BYTES)
                except self._Denied as d:
                    if getattr(d, "code", "") != "already_done" or setting.endswith("/retake-1"):
                        raise
                    setting += "/retake-1"
                    self.retakes += 1
                    ticket = self.gate.reserve(say.encode(), input_id, setting=setting,
                                               run=self.run, expect_min_bytes=MIN_AUDIO_BYTES)
            except self._Wait as w:
                self.sleep(min(120.0, max(5.0, float(getattr(w, "retry_after", 0) or 5.0))))
                last = "guard said wait (%s)" % getattr(w, "code", "")
                continue
            except self._Denied as d:
                raise Stop("the provider guard refused this sentence (%s): %s" % (getattr(d, "code", ""), str(d)[:300]))
            except self._Ledger as e:
                raise Stop("the provider guard's ledger could not be read: %s" % e)
            status, parsed, headers, seconds, err = self.post(body, self.key)
            self.calls += 1
            reply = (self._Reply(timed_out=True, stderr=err, seconds=seconds) if status is None
                     else self._Reply(http_status=status, body=parsed, headers=headers, seconds=seconds))
            res = self.gate.settle(ticket, reply)
            if res.cls == "ok":
                part = parsed["candidates"][0]["content"]["parts"][0]
                _write_wav(part.get("inlineData") or part.get("inline_data"), wav)
                usage = parsed.get("usageMetadata") or {}
                audio = sum(int(d.get("tokenCount", 0)) for d in usage.get("candidatesTokensDetails") or []
                            if d.get("modality") == "AUDIO") or int(usage.get("candidatesTokenCount", 0))
                text = int(usage.get("promptTokenCount", 0))
                self.audio_tokens += audio
                self.text_tokens += text
                return {"audio_tokens": audio, "text_tokens": text, "seconds": round(seconds, 2)}
            if res.cls == "technical" and res.may_retry and not res.run_stopped and not res.account_stopped:
                last = "technical: %s" % (res.cause or res.detail)
                self.sleep(min(120.0, max(5.0, float(res.retry_after or 30.0))))
                continue
            if res.cls != "technical":   # refused, blank or unrecognised: never sent again
                _remember_refusal(say, "%s: %s" % (res.cls, res.detail))
            raise Stop("Gemini did not speak this sentence (%s: %s)%s. It will not be sent again. Sentence starts: %r"
                       % (res.cls, res.detail or res.cause, "; the guard stopped the account" if res.account_stopped
                          else "; the guard stopped this run" if res.run_stopped else "", say[:80]))
        raise Stop("gave up on one sentence after %d tries (%s)" % (TECH_TRIES, last))


def speak_all(speaker: Speaker, cache, says: list[str], max_usd: float, held: list | None = None) -> tuple[list[Path], dict]:
    """A wav for every sentence, from the cache where it holds one. Stops before the money limit is passed.
    With a `held` list, a sentence the local screen holds back is noted there and the reading goes on (its place in
    the returned list is None); the caller must not publish while the list is not empty. 26 Nov 2026: one sentence
    of 6,426 (Herod and the children of Bethlehem) stopped a nine-hour reading at its first hour."""
    wavs: list[Path] = []
    stats = {"sentences": len(says), "reused": 0, "spoken": 0, "held": 0}
    for say in says:
        got = cache.get(say)
        if got is None:
            if cost_usd(speaker.audio_tokens, speaker.text_tokens) >= max_usd:
                raise Stop("reached the limit of $%.2f for this run after %d sentences" % (max_usd, stats["spoken"]))
            final = cache.target(say)
            if final is None:
                raise Stop("the resume cache cannot be written (disk short?), so nothing would survive a stop")
            scratch = cache.scratch(final)
            try:
                speaker.speak(say, scratch)
            except Screened as e:
                if held is None:
                    raise
                held.append({"say": say, "why": str(e)})
                stats["held"] += 1
                print("  held back, not sent: %s" % str(e)[:260], flush=True)
                wavs.append(None)
                continue
            cache.commit(scratch, final, say)
            got = final
            stats["spoken"] += 1
        else:
            stats["reused"] += 1
        wavs.append(got)
    return wavs, stats


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=noprint_wrappers=1:nokey=1", str(path)], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def _join_mp3(wavs: list[Path], mp3: Path) -> None:
    listing = mp3.with_suffix(".concat.txt")
    listing.write_text("".join("file '%s'\n" % w for w in wavs))
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-b:a", "128k", str(mp3)], check=True, stdin=subprocess.DEVNULL)
    finally:
        listing.unlink(missing_ok=True)


SETTINGS = {"engine": "gemini", "model": MODEL}
ADOPT_TOLERANCE_S = 0.08


def adopt(cache, rows: list[dict], wav_dir: Path, stem: str, to_say) -> dict:
    """Sentence files of an earlier one-off run (STEM_0000.wav in row order) into the cache. A file is taken only
    when its length equals the span the live manifest records for that row, which proves file i is row i."""
    out = {"rows": len(rows), "adopted": 0, "already": 0, "missing": 0, "length_differs": 0}
    for i, row in enumerate(rows):
        say = to_say(str(row.get("t", "")))
        src = wav_dir / ("%s_%04d.wav" % (stem, i))
        if not src.is_file():
            out["missing"] += 1
            continue
        if cache.get(say) is not None:
            out["already"] += 1
            continue
        span = float(row.get("e", 0)) - float(row.get("s", 0))
        if abs(_duration(src) - span) > ADOPT_TOLERANCE_S:
            out["length_differs"] += 1
            continue
        final = cache.target(say)
        if final is None:
            break
        scratch = cache.scratch(final)
        shutil.copyfile(src, scratch)
        cache.commit(scratch, final, say)
        out["adopted"] += 1
    cache.hits = 0
    return out


STANDIN_VOICE = "bm_daniel"      # the site's own free narrator (build_audio.VOICE), on the Mini, no network


def _local_speak(say: str, wav: Path, voice: str) -> None:
    """One sentence in the local Kokoro voice, 24 kHz mono."""
    import soundfile as sf
    import torch
    sys.path.insert(0, str(HERE))
    import build_audio as ba
    pipeline, _fallback, _mlx = ba._load_engine()
    if pipeline is None:
        raise Stop("the local voice is not loaded (KOKORO_ENGINE must be torch for a stand-in)")
    clip = torch.cat([audio for _, _, audio in pipeline(say, voice=voice, speed=ba.SPEED)])
    sf.write(str(wav), clip.numpy(), 24000, format="WAV", subtype="PCM_16")


def _match_loudness(wav: Path, neighbours: list[Path]) -> float:
    """Bring wav to the average loudness (RMS) of its neighbours, peak kept under 0.98. Returns the gain used."""
    import numpy as np
    import soundfile as sf

    def rms(path) -> float:
        data, _rate = sf.read(str(path), dtype="float32")
        return float(np.sqrt(np.mean(data ** 2))) if len(data) else 0.0
    want = [r for r in (rms(n) for n in neighbours) if r > 0]
    data, rate = sf.read(str(wav), dtype="float32")
    have = float(np.sqrt(np.mean(data ** 2))) if len(data) else 0.0
    if not want or have <= 0:
        return 1.0
    gain = min((sum(want) / len(want)) / have, 0.98 / (float(np.max(np.abs(data))) or 1.0))
    sf.write(str(wav), data * gain, rate, format="WAV", subtype="PCM_16")
    return round(gain, 3)


def stand_in(cache, says: list[str], screen, local, voice: str = STANDIN_VOICE) -> list[dict]:
    """A local-voice recording, at the loudness of its neighbours, for each sentence that has no audio and that the
    screen will not let go to Gemini (held by the word list, or refused once and never to be resent). A sentence the
    screen allows is never stood in for: it is Gemini's to speak. 27 Nov 2026, Origen, Against Celsus: Google
    refused one sentence of 6,426 and the screen holds one more."""
    out = []
    for i, say in enumerate(says):
        if cache.get(say) is not None:
            continue
        why = screen(say)
        if not why:
            continue
        final = cache.target(say)
        if final is None:
            raise Stop("the resume cache cannot be written (disk short?)")
        scratch = cache.scratch(final)
        local(say, scratch, voice)
        near = [w for w in (cache.get(says[j]) for j in (i - 2, i - 1, i + 1, i + 2) if 0 <= j < len(says)) if w is not None]
        gain = _match_loudness(scratch, near)
        cache.commit(scratch, final, say)
        out.append({"sentence": i + 1, "voice": voice, "why": why[:160], "gain": gain,
                    "seconds": round(_duration(final), 2), "starts": say[:60]})
    cache.hits = 0
    return out


def _standins_path(ba, work: str) -> Path:
    return ba._partial_root() / work / "stand-ins.jsonl"


def cmd_standin(a) -> int:
    sys.path.insert(0, str(HERE))
    import build_audio as ba
    from speak_text import speak_text
    lock = ba._hold_next_lock()      # never a second Kokoro model beside the narrator
    if lock is None:
        print("stand-in: another narrator holds the lock; try again later", flush=True)
        return ba.EX_TEMPFAIL
    label = voice_label(a.voice)
    rows = []
    for eng in sorted((ba.BOOKS / a.work / "translations").glob("*_english.json")):
        sentences, _parts, _sig, _qv = ba._passage_plan(eng, None)
        if not sentences:
            continue
        cache = ba.PartialCache(a.work, eng.stem, label, SETTINGS)
        for r in stand_in(cache, [speak_text(x) for x in sentences], _screen, _local_speak, a.local_voice):
            rows.append(dict(r, stem=eng.stem, at=time.strftime("%Y-%m-%dT%H:%M:%S%z")))
    if rows:
        path = _standins_path(ba, a.work)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    for r in rows:
        print("stand-in %s sentence %d: %s, %.1f s, gain %.2f (%s)" % (r["stem"], r["sentence"], r["voice"], r["seconds"],
                                                                      r["gain"], r["why"][:70]), flush=True)
    print(json.dumps({"work": a.work, "stand_ins": len(rows)}))
    return 0


def cmd_publish(a) -> int:
    sys.path.insert(0, str(HERE))
    import build_audio as ba
    import audio_r2
    from speak_text import speak_text
    label = voice_label(a.voice)
    folder = ba.BOOKS / a.work / "translations"
    files = (ba._english_files(a.work, [x for x in a.stems.split(",") if x]) if a.stems
             else sorted(folder.glob("*_english.json")))
    if not files:
        raise Stop("no English passages for %s" % a.work)
    old = ba._old_manifest(a.work)
    plans = []
    for eng in files:
        sentences, _parts, sig, _qv = ba._passage_plan(eng, None)
        if not sentences:
            continue
        cache = ba.PartialCache(a.work, eng.stem, label, SETTINGS)
        says = [speak_text(x) for x in sentences]
        if a.adopt_dir:
            prev = old["passages"].get(eng.stem) or {}
            if (prev.get("voice") or old.get("voice")) == label and prev.get("sentences"):
                print("adopt %s: %s" % (eng.stem, json.dumps(adopt(cache, prev["sentences"], Path(a.adopt_dir), eng.stem, speak_text))),
                      flush=True)
            else:
                print("adopt %s: skipped, the live recording is not in %s" % (eng.stem, label), flush=True)
        todo = [x for x in says if cache.get(x) is None]
        cache.hits = 0
        plans.append({"stem": eng.stem, "sentences": sentences, "says": says, "sig": sig, "cache": cache,
                      "to_speak": len(todo), "chars_to_speak": sum(len(x) for x in todo)})
    calls = sum(p["to_speak"] for p in plans)
    chars = sum(p["chars_to_speak"] for p in plans)
    for p in plans:
        print("  %-40s %5d sentences, %5d to speak, %5d in the cache" % (p["stem"], len(p["says"]), p["to_speak"],
                                                                        len(p["says"]) - p["to_speak"]), flush=True)
    print("plan: %d passages, %d sentences, %d calls to make, %d characters to speak, about $%.2f at the rate "
          "measured on 20 Nov 2026 ($0.0148 per 1,000 characters); limit for this run $%.2f"
          % (len(plans), sum(len(p["says"]) for p in plans), calls, chars, chars / 1000 * 0.0148, a.max_usd), flush=True)
    if a.dry_run:
        return 0
    run = a.run or _run_name(a.work, "work")
    speaker = Speaker(a.voice, run, planned=max(1, calls))
    done, held = [], []
    for p in plans:   # every passage complete before anything is published
        wavs, stats = speak_all(speaker, p["cache"], p["says"], a.max_usd, held)
        print("  %s: %d spoken, %d from the cache, %d held back" % (p["stem"], stats["spoken"], stats["reused"], stats["held"]),
              flush=True)
        done.append((p, wavs, stats))
    if held:
        raise Stop("every other sentence is kept, but %d sentence(s) were held back by the local screen and not sent, "
                   "so nothing is published: %s" % (len(held), " | ".join(h["say"][:80] for h in held)))
    out_dir = ba.OUT / a.work
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"work": a.work, "voice": label, "quote_voice": None, "passages": {}}
    pending_rows, total = [], 0
    for p, wavs, stats in done:
        offsets = ba.sentence_offsets(wavs)
        mp3 = out_dir / (p["stem"] + ".mp3")
        _join_mp3(wavs, mp3)
        want, got = (offsets[-1][1] if offsets else 0.0), _duration(mp3)
        if abs(want - got) > 1.0:
            raise Stop("%s: the joined mp3 is %.1f s but its sentences add up to %.1f s; nothing published" % (p["stem"], got, want))
        key = audio_r2.file_key(mp3, "narration/" + a.work, p["stem"])
        pending_rows.append({"src": str(mp3), "key": key})
        manifest["passages"][p["stem"]] = {"audio": "%s/%s" % (ba.AUDIO_PUBLIC, key), "voice": label, "quote_voice": None,
                                           "sentences": ba.timing_rows(p["sentences"], offsets, p["sig"]),
                                           "r2_key": key, "bytes": mp3.stat().st_size}
        total += len(p["sentences"])
    pending = ba._partial_root() / a.work / "r2-pending.jsonl"
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text("".join(json.dumps(r) + "\n" for r in pending_rows))
    rc = audio_r2.sync(pending)
    if rc != 0:
        raise Stop("the upload to R2 returned %d; the live manifest is unchanged" % rc)
    ba._write_manifest(a.work, manifest, total)
    for p, _wavs, stats in done:
        ba._audit(a.work, p["stem"], len(p["sentences"]), stats["reused"], stats["spoken"])
    usd = cost_usd(speaker.audio_tokens, speaker.text_tokens)
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "work": a.work, "voice": label, "model": MODEL, "run": run,
           "passages": len(done), "sentences": total, "spoken": sum(s["spoken"] for _p, _w, s in done),
           "audio_tokens": speaker.audio_tokens, "text_tokens": speaker.text_tokens, "usd": round(usd, 4)}
    try:   # sentences read in the local stand-in voice, so the record of the recording says so
        row["stand_ins"] = [{k: r.get(k) for k in ("stem", "sentence", "voice")}
                            for r in map(json.loads, _standins_path(ba, a.work).read_text().splitlines())]
    except (OSError, ValueError):
        pass
    with open(ba.OUT / "gemini-narration-ledger.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    check = subprocess.run([sys.executable, str(HERE / "check_audiobook.py"), a.work], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
    print((check.stdout or check.stderr).strip()[-600:], flush=True)
    print(json.dumps(dict(row, done=True, check_audiobook_exit=check.returncode)))
    return 0 if check.returncode == 0 else 1


def _run_name(work: str, kind: str) -> str:
    return "vp-tts-%s-%s-%s" % (kind, work[:40], time.strftime("%Y%m%d"))


def cmd_smoke(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    wav = out / "smoke.wav"
    speaker = Speaker(a.voice, _run_name("smoke", "smoke"), planned=1)
    info = speaker.speak(SMOKE_TEXT, wav)
    print(json.dumps({"ok": True, "voice": a.voice, "wav": str(wav), "seconds_of_audio": round(_duration(wav), 2),
                      **info, "usd": round(cost_usd(speaker.audio_tokens, speaker.text_tokens), 5)}))
    return 0


def cmd_pilot(a) -> int:
    sys.path.insert(0, str(HERE))
    import build_audio as ba
    from speak_text import speak_text
    eng = ba._english_files(a.work, [a.stem])[0]
    sentences = ba._passage_plan(eng, None)[0][:a.sentences]
    says = [speak_text(s) for s in sentences]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache = ba.PartialCache(a.work, a.stem, voice_label(a.voice), SETTINGS)
    todo = sum(1 for s in says if cache.get(s) is None)
    cache.hits = 0
    speaker = Speaker(a.voice, _run_name(a.work, "pilot"), planned=max(1, todo))
    wavs, stats = speak_all(speaker, cache, says, a.max_usd)
    mp3 = out / ("%s-%s-%s-first%d.mp3" % (a.work, a.stem, voice_label(a.voice), len(says)))
    _join_mp3(wavs, mp3)
    seconds = _duration(mp3)
    chars = sum(len(s) for s in says)
    usd = cost_usd(speaker.audio_tokens, speaker.text_tokens)
    report = {"work": a.work, "stem": a.stem, "voice": voice_label(a.voice), "model": MODEL, **stats,
              "characters": chars, "seconds_of_audio": round(seconds, 1), "audio_tokens": speaker.audio_tokens,
              "text_tokens": speaker.text_tokens, "usd": round(usd, 4),
              "usd_per_1000_characters": round(usd / chars * 1000, 5) if chars and stats["spoken"] == len(says) else None,
              "mp3": str(mp3), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (out / "pilot-report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read a work aloud in a Gemini voice.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("smoke")
    s.add_argument("--voice", default="Sadaltager")
    s.add_argument("--out", required=True)
    p = sub.add_parser("pilot")
    p.add_argument("work")
    p.add_argument("--stem", required=True)
    p.add_argument("--sentences", type=int, default=40)
    p.add_argument("--voice", default="Sadaltager")
    p.add_argument("--max-usd", type=float, default=1.0)
    p.add_argument("--out", required=True)
    w = sub.add_parser("publish")
    w.add_argument("work")
    w.add_argument("--voice", default="Sadaltager")
    w.add_argument("--stems", default="")
    w.add_argument("--max-usd", type=float, required=True)
    w.add_argument("--adopt-dir", default="")
    w.add_argument("--run", default="")
    w.add_argument("--dry-run", action="store_true")
    d = sub.add_parser("standin")
    d.add_argument("work")
    d.add_argument("--voice", default="Sadaltager")
    d.add_argument("--local-voice", default=STANDIN_VOICE)
    a = ap.parse_args(argv)
    try:
        return {"smoke": cmd_smoke, "pilot": cmd_pilot, "publish": cmd_publish, "standin": cmd_standin}[a.cmd](a)
    except Stop as e:
        print("STOPPED: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
