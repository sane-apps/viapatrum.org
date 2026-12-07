#!/usr/bin/env python3
"""Put a finished recording made outside the site pipeline on the site.

Why (7 Dec 2026): the Kokoro am_michael rebuild of the Wesley sermons and the
warble re-dos (Spark's lane) were made on other machines and wait on SaneBulk
as packages: <name>.mp3 plus site_audio_manifest.json (sentence timings). The
site plays a passage by sentence number, so a recording may replace a passage
only when its sentences are the book's sentences, in order, word for word.
Nothing is spoken here: a package that does not match is refused, and nothing
changes (owner, 11 Nov 2026: never re-record; a recording must match its page).

Allowed difference: a Wesley sermon's book file opens with a spoken note
("This is a listening version of ...") that the page leaves out and the new
recordings leave out too. Those sentences get zero-length rows at 0.0, so the
sentence numbers the pages use still line up.

Order: match every package, check each mp3 (sha256 file when present,
length against its timings), upload to R2 and check it is reachable
(audio_r2.sync), and only then write outputs/audio/<work>/manifest.json. The
old manifest and any old local mp3 of a replaced passage go to --backup-dir.
The next automatic ship sees the changed manifest and re-injects the pages.

  scripts/adopt_recording.py <work> --voice am_michael --engine kokoro-onnx-fp32 \
      --package /Volumes/SaneBulk/wesley-kokoro-hq/john-wesley-catholic-spirit [--package ...] \
      --backup-dir outputs/kokoro50-site-swap-20261207 [--dry-run]

Needs CLOUDFLARE_API_TOKEN for the upload. Tests: adopt_recording_test.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audio_r2  # noqa: E402
import build_audio as ba  # noqa: E402

# Same note inject_audio.LISTENING_NOTE skips (build_site._WESLEY_LISTENING_LINE).
LISTENING_NOTE = re.compile(r"\s*This is a listening version\b", re.I)
MAX_NOTE_SENTENCES = 5
LENGTH_SLACK_S = 1.0


class Stop(Exception):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL)
    try:
        return float(out.stdout.strip())
    except ValueError:
        raise Stop("%s: ffprobe could not read the length" % path)


def load_package(folder: Path) -> dict:
    """The package's mp3 (named after its folder), its timings, its sha256."""
    timings = folder / "site_audio_manifest.json"
    mp3 = folder / (folder.name + ".mp3")
    if not timings.is_file() or not mp3.is_file():
        raise Stop("%s: needs %s and site_audio_manifest.json" % (folder, mp3.name))
    data = json.loads(timings.read_text(encoding="utf-8"))
    rows = data.get("sentences") or []
    if not rows:
        raise Stop("%s: no sentences in site_audio_manifest.json" % folder)
    digest = _sha256(mp3)
    sha_file = folder / (mp3.name + ".sha256")
    if sha_file.is_file():
        want = sha_file.read_text().split()[0].lower()
        if want != digest:
            raise Stop("%s: sha256 %s does not match %s" % (mp3, digest[:12], sha_file.name))
    last = 0.0
    for i, r in enumerate(rows):
        if not (r["e"] >= r["s"] >= last - 1e-6):
            raise Stop("%s: sentence %d timings go backwards (%s..%s)" % (folder, i, r["s"], r["e"]))
        last = r["e"]
    length = _duration(mp3)
    if abs(length - last) > LENGTH_SLACK_S:
        raise Stop("%s: the mp3 is %.1f s but its timings end at %.1f s" % (folder, length, last))
    return {"folder": folder, "mp3": mp3, "rows": rows, "texts": [r["t"] for r in rows], "sha256": digest,
            "voice": data.get("voice"), "engine": data.get("engine")}


def note_offset(book: list[str], texts: list[str]) -> int | None:
    """Sentences before the recording's first one, or None when it is not this passage."""
    off = len(book) - len(texts)
    if off < 0 or book[off:] != texts:
        return None
    if off == 0:
        return 0
    if off <= MAX_NOTE_SENTENCES and LISTENING_NOTE.match(book[0]):
        return off
    return None


def book_passages(work: str) -> dict:
    folder = ba.BOOKS / work / "translations"
    out = {}
    for eng in sorted(folder.glob("*_english.json")):
        sentences, _parts, _sig, _qv = ba._passage_plan(eng, None)
        if sentences:
            out[eng.stem] = sentences
    if not out:
        raise Stop("no English passages for %s in %s" % (work, folder))
    return out


def match(book: dict, pkgs: list[dict]) -> list[tuple[str, int, dict]]:
    """(stem, offset, package) for each package: exactly one passage each, never two packages on one passage."""
    plan, used = [], {}
    for p in pkgs:
        hits = [(stem, off) for stem, sents in book.items() if (off := note_offset(sents, p["texts"])) is not None]
        if len(hits) != 1:
            near = max(book, key=lambda s: sum(1 for a, b in zip(reversed(book[s]), reversed(p["texts"])) if a == b))
            same = sum(1 for a, b in zip(reversed(book[near]), reversed(p["texts"])) if a == b)
            raise Stop("%s: matches %d passages word for word (nearest %s: %d of %d sentences the same, book has %d); "
                       "nothing changed" % (p["folder"].name, len(hits), near, same, len(p["texts"]), len(book[near])))
        stem, off = hits[0]
        if stem in used:
            raise Stop("%s and %s both match %s" % (used[stem], p["folder"].name, stem))
        used[stem] = p["folder"].name
        plan.append((stem, off, p))
    return plan


def passage_rows(sentences: list[str], off: int, pkg: dict) -> list[dict]:
    note = [{"t": t, "s": 0.0, "e": 0.0, "unspoken": True} for t in sentences[:off]]
    spoken = ba.timing_rows(sentences[off:], [(float(r["s"]), float(r["e"])) for r in pkg["rows"]], {})
    return note + spoken


def run(a) -> dict:
    book = book_passages(a.work)
    pkgs = [load_package(Path(p)) for p in a.package]
    plan = match(book, pkgs)
    for stem, off, p in plan:
        print("  %-28s <- %-48s %4d sentences%s" % (stem, p["folder"].name, len(p["rows"]),
                                                    (", %d-sentence spoken note left out" % off) if off else ""),
              flush=True)
    if a.dry_run:
        return {"work": a.work, "matched": len(plan), "dry_run": True}
    old = ba._old_manifest(a.work)
    new = {k: v for k, v in old.items() if k != "passages"}
    new["passages"] = dict(old["passages"])
    pending_rows, total = [], 0
    for stem, off, p in plan:
        key = audio_r2.file_key(p["mp3"], "narration/" + a.work, stem)
        pending_rows.append({"src": str(p["mp3"]), "key": key})
        new["passages"][stem] = {"audio": "%s/%s" % (ba.AUDIO_PUBLIC, key), "r2_key": key,
                                 "bytes": p["mp3"].stat().st_size, "voice": a.voice, "quote_voice": None,
                                 "engine": a.engine, "source": {"package": str(p["folder"]), "sha256": p["sha256"]},
                                 "sentences": passage_rows(book[stem], off, p)}
        total += len(book[stem])
    voices = {v.get("voice") for v in new["passages"].values()}
    if voices == {a.voice}:
        new["voice"], new["quote_voice"] = a.voice, None
    pending = ba._partial_root() / a.work / "adopt-r2-pending.jsonl"
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text("".join(json.dumps(r) + "\n" for r in pending_rows))
    rc = audio_r2.sync(pending)
    if rc != 0:
        raise Stop("the upload to R2 returned %d; the live manifest is unchanged" % rc)
    backup = Path(a.backup_dir) / a.work
    backup.mkdir(parents=True, exist_ok=True)
    live = ba.OUT / a.work / "manifest.json"
    if live.is_file():
        shutil.copy2(live, backup / ("manifest.before-%s.json" % time.strftime("%Y%m%d-%H%M%S")))
    for stem, _off, _p in plan:
        stale = ba.OUT / a.work / (stem + ".mp3")
        if stale.is_file():
            shutil.move(str(stale), str(backup / stale.name))
    ba._write_manifest(a.work, new, total)
    return {"work": a.work, "matched": len(plan), "sentences": total, "voice": new.get("voice"),
            "keys": [r["key"] for r in pending_rows]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("work")
    ap.add_argument("--package", action="append", required=True)
    ap.add_argument("--voice", required=True)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--backup-dir", default=str(ba.OUT.parent / "audio-adopt-backups"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        print(json.dumps(run(a)), flush=True)
    except Stop as e:
        print("STOP: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
