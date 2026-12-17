#!/usr/bin/env python3
"""Sentence-tracked audiobook renderer for fathers.site works (Kokoro TTS).

Pilot: one work at a time. Run with the Kokoro venv python (Mini-only):
  ~/Models/kokoro/.venv/bin/python scripts/build_audio.py amphilochius-in-zacchaeum

For each English passage file: sentence-split (boundary-only breaks, never
mid-word), render one wav per sentence with a single loaded voice, concat to
one mp3 per passage with ffmpeg, and write a sentence timing manifest consumed
by the read-along player. Output: outputs/audio/<work>/ (gitignored; the site
build copies it into dist/).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOKS = Path.home() / "SaneApps/clients/translations/books"
OUT = ROOT / "outputs" / "audio"


def _now() -> str:
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _say(msg: str, err: bool = False) -> None:
    """One log line with its ISO time (2026-10-06: the drain log had none)."""
    print("%s %s" % (_now(), msg), file=sys.stderr if err else sys.stdout, flush=True)

# Default narrator for NEW works: am_michael (rules B6, owner pick by ear Nov 22 2026; matches
# the Wesley pipeline). Recorded works keep their recorded voice (work_voices, B3/B4); this
# never re-voices anything. Was bm_daniel until Dec 9 2026 (reconciled by pipeline enforcement).
VOICE = "am_michael"
# Defaults for NEW works on the Cloudflare engines (owner 2026-10-09: Aura-2 arcas
# narrates, Aura-2 mars reads Scripture quotations; Muse rejected as too manual).
# A recorded work keeps its own voices; these never re-voice anything.
DEFAULT_CF_SPEAKER = "arcas"
DEFAULT_QUOTE_VOICE = "mars"
# "cf": Workers AI speaks, the Mini joins and uploads. "cf-worker": the
# viapatrum-narrator Worker speaks, joins and writes the mp3 to R2 itself.
CF_ENGINES = ("cf", "cf-worker")
AUDIO_PUBLIC = os.environ.get("AUDIO_BASE", "https://audio.viapatrum.org").rstrip("/")
LANG = "b"
SPEED = 1.0
MP3_BITRATE = "64k"


def _voice_name() -> str:
    """The DEFAULT narrator: only for a work that has no voice of its own yet.

    Audiobook voice rule (owner 2026-10-09, clients/translations/docs/SOP.md):
    one narrator voice and one Scripture-quotation voice per work, kept for
    every part of it; different works may differ; never one site-wide voice.
    A recorded work keeps the voices in its manifest (work_voices,
    restem_voices); this is not a lock on the whole site."""
    import os
    if os.environ.get("KOKORO_ENGINE") in CF_ENGINES:
        return "aura-2-" + (os.environ.get("CF_TTS_SPEAKER") or DEFAULT_CF_SPEAKER)
    return VOICE


def _default_quote_voice() -> str | None:
    """Default Scripture-quotation voice for a work with none recorded
    (CF_TTS_QUOTE_VOICE, else mars; Cloudflare engines only; set it empty for
    none). Owner 2026-10-09: keep a separate quotation voice."""
    if os.environ.get("KOKORO_ENGINE") in CF_ENGINES:
        return os.environ.get("CF_TTS_QUOTE_VOICE", DEFAULT_QUOTE_VOICE) or None
    return None


_KOKORO_VOICE = re.compile(r"[a-z][fm]_[a-z]+")
_AURA_VOICE = re.compile(r"aura-2-[a-z]+")


def _speakable(voice) -> bool:
    """True when the current engine can read in this narrator voice, so a
    work recorded in it can be fixed in that same voice."""
    if not voice:
        return False
    if voice == _voice_name():
        return True
    if os.environ.get("KOKORO_ENGINE") in CF_ENGINES:
        return bool(_AURA_VOICE.fullmatch(voice))
    return bool(_KOKORO_VOICE.fullmatch(voice))


def _cf_speaker(voice: str | None) -> str:
    """Aura-2 speaker for a manifest voice name: "aura-2-apollo" -> "apollo"."""
    voice = voice or _voice_name()
    return voice[len("aura-2-"):] if voice.startswith("aura-2-") else voice


def _majority(values: list):
    """Most common value (first seen wins a tie), or None for no values."""
    if not values:
        return None
    counts: dict = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return max(counts, key=lambda v: (counts[v], -values.index(v)))


def recorded_voice(manifest: dict | None) -> str | None:
    """The narrator a recorded work was read in: most of its passages' voice
    (a passage without one was read in the manifest's voice)."""
    manifest = manifest or {}
    passages = manifest.get("passages") or {}
    return _majority([v.get("voice") or manifest.get("voice") for v in passages.values()]) \
        or manifest.get("voice")


def recorded_quote_voice(manifest: dict | None) -> str | None:
    """The Scripture-quotation voice a recorded work was read with (None: the
    work has no separate quotation voice)."""
    manifest = manifest or {}
    passages = manifest.get("passages") or {}
    if passages:
        return _majority([v["quote_voice"] if "quote_voice" in v else manifest.get("quote_voice")
                          for v in passages.values()]) or None
    return manifest.get("quote_voice") or None


_UNSET = object()


def _book_setting(work: str, key: str):
    """A per-work audio choice from the book's book.yml (read only):
    `audio_voice: aura-2-apollo`, `audio_quote_voice: arcas` (or `none`).
    _UNSET when the book does not say."""
    try:
        text = (BOOKS / work / "book.yml").read_text(encoding="utf-8")
    except OSError:
        return _UNSET
    m = re.search(r"^%s:[ \t]*[\"']?([A-Za-z0-9_.-]*)[\"']?[ \t]*(?:#.*)?$" % re.escape(key), text, re.M)
    if not m:
        return _UNSET
    val = m.group(1)
    return None if val.lower() in ("", "none", "null", "off") else val


def work_voices(work: str, manifest: dict | None = None, voice: str | None = None,
                quote_voice=_UNSET) -> tuple[str, str | None]:
    """(narrator, quotation voice) for reading a work whole or for the first
    time. Each: explicit choice (CLI --voice / --quote-voice), else the
    book's book.yml audio_voice / audio_quote_voice, else the voice the work
    was recorded in (narrator: when this engine can still speak it), else the
    default. Never the default just because it is the default."""
    has_audio = bool((manifest or {}).get("passages"))
    if voice:
        if not _speakable(voice):
            raise SystemExit("voice %s cannot be spoken by engine %s"
                             % (voice, os.environ.get("KOKORO_ENGINE") or "torch"))
        narrator = voice
    else:
        chosen = _book_setting(work, "audio_voice")
        if chosen is not _UNSET and chosen and _speakable(chosen):
            narrator = chosen
        else:
            if chosen is not _UNSET and chosen:
                _say("%s: book.yml audio_voice %s cannot be spoken here; ignored" % (work, chosen), err=True)
            rec = recorded_voice(manifest) if has_audio else None
            narrator = rec if _speakable(rec) else _voice_name()
    if quote_voice is _UNSET:
        quote_voice = _book_setting(work, "audio_quote_voice")
    if quote_voice is _UNSET:
        quote_voice = (recorded_quote_voice(manifest) if has_audio else None) or _default_quote_voice()
    if os.environ.get("KOKORO_ENGINE") not in CF_ENGINES:
        quote_voice = None  # only the Cloudflare engines read quotations in a second voice
    return narrator, quote_voice or None


def restem_voices(manifest: dict) -> tuple[str, str | None]:
    """(narrator, quotation voice) for re-reading some files of a recorded
    work: exactly what the work was recorded in, so it never mixes voices.
    Only when the engine cannot speak its narrator any more (the caller
    forced it: AUDIO_RESTEM_OLD_VOICE=1 or --stems) does the default stand in."""
    rec = recorded_voice(manifest)
    narrator = rec if _speakable(rec) else _voice_name()
    qv = recorded_quote_voice(manifest)
    if os.environ.get("KOKORO_ENGINE") not in CF_ENGINES:
        qv = None
    return narrator, qv


def _mp3_bitrate() -> str:
    import os
    if os.environ.get("KOKORO_ENGINE") in CF_ENGINES:
        return "128k"  # owner 2026-10-03: 128 kbps narration
    return MP3_BITRATE
# Over this length a sentence may split once more, at clause marks only.
LONG_SENTENCE = 400

ABBREV = {
    "St.", "Ps.", "cf.", "e.g.", "i.e.", "etc.", "v.", "vv.", "ch.", "Ch.",
    "Gen.", "Ex.", "Lev.", "Num.", "Deut.", "Josh.", "Judg.", "Sam.", "Kgs.",
    "Chr.", "Ez.", "Neh.", "Est.", "Job.", "Prov.", "Eccl.", "Isa.", "Jer.",
    "Ezek.", "Dan.", "Hos.", "Matt.", "Mk.", "Lk.", "Jn.", "Rom.", "Cor.",
    "Gal.", "Eph.", "Phil.", "Col.", "Thess.", "Tim.", "Tit.", "Heb.", "Jas.",
    "Pet.", "Rev.", "No.", "no.", "vs.", "Dr.", "Mr.", "Mrs.", "Ms.",
}
TERMINAL = ".!?;:"


def split_sentences(text: str) -> list[str]:
    """Split into speakable chunks. Breaks only after terminal/clause marks
    at whitespace; never mid-word. Over-long sentences re-split at clause
    marks (comma, semicolon, colon, dash)."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    # Protect abbreviations and verse refs (32:1) from splitting.
    shielded = text
    for ab in sorted(ABBREV, key=len, reverse=True):
        shielded = shielded.replace(ab, ab.replace(".", "\u0001"))
    shielded = re.sub(r"(\d):(\d)", "\\1\x02\\2", shielded)
    out = []
    pattern = ".*?[.!?…][\"”')\\]]?(?=\\s+[A-Z0-9\u201c\"(]|$)"
    pos = 0
    for match in re.finditer(pattern, shielded):
        chunk = match.group(0).replace("\u0001", ".").replace("\u0002", ":").strip()
        pos = match.end()
        if not chunk:
            continue
        out.extend(_split_long(chunk) if len(chunk) > LONG_SENTENCE else [chunk])
    # Trailing fragment without terminal punctuation (tail of a paragraph).
    tail = shielded[pos:].replace("\u0001", ".").replace("\u0002", ":").strip()
    if tail:
        out.extend(_split_long(tail) if len(tail) > LONG_SENTENCE else [tail])
    return out


def _split_long(sentence: str) -> list[str]:
    """Clause-boundary fallback for over-long sentences. Never mid-word."""
    clauses = re.split("(?<=[,;:\u2014-])\\s+", sentence)
    if len(clauses) < 2:
        return [sentence]
    out, buf = [], ""
    for clause in clauses:
        if buf and len(buf) + 1 + len(clause) > LONG_SENTENCE:
            out.append(buf.strip())
            buf = clause
        else:
            buf = (buf + " " + clause).strip() if buf else clause
    if buf.strip():
        out.append(buf.strip())
    return out


def sentence_offsets(wavs: list[Path]) -> list[tuple[float, float]]:
    """(start, end) seconds per wav via ffprobe durations."""
    offsets, t = [], 0.0
    for wav in wavs:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(wav)],
            capture_output=True, text=True, check=True)
        dur = float(probe.stdout.strip())
        offsets.append((round(t, 3), round(t + dur, 3)))
        t += dur
    return offsets


from speak_text import read_text, speak_text as _site_speak_text


def _gate_dir_on_path() -> None:
    gate_dir = Path.home() / "SaneApps/infra/SaneProcess/scripts/viapatrum-youtube"
    if str(gate_dir) not in sys.path:
        sys.path.insert(0, str(gate_dir))


# Per-work override (grok decision, 10 Dec 2026 6:38 PM; scoped to one work, not site-wide): works whose
# English is a real numbered list whose points start with a word number_pause treats as a book name
# ("2. Timothy, who became bishop of Ephesus..."). Site-wide the label is kept bare ("2 Timothy"), which
# number_pause cannot tell from the epistle, so the digit is left in the synthesis text. For these works
# the leading label is spoken as words, the same "two. <point>" form the pronunciation gate and
# number_pause give every other label. Add a work here only by decision.
NUMBERED_LABEL_AS_WORDS = frozenset({"epiphanius-index-discipulorum"})


def speak_text(text: str, work: str | None = None) -> str:
    """What the engine is told to say: the site's own reading (verses, abbreviations) and then the
    Wesley synthesis prep (digits to words, heteronym respelling, pronunciation table; synthesis_prep.py,
    Dec 9 2026). A numbered point ("74 A temptation...") keeps its digit label, which number_pause
    speaks as words with the defined pause; only the point itself is prepared. Display text and the
    manifest keep the original English."""
    _gate_dir_on_path()
    import number_pause
    import synthesis_prep
    say = _site_speak_text(text)
    np_ = number_pause.split_numbered_point(say)
    if np_:
        if work in NUMBERED_LABEL_AS_WORDS and np_[0].isdigit():
            return synthesis_prep.cardinal_words(int(np_[0])) + ". " + synthesis_prep.prepare_synthesis_text(np_[1])[0]
        return np_[0] + " " + synthesis_prep.prepare_synthesis_text(np_[1])[0]
    return synthesis_prep.prepare_synthesis_text(say)[0]


_ENGINE = None


def _load_engine():
    """Cached: the Kokoro model is ~1.5 GB; load it once per process."""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = _load_engine_uncached()
    return _ENGINE


_SANE_LOCAL_KOKORO_URL_CACHE: str | None = None


def _sane_local_tts_wav(text: str, voice: str, speed: float, lang_code: str) -> bytes:
    """Synthesize one 24 kHz mono WAV via Beelink sane-kokoro (:11436, 4x2 kokoro-onnx, 8.1x RT)."""
    global _SANE_LOCAL_KOKORO_URL_CACHE
    import urllib.request
    env_url = (os.environ.get("SANE_LOCAL_KOKORO_URL") or "").strip().rstrip("/")
    defaults = ("http://10.77.0.2:11436", "http://100.125.21.57:11436")
    lang_map = {"b": "en-gb", "a": "en-us"}
    lang = lang_map.get(lang_code, lang_code)
    if voice[:2] in ("am", "af"):  # American Kokoro voices speak en-us whatever LANG says
        lang = "en-us"
    payload = json.dumps({"text": text, "voice": voice, "speed": float(speed), "lang": lang}).encode("utf-8")
    urls = []
    for u in (env_url, _SANE_LOCAL_KOKORO_URL_CACHE, *defaults):
        if u and u not in urls:
            urls.append(u)
    last_err = None
    for base in urls:
        req = urllib.request.Request(
            f"{base}/v1/tts",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                wav_bytes = r.read()
            _SANE_LOCAL_KOKORO_URL_CACHE = base
            return wav_bytes
        except Exception as exc:
            last_err = f"{base}: {type(exc).__name__}: {exc}"
    raise RuntimeError(f"sane-local Kokoro TTS failed ({last_err})")


def _load_engine_uncached():
    """One Kokoro voice. torch on CPU unless the environment says otherwise."""
    import os
    engine = os.environ.get("KOKORO_ENGINE", "torch")
    device = os.environ.get("KOKORO_DEVICE", "cpu")
    if engine in CF_ENGINES:
        return None, None, None
    if engine == "mlx":
        from mlx_audio.tts import load as mlx_load
        return None, None, mlx_load("mlx-community/Kokoro-82M-bf16")
    if engine == "sane-local":
        return "sane-local", None, None
    from kokoro import KPipeline  # local venv only
    pipeline = KPipeline(lang_code=LANG, device=device)
    fallback = KPipeline(lang_code=LANG, device="cpu") if device != "cpu" else None
    return pipeline, fallback, None


def reuse_plan(old: list[dict], new: list[str]) -> dict[int, tuple[float, float]]:
    """New sentence index -> (start, end) of the identical sentence already
    recorded. Text-matched in reading order, so a corrected sentence is the
    only one read again; everything around it keeps its recording."""
    import difflib
    old_texts = [str(s.get("t", "")) for s in old]
    plan: dict[int, tuple[float, float]] = {}
    matcher = difflib.SequenceMatcher(None, old_texts, new, autojunk=False)
    for a, b, size in matcher.get_matching_blocks():
        for k in range(size):
            seg = old[a + k]
            start, end = float(seg.get("s", 0)), float(seg.get("e", 0))
            if end > start:
                plan[b + k] = (start, end)
    return plan


def _join_wavs(parts: list[Path], wav: Path) -> None:
    """One sentence from its parts (narrator and quotation voices), 24 kHz mono."""
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for part in parts:
        cmd += ["-i", str(part)]
    cmd += ["-filter_complex", "".join("[%d:a]" % k for k in range(len(parts)))
            + "concat=n=%d:v=0:a=1[a]" % len(parts), "-map", "[a]", "-ar", "24000", "-ac", "1", str(wav)]
    subprocess.run(cmd, check=True)


def _cut_wav(mp3: Path, start: float, end: float, wav: Path) -> None:
    """Decode one sentence span of an existing recording to a 24 kHz wav."""
    # Seek before -i: ffmpeg jumps to the sentence instead of decoding the
    # whole file up to it (2026-10-05: 0.5 s vs 15 s per cut at the end of an
    # 11 h recording). Measured against the old form: max difference 1 of
    # 32768 in the first ~50 ms (decoder warm-up), inaudible.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % start, "-i", str(mp3),
                    "-t", "%.3f" % (end - start),
                    "-ar", "24000", "-ac", "1", str(wav)], check=True)


def _passage_plan(eng_file: Path, quote_voice=_UNSET) -> tuple[list[str], dict, dict, str]:
    """(sentences, quotation parts by sentence, quotation signature by
    sentence, quotation voice) for one English file. quote_voice is the
    work's own quotation voice (None: no separate voice); unset, the default."""
    import os as _os
    rows = json.loads(eng_file.read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("sections", [])
    sentences: list[str] = []
    source_para: list[str] = []  # raw paragraph per sentence: its links mark quotations
    for row in rows:
        for para in row.get("english", []) or []:
            got = split_sentences(read_text(para))
            sentences.extend(got)
            source_para.extend([para] * len(got))
    # Bible quotations in a second voice (owner 2026-10-03: Orion narrates,
    # Arcas reads Scripture). Only words that match the cited verse count.
    cf_mode = _os.environ.get("KOKORO_ENGINE") in CF_ENGINES
    if quote_voice is _UNSET:
        quote_voice = _default_quote_voice()
    quote_voice = (quote_voice or "") if cf_mode else ""
    parts_of: dict[int, list] = {}
    if quote_voice:
        from scripture_quotes import quote_parts
        for i, sentence in enumerate(sentences):
            parts = quote_parts(sentence, source_para[i])
            if any(q for _, q in parts):
                parts_of[i] = parts
    sig = {i: " | ".join(t for t, q in parts if q) for i, parts in parts_of.items()}
    return sentences, parts_of, sig, quote_voice


def reread_block(work: str, stem: str, prev: dict | None, prev_voice: str | None,
                 voice: str, old_mp3: Path) -> str | None:
    """Refuse a re-read that would re-speak a recorded passage whole.

    SOP (owner, 11 Nov 2026): never re-record unless needed, and then only the
    broken parts. Each book keeps its own narrator; there is no site voice.
    A passage that already has a recording is re-read only when its old mp3 is
    here in the same voice, so reuse_plan keeps every unchanged sentence and
    only edited ones are spoken. Cause: on 10 Nov two works were re-spoken in
    full ($10.31) because their old mp3s were not on the Mini."""
    old = (prev or {}).get("sentences") or []
    if not old:
        return None
    why = None
    if prev_voice != voice:
        why = "it was recorded as %s but this run would read it as %s" % (prev_voice, voice)
    elif not old_mp3.is_file():
        why = "its old recording %s is not on this machine, so no sentence could be reused" % old_mp3
    if why is None:
        return None
    return ("REFUSED: %s/%s already has a recording (%d sentences) and %s. SOP: never re-record unless needed, "
            "and then only the broken parts. Every published recording is in the R2 bucket; %s. Download it to %s "
            "(same voice) so only changed sentences are spoken. A full re-read needs AUDIO_REREAD_PROOF=<spend "
            "proof> from ~/SaneApps/infra/SaneProcess/scripts/spend_proof.rb with --full-redo-reason, and the "
            "owner's approval." % (work, stem, len(old), why, _r2_copies(work, stem), old_mp3))


def fetch_old_mp3(prev: dict | None, old_mp3: Path) -> bool:
    """Download a recorded passage's mp3 from R2 so reuse_plan can keep every
    unchanged sentence (SOP, owner 11 Nov 2026: only the broken parts). The
    manifest's r2_key and bytes name the exact recording its timings belong to;
    a size mismatch is discarded. Returns True when the file is in place."""
    prev = prev or {}
    key, size = prev.get("r2_key"), prev.get("bytes")
    if old_mp3.is_file():
        return True
    if not key or not prev.get("sentences"):
        return False
    import urllib.request
    part = old_mp3.with_suffix(".part.mp3")
    old_mp3.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request("%s/%s" % (AUDIO_PUBLIC, key),
                                 headers={"User-Agent": "Mozilla/5.0 (viapatrum build_audio)"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r, open(part, "wb") as out:
            shutil.copyfileobj(r, out, 1 << 20)
    except OSError as e:
        part.unlink(missing_ok=True)
        _say("old recording %s not fetched: %s" % (key, e), err=True)
        return False
    if size and part.stat().st_size != int(size):
        _say("old recording %s is %d bytes, manifest says %s; not used" % (key, part.stat().st_size, size), err=True)
        part.unlink(missing_ok=True)
        return False
    part.replace(old_mp3)
    return True


def _r2_copies(work: str, stem: str) -> str:
    """Where the old recording sits in R2, from the bucket ledger (outputs/audio-r2-ledger.json)."""
    try:
        ledger = json.loads((ROOT / "outputs" / "audio-r2-ledger.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "look it up in outputs/audio-r2-ledger.json"
    keys = sorted(k for k in ledger if k.startswith("narration/%s/%s." % (work, stem)))
    if not keys:
        return "the ledger lists no narration/%s/%s.*.mp3; ask before going further" % (work, stem)
    return "the ledger lists " + ", ".join("%s/%s" % (AUDIO_PUBLIC, k) for k in keys[:3])


def _reread_proof_ok(path: str) -> bool:
    """True when path is a valid signed spend proof (checked by the SaneProcess hook code)."""
    if not path:
        return False
    hooks = Path.home() / "SaneApps/infra/SaneProcess/scripts/hooks"
    code = "require_relative %r; p = SaneSpendProof.verify(ARGV[0]); puts(p.nil? ? 'OK' : p)" % str(hooks / "core/spend_proof.rb")
    try:
        out = subprocess.run(["ruby", "-e", code, str(Path(path).expanduser())], capture_output=True,
                             text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return out == "OK"


# --- Resume cache for local (Kokoro) reads (2026-11-20 audit) ----------------
# The night lane is stopped at 7 AM. Its spoken sentences used to live in a
# TemporaryDirectory, so a long re-read (Le Blanc: 7,968 sentences, about 900
# a night) started from zero every night and never finished. Each spoken
# sentence is now kept under outputs/audio-partial/<work>/<stem>/ (outputs is on
# SaneBulk; not under outputs/audio, which backup_audio.py uploads) as
# <key>.wav plus <key>.json, where key = sha256 of the spoken text, voice and
# engine settings. A file is reused only when its sidecar names that same text,
# voice and engine, and the wav reads back; anything else is spoken again. The
# folder is removed once the passage's mp3 is assembled, checked against the
# sentence timings and the manifest that points at it is written.
PARTIAL_VERSION = "p1"  # bump when anything that shapes a sentence wav changes
PARTIAL_FREE_FLOOR = 16 * 2**30  # write no new cache files below this much free space
_PARTIAL_DONE: list = []  # caches whose passage is assembled, awaiting the manifest write


def _partial_root() -> Path:
    # Beside outputs/audio (OUT), never inside it: backup_audio.py uploads every .wav/.json there.
    return Path(os.environ.get("AUDIO_PARTIAL_DIR") or (OUT.parent / "audio-partial"))


def _engine_settings(mlx) -> dict:
    """What, besides text and voice, shapes a spoken sentence on the local engine."""
    if os.environ.get("KOKORO_ENGINE") == "sane-local":
        engine = {"engine": "sane-local", "model": "kokoro-v1.0.onnx"}
    elif mlx is not None:
        engine = {"engine": "mlx", "model": "mlx-community/Kokoro-82M-bf16"}
    else:
        engine = {"engine": "torch", "model": "hexgrad/Kokoro-82M",
                  "device": os.environ.get("KOKORO_DEVICE", "cpu")}
    return dict(engine, version=PARTIAL_VERSION, speed=SPEED, lang=LANG, rate=24000)


class PartialCache:
    """Spoken sentences of one passage that survive a stopped run."""

    def __init__(self, work: str, stem: str, voice: str, settings: dict, root: Path | None = None):
        self.dir = (root or _partial_root()) / work / stem
        self.voice, self.settings = voice, settings
        self.hits = self.writes = 0
        self.writable = True

    def key(self, say: str) -> str:
        import hashlib
        blob = json.dumps({"text": say, "voice": self.voice, "settings": self.settings},
                          ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:40]

    def _meta(self, say: str) -> dict:
        return {"text": say, "voice": self.voice, "settings": self.settings}

    def get(self, say: str) -> Path | None:
        """The cached wav for exactly this text, voice and engine, or None."""
        k = self.key(say)
        wav, side = self.dir / (k + ".wav"), self.dir / (k + ".json")
        try:
            if json.loads(side.read_text(encoding="utf-8")) != self._meta(say):
                return None
            import soundfile as sf
            info = sf.info(str(wav))
            if info.samplerate != 24000 or info.frames <= 0 or info.channels != 1:
                return None
        except Exception:  # missing, half-written or unreadable: speak it again
            return None
        self.hits += 1
        return wav

    def target(self, say: str) -> Path | None:
        """Where to write a newly spoken sentence, or None when the disk is short (tmpdir then)."""
        if not self.writable:
            return None
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.dir).free < PARTIAL_FREE_FLOOR:
                self.writable = False
                _say("resume cache: under %d GB free at %s; this run keeps sentences in a temp folder"
                     % (PARTIAL_FREE_FLOOR // 2**30, self.dir), err=True)
                return None
        except OSError as e:
            self.writable = False
            _say("resume cache unavailable (%s); this run keeps sentences in a temp folder" % e, err=True)
            return None
        return self.dir / (self.key(say) + ".wav")

    @staticmethod
    def scratch(final: Path) -> Path:
        """Write here first (same folder, still a .wav for soundfile), then commit()."""
        return final.with_name(final.stem + ".part%d.wav" % os.getpid())

    def commit(self, scratch: Path, final: Path, say: str) -> None:
        """The wav first, the sidecar last: a sidecar means a whole file."""
        os.replace(scratch, final)
        side = final.with_suffix(".json")
        tmp = side.with_name(side.name + ".part%d" % os.getpid())
        tmp.write_text(json.dumps(self._meta(say), ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(tmp, side)
        self.writes += 1

    def remove(self) -> None:
        """Delete this passage's cache folder (its own files only) and empty parents."""
        if not self.dir.is_dir():
            return
        for f in self.dir.iterdir():
            if f.is_file() and (f.suffix in (".wav", ".json") or ".part" in f.name):
                try:
                    f.unlink()
                except OSError:
                    pass
        for d in (self.dir, self.dir.parent):
            try:
                d.rmdir()
            except OSError:
                break


def _mp3_seconds(mp3: Path) -> float:
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=noprint_wrappers=1:nokey=1", str(mp3)],
                           capture_output=True, text=True, check=True)
    return float(probe.stdout.strip())


def _partial_cleanup() -> None:
    """After a manifest write: drop the resume caches of the passages it now records."""
    while _PARTIAL_DONE:
        try:
            _PARTIAL_DONE.pop().remove()
        except Exception as e:  # noqa: BLE001  a leftover cache costs disk, never audio
            _say("resume cache cleanup failed: %s" % e, err=True)


def _render_english_file(eng_file: Path, pipeline, cpu_fallback, mlx, tmpdir: Path,
                         work: str, manifest: dict, prev: dict | None = None,
                         prev_voice: str | None = None) -> int:
    """Render one English file into the manifest. Returns the sentence count.

    prev is this file's earlier manifest entry. When it was read in the same
    voice, unchanged sentences are cut from the old mp3 and only new or
    corrected sentences are spoken again (text fix -> audio fix).
    """
    import os as _os
    cf_mode = _os.environ.get("KOKORO_ENGINE") in CF_ENGINES
    if not cf_mode:
        import soundfile as sf
        import numpy as np
    voice = manifest.get("voice") or _voice_name()  # this work's narrator
    sentences, parts_of, sig, quote_voice = _passage_plan(
        eng_file, manifest["quote_voice"] if "quote_voice" in manifest else _UNSET)
    old_mp3 = OUT / work / (eng_file.stem + ".mp3")
    if _os.environ.get("KOKORO_ENGINE") == "cf-worker":
        return _render_via_worker(eng_file, work, manifest, sentences, parts_of, sig, quote_voice)
    if prev and not old_mp3.is_file():
        fetch_old_mp3(prev, old_mp3)  # the exact recording the timings belong to, from R2
    refused = reread_block(work, eng_file.stem, prev, prev_voice, voice, old_mp3)
    if refused and not _reread_proof_ok(_os.environ.get("AUDIO_REREAD_PROOF", "")):
        raise SystemExit(refused)
    plan: dict[int, tuple[float, float]] = {}
    if prev and prev_voice == voice and old_mp3.is_file():
        if quote_voice:
            # A sentence is reused only when its quoted parts are unchanged too;
            # recordings made before this have none, so quotations are re-spoken.
            old = [dict(x, t=str(x.get("t", "")) + "\x00" + str(x.get("q", ""))) for x in prev.get("sentences") or []]
            plan = reuse_plan(old, [t + "\x00" + sig.get(i, "") for i, t in enumerate(sentences)])
        else:
            plan = reuse_plan(prev.get("sentences") or [], sentences)
    wavs = [tmpdir / ("%s_%04d.wav" % (eng_file.stem, i)) for i in range(len(sentences))]
    # Sentences cut from the old recording are kept between stopped runs too (21 Nov 2026): on 20-21 Nov the
    # night lane spent five of its nine hours re-cutting Le Blanc's 3,543 reusable sentences before it spoke
    # one. A cut is reused only for the same recording (its size and R2 key) and the same span.
    cuts = None
    if plan and not cf_mode:
        cuts = PartialCache(work, eng_file.stem + ".cuts", voice,
                            {"cut_of": str((prev or {}).get("r2_key") or ""), "mp3_bytes": old_mp3.stat().st_size})
    for i, (start, end) in plan.items():
        span = "%.3f-%.3f" % (start, end)
        hit = cuts.get(span) if cuts is not None else None
        if hit is not None:
            wavs[i] = hit
            continue
        final = cuts.target(span) if cuts is not None else None
        if final is None:
            _cut_wav(old_mp3, start, end, wavs[i])
            continue
        scratch = PartialCache.scratch(final)
        _cut_wav(old_mp3, start, end, scratch)
        cuts.commit(scratch, final, span)
        wavs[i] = final
    todo = [i for i in range(len(sentences)) if i not in plan]
    if plan:
        print("  %s reuse %d, speak %d of %d sentences"
              % (eng_file.stem, len(plan), len(todo), len(sentences)), flush=True)
    if cf_mode:
        if os.environ.get("TTS_PROVIDER", "").strip().lower() == "deepgram":
            from dg_tts import render_all   # same Aura-2 voices, Deepgram's own API (owner, 10 Nov 2026)
        else:
            from cf_tts import render_all
        CF_SPEAKER = _cf_speaker(voice)
        mixed = [i for i in todo if i in parts_of]
        print("  %s cf_tts %d sentences (%s%s)"
              % (eng_file.stem, len(todo), CF_SPEAKER,
                 ", %d with quotations in %s" % (len(mixed), quote_voice) if quote_voice else ""), flush=True)
        plain = [i for i in todo if i not in parts_of]
        if plain:
            render_all([speak_text(sentences[i], work) for i in plain],
                       [wavs[i] for i in plain], CF_SPEAKER)
        jobs: dict[str, list] = {}
        pieces: dict[int, list] = {}
        for i in mixed:
            pieces[i] = []
            for k, (text, is_quote) in enumerate(parts_of[i]):
                w = tmpdir / ("%s_%04d_%d.wav" % (eng_file.stem, i, k))
                jobs.setdefault(quote_voice if is_quote else CF_SPEAKER, []).append((speak_text(text, work), w))
                pieces[i].append(w)
        for speaker, job in jobs.items():
            render_all([t for t, _ in job], [w for _, w in job], speaker)
        for i, parts in pieces.items():
            _join_wavs(parts, wavs[i])
    cache = None if cf_mode else PartialCache(work, eng_file.stem, voice, _engine_settings(mlx))
    if not cf_mode and pipeline == "sane-local":
        from concurrent.futures import ThreadPoolExecutor
        pending = []
        for i in todo:
            say = speak_text(sentences[i], work)
            hit = cache.get(say)
            if hit is not None:
                wavs[i] = hit
                continue
            final = cache.target(say)
            wav = PartialCache.scratch(final) if final is not None else wavs[i]
            pending.append((i, say, final, wav))
        workers = max(1, int(os.environ.get("SANE_LOCAL_KOKORO_WORKERS", "4")))
        def _synth_one(item):
            i, say, final, wav = item
            # Numbered points get a defined pause after the number (number_pause.py, element d)
            wav_bytes = _number_pause().synth_numbered(
                say, lambda t: _sane_local_tts_wav(t, voice, SPEED, LANG))
            if wav_bytes is None:
                wav_bytes = _sane_local_tts_wav(say, voice, SPEED, LANG)
            Path(wav).write_bytes(wav_bytes)
            if final is not None:
                cache.commit(wav, final, say)
                return i, final
            return i, wav
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for done_n, (i, out_wav) in enumerate(pool.map(_synth_one, pending), 1):
                wavs[i] = out_wav
                if done_n % 25 == 0:
                    print("  %s sentence %d/%d (sane-local)" % (eng_file.stem, done_n, len(pending)), flush=True)
    for n, i in enumerate([] if (cf_mode or pipeline == "sane-local") else todo):
        sentence = sentences[i]
        if n and n % 25 == 0:
            print("  %s sentence %d/%d" % (eng_file.stem, n, len(todo)), flush=True)
        say = speak_text(sentence, work)
        hit = cache.get(say)
        if hit is not None:  # spoken on an earlier, stopped run: same text, voice and engine
            wavs[i] = hit
            continue
        final = cache.target(say)
        wav = PartialCache.scratch(final) if final is not None else wavs[i]
        def _speak_to_wav(text_, out_wav, _i=i):
            if mlx is not None:
                parts = []
                for chunk in mlx.generate(text=text_, voice=voice, speed=SPEED, lang_code=LANG):
                    parts.append(np.asarray(chunk.audio).squeeze())
                clip = np.concatenate(parts)
                assert np.isfinite(clip).all(), "non-finite mlx audio at sentence %d" % _i
                sf.write(str(out_wav), clip, 24000, format="WAV")
            else:
                import torch
                audios = []
                for _, _, audio in pipeline(text_, voice=voice, speed=SPEED):
                    audios.append(audio)
                clip = torch.cat(audios)
                if cpu_fallback is not None and not bool(torch.isfinite(clip).all()):
                    print("mps fallback to cpu at sentence %d" % _i)
                    audios = [a for _, _, a in cpu_fallback(text_, voice=voice, speed=SPEED)]
                    clip = torch.cat(audios)
                sf.write(str(out_wav), clip.numpy(), 24000, format="WAV")
        # Numbered points get the defined pause after the number on the torch and MLX engines too (element d)
        _number_pause().synth_numbered_to_wav(say, wav, _speak_to_wav)
        if final is not None:
            cache.commit(wav, final, say)
            wavs[i] = final
    if cache is not None and cache.hits:
        print("  %s resume cache: %d sentences from earlier runs, %d spoken now"
              % (eng_file.stem, cache.hits, len(todo) - cache.hits), flush=True)
    offsets = sentence_offsets(wavs)
    concat_list = tmpdir / (eng_file.stem + ".txt")
    concat_list.write_text("".join("file '%s'\n" % w for w in wavs))
    mp3 = OUT / work / (eng_file.stem + ".mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat",
                    "-safe", "0", "-i", str(concat_list), "-b:a",
                    _mp3_bitrate(), str(mp3)], check=True)
    if cache is not None and (cache.hits or cache.writes):
        # Keep the cache unless the joined mp3 is as long as the sentence timings say.
        want, got = offsets[-1][1] if offsets else 0.0, _mp3_seconds(mp3)
        if abs(got - want) > max(1.0, 0.005 * want):
            raise RuntimeError("%s: assembled mp3 is %.1f s, sentences add up to %.1f s; resume cache kept at %s"
                               % (eng_file.stem, got, want, cache.dir))
        _PARTIAL_DONE.append(cache)
    if cuts is not None:
        _PARTIAL_DONE.append(cuts)  # removed with the sentence cache, after the manifest write
    manifest["passages"][eng_file.stem] = {
        "audio": "assets/audio/%s/%s.mp3" % (work, eng_file.stem),
        "voice": voice,
        "quote_voice": quote_voice or None,
        "sentences": timing_rows(sentences, offsets, sig),
    }
    print("rendered %s: %d sentences -> %s" % (eng_file.stem, len(sentences), mp3.name), flush=True)
    _audit(work, eng_file.stem, len(sentences), len(plan), len(todo))
    return len(sentences)


def _audit(work: str, stem: str, total: int, reused: int, spoken: int) -> None:
    try:
        if not (BOOKS / work).is_dir():
            raise LookupError("not a library book (tests)")
        sys.path.insert(0, str(BOOKS.parent / "scripts"))
        import audit_log
        audit_log.record(work, "audio", "Audio %s: %d sentences (%d reused, %d spoken)"
                         % (stem, total, reused, spoken),
                         ref="outputs/audio/%s/manifest.json" % work)
    except Exception:
        pass  # the log must never stop narration


def _worker_spec(eng_file: Path, work: str, plan=None, manifest: dict | None = None) -> dict:
    """The narrator Worker job for one English file (no network), in the
    voices of the manifest it goes into (the work's own; default if none)."""
    m = manifest or {}
    voice = m.get("voice") or _voice_name()
    sentences, parts_of, sig, quote_voice = plan or _passage_plan(
        eng_file, m["quote_voice"] if "quote_voice" in m else _UNSET)
    job = []
    for i, sentence in enumerate(sentences):
        if i in parts_of:
            job.append({"text": speak_text(sentence, work),
                        "parts": [{"text": speak_text(t, work), "quote": bool(q)} for t, q in parts_of[i]]})
        else:
            job.append({"text": speak_text(sentence, work)})
    return {"work": work, "stem": eng_file.stem, "sentences": sentences, "sig": sig,
            "quote_voice": quote_voice, "n_quotes": len(parts_of), "job": job,
            "voice": voice, "speaker": _cf_speaker(voice)}


def _say_spec(spec: dict) -> None:
    qv = spec["quote_voice"]
    _say("  %s cf-worker %d sentences (%s%s)"
         % (spec["stem"], len(spec["sentences"]), spec["speaker"],
            ", %d with quotations in %s" % (spec["n_quotes"], qv) if qv else ""))


MIN_SENTENCE_S = 0.12


def min_width(rows: list[dict]) -> list[dict]:
    """A silent sentence ('...' alone) comes back with end == start. The
    read-along never highlights it, and a click on it lands in the next
    sentence (2026-10-07: 16 such sentences). Give it MIN_SENTENCE_S taken
    from the start of the next sentence, never past that sentence's end."""
    for i, r in enumerate(rows):
        if r["e"] - r["s"] > 0:
            continue
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        room = (nxt["e"] - nxt["s"]) / 2 if nxt else MIN_SENTENCE_S
        width = max(0.0, min(MIN_SENTENCE_S, room))
        r["e"] = round(r["s"] + width, 3)
        if nxt and nxt["s"] < r["e"]:
            nxt["s"] = r["e"]
    return rows


def timing_rows(sentences: list[str], spans: list[tuple[float, float]], sig: dict) -> list[dict]:
    """Manifest timing rows for one passage. Both render paths (local and
    Worker) use this, so a silent sentence is widened on either path."""
    return min_width([dict({"t": s, "s": a, "e": b}, **({"q": sig[i]} if i in sig else {}))
                      for i, (s, (a, b)) in enumerate(zip(sentences, spans))])


def _apply_worker_result(spec: dict, result: dict, manifest: dict) -> int:
    """Put one finished Worker result into the manifest. Returns the sentence count."""
    sentences, sig = spec["sentences"], spec["sig"]
    manifest["passages"][spec["stem"]] = {
        "audio": "%s/%s" % (AUDIO_PUBLIC, result["key"]),
        "r2_key": result["key"],
        "bytes": result["bytes"],
        "voice": spec.get("voice") or _voice_name(),
        "quote_voice": spec["quote_voice"] or None,
        "sentences": timing_rows(sentences, [(r["s"], r["e"]) for r in result["sentences"]], sig),
    }
    units, spoken = int(result.get("units", 0)), int(result.get("spoken", 0))
    # Characters actually spoken (the Worker's cache serves the rest), for the
    # re-voice dollar cap. No unit counts in the reply: count it all as spoken.
    chars = sum(len(j.get("text") or "") for j in spec.get("job") or [])
    _RUN["spoken_chars"] = _RUN.get("spoken_chars", 0) + (chars * spoken / units if units else chars)
    # Starts with "rendered": fathers_watch.py counts these lines, so the time goes last.
    print("rendered %s: %d sentences -> %s (%d of %d parts spoken, rest cached) at %s"
          % (spec["stem"], len(sentences), result["key"], spoken, units, _now()), flush=True)
    _audit(spec["work"], spec["stem"], len(sentences), units - spoken, spoken)
    return len(sentences)


def _render_via_worker(eng_file: Path, work: str, manifest: dict, sentences: list[str],
                       parts_of: dict, sig: dict, quote_voice: str) -> int:
    """KOKORO_ENGINE=cf-worker: the viapatrum-narrator Worker speaks, joins and
    stores the mp3 on R2, and returns its key and sentence timings. Nothing is
    downloaded or uploaded here. The Worker caches each spoken sentence, so a
    corrected passage re-speaks only the sentences that changed."""
    if not sentences:
        return 0
    from cf_tts import narrate_passage
    spec = _worker_spec(eng_file, work, (sentences, parts_of, sig, quote_voice), manifest)
    _say_spec(spec)
    result = narrate_passage(work, eng_file.stem, spec["job"], spec["speaker"], quote_voice)
    return _apply_worker_result(spec, result, manifest)


def _write_manifest(work: str, manifest: dict, total_sentences: int) -> None:
    """Write to a temp file, then swap it in: ship.sh reads manifests while
    the drain runs, and a half-written file failed the whole ship.

    inject_audio labels a manifest with the public works that play it
    ("work" and "sites"; build_site.playing_slugs counts every site). A new recording
    keeps that label until the next ship looks at the pages again."""
    import fcntl
    path = OUT / work / "manifest.json"
    # Same lock inject_audio.label_manifest holds while it relabels, so the
    # label read here is never one a ship is about to replace.
    OUT.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(OUT / ".manifest.lock"), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            on_disk = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            on_disk = {}
        if isinstance(on_disk, dict) and isinstance(on_disk.get("sites"), list):
            manifest["work"], manifest["sites"] = on_disk.get("work"), on_disk["sites"]
        tmp = path.with_name("manifest.json.tmp%d" % os.getpid())
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        os.close(fd)
    _say("manifest: %d passages, %d sentences" % (len(manifest["passages"]), total_sentences))



def _number_pause():
    gate_dir = Path.home() / "SaneApps/infra/SaneProcess/scripts/viapatrum-youtube"
    if str(gate_dir) not in sys.path:
        sys.path.insert(0, str(gate_dir))
    import number_pause
    return number_pause


def _pronunciation_gate(work: str, english_files, work_out: Path) -> None:
    """Pronunciation/heteronym gate (element e), BLOCKING (Dec 9 2026, after the Wesley synthesis prep
    was ported into speak_text): the sentences about to be spoken must clear hetfix G1-G3, the registry
    forms and one spelling per name. Report goes to <audio>/<work>/pronunciation-gate.json; a failure
    stops the work (SystemExit) and is logged to prod-state/certification-blocks.jsonl."""
    _number_pause()  # puts the viapatrum-youtube dir on sys.path
    import chain_gates
    import number_pause
    import synthesis_prep
    plan = []
    for f in english_files:
        for row in json.loads(f.read_text(encoding="utf-8")):
            eng = row.get("english") if isinstance(row, dict) else None
            for para in (eng if isinstance(eng, list) else [eng] if isinstance(eng, str) else []):
                for t in split_sentences(speak_text(para, work)):
                    np_ = number_pause.split_numbered_point(t)   # the label is spoken as words (number_pause)
                    if np_ and np_[0].isdigit():
                        t = synthesis_prep.cardinal_words(int(np_[0])) + ". " + np_[1]
                    plan.append({"idx": len(plan), "synthesis_text": t})
    ok, fails = chain_gates.check_pronunciation(plan)
    (work_out / "pronunciation-gate.json").write_text(
        json.dumps({"ok": ok, "enforcement": "blocking", "sentences": len(plan), "fails": fails[:200]}, indent=1))
    if not ok:
        try:
            import datetime
            log = Path.home() / "SaneApps/outputs/viapatrum/prod-state/certification-blocks.jsonl"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a") as fh:
                fh.write(json.dumps({"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                     "slug": work, "kind": "pronunciation", "reasons": fails[:10]}) + "\n")
        except OSError:
            pass
        raise SystemExit("BLOCKED: %s fails the pronunciation gate (%d issue(s)): %s"
                         % (work, len(fails), "; ".join(fails[:3])))


def _require_certified(work: str) -> None:
    """Certification gate (Stephan, Dec 9 2026): only certified text becomes audio.
    Fails closed: uncertified, receipt-less or Pass A/B-failing text is refused
    and logged to prod-state/certification-blocks.jsonl."""
    gate_dir = Path.home() / "SaneApps/infra/SaneProcess/scripts/viapatrum-youtube"
    if str(gate_dir) not in sys.path:
        sys.path.insert(0, str(gate_dir))
    try:
        from certification_gate import check_certified
    except Exception as exc:  # fail closed: a missing gate refuses
        raise SystemExit("certification gate unavailable (%s): refusing audio for %s" % (exc, work))
    ok, reasons = check_certified(work)
    if not ok:
        raise SystemExit("BLOCKED: %s is not certified; no audio. %s" % (work, "; ".join(reasons[:3])))


def render_book(work: str, voice: str | None = None, quote_voice=_UNSET) -> dict:
    """Read a whole work in its own voices (work_voices): the recorded ones,
    the book's book.yml choice, or the explicit --voice / --quote-voice."""
    _require_certified(work)
    book = BOOKS / work
    english_files = sorted((book / "translations").glob("*_english.json"))
    if not english_files:
        raise SystemExit("no English passages for %s" % work)
    work_out = OUT / work
    work_out.mkdir(parents=True, exist_ok=True)
    _pronunciation_gate(work, english_files, work_out)
    pipeline, cpu_fallback, mlx = _load_engine()
    old = _old_manifest(work)
    narrator, qv = work_voices(work, old, voice, quote_voice)
    manifest = {"work": work, "voice": narrator, "quote_voice": qv, "passages": {}}
    total_sentences = 0
    _PARTIAL_DONE.clear()  # only passages this call assembles may be cleaned up after its manifest write
    with tempfile.TemporaryDirectory(prefix="fathers-audio-") as tmp:
        tmpdir = Path(tmp)
        for eng_file in english_files:
            prev = old["passages"].get(eng_file.stem)
            total_sentences += _render_english_file(
                eng_file, pipeline, cpu_fallback, mlx, tmpdir, work, manifest,
                prev, (prev or {}).get("voice") or old.get("voice"))
    _write_manifest(work, manifest, total_sentences)
    _partial_cleanup()
    return manifest


def _old_manifest(work: str) -> dict:
    path = OUT / work / "manifest.json"
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    old.setdefault("passages", {})
    return old


def _hold_next_lock():
    """Keep the 15-minute narrator from loading a second Kokoro model."""
    import fcntl
    import os
    OUT.mkdir(parents=True, exist_ok=True)
    lock_path = OUT / ".next.lock"
    lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock_fd)
        return None
    return lock_fd


EX_TEMPFAIL = 75  # deferred, try again later: scripts can tell this from done


def render_stems(work: str, stems: list[str]) -> int:
    """Re-read named English files and merge them into the existing manifest.

    Used when the page moved on and the old recording no longer matches.
    The whole-book renderer would also re-read every tip file.
    Returns 75 (EX_TEMPFAIL) when it defers, so callers can tell it from done.
    """
    _require_certified(work)
    level = _pressure_level()
    heat = _memory_heat()
    shipping = _ship_busy()
    if level >= 2 or heat >= 30 or shipping:
        _say("restem deferred: level %s heat %s ship %s" % (level, heat, shipping), err=True)
        return EX_TEMPFAIL
    lock_fd = _hold_next_lock()
    if lock_fd is None:
        _say("restem deferred: audio next already running", err=True)
        return EX_TEMPFAIL
    try:
        return _render_stems_locked(work, stems)
    finally:
        import os
        os.close(lock_fd)


def _english_files(work: str, stems: list[str]) -> list[Path]:
    folder = BOOKS / work / "translations"
    files = []
    for stem in stems:
        name = stem if stem.endswith(".json") else stem + ".json"
        path = folder / name
        if not path.is_file():
            raise SystemExit("no English file %s for %s" % (name, work))
        files.append(path)
    return files


def _stems_manifest(work: str, voice: str | None = None, quote_voice=_UNSET) -> dict:
    """The work's manifest, ready for re-read files to be merged in. The
    re-read files use the work's own recorded voices (restem_voices), not
    the default. Untouched passages keep the voices they were read in."""
    manifest_path = OUT / work / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"work": work, "passages": {}}
    manifest.setdefault("passages", {})
    old_voice, had_qv = manifest.get("voice"), "quote_voice" in manifest
    old_qv = manifest.get("quote_voice")
    for entry in manifest["passages"].values():
        if old_voice:
            entry.setdefault("voice", old_voice)
        if had_qv:
            entry.setdefault("quote_voice", old_qv)
    if manifest["passages"]:
        narrator, qv = restem_voices(manifest)
    else:
        narrator, qv = work_voices(work, None)
    if voice:
        narrator = voice
    if quote_voice is not _UNSET:
        qv = quote_voice or None
    manifest["voice"], manifest["quote_voice"] = narrator, qv
    return manifest


def _render_stems_locked(work: str, stems: list[str], quote_voice=_UNSET) -> int:
    """render_stems body; the caller holds the narrator lock."""
    files = _english_files(work, stems)
    (OUT / work).mkdir(parents=True, exist_ok=True)
    manifest = _stems_manifest(work, quote_voice=quote_voice)
    pipeline, cpu_fallback, mlx = _load_engine()
    total_sentences = 0
    _PARTIAL_DONE.clear()
    with tempfile.TemporaryDirectory(prefix="fathers-audio-") as tmp:
        tmpdir = Path(tmp)
        for eng_file in files:
            prev = manifest["passages"].get(eng_file.stem)
            total_sentences += _render_english_file(
                eng_file, pipeline, cpu_fallback, mlx, tmpdir, work, manifest,
                prev, (prev or {}).get("voice"))
            _write_manifest(work, manifest, total_sentences)
            _partial_cleanup()
    return 0


# Sections per book whose page matches neither the recording nor the current
# English file (a re-read cannot fix them), from the last stale_stems call.
_PAGE_OFF: dict[str, int] = {}


def stale_stems(work: str) -> list[str]:
    """English files to re-read because their page moved on.

    A passage whose recording no longer matches its page gets no Play bar
    (inject_audio skips it). Return each English file whose current words
    are that page's words, so a re-read makes the audio attach again.
    A page is compared only with the English files build_site made it from
    (dist/data/work-sources.json), when that map names them.
    """
    import inject_audio as ia
    _PAGE_OFF[work] = 0
    site_dirs = site_dirs_for(work)
    manifest_path = OUT / work / "manifest.json"
    folder = BOOKS / work / "translations"
    if not site_dirs or not manifest_path.is_file() or not folder.is_dir():
        return []
    passages = json.loads(manifest_path.read_text(encoding="utf-8")).get("passages") or {}
    texts: dict[tuple[str, str], str] = {}
    for eng_file in sorted(folder.glob("*_english.json")):
        rows = json.loads(eng_file.read_text(encoding="utf-8"))
        rows = rows if isinstance(rows, list) else rows.get("sections", [])
        for row in rows:
            sents = []
            for para in row.get("english", []) or []:
                sents.extend(split_sentences(read_text(para)))
            texts[(eng_file.stem, str(row.get("section")))] = ia.norm(" ".join(sents))
    # Public pages can use other section ids than the English file
    # (2026-10-06: To Florus pages are 1.134 where book 1 says 134), so every
    # page of the work is checked, and a page whose id is not the file's is
    # matched by its words: first to a recording, then to current English.
    by_key: dict[str, set] = {}
    for (stem, _sec), text in texts.items():
        by_key.setdefault(ia.match_key(text), set()).add(stem)
    stale = set()
    off = 0
    candidates = ia.section_candidates(work)
    recorded: dict | None = None
    for site_dir in site_dirs:
        allowed = _site_stems(work, site_dir.name)
        for page in sorted(site_dir.glob("*/index.html")):
            sec = page.parent.name
            plain = ia._body_plain(page)
            if not plain or SCAFFOLD.search(plain):
                continue
            opts = [o for o in candidates.get(sec, []) if allowed is None or o[0] in allowed]
            if opts and ia.matching_choices(opts, passages, plain):
                continue
            if recorded is None:
                recorded = _recorded_index(candidates, passages)
            heard = recorded.get(plain) or recorded.get(ia.match_key(plain)) or ()
            if any(allowed is None or st in allowed for st in heard):
                continue
            key = ia.match_key(plain)
            hits = {st for st, _f, _l in opts if ia.match_key(texts.get((st, sec), "")) == key}
            if not hits:
                hits = {st for st in by_key.get(key, ()) if allowed is None or st in allowed}
            stale |= hits
            off += not hits
    _PAGE_OFF[work] = off
    return sorted(stale)


def _recorded_index(candidates: dict, passages: dict) -> dict:
    """Recorded words (exact text and match_key) -> stems that recorded them,
    for pages whose ids are not the English file's (inject's text-first rule)."""
    import inject_audio as ia
    out: dict[str, set] = {}
    for opts in candidates.values():
        for stem, first, last in opts:
            got = ia._window(passages, stem, first, last)
            if got:
                said = ia._expected_plain(got[1])
                out.setdefault(said, set()).add(stem)
                out.setdefault(ia.match_key(said), set()).add(stem)
    return out


SCAFFOLD = re.compile(
    r"Lemma-led|Rem (?:early|mid|CLOSEOUT)|PLACEHOLDER|translation pending",
    re.I,
)
# Audio lives on R2 since 2026-10-03 (the old cap came from Pages' 25 MiB file
# limit) and the narrator Worker encodes in ~20-minute segments. Owner
# 2026-10-05: every certified work gets full audio; the longest is ~17.6k words.
MAX_WORDS = 25000


_SLUGS: dict | None = None
_SOURCE_META_KEYS = ("stamp", "generated", "no_source", "unresolved", "works")


def _work_sources_path() -> Path:
    return ROOT / "dist" / "data" / "work-sources.json"


def _work_sources(path: Path | None = None) -> tuple[dict, set]:
    """build_site's map (dist/data/work-sources.json, or `path` for another
    build, as inject_audio reads it): site slug -> {"book",
    "stems", "start_here"}, and the published slugs it lists as having no
    English book (a null book, or a "no_source" list).

    Contract with build_site (P3, 2026-10-06):
      {"works": {"<site slug>": {"book": "<books/ folder>" | null,
                                 "stems": ["<x>_english", ...],
                                 "start_here": true (optional)}},
       "no_source": ["<site slug>", ...]}
    build_site.write_work_sources names that list "unresolved"; both are read.
    "stems" may be empty (all of the book's English files). A bare
    {slug: row} map is also read."""
    try:
        data = json.loads((path or _work_sources_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, set()
    if not isinstance(data, dict):
        return {}, set()
    nested = isinstance(data.get("works"), dict)
    works = data["works"] if nested else data
    none: set = set()
    for key in ("no_source", "unresolved"):
        listed = data.get(key)
        if isinstance(listed, list):
            none |= {str(x) for x in listed}
    out: dict = {}
    for slug, row in works.items():
        if not nested and slug in _SOURCE_META_KEYS:
            continue
        if isinstance(row, str):
            row = {"book": row}
        if not isinstance(row, dict):
            continue
        if row.get("book"):
            out[str(slug)] = {"book": str(row["book"]),
                              "stems": [str(x) for x in row.get("stems") or []],
                              "start_here": row.get("start_here") is True}
        else:
            none.add(str(slug))
    return out, none


def _slug_maps() -> tuple[dict, dict]:
    """(site slug -> books, book -> site slugs).

    First from dist/data/work-sources.json, which build_site writes from every
    work it publishes, hand-packed ones too (2026-10-06: origen-on-prayer is
    built from origen-prayer-martyrdom and was never re-read). Then from each
    English file's meta "slug" for pages that map does not list. Reloaded
    when the map file changes (a ship rebuilds dist during a long drain)."""
    global _SLUGS
    try:
        stamp = _work_sources_path().stat().st_mtime_ns
    except OSError:
        stamp = None
    if _SLUGS is None or _SLUGS.get("stamp", "unset") != stamp:
        sources, none = _work_sources()
        site_book: dict[str, set] = {}
        book_sites: dict[str, set] = {}
        stems: dict[tuple[str, str], set] = {}
        for slug, row in sources.items():
            site_book[slug] = {row["book"]}
            book_sites.setdefault(row["book"], set()).add(slug)
            if row["stems"]:
                stems[(row["book"], slug)] = {st[:-5] if st.endswith(".json") else st for st in row["stems"]}
        for meta in BOOKS.glob("*/translations/*_meta.json"):
            try:
                slug = json.loads(meta.read_text(encoding="utf-8")).get("slug")
            except (OSError, ValueError, AttributeError):
                continue
            book = meta.parent.parent.name
            if slug and slug != book and slug not in sources and slug not in none:
                site_book.setdefault(slug, set()).add(book)
                book_sites.setdefault(book, set()).add(slug)
        _SLUGS = {"stamp": stamp, "site": site_book, "book": book_sites, "stems": stems,
                  "sources": set(sources), "none": none,
                  "start_here": {s for s, row in sources.items() if row["start_here"]}}
    return _SLUGS["site"], _SLUGS["book"]


def _site_stems(book: str, site: str) -> set | None:
    """English files the page folder `site` was built from, or None when unknown."""
    _slug_maps()
    return _SLUGS["stems"].get((book, site))


def book_for_site(site: str) -> str | None:
    """The book folder a public work slug is built from (2026-10-05: renamed
    works such as cyril-ad-xystum <- cyril-alexandria-ad-xystum were never
    narrated because their site slug is not a book folder). None for a page
    build_site lists as having no English book."""
    site_book = _slug_maps()[0]
    if site in _SLUGS["none"]:
        return None
    books = site_book.get(site) or set()
    if site in _SLUGS["sources"]:
        return next(iter(books))
    if (BOOKS / site / "translations").is_dir():
        return site
    # No unique book: keep the old behaviour (the site slug itself; unknown
    # slugs count 0 words and are skipped).
    return next(iter(books)) if len(books) == 1 else site


def site_dirs_for(work: str) -> list:
    """Public page folders of a book: its own slug, else the slugs mapped to it."""
    works = ROOT / "dist" / "works"
    book_sites = _slug_maps()[1]
    own = (works / work).is_dir() and work not in _SLUGS["none"] and (
        work not in _SLUGS["sources"] or work in (book_sites.get(work) or ()))
    names = ([work] if own else []) + sorted(s for s in book_sites.get(work) or () if s != work)
    return [works / s for s in names if (works / s).is_dir()]


def unmapped_sites() -> list[str]:
    """Published work folders that resolve to no English book and are not
    listed as having none: the drain cannot narrate or re-check them."""
    works = ROOT / "dist" / "works"
    if not works.is_dir():
        return []
    out = []
    for d in sorted(works.iterdir()):
        if not d.is_dir():
            continue
        book = book_for_site(d.name)
        if book is not None and not (BOOKS / book / "translations").is_dir():
            out.append(d.name)
    return out


def _work_words(work: str) -> tuple[int, bool]:
    words = 0
    scaffold = False
    folder = BOOKS / work / "translations"
    if not folder.is_dir():
        return 0, True
    for eng in folder.glob("*_english.json"):
        try:
            rows = json.loads(eng.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0, True
        rows = rows if isinstance(rows, list) else rows.get("sections", [])
        for row in rows:
            for para in row.get("english") or []:
                text = str(para).strip()
                if SCAFFOLD.search(text):
                    scaffold = True
                words += len(text.split())
    return words, scaffold


def _pressure_level() -> int:
    """Kernel level. 0 normal, 1 warning, 2 urgent, 3 critical."""
    try:
        out = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            text=True,
        ).strip()
        return int(out)
    except (OSError, ValueError, subprocess.CalledProcessError):  # Linux (sane-local): no such sysctl, 0 = normal
        return 0


def _memory_heat() -> int:
    """vm.memory_pressure. It was 54 when the warning popped and 0 after."""
    try:
        out = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "vm.memory_pressure"],
            text=True,
        ).strip()
        return int(out)
    except (OSError, ValueError, subprocess.CalledProcessError):  # Linux (sane-local): no such sysctl, 0 = normal
        return 0


def _ship_busy() -> bool:
    """True when a site ship holds outputs/ship.lock."""
    import fcntl
    import os
    lock = ROOT / "outputs" / "ship.lock"
    if not lock.exists():
        return False
    fd = os.open(str(lock), os.O_RDONLY)
    try:
        # Concurrent probes can coexist. The actual ship holds LOCK_EX.
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def render_next() -> int:
    """Narrate one published work that has no audiobook yet.

    Short real works first. A book too long for one Pages file waits until
    the renderer can split it. Scaffold text is not read aloud.
    The Kokoro model is about 1.5 GB. On this 8 GB Mini that load, on top of a
    site build, is what popped the memory warning.
    """
    import fcntl
    import os
    level = _pressure_level()
    heat = _memory_heat()
    shipping = _ship_busy()
    # Level 1 stays set on this machine after the spike has passed, so it
    # cannot be the only gate or narration would never resume.
    if level >= 2 or heat >= 30 or shipping:
        _say("audio next deferred: level %s heat %s ship %s" % (level, heat, shipping), err=True)
        return EX_TEMPFAIL
    OUT.mkdir(parents=True, exist_ok=True)
    lock_path = OUT / ".next.lock"
    lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock_fd)
        _say("audio next deferred: already running", err=True)
        return EX_TEMPFAIL
    published = ROOT / "dist" / "works"
    if not published.is_dir():
        _say("audio next deferred: no site build to narrate", err=True)
        return EX_TEMPFAIL
    # Pages that lost their Play bar come first: the text changed after
    # recording, so re-read just those English files.
    for manifest_path in sorted(OUT.glob("*/manifest.json")):
        stems = stale_stems(manifest_path.parent.name)
        if stems:
            print("restem %s: %s" % (manifest_path.parent.name, " ".join(stems)), flush=True)
            return _render_stems_locked(manifest_path.parent.name, stems)
    candidates, _aside = _book_candidates(_queue_tiers(), _load_failures())
    if not candidates:
        print("no short published work is waiting for audio", flush=True)
        return 0
    _tier, words, slug = candidates[0]
    print("next audiobook: %s (%d words)" % (slug, words), flush=True)
    render_book(slug)
    return 0


QUEUE = BOOKS.parent / "outputs" / "work-pipeline" / "queue.json"


def _queue_tiers() -> dict[str, int]:
    """Work slug -> narration tier from the translation queue.
    0 certified (its text is final), 2 still running (its text will change
    again, so audio now is likely read twice). Works not listed are tier 1."""
    try:
        rows = json.loads(QUEUE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    tiers = {}
    for slug, row in (rows.items() if isinstance(rows, dict) else ()):
        result = (row or {}).get("result") if isinstance(row, dict) else None
        tiers[slug] = 0 if result == "certified" else 2 if result == "running" else 1
    return tiers


def _sentence_count(work: str, stems=None) -> int:
    """Sentences the narrator would speak for these English files (all when None)."""
    folder = BOOKS / work / "translations"
    total = 0
    for eng_file in sorted(folder.glob("*_english.json")) if folder.is_dir() else ():
        if stems is not None and eng_file.stem not in stems:
            continue
        try:
            rows = json.loads(eng_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows = rows if isinstance(rows, list) else rows.get("sections", [])
        for row in rows:
            for para in row.get("english", []) or []:
                total += len(split_sentences(read_text(para)))
    return total


# --- Failures: one bad item must not stop the drain (2026-10-06) ------------
FAIL_LIMIT = 2            # failures in a row before an item is set aside
FAIL_SKIP_S = 6 * 3600    # how long it is set aside
NARRATOR_BATCH = int(os.environ.get("NARRATOR_BATCH", "50"))  # passages sent together
FAIL_KEEP_S = 7 * 86400   # a failure record nobody retried for this long is dropped
_RUN: dict = {"key": None, "items": 1, "done": set(), "scan": None, "failed": 0, "batch": None, "deferred": 0}
REFUSED_TAG = "spend guard refused"  # = spend_guard.REFUSED_TAG (translations repo)


def _is_refusal(err) -> bool:
    """A spend-guard refusal is a wait, not a failure (2026-11-20 audit: refused passages were counted as
    failures, set aside for 6 h and reported as 12 failing items). The item waits for the next run."""
    return str(err).startswith(REFUSED_TAG)


def _defer(key: str, why) -> None:
    """Record nothing against the item: it is done for this run and tried again next run.
    A failure record that only came from earlier refusals is dropped, so the item is not set aside."""
    _RUN["deferred"] = _RUN.get("deferred", 0) + 1
    rec = _load_failures().get(key)
    if isinstance(rec, dict) and REFUSED_TAG in str(rec.get("error", "")):
        _clear_failure(key)
    _say("WAITING %s: the spend guard refused it this run; it is tried again next run: %s" % (key, str(why)[:300]))


def _failures_path() -> Path:
    return OUT / ".failures.json"


def _load_failures() -> dict:
    try:
        data = json.loads(_failures_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_failures(data: dict) -> None:
    path = _failures_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp%d" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _record_failure(key: str, err) -> None:
    import time
    data = _load_failures()
    rec = data.get(key) if isinstance(data.get(key), dict) else {}
    count = int(rec.get("count", 0)) + 1
    data[key] = {"count": count, "error": str(err)[:500], "at": time.time(), "when": _now()}
    try:
        _save_failures(data)
    except OSError as e:  # disk full: still log it and keep the drain going
        _say("could not save %s: %s" % (_failures_path().name, e), err=True)
    _RUN["failed"] += 1
    _say("FAILED %s (%d in a row%s): %s" % (key, count, ", set aside 6 h" if count >= FAIL_LIMIT else "",
                                            str(err)[:300]), err=True)


def _clear_failure(key: str) -> None:
    data = _load_failures()
    if key in data:
        del data[key]
        try:
            _save_failures(data)
        except OSError as e:  # disk full (2026-10-06): the drain must not exit 0 over it
            _RUN["report_failed"] = True
            _say("audio drain: FAILED to save %s: %s" % (_failures_path().name, e), err=True)


def _skipped(key: str, failures: dict) -> bool:
    """Set aside: failed FAIL_LIMIT times in a row within FAIL_SKIP_S, or
    already done in this run (a re-read that still does not match must not
    loop for the whole 3-hour budget)."""
    import time
    if key in _RUN["done"]:
        return True
    rec = failures.get(key)
    if not isinstance(rec, dict):
        return False
    return int(rec.get("count", 0)) >= FAIL_LIMIT and time.time() - float(rec.get("at", 0)) < FAIL_SKIP_S


def _queue_refusal(key: str, rec: dict) -> bool:
    """Only the canonical book's explicit queue refusal can wait on a tier change.
    Receipt, gate and rendering failures retain their normal cooldown."""
    kind, _, book = key.partition(":")
    return (kind == "book" and bool(book) and isinstance(rec, dict)
            and str(rec.get("error", "")).startswith(
                f"BLOCKED: {book} is not certified; no audio. queue result is "))


def _long_local_ready(book: str, words: int) -> bool:
    """Allow oversized titles only on the free local lane against a checked receipt."""
    import hashlib
    if os.environ.get("KOKORO_ENGINE") != "sane-local" or Path(book).name != book:
        return False
    try:
        approval = json.loads((OUT / "local-long-work.json").read_text())[book]
        if approval["words"] != words or not approval["colab_unavailable"].strip():
            return False
        receipt = BOOKS / book / "reviews" / "work_receipt.json"
        return (approval["receipt"] == hashlib.sha256(receipt.read_bytes()).hexdigest()
                and book not in _held_works() and not any((OUT / book).glob("*.mp3")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def _book_candidates(tiers: dict, failures: dict) -> tuple[list, int]:
    """([(tier, words, book)] published works with no audio yet, number set aside)."""
    published = ROOT / "dist" / "works"
    candidates, aside, seen = [], 0, set()
    for work_dir in sorted(published.iterdir()) if published.is_dir() else ():
        book = book_for_site(work_dir.name) if work_dir.is_dir() else None
        if not book or book in seen or (OUT / book / "manifest.json").is_file():
            continue
        seen.add(book)
        words, scaffold = _work_words(book)
        if scaffold or words < 40:
            continue
        key = "book:" + book
        tier = tiers.get(book, 1)
        if words > MAX_WORDS and (tier != 0 or not _long_local_ready(book, words)):
            continue
        if _queue_refusal(key, failures.get(key)):
            # A new certification can release the wait immediately, but never
            # rerun a book already attempted in this drain or bypass render gates.
            skip = tier != 0 or key in _RUN["done"]
        else:
            skip = _skipped(key, failures)
        if skip:
            aside += 1
            continue
        candidates.append((tier, words, book))
    return sorted(candidates), aside


def _changed_count(work: str, stems, passages: dict) -> int:
    """Sentences that would actually be spoken again for these English files: new or changed
    sentences only, since unchanged ones are reused (2026-11-11: sorting the stale queue by
    total size left passages with one corrected reference behind costly rewrites)."""
    folder = BOOKS / work / "translations"
    total = 0
    for stem in stems:
        eng = folder / (stem + ".json")
        if not eng.is_file():
            continue
        new = []
        try:
            rows = json.loads(eng.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows = rows if isinstance(rows, list) else rows.get("sections", [])
        for row in rows:
            for para in row.get("english", []) or []:
                new.extend(split_sentences(read_text(para)))
        old = [str(x.get("t", "")) for x in ((passages.get(stem) or {}).get("sentences") or [])]
        import difflib
        same = sum(b.size for b in difflib.SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks())
        total += max(0, len(new) - same)
    return total


def _held_works() -> dict:
    """{work: reason} from outputs/audio/narration-hold.json: works this drain must leave alone, whatever
    their voice. Added 20 Nov 2026: Origen, Against Celsus waits for a whole-work reading in a Gemini voice
    (owner: "yes do it"), and without a hold the cloud drain would re-read it in the paid Aura-2 voice first.
    A held work is reported with the old-voice works, never dropped in silence. A missing or unreadable
    file holds nothing."""
    try:
        data = json.loads((OUT / "narration-hold.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def _scan_stale(tiers: dict, failures: dict) -> dict:
    """Every recorded book's changed text, split by what the drain may do.

    ready: [(tier, changed sentences, work, stems)] in the current voice (any voice
    with AUDIO_RESTEM_OLD_VOICE=1). old_voice: works whose changed files are in
    an older voice; a re-read would re-voice them in full, so they wait for the
    owner and are reported instead of dropped in silence."""
    old_ok = os.environ.get("AUDIO_RESTEM_OLD_VOICE") == "1"
    held = _held_works()
    ready, old = [], []
    counts = {"stale_current_voice": 0, "stale_old_voice": 0, "page_not_english": 0,
              "scan_errors": 0, "set_aside": 0}
    for manifest_path in sorted(OUT.glob("*/manifest.json")):
        work = manifest_path.parent.name
        try:
            stems = stale_stems(work)
            counts["page_not_english"] += _PAGE_OFF.get(work, 0)
            if not stems:
                continue
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as e:  # one bad manifest must not hide the rest
            counts["scan_errors"] += 1
            _say("scan %s failed: %s" % (work, e), err=True)
            continue
        passages = manifest.get("passages") or {}

        def voice_of(st):
            return (passages.get(st) or {}).get("voice") or manifest.get("voice")
        # Changed text is re-read in the work's own recorded voice (voice
        # rule 2026-10-09), whatever the default is. Only a work whose voice
        # this engine can no longer speak waits: fixing it would mix narrators.
        own = _speakable(recorded_voice(manifest))
        now = [] if work in held else [st for st in stems if old_ok or own]
        later = [st for st in stems if st not in now]
        counts["stale_old_voice"] += len(later)
        if later:
            row = {"work": work, "stems": later, "tier": tiers.get(work, 1),
                   "voices": sorted({str(voice_of(st)) for st in later})}
            if work in held:
                row["hold"] = held[work]
            old.append(row)
        if now:
            if _skipped("stems:" + work, failures):
                counts["set_aside"] += 1
                continue
            counts["stale_current_voice"] += len(now)
            ready.append((tiers.get(work, 1), _changed_count(work, now, passages), work, now))
    return {"ready": sorted(ready, key=lambda r: r[:3]), "old_voice": old, "counts": counts}


def _cloud_may_start_new_works() -> bool:
    """False on a cloud engine unless DRAIN_NEW_WORKS_CLOUD=1 (owner 9 Nov 2026: new works are read by Kokoro)."""
    if os.environ.get("KOKORO_ENGINE") not in CF_ENGINES:
        return True
    return os.environ.get("DRAIN_NEW_WORKS_CLOUD") == "1"


def _next_item() -> str:
    """One unit of work under the held lock: 'book', 'stale' or 'idle'.

    Owner 2026-10-03 (evening): volume first. Every published work must have
    audio, so works with no audio come first (certified works first, fewest
    words first). Finished audiobooks are never re-read for a voice change:
    a work is re-recorded only where its text changed, and only those English
    files. Re-reading old works for the quotation voice runs only when
    AUDIO_REREAD_OLD=1. (The re-voicing rule this replaces spent about $140 on
    Oct 3 without adding one new audiobook.)

    With the narrator Worker, up to NARRATOR_BATCH passages from several
    items are sent at once and collected together."""
    _RUN["key"], _RUN["items"] = None, 1
    published = ROOT / "dist" / "works"
    if not published.is_dir():
        return "idle"
    tiers = _queue_tiers()
    failures = _load_failures()
    batch = os.environ.get("KOKORO_ENGINE") == "cf-worker"
    candidates, _aside = _book_candidates(tiers, failures)
    if candidates and not _cloud_may_start_new_works():
        # Owner 9 Nov 2026: "Kokoro for all new work." The cloud drain only re-reads changed passages of works
        # already recorded (repairs keep the work's voice); a work with no audio waits for a Kokoro lane.
        _RUN["new_waiting"] = len(candidates)
        candidates = []
    if candidates:
        if batch:
            return _book_batch(candidates)
        _tier, words, slug = candidates[0]
        _RUN["key"] = "book:" + slug
        _say("next audiobook: %s (%d words)" % (slug, words))
        render_book(slug)
        return "book"
    # Changed text: re-record only files recorded in the current voice. The
    # narrator Worker caches every spoken sentence, so only the changed
    # sentences are spoken again (owner 2026-10-03: re-record only the changed
    # lines). A file in an older voice has nothing cached and would be re-voiced
    # in full, so it waits for the owner (AUDIO_RESTEM_OLD_VOICE=1) and is
    # listed in outputs/audio/stale-old-voice.json.
    scan = _scan_stale(tiers, failures)
    _RUN["scan"] = scan
    if scan["ready"]:
        if batch:
            return _stale_batch(scan["ready"])
        _tier, _size, work, stems = scan["ready"][0]
        _RUN["key"] = "stems:" + work
        _say("restem %s: %s" % (work, " ".join(stems)))
        _render_stems_locked(work, stems)
        return "stale"
    if _revoice_on():
        return _revoice_item(tiers, failures, scan)
    if os.environ.get("AUDIO_REREAD_OLD") == "1":
        return _quote_voice_item()
    return "idle"


# --- Re-voice (owner, via Claude at the owner's request, 2026-10-07: "the spend
# is fine"; every audiobook in the current voice). A work recorded wholly or
# partly in an older voice (bm_daniel, aura-2-apollo, aura-2-odysseus), or in
# the current voice before Scripture had its own voice, is re-read whole as one
# fresh item: the new manifest replaces the old one only when every passage is
# back, so the old audio keeps playing until then and a book never mixes
# narrators. Sentences already spoken in the current voice come from the
# Worker's cache, so a current-voice work pays only for its quotations.
# Spend is capped per day (Aura-2 $0.030 per 1,000 characters,
# docs/GPU_RENDER_COSTS.md; re-verify the price before raising the cap).
USD_PER_1K_CHARS = 0.030


# Narration budget (owner 9 Nov 2026: "speed isnt priority accuracy and cost are ... run daily jobs in efficient
# ways so it fills in over time"). NARRATION_USD_PER_DAY caps everything the drain speaks in a day (stale
# re-reads, new books, quotes); unset means no cap of its own (spend_guard's caps still apply). One batch can
# run past the cap by its own size; the next starts tomorrow.
def _narration_cap() -> float | None:
    try:
        v = os.environ.get("NARRATION_USD_PER_DAY")
        return float(v) if v else None
    except ValueError:
        return None


def _narration_path() -> Path:
    return OUT / ".narration-spend.json"


def _narration_spent(day: str | None = None) -> float:
    import time
    try:
        return float(json.loads(_narration_path().read_text(encoding="utf-8")).get(day or time.strftime("%Y-%m-%d"), 0.0))
    except (OSError, ValueError, AttributeError):
        return 0.0


def _narration_add(usd: float, day: str | None = None) -> float:
    import time
    day = day or time.strftime("%Y-%m-%d")
    try:
        data = json.loads(_narration_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[day] = round(float(data.get(day, 0.0)) + usd, 4)
    tmp = _narration_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, _narration_path())
    return data[day]


def _revoice_on() -> bool:
    return os.environ.get("AUDIO_REVOICE") == "1" and os.environ.get("KOKORO_ENGINE") in CF_ENGINES


def _revoice_cap() -> float:
    try:
        return float(os.environ.get("REVOICE_USD_PER_DAY", "150"))
    except ValueError:
        return 150.0


def _spend_path() -> Path:
    return OUT / ".revoice-spend.json"


def _spent_today() -> float:
    import time
    try:
        data = json.loads(_spend_path().read_text(encoding="utf-8"))
        return float(data.get(time.strftime("%Y-%m-%d"), 0.0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0.0


def _add_spend(usd: float) -> float:
    """Add to today's re-voice spend; keep two weeks of days. Returns today's total."""
    import time
    try:
        data = json.loads(_spend_path().read_text(encoding="utf-8"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    today = time.strftime("%Y-%m-%d")
    data[today] = round(float(data.get(today, 0.0)) + usd, 4)
    data = {k: data[k] for k in sorted(data)[-14:]}
    try:
        _write_json(_spend_path(), data)
    except OSError as e:  # a full disk must not lose the item; the cap then counts from memory
        _say("could not save %s: %s" % (_spend_path().name, e), err=True)
    return data[today]


def _behind(manifest: dict, work: str | None = None) -> bool:
    """True when the work is not in one narrator and one quotation voice of
    its own: its passages mix narrators or quotation voices, or the book
    chose other voices (book.yml audio_voice / audio_quote_voice) than the
    ones recorded. A work in voices other than the defaults is NOT behind
    (voice rule, owner 2026-10-09)."""
    passages = manifest.get("passages") or {}
    if not passages:
        return False
    voices = {v.get("voice") or manifest.get("voice") for v in passages.values()}
    qvs = {(v["quote_voice"] if "quote_voice" in v else manifest.get("quote_voice")) or None
           for v in passages.values()}
    if len(voices) > 1 or len(qvs) > 1:
        return True
    if work:
        want = _book_setting(work, "audio_voice")
        if want is not _UNSET and want and _speakable(want) and voices != {want}:
            return True
        want_q = _book_setting(work, "audio_quote_voice")
        if want_q is not _UNSET and qvs != {want_q}:
            return True
    return False


def revoice_queue(tiers: dict, failures: dict, scan: dict | None = None) -> list[str]:
    """Works to re-read whole, best first: works whose changed text has no Play
    bar (old voice) first, then start-here books, certified works, and shorter
    works. Only works with a published page and English on disk."""
    missing_play = {r["work"] for r in (scan or {}).get("old_voice") or []}
    start_here = _start_here_books()
    held = _held_works()
    rows = []
    for manifest_path in sorted(OUT.glob("*/manifest.json")):
        work = manifest_path.parent.name
        if work in held:  # a held work is never re-voiced by the drain either
            continue
        if _skipped("revoice:" + work, failures) or not (BOOKS / work / "translations").is_dir():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not _behind(manifest, work) or not site_dirs_for(work):
            continue
        rows.append(((work not in missing_play, work not in start_here, tiers.get(work, 1),
                      _sentence_count(work)), work))
    return [w for _k, w in sorted(rows)]


def _revoice_item(tiers: dict, failures: dict, scan: dict | None) -> str:
    cap, spent = _revoice_cap(), _spent_today()
    if spent >= cap:
        _say("revoice: today's cap reached ($%.2f of $%.2f, REVOICE_USD_PER_DAY); resumes tomorrow" % (spent, cap))
        return "idle"
    queue = revoice_queue(tiers, failures, scan)
    if not queue:
        return "idle"

    def size(work):
        return len(list((BOOKS / work / "translations").glob("*_english.json")))
    groups = []
    for work in _take(queue, size):
        narrator, qv = work_voices(work, _old_manifest(work))
        _say("revoice %s: whole work in %s (quotations: %s)" % (work, narrator, qv or "narrator"))
        files = sorted((BOOKS / work / "translations").glob("*_english.json"))
        groups.append({"key": "revoice:" + work, "work": work, "files": files, "fresh": True,
                       "voice": narrator, "quote_voice": qv})
    _RUN["items"] = len(groups)
    before = _RUN.get("spoken_chars", 0)
    try:
        _narrate_batch(groups)
    finally:
        usd = (_RUN.get("spoken_chars", 0) - before) / 1000 * USD_PER_1K_CHARS
        total = _add_spend(usd)
        _say("revoice: about $%.2f spoken this batch, $%.2f today (cap $%.2f), %d works still to re-voice"
             % (usd, total, cap, max(0, len(queue) - len(groups))))
    return "revoice"


def _take(rows: list, size) -> list:
    """Rows in order while their passages fit NARRATOR_BATCH (at least one)."""
    out, total = [], 0
    for row in rows:
        n = max(1, size(row))
        if out and total + n > NARRATOR_BATCH:
            break
        out.append(row)
        total += n
    return out


def _book_batch(candidates: list) -> str:
    def size(row):
        return len(list((BOOKS / row[2] / "translations").glob("*_english.json")))
    rows = _take(candidates, size)
    groups = []
    for _tier, words, book in rows:
        _say("next audiobook: %s (%d words)" % (book, words))
        files = sorted((BOOKS / book / "translations").glob("*_english.json"))
        groups.append({"key": "book:" + book, "work": book, "files": files, "fresh": True})
    _RUN["items"] = len(groups)
    _narrate_batch(groups)
    return "book"


def _stale_batch(ready: list) -> str:
    rows = _take(ready, lambda row: len(row[3]))
    groups = []
    for _tier, _size, work, stems in rows:
        _say("restem %s: %s" % (work, " ".join(stems)))
        groups.append({"key": "stems:" + work, "work": work, "stems": stems, "fresh": False})
    _RUN["items"] = len(groups)
    _narrate_batch(groups)
    return "stale"


class NarratorBlocked(RuntimeError):
    """Nothing can be narrated this run (the LLM receipt gate refused): stop
    the drain without blaming, or setting aside, any item."""


def _receipt_ready() -> None:
    """The cf_tts receipt check, once, before any passage goes out. It exits
    with SystemExit(2) when the receipt is missing or stale; that is a run
    problem, not an item problem."""
    import cf_tts
    try:
        cf_tts.require_llm_receipt([cf_tts.MODEL], purpose="tts-render")
    except SystemExit as e:
        raise NarratorBlocked("LLM receipt missing or stale for %s (llm_vendor_gate exit %s)"
                              % (cf_tts.MODEL, e.code)) from None


def _finish_group(g: dict) -> bool:
    """Record one batch item's outcome. True when it finished."""
    if g.get("finished"):
        return True
    _RUN["done"].add(g["key"])
    if not g["errors"] and not g.get("deferred") and g["fresh"] and not g["written"]:
        try:
            _write_manifest(g["work"], g["manifest"], g["sentences"])
        except Exception as e:  # disk full (2026-10-03): fail the item, not the drain
            g["errors"].append("manifest write: %s: %s" % (type(e).__name__, e))
    g["finished"] = True
    if g["errors"]:
        _record_failure(g["key"], "; ".join(g["errors"]))
        return False
    if g.get("deferred"):  # some passages were refused by the spend guard: not done, not failed
        _defer(g["key"], "; ".join(g["deferred"]))
        return False
    _clear_failure(g["key"])
    return True


def _narrate_batch(groups: list[dict]) -> int:
    """Narrator Worker: send the passages of these items in waves of at most
    NARRATOR_BATCH and collect each wave together (2026-10-06: one passage at
    a time, ~23 s each, capped the backlog; a 244-file book in one go would
    send 244 jobs at once). The drain holds the narrator lock throughout, so
    manifest writes stay single-writer. A re-read work's manifest is written
    after each passage; a new book's once all its passages are back. A failed
    passage, bad result or failed write marks its item failed and the others
    carry on. Returns items finished."""
    from cf_tts import collect_passages, submit_passage
    _receipt_ready()
    _RUN["batch"] = groups  # drain() records any item left unfinished by a crash here
    jobs = []
    for g in groups:
        g.update(errors=[], deferred=[], sentences=0, written=False, finished=False)
        try:
            if g["fresh"]:
                if g["key"].startswith("book:"):
                    _require_certified(g["work"])
                if not g["files"]:
                    raise SystemExit("no English passages for %s" % g["work"])
                if "voice" in g:
                    narrator, qv = g["voice"], g.get("quote_voice")
                else:  # a new audiobook: its own choice (book.yml) or the defaults
                    narrator, qv = work_voices(g["work"], _old_manifest(g["work"]))
                g["manifest"] = {"work": g["work"], "voice": narrator, "quote_voice": qv, "passages": {}}
            else:
                g["files"] = _english_files(g["work"], g["stems"])
                g["manifest"] = _stems_manifest(g["work"])
            (OUT / g["work"]).mkdir(parents=True, exist_ok=True)
        except (Exception, SystemExit) as e:
            g["errors"].append(str(e))
            continue
        jobs.extend((g, eng_file) for eng_file in g["files"])
    size = max(1, NARRATOR_BATCH)
    waves = [jobs[k:k + size] for k in range(0, len(jobs), size)]
    for n, wave in enumerate(waves, 1):
        handles = []
        for g, eng_file in wave:
            if (g["errors"] or g["deferred"]) and g["fresh"]:
                continue  # a new book with a failed or refused passage is not published: stop spending on it
            try:
                spec = _worker_spec(eng_file, g["work"], manifest=g["manifest"])
                if not spec["sentences"]:
                    continue
                _say_spec(spec)
                handle = submit_passage(g["work"], spec["stem"], spec["job"], spec["speaker"],
                                        spec["quote_voice"])
            except SystemExit as e:  # the receipt gate, mid-batch: the run stops
                raise NarratorBlocked("submit %s: SystemExit(%s)" % (eng_file.stem, e.code)) from None
            except Exception as e:
                if _is_refusal(e):  # wait for the next run; no failure, no set-aside
                    g["deferred"].append("%s: %s" % (eng_file.stem, e))
                    continue
                g["errors"].append("%s: %s" % (eng_file.stem, e))
                continue
            handle["spec"], handle["group"] = spec, g
            handles.append(handle)
        _say("narrator batch: wave %d of %d, %d passages from %d items sent"
             % (n, len(waves), len(handles), len({id(g) for g, _f in wave})))
        for handle, got in collect_passages(handles):
            g, spec = handle["group"], handle["spec"]
            if isinstance(got, Exception):
                g["errors"].append("%s: %s" % (spec["stem"], got))
                _say("  %s %s failed: %s" % (g["work"], spec["stem"], got), err=True)
                continue
            try:
                g["sentences"] += _apply_worker_result(spec, got, g["manifest"])
                if not g["fresh"]:
                    _write_manifest(g["work"], g["manifest"], g["sentences"])
                    g["written"] = True
            except Exception as e:  # a bad result or a failed write fails this item only
                g["errors"].append("%s: %s: %s" % (spec["stem"], type(e).__name__, e))
                _say("  %s %s failed: %s: %s" % (g["work"], spec["stem"], type(e).__name__, e), err=True)
    finished = sum(_finish_group(g) for g in groups)
    _RUN["batch"] = None
    return finished


def _quote_voice_item() -> str:
    """Re-read works recorded before Bible quotations had their own voice.
    Same narrator: only quotation sentences are spoken again. An older
    narrator: the whole work is re-read so one book never mixes narrators."""
    import os
    qv = _default_quote_voice() or ""
    if not qv or os.environ.get("KOKORO_ENGINE") not in CF_ENGINES:
        return "idle"
    for manifest_path in sorted(OUT.glob("*/manifest.json")):
        work = manifest_path.parent.name
        if not (BOOKS / work / "translations").is_dir():
            continue
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        passages = m.get("passages") or {}
        # The work's own quotation voice (book.yml, else recorded, else default).
        _n, want = work_voices(work, m)
        if not want:
            continue
        behind = [k for k, v in passages.items() if v.get("quote_voice") != want]
        if not behind:
            continue
        voices = {v.get("voice") or m.get("voice") for v in passages.values()}
        if len(voices) > 1 or not _speakable(next(iter(voices))):
            print("revoice %s for quotation voice" % work, flush=True)
            render_book(work, quote_voice=want)
        else:
            print("quotation voice %s: %s" % (work, " ".join(behind)), flush=True)
            _render_stems_locked(work, behind, quote_voice=want)
        return "quotes"
    return "idle"


def _start_here_books() -> set:
    """Books behind build_site's START_HERE works (the first work a new reader
    is sent to for an author). Read from the source text, not imported."""
    import ast
    _slug_maps()
    flagged = _SLUGS.get("start_here") or set()
    if flagged:  # build_site's work-sources.json marks them ("start_here": true)
        return {book_for_site(s) for s in flagged} - {None}
    try:
        src = (ROOT / "scripts" / "build_site.py").read_text(encoding="utf-8")
        # re.S: still found if START_HERE is ever spread over several lines.
        m = re.search(r"^START_HERE\s*=\s*(\{.*?\})\s*$", src, re.M | re.S)
        sites = ast.literal_eval(m.group(1)).values() if m else ()
    except (OSError, ValueError, SyntaxError):
        return set()
    return {book_for_site(str(s)) for s in sites} - {None}


# Same two skip lines fathers_watch.MISMATCH_RE counts. A section is one pair.
_DRIFT_SKIP = re.compile(
    r"^skip (\S+) (\S+): (?:audio does not match the page|sentence drift)",
    re.M,
)


def _ship_drift() -> int:
    """Sections the last build's injection skipped because the recording does
    not match the page. One source of truth (2026-10-07: the drain read 30 from
    one ship log, the watch 58 from another): inject_audio writes
    outputs/audio/last-inject.json on every build that ships. Older trees
    without that file fall back to the newest ship log with injection lines."""
    try:
        data = json.loads((OUT / "last-inject.json").read_text(encoding="utf-8"))
        return int(data["audio_mismatch"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    logs = sorted((ROOT / "outputs").glob("ship-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    for log in logs[:10]:
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "+ audio:" in text:
            return len(set(_DRIFT_SKIP.findall(text)))
    return 0


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp%d" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _prune_failures(failures: dict) -> dict:
    """Drop failure records that can never clear on their own: untouched for
    FAIL_KEEP_S, a book that now has audio or is no longer published, or a
    re-read work with no recording left. Saves and returns what is kept."""
    import time
    published = None
    works = ROOT / "dist" / "works"
    if works.is_dir():  # mid-ship dist may be gone: then keep book records
        published = {book_for_site(d.name) for d in works.iterdir() if d.is_dir()} - {None}
    kept = {}
    for key, rec in failures.items():
        # A pending certification can outlast the usual seven-day retention.
        if not isinstance(rec, dict):
            continue
        if not _queue_refusal(key, rec) and time.time() - float(rec.get("at", 0) or 0) > FAIL_KEEP_S:
            continue
        kind, _, work = key.partition(":")
        has_audio = (OUT / work / "manifest.json").is_file()
        if kind == "book" and (has_audio or (published is not None and work not in published)):
            continue
        if kind == "stems" and not has_audio:
            continue
        kept[key] = rec
    if kept != failures:
        try:
            _save_failures(kept)
        except OSError as e:
            _RUN["report_failed"] = True
            _say("audio drain: FAILED to save %s: %s" % (_failures_path().name, e), err=True)
    return kept


def write_reports(scan: dict | None = None, books_waiting: int | None = None,
                  done: dict | None = None, minutes: float = 0.0) -> dict:
    """outputs/audio/stale-old-voice.json (changed text in an older voice, for
    the owner) and outputs/audio/drain-status.json. Returns the status.

    drain-status.json, read by fathers_watch.py and status_site.py:
      backlog  works_without_audio + stale_current_voice: what the drain can
               render now. Only this should drive a "nothing rendered" alarm.
      counts   the backlog parts plus "failures" (items set aside after
               FAIL_LIMIT failures in a row). Every int here is either backlog
               or has "fail" in its name, so a reader that sums the non-fail
               ints gets the backlog.
      waiting  counts that do not go down on their own: old-voice files (owner
               decision), pages that match no English file, recordings that do not
               match the page (sentence drift, or audio does not match),
               unmapped works, and items failed once that will be retried."""
    tiers = _queue_tiers()
    failures = _prune_failures(_load_failures())
    if scan is None:
        scan = _scan_stale(tiers, failures)
    if books_waiting is None:
        books_waiting = len(_book_candidates(tiers, failures)[0])
    start_here = _start_here_books()
    rows = []
    for row in scan["old_voice"]:
        work = row["work"]
        rows.append(dict(row, start_here=work in start_here, certified=row["tier"] == 0,
                         sentences=_sentence_count(work, set(row["stems"])),
                         sites=[d.name for d in site_dirs_for(work)]))
    rows.sort(key=lambda r: (not r["start_here"], not r["certified"], r["sentences"], r["work"]))
    for r in rows:
        r.pop("tier", None)
    _write_json(OUT / "stale-old-voice.json", {
        "generated": _now(), "voice_now": _voice_name(),
        "note": ("Changed text in works whose own narrator this engine can no longer speak. "
                 "Fixing it would mix narrators, so it waits: build_audio.py <book> --voice V "
                 "re-reads the whole work in one new voice (voice rule 2026-10-09)."),
        "files": sum(len(r["stems"]) for r in rows), "works": rows})
    unmapped = unmapped_sites()
    refusals = {k for k, v in failures.items() if _queue_refusal(k, v)}
    awaiting = sorted(k for k in refusals if tiers.get(k.partition(":")[2]) != 0)
    set_aside = sorted(k for k, v in failures.items()
                       if k not in refusals and int(v.get("count", 0)) >= FAIL_LIMIT)
    retrying = sorted(set(failures) - set(set_aside) - set(awaiting))
    counts = {
        "works_without_audio": books_waiting,
        "stale_current_voice": scan["counts"]["stale_current_voice"],
        "failures": len(set_aside),
    }
    waiting = {
        "stale_old_voice": scan["counts"]["stale_old_voice"],
        "page_not_english": scan["counts"]["page_not_english"],
        "sentence_drift": _ship_drift(),
        "unmapped_works": len(unmapped),
        "retrying": len(retrying),
        "certification": len(awaiting),
        "revoice_works": len(revoice_queue(tiers, failures, scan)) if _revoice_on() else 0,
    }
    backlog = counts["works_without_audio"] + counts["stale_current_voice"]
    status = {"generated": _now(), "minutes": round(minutes, 1), "voice": _voice_name(),
              "done": done or {}, "backlog": backlog, "counts": counts, "waiting": waiting,
              "waiting_for_certification": awaiting[:100],
              "scan_errors": scan["counts"]["scan_errors"],
              "unmapped": unmapped[:100], "failing": set_aside[:100], "retrying": retrying[:100],
              "old_voice_first": [r["work"] for r in rows[:10]]}
    _write_json(OUT / "drain-status.json", status)
    if rows:
        _say("old voice: %d changed files in %d works %s, first %s; see outputs/audio/stale-old-voice.json"
             % (sum(len(r["stems"]) for r in rows), len(rows),
                "are re-voiced first (AUDIO_REVOICE=1)" if _revoice_on() else "wait (AUDIO_REVOICE is off)",
                rows[0]["work"]))
    _say("audio backlog %d: " % backlog
         + ", ".join("%s %d" % (k.replace("_", " "), v) for k, v in list(counts.items()) + list(waiting.items())))
    return status


def _where(e: BaseException) -> str:
    """Exception type, message and the line it came from, for the drain log."""
    import traceback
    frames = traceback.extract_tb(e.__traceback__)
    at = (" at %s:%d in %s" % (Path(frames[-1].filename).name, frames[-1].lineno, frames[-1].name)
          if frames else "")
    msg = e.code if isinstance(e, SystemExit) else e
    hint = " (receipt gate?)" if isinstance(e, SystemExit) and e.code == 2 else ""
    return "%s(%s)%s%s" % (type(e).__name__, msg, at, hint)


def drain(budget_s: int = 3 * 3600) -> int:
    """Render stale and missing audio back to back until none is left or the
    budget runs out (owner 2026-10-03: audio for all missing or corrected
    sections). Waits out ships and memory spikes instead of skipping 15 min.
    A failing item is recorded in outputs/audio/.failures.json and set aside
    after FAIL_LIMIT failures; the drain goes on to the next item.

    Exit code (launchd records it): 0 when every item it tried was read,
    DRAIN_BUSY when another narrator holds the lock, 1 when the narrator was
    blocked, the drain stopped outside an item, or any item failed."""
    import time
    lock_fd = _hold_next_lock()
    if lock_fd is None:
        _say("audio drain: another narrator holds the lock")
        return DRAIN_BUSY
    stopped = False
    t0, done = time.time(), {"stale": 0, "book": 0, "quotes": 0, "revoice": 0, "failed": 0, "deferred": 0}
    idle = False
    _RUN["done"], _RUN["scan"], _RUN["failed"], _RUN["deferred"] = set(), None, 0, 0
    _RUN["report_failed"] = False
    try:
        while time.time() - t0 < budget_s:
            level, heat, shipping = _pressure_level(), _memory_heat(), _ship_busy()
            if os.environ.get("KOKORO_ENGINE") in CF_ENGINES:
                # Cloudflare does the speaking: Mini memory is not at stake.
                # A running ship still counts: it injects and uploads from the
                # manifests this drain rewrites (2026-10-06 audit: the old
                # "dist/works exists" exception meant it never waited).
                level, heat = 0, 0
            if level >= 2 or heat >= 30 or shipping:
                _say("audio drain waiting: level %s heat %s ship %s" % (level, heat, shipping))
                time.sleep(60)
                continue
            failed_before, deferred_before = _RUN["failed"], _RUN["deferred"]
            _RUN["batch"] = None
            cap = _narration_cap()
            if cap is not None and _narration_spent() >= cap:
                _say("audio drain: today's narration budget is spent ($%.2f of $%.2f, NARRATION_USD_PER_DAY); "
                     "resumes tomorrow" % (_narration_spent(), cap))
                idle = True
                break
            chars_before = _RUN.get("spoken_chars", 0)
            try:
                what = _next_item()
            except NarratorBlocked as e:  # a run problem: blame no item
                _say("audio drain: stopped, narrator blocked: %s" % e, err=True)
                stopped = True
                break
            except (Exception, SystemExit) as e:
                key, batch = _RUN["key"], _RUN["batch"]
                if batch:  # crashed inside a narrator batch: fail what it left unfinished
                    _say("audio drain: batch stopped by %s; failing its unfinished items"
                         % _where(e), err=True)
                    for g in batch:
                        if not g.get("finished"):
                            g.setdefault("errors", []).append("batch stopped: %s" % _where(e))
                            _finish_group(g)
                    _RUN["batch"] = None
                    continue
                if key is None:  # not inside an item: nothing to set aside, so stop
                    _say("audio drain: stopped outside an item: %s" % _where(e), err=True)
                    stopped = True
                    break
                _RUN["done"].add(key)
                if _is_refusal(e):  # single item (Cloudflare per-sentence path): waits for the next run
                    _defer(key, e)
                    continue
                _record_failure(key, e)
                continue
            finally:  # count what this item spoke, whether it passed, failed or stopped
                spent = (_RUN.get("spoken_chars", 0) - chars_before) / 1000 * USD_PER_1K_CHARS
                if spent > 0:
                    _narration_add(spent)
            if what == "idle":
                idle = True
                _say("audio drain: nothing left to read")
                break
            if _RUN["key"]:  # single item (Kokoro path) finished
                _RUN["done"].add(_RUN["key"])
                _clear_failure(_RUN["key"])
            done[what] = done.get(what, 0) + max(0, _RUN["items"] - (_RUN["failed"] - failed_before)
                                                 - (_RUN["deferred"] - deferred_before))
        minutes = (time.time() - t0) / 60
        done["failed"] = _RUN["failed"]
        done["deferred"] = _RUN["deferred"]
        _say("audio drain: %d stale works re-read, %d new audiobooks, %d works given the quotation voice, "
             "%d works re-voiced, %d failed, %d waiting for the spend guard, %.0f min"
             % (done["stale"], done["book"], done["quotes"], done["revoice"], done["failed"],
                done["deferred"], minutes))
        if _RUN.get("new_waiting"):
            _say("audio drain: %d works with no audio wait for Kokoro (cloud drain re-reads only; "
                 "DRAIN_NEW_WORKS_CLOUD=1 overrides)" % _RUN["new_waiting"])
        try:
            # After an idle pass the last scan is current: reuse it.
            write_reports(_RUN["scan"] if idle else None, None, done, minutes)
        except (Exception, SystemExit) as e:  # the report must never stop narration
            # ...but a run whose status file could not be written is not a clean
            # run: exit 1 so launchd and fathers-watch see it (2026-10-06: nine
            # ENOSPC report failures, every run exited 0).
            _RUN["report_failed"] = True
            _say("audio drain: FAILED status report: %s" % _where(e), err=True)
    finally:
        os.close(lock_fd)
    return 1 if stopped or done["failed"] or _RUN.get("report_failed") else 0


# Same number as ship_if_changed.EXIT_BUSY: busy, not broken.
DRAIN_BUSY = 75


def _voice_flags(argv: list[str]) -> tuple[list[str], dict]:
    """Pull --voice V and --quote-voice Q (or none) out of argv."""
    rest, opts, k = [], {}, 0
    while k < len(argv):
        if argv[k] in ("--voice", "--quote-voice") and k + 1 < len(argv):
            val = argv[k + 1]
            if argv[k] == "--voice":
                opts["voice"] = val
            else:
                opts["quote_voice"] = None if val.lower() in ("none", "off", "") else val
            k += 2
            continue
        rest.append(argv[k])
        k += 1
    return rest, opts


def main(argv: list[str]) -> int:
    argv, opts = _voice_flags(argv)
    if len(argv) == 2 and argv[1] == "--drain":
        return drain()
    if len(argv) == 2 and argv[1] == "--next":
        return render_next()
    if len(argv) >= 4 and argv[1] == "--stems":
        return render_stems(argv[2], argv[3:])
    if len(argv) != 2:
        print("usage: build_audio.py <work-slug> [--voice V] [--quote-voice Q|none] | build_audio.py --next"
              " | build_audio.py --stems <work> <stem>...", file=sys.stderr)
        return 2
    render_book(argv[1], **opts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
