"""Paradise Lost, in Modern English (/paradise-lost/).

Built to the Via Patrum Finished Edition Standard (EDITION_STANDARD_2026-11-23.md,
item 8) from Spark's handoff package in data/paradise-lost/ plus any staged poem
text, production artwork, audiobook MP3s, or PDF/EPUB editions under
/Volumes/SaneBulk/viapatrum/paradise-lost-2026-11-24/ (or data/paradise-lost/).

Generates 14 pages + compact runtime glossary JSON:
  - /paradise-lost/               Series hub (hero, 12-book atlas, intro, edition matter)
  - /paradise-lost/book-1/..12/   Book pages (cover/video, audio, Argument, intro, verse, rail)
  - /paradise-lost/glossary/      Interactive 489-entry name & place glossary
  - /data/paradise-lost/glossary.json
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections import defaultdict
from html import escape
from pathlib import Path
from typing import Callable

if __package__:
    from . import youtube_catalog
else:
    import youtube_catalog

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "paradise-lost"
# Staged deliveries, first match wins (27 Nov 2026): MP3-time sentence timing (Claude, aligned to the Nov 25
# audiobooks; Spark's Nov 25 timing/ is in video time and drifts from the MP3s), then Spark's Nov 25 package
# (rebuilt audiobook MP3s, PDFs, revised intros), then the Nov 24 package (poem text, artwork; its text is
# byte-identical to the final display text per the Nov 25 README).
STAGE_DIRS = (
    Path("/Volumes/SaneBulk/viapatrum/paradise-lost-2026-11-27-audiotime"),
    Path("/Volumes/SaneBulk/viapatrum/paradise-lost-2026-11-25"),
    Path("/Volumes/SaneBulk/viapatrum/paradise-lost-2026-11-24"),
)
STAGE_DEFAULT = STAGE_DIRS[-1]  # kept for callers that read one folder
# Audiobook MP3s go to R2 like every other Via Patrum recording (audio_r2.py): ~60 MB each, over the Pages file
# limit. With AUDIO_BASE set (ship.sh sets it) the page points at the R2 key and the row waits here until
# build_site._list_kjv_audio writes it to the upload list, after _attach_players resets that list.
AUDIO_PENDING: list[dict] = []
WEB_ART_CACHE = ROOT / "outputs" / "paradise-lost-web-art"
CWEBP_BIN = shutil.which("cwebp") or ("/opt/homebrew/bin/cwebp" if Path("/opt/homebrew/bin/cwebp").is_file() else None)
PNG_SIG = b"\x89PNG\r\n\x1a\n"
URL = "/paradise-lost/"
TITLE = "Paradise Lost, in Modern English"
DESCRIPTION = (
    "John Milton\u2019s Paradise Lost retold in modern English, line for line: "
    "all twelve books with introductions, artwork, framed readings, and a 489-entry glossary."
)

TYPE_LABELS = {
    "person": "Person",
    "place": "Place",
    "being": "Being",
    "people": "People",
    "thing": "Thing",
}
TYPE_PLURALS = {
    "place": "Places",
    "being": "Beings",
    "person": "People",
    "people": "Peoples",
    "thing": "Things",
}
ROMAN = {
    1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI",
    7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII",
}

# Skip common everyday words that appear as standalone glossary entries so prose
# does not over-underline ordinary English nouns.
_SKIP_TERMS = {
    "Man", "Men", "Son", "God", "Day", "Night", "Light", "Earth",
    "Heaven", "Hell", "Sin", "Death", "West", "East", "North", "South",
}


def _parse_md_sections(text: str) -> dict[str, str]:
    """Split markdown by ## headings into {heading: body}."""
    sections: dict[str, list[str]] = {"_lead": []}
    cur = "_lead"
    for line in text.replace("\r\n", "\n").splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1).strip()
            sections.setdefault(cur, [])
        elif not line.startswith("# "):
            sections.setdefault(cur, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _paragraphs(md_body: str) -> list[str]:
    out = []
    for block in re.split(r"\n\s*\n", md_body.strip()):
        cleaned = re.sub(r"\s+", " ", block).strip()
        if cleaned and cleaned != "---":
            out.append(cleaned)
    return out


def _scene_label_from_filename(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r"^scene-\d+-", "", stem)
    return stem.replace("-", " ").strip().title()


def _build_term_matcher(entries: list[dict], book_num: int | None = None):
    """Build a case-sensitive longest-first regex mapping exact glossary variants to ids."""
    variant_to_id: dict[str, str] = {}
    scoped = [
        e for e in entries
        if book_num is None or str(book_num) in (e.get("books") or {})
    ]
    for e in scoped:
        eid = e["id"]
        cands = list(dict.fromkeys([e["name"], *(e.get("variants") or [])]))
        for v in cands:
            v = str(v).strip()
            if len(v) < 3 or v in _SKIP_TERMS:
                continue
            variant_to_id.setdefault(v, eid)
    if not variant_to_id:
        return None, {}
    ordered = sorted(variant_to_id, key=len, reverse=True)
    pat = re.compile(
        r"(?<![A-Za-z\u2019'])(" + "|".join(re.escape(w) for w in ordered) + r")(?![A-Za-z])"
    )
    return pat, variant_to_id


def _link_terms(text: str, matcher, variant_to_id: dict[str, str], names_by_id: dict[str, str]) -> str:
    """Escape text and wrap recognized glossary terms in accessible tap-to-define buttons."""
    if not matcher or not text:
        return escape(text)
    out: list[str] = []
    pos = 0
    for m in matcher.finditer(text):
        if m.start() > pos:
            out.append(escape(text[pos:m.start()]))
        word = m.group(1)
        tid = variant_to_id[word]
        cname = names_by_id.get(tid, word)
        out.append(
            f'<button type="button" class="pl-term" data-term="{escape(tid)}" '
            f'aria-expanded="false" title="Define {escape(cname)}">{escape(word)}</button>'
        )
        pos = m.end()
    if pos < len(text):
        out.append(escape(text[pos:]))
    return "".join(out)


def _fmt_duration(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return ""
    total_min = int(round(seconds / 60.0))
    if total_min >= 60:
        hrs, mins = divmod(total_min, 60)
        return f"{hrs} hr {mins} min" if mins else f"{hrs} hr"
    return f"{total_min} min"


def _find_book_text(book_num: int, roots: list[Path]) -> list[str] | None:
    """Auto-discover modern-English poem lines for Book N from staging or data/."""
    names = [
        f"text/book{book_num}-modernized.txt", f"text/book{book_num:02d}-modernized.txt",
        f"text/book{book_num:02d}.txt", f"text/book{book_num}.txt",
        f"text/book{book_num:02d}.md", f"text/book{book_num}.md",
        f"text/book{book_num:02d}.json", f"text/book{book_num}.json",
        f"book{book_num}-modernized.txt", f"book{book_num:02d}.txt", f"book{book_num}.txt",
    ]
    for base in roots:
        if not base or not base.exists():
            continue
        for rel in names:
            fp = base / rel
            if not fp.is_file():
                continue
            if fp.suffix == ".json":
                d = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(d, list):
                    return [str(x).rstrip() for x in d if str(x).strip()]
                if isinstance(d, dict) and isinstance(d.get("lines"), list):
                    return [str(x).rstrip() for x in d["lines"] if str(x).strip()]
            else:
                lines = [ln.rstrip() for ln in fp.read_text(encoding="utf-8").replace("\r\n", "\n").splitlines()]
                cleaned = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]
                if cleaned:
                    return cleaned
    return None


def _stage_image(src: Path, book_num: int, dest_dir: Path, cache_dir: Path | None) -> str:
    """Encode real PNGs to cached 1440px WebP for fast web loads; copy non-PNG/fixture files verbatim."""
    if CWEBP_BIN and src.suffix.lower() == ".png":
        try:
            with src.open("rb") as fh:
                is_real_png = fh.read(8) == PNG_SIG
        except OSError:
            is_real_png = False
        if is_real_png:
            st = src.stat()
            out_name = f"{src.stem}.webp"
            cdir = cache_dir or WEB_ART_CACHE
            cdir.mkdir(parents=True, exist_ok=True)
            cached = cdir / f"b{book_num:02d}-{src.stem}-{st.st_size}-{int(st.st_mtime)}.webp"
            if not cached.is_file():
                r = subprocess.run(
                    [CWEBP_BIN, "-quiet", "-q", "84", "-resize", "1440", "0", str(src), "-o", str(cached)],
                    capture_output=True,
                    check=False,
                )
                if r.returncode != 0 or not cached.is_file():
                    shutil.copy2(src, dest_dir / src.name)
                    return src.name
            shutil.copy2(cached, dest_dir / out_name)
            return out_name
    shutil.copy2(src, dest_dir / src.name)
    return src.name


def _find_and_stage_art(
    book_num: int,
    roots: list[Path],
    dist: Path,
    *,
    cache_dir: Path | None = None,
) -> tuple[str | None, list[tuple[str, str]]]:
    """Stage cover + production scene artwork into dist/assets/paradise-lost/book-N/ (WebP-optimized)."""
    cover_url: str | None = None
    scenes: list[tuple[str, str]] = []
    for base in roots:
        if not base or not base.exists():
            continue
        for sub in (f"art/book{book_num}", f"art/book{book_num:02d}"):
            adir = base / sub
            if not adir.is_dir():
                continue
            dest_dir = dist / "assets" / "paradise-lost" / f"book-{book_num}"
            dest_dir.mkdir(parents=True, exist_ok=True)
            for ext in (".webp", ".jpg", ".jpeg", ".png"):
                cpath = adir / f"cover{ext}"
                if cpath.is_file():
                    out_name = _stage_image(cpath, book_num, dest_dir, cache_dir)
                    cover_url = f"/assets/paradise-lost/book-{book_num}/{out_name}"
                    break
            seen_stems: set[str] = set()
            for sp in sorted(adir.glob("scene-*")):
                if sp.suffix.lower() not in {".webp", ".jpg", ".jpeg", ".png"} or sp.stem in seen_stems:
                    continue
                seen_stems.add(sp.stem)
                out_name = _stage_image(sp, book_num, dest_dir, cache_dir)
                scenes.append((f"/assets/paradise-lost/book-{book_num}/{out_name}", _scene_label_from_filename(sp.name)))
            if cover_url or scenes:
                return cover_url, scenes
    return cover_url, scenes


def _find_and_stage_timing(
    book_num: int,
    roots: list[Path],
    dist: Path,
) -> tuple[str | None, float | None, dict[int, int], list[int]]:
    """Read sentence timing manifest (timing/bookN/manifest.json) and emit compact timings JSON."""
    for base in roots:
        if not base or not base.exists():
            continue
        for rel in (
            f"timing/book{book_num}/manifest.json",
            f"timing/book{book_num:02d}/manifest.json",
            f"audio/book{book_num:02d}-timings.json",
            f"audio/book{book_num}-timings.json",
        ):
            tp = base / rel
            if not tp.is_file():
                continue
            raw = json.loads(tp.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("sentences"), list):
                sents = raw["sentences"]
                dur = float(raw.get("total_duration_s") or 0.0)
                line_to_sent: dict[int, int] = {}
                sent_ends: list[int] = []
                compact = []
                for idx, seg in enumerate(sents, 1):
                    ls = int(seg.get("line_start") or 0)
                    le = int(seg.get("line_end") or ls)
                    if ls > 0 and le >= ls:
                        for ln in range(ls, le + 1):
                            line_to_sent[ln] = idx
                        sent_ends.append(le)
                    compact.append({
                        "sentence": idx,
                        "start": round(float(seg.get("start") or 0.0), 3),
                        "end": round(float(seg.get("end") or 0.0), 3),
                        "line_start": ls,
                        "line_end": le,
                    })
                dest = dist / "data" / "paradise-lost" / f"book-{book_num:02d}-timings.json"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(compact, separators=(",", ":")), encoding="utf-8")
                return f"/data/paradise-lost/book-{book_num:02d}-timings.json", (dur if dur > 0 else None), line_to_sent, sent_ends
            if isinstance(raw, list):
                dest = dist / "data" / "paradise-lost" / f"book-{book_num:02d}-timings.json"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tp, dest)
                return f"/data/paradise-lost/book-{book_num:02d}-timings.json", None, {}, []
    return None, None, {}, []


def _find_and_stage_audio(book_num: int, roots: list[Path], dist: Path) -> str | None:
    """Auto-discover audiobook MP3 for Book N."""
    for base in roots:
        if not base or not base.exists():
            continue
        for rel in (
            f"audio/book{book_num:02d}.mp3",
            f"audio/book{book_num}.mp3",
            f"audio/paradise-lost-book-{book_num:02d}.mp3",
            f"audio/paradise-lost-book{book_num:02d}.mp3",  # Spark's Nov 25 names
        ):
            ap = base / rel
            if ap.is_file():
                # The word timings belong to one recording. Keep its fingerprint in both URLs.
                from audio_r2 import file_key
                key = file_key(ap, "paradise-lost", f"book-{book_num:02d}")
                audio_base = os.environ.get("AUDIO_BASE", "").rstrip("/")
                if audio_base:
                    AUDIO_PENDING.append({"src": str(ap), "key": key})
                    return f"{audio_base}/{key}"
                dest = dist / "assets" / "paradise-lost" / "audio" / Path(key).name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ap, dest)
                return f"/assets/paradise-lost/audio/{dest.name}"
    return None


def write_pending(path: Path) -> int:
    """Append this build's audiobook rows to the R2 upload list ship.sh syncs; returns the count."""
    rows = list({r["key"]: r for r in AUDIO_PENDING}.values())
    if rows:
        with open(path, "a") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
    return len(rows)


def _pick_scene_positions(lines: list[str], count: int, sent_ends: list[int]) -> list[int]:
    """Space N illuminated plates cleanly across the book, snapped to full terminal-punctuation ends."""
    total = len(lines)
    if count <= 0 or total < 20:
        return []
    term_re = re.compile(r'[.!?]["\u201d\'\u2019)]*$')
    full_stops = [i for i, ln in enumerate(lines, 1) if term_re.search(ln.strip()) and i < total]
    # Prefer lines that are both timing sentence ends AND real terminal punctuation
    preferred = [e for e in sent_ends if 1 <= e < total and term_re.search(lines[e - 1].strip())]
    candidates = preferred or full_stops or [e for e in sent_ends if 1 <= e < total]
    targets = [
        max(12, min(total - 10, int(round(total * (idx + 0.65) / (count + 0.5)))))
        for idx in range(count)
    ]
    used: set[int] = set()
    chosen: list[int] = []
    for t in targets:
        if candidates:
            best = min(candidates, key=lambda e: (abs(e - t) + (10000 if e in used else 0)))
            pos = best if best not in used else t
        else:
            pos = t
        while pos in used and pos < total - 1:
            pos += 1
        used.add(pos)
        chosen.append(pos)
    return chosen


def _render_poem_lines(
    lines: list[str],
    scenes: list[tuple[str, str]],
    matcher,
    variant_to_id: dict[str, str],
    names_by_id: dict[str, str],
    *,
    line_to_sent: dict[int, int] | None = None,
    sent_ends: list[int] | None = None,
) -> str:
    """Render blank-verse lines with 5-line margin numbering, reader toolbar, tap-to-define terms, and scene plates."""
    total = len(lines)
    positions = _pick_scene_positions(lines, len(scenes), sent_ends or [])
    scene_at: dict[int, tuple[int, str, str]] = {}
    plate_pills: list[str] = []
    for idx, (pos, (s_url, s_cap)) in enumerate(zip(positions, scenes), 1):
        scene_at[pos] = (idx, s_url, s_cap)
        rnum = ROMAN.get(idx, str(idx))
        plate_pills.append(
            f'<a class="pl-plate-pill" href="#plate-{idx}" title="Plate {rnum}: {escape(s_cap)}">{rnum}</a>'
        )

    plate_nav_html = (
        f'<div class="pl-plate-nav" aria-label="Jump to illustrations">'
        f'<span>Plates:</span>{"".join(plate_pills)}</div>'
        if plate_pills
        else ""
    )
    readbar_html = (
        '<div class="pl-readbar">'
        '<form class="pl-jump-form" id="pl-jump-form">'
        '<label for="pl-line-jump">Line</label>'
        f'<input id="pl-line-jump" type="number" min="1" max="{total}" placeholder="1\u2013{total}" inputmode="numeric">'
        '<button type="submit">Go</button></form>'
        f"{plate_nav_html}"
        '<button type="button" class="pl-toggle-marks" id="pl-toggle-marks" aria-pressed="true">Name underlines: On</button>'
        "</div>"
    )

    sent_id = 1
    out = [readbar_html, '<div class="pl-poem" data-pl-poem><ol class="pl-lines">']
    for i, line in enumerate(lines, 1):
        linked = _link_terms(line, matcher, variant_to_id, names_by_id)
        mark = i == 1 or i % 5 == 0
        num_cls = "pl-lnum is-mark" if mark else "pl-lnum"
        num_txt = str(i) if mark else ""
        sid = (line_to_sent or {}).get(i, sent_id)
        out.append(
            f'<li class="pl-line" id="l{i}" data-line="{i}" data-sent="{sid}">'
            f'<span class="{num_cls}" aria-hidden="true">{num_txt}</span>'
            f'<span class="pl-ltxt">{linked}</span></li>'
        )
        if not line_to_sent and re.search(r'[.!?]["\u201d\'\u2019)]*$', line.strip()):
            sent_id += 1
        if i in scene_at:
            pidx, s_url, s_cap = scene_at[i]
            rnum = ROMAN.get(pidx, str(pidx))
            out.append("</ol>")
            out.append(
                f'<figure class="pl-scene-fig" id="plate-{pidx}">'
                f'<img src="{escape(s_url)}" alt="Plate {rnum}: {escape(s_cap)}" loading="lazy">'
                f'<figcaption><span class="pl-plate-tag">Plate {rnum}</span>{escape(s_cap)}</figcaption></figure>'
            )
            out.append('<ol class="pl-lines">')
    out.append("</ol></div>")
    return "".join(out)


def _cover_plate_html(book_num: int, roman: str, tagline: str, cover_url: str | None, video_id: str) -> str:
    """16:9 cover visual: local staged cover -> YouTube maxres thumbnail -> engraved classical plate."""
    if cover_url:
        return f'<img src="{escape(cover_url)}" alt="Paradise Lost Book {roman} \u2014 {escape(tagline)}" loading="lazy">'
    if video_id:
        thumb = f"https://i.ytimg.com/vi/{escape(video_id)}/maxresdefault.jpg"
        return f'<img src="{thumb}" alt="Paradise Lost Book {roman} \u2014 {escape(tagline)}" loading="lazy">'
    return (
        f'<div class="pl-plate" aria-hidden="true">'
        f'<span class="pl-plate-eyebrow">John Milton · 1674</span>'
        f'<span class="pl-plate-roman">Book {escape(roman)}</span>'
        f'<span class="pl-plate-rule"></span>'
        f'<span class="pl-plate-sub">{escape(tagline)}</span>'
        f"</div>"
    )


def catalog_work(data_dir: Path | None = None) -> dict:
    """Catalogue entry for /works/ (author-catalog + works-by-title) so John Milton is discoverable."""
    ddir = data_dir or DATA_DIR
    live_videos = 12
    glossary_n = 489
    if (ddir / "manifest.json").is_file():
        m = json.loads((ddir / "manifest.json").read_text(encoding="utf-8"))
        live_videos = sum(1 for b in (m.get("books") or []) if (b.get("video_id") or "").strip())
    if (ddir / "glossary.json").is_file():
        g = json.loads((ddir / "glossary.json").read_text(encoding="utf-8"))
        glossary_n = len(g.get("entries") or []) or glossary_n
    return {
        "slug": "paradise-lost",
        "href": URL,
        "author_href": URL,
        "title": TITLE,
        "author": "John Milton",
        "author_slug": "john-milton",
        "period": "AD 1674",
        "year": 1674,
        "section_count": 12,
        "section_unit": "book",
        "standalone": True,
        "has_audio": True,
        "related_topics": ["creation", "fall", "free-will", "angels", "redemption"],
        "blurb": (
            f"Milton\u2019s twelve-book epic retold in modern English, line for line: "
            f"10,566 lines, 73 original paintings, {live_videos} framed video readings, "
            f"and a {glossary_n}-entry glossary."
        ),
    }


_SENTENCE_END = re.compile(r'[.!?]["\u201d\'\u2019)]*$')


def app_work(data_dir: Path | None = None, stage_dir: Path | None = None) -> dict | None:
    """Paradise Lost as a work row for the iPhone/iPad app export (scripts/app_export.py, docs/APP_DATA.md).

    The poem pages are built here, not by build_site's works list, so without this the app never saw
    Milton (owner, 25 Nov 2026). One section per book: id "1".."12", head "Book I: <tagline>". Each
    paragraph is one verse sentence, its lines joined by newlines (the app's Text keeps them), split
    where a line ends a sentence: the same rule the page uses when no timing file is staged.
    None (with a printed reason) unless all twelve books have text, so the app never gets half a poem.
    """
    ddir = data_dir or DATA_DIR
    sdirs = [stage_dir] if stage_dir is not None else list(STAGE_DIRS)
    if not (ddir / "manifest.json").is_file():
        return None
    manifest = json.loads((ddir / "manifest.json").read_text(encoding="utf-8"))
    roots = [*sdirs, ddir]
    sections = []
    for bm in manifest.get("books") or []:
        bn = int(bm["book"])
        lines = _find_book_text(bn, roots)
        if not lines:
            print(f"paradise-lost app export: no text for Book {bn}; the app keeps its last copy", flush=True)
            return None
        paras, cur = [], []
        for ln in lines:
            cur.append(ln.strip())
            if _SENTENCE_END.search(ln.strip()):
                paras.append({"t": "\n".join(cur)})
                cur = []
        if cur:
            paras.append({"t": "\n".join(cur)})
        sections.append({"id": str(bn), "n": str(bn), "head": f"Book {bm['roman']}: {bm['tagline']}", "p": paras})
    if len(sections) != 12:
        print(f"paradise-lost app export: {len(sections)} books in the manifest, want 12", flush=True)
        return None
    w = catalog_work(ddir)
    return {
        "slug": w["slug"],
        "title": TITLE,
        "author": w["author"],
        "author_slug": w["author_slug"],
        # No per-book MP3 is staged yet; the app asks /assets/audio/paradise-lost/<n>.json and hides Listen on 404.
        "has_audio": False,
        "related_topics": w["related_topics"],
        "first_english": False,
        # The page, Word, EPUB and audiobook files for this edition come from Spark, not build_ebooks/library_sync.
        "standalone": True,
        "_export_sections": sections,
    }


def works_feature_html(data_dir: Path | None = None) -> str:
    """Compact featured edition strip shown at the top of /works/ so readers find Paradise Lost immediately."""
    w = catalog_work(data_dir)
    return (
        '<aside class="pl-works-feature" aria-label="Featured edition: Paradise Lost">'
        '<a class="pl-wf-link" href="/paradise-lost/">'
        '<div class="pl-wf-thumb">'
        '<img src="/assets/paradise-lost/book-1/cover.webp" alt="Paradise Lost, Book I cover artwork" loading="lazy">'
        "</div>"
        '<div class="pl-wf-body">'
        '<p class="pl-wf-eyebrow">Featured Edition · John Milton · AD 1674</p>'
        "<h2>Paradise Lost, in Modern English</h2>"
        f'<p class="pl-wf-desc">{escape(w["blurb"])}</p>'
        '<span class="pl-wf-cta">Read &amp; Watch All 12 Books &rarr;</span>'
        "</div></a></aside>"
    )


def search_docs(data_dir: Path | None = None) -> list[dict]:
    """Search index records for global site search (hub, 12 books, glossary)."""
    ddir = data_dir or DATA_DIR
    if not (ddir / "manifest.json").is_file():
        return []
    manifest = json.loads((ddir / "manifest.json").read_text(encoding="utf-8"))
    docs = [
        {
            "kind": "work",
            "id": "paradise-lost-hub",
            "title": TITLE,
            "author": "John Milton",
            "href": URL,
            "verified": True,
            "text": (
                "Paradise Lost by John Milton (1674) retold in modern English, line for line. "
                "All twelve books, 10,566 lines, 73 original paintings, framed read-along videos, "
                "introductions, Arguments, and a 489-entry names and places glossary."
            ),
        }
    ]
    for bm in manifest.get("books") or []:
        bn = bm["book"]
        roman = bm["roman"]
        tagline = bm["tagline"]
        intro_path = ddir / "intros" / f"intro-book{bn:02d}.md"
        arg_text = ""
        if intro_path.is_file():
            secs = _parse_md_sections(intro_path.read_text(encoding="utf-8"))
            arg_text = " ".join(_paragraphs(secs.get("The Argument", "")))
        docs.append(
            {
                "kind": "work",
                "id": f"paradise-lost-book-{bn}",
                "title": f"Paradise Lost, Book {roman}: {tagline}",
                "author": "John Milton",
                "href": f"/paradise-lost/book-{bn}/",
                "verified": True,
                "text": f"Paradise Lost Book {roman} ({tagline}) by John Milton. {arg_text}".strip(),
            }
        )
    gloss_names = ""
    if (ddir / "glossary.json").is_file():
        g = json.loads((ddir / "glossary.json").read_text(encoding="utf-8"))
        gloss_names = ", ".join(e["name"] for e in (g.get("entries") or [])[:120])
    docs.append(
        {
            "kind": "work",
            "id": "paradise-lost-glossary",
            "title": "Paradise Lost Glossary — 489 Names & Places",
            "author": "John Milton",
            "href": "/paradise-lost/glossary/",
            "verified": True,
            "text": f"Plain-language glossary of 489 names, places, angels, and references in Paradise Lost: {gloss_names}",
        }
    )
    return docs


def build(
    dist: Path,
    layout: Callable,
    write: Callable,
    *,
    data_dir: Path | None = None,
    stage_dir: Path | None = None,
) -> dict:
    """Build /paradise-lost/, /paradise-lost/book-1..12/, and /paradise-lost/glossary/."""
    ddir = data_dir or DATA_DIR
    sdirs = [stage_dir] if stage_dir is not None else list(STAGE_DIRS)
    if not (ddir / "manifest.json").is_file():
        return {"pages": 0, "books": 0, "glossary": 0}

    manifest = json.loads((ddir / "manifest.json").read_text(encoding="utf-8"))
    glossary_raw = json.loads((ddir / "glossary.json").read_text(encoding="utf-8"))
    art_inv = (
        json.loads((ddir / "art-inventory.json").read_text(encoding="utf-8"))
        if (ddir / "art-inventory.json").is_file()
        else []
    )
    entries: list[dict] = glossary_raw.get("entries") or []
    names_by_id = {e["id"]: e["name"] for e in entries}

    # Compact runtime glossary JSON for tap-to-define popovers
    compact_glossary = {
        e["id"]: {
            "name": e["name"],
            "type": e.get("type", ""),
            "definition": e.get("definition", ""),
            "poem_note": e.get("poem_note", ""),
            "variants": [v for v in (e.get("variants") or []) if v != e["name"]][:5],
            "books": sorted(int(b) for b in (e.get("books") or {})),
            "first_lines": {
                str(b): int(info["first_line"])
                for b, info in (e.get("books") or {}).items()
                if isinstance(info, dict) and info.get("first_line")
            },
        }
        for e in entries
    }
    gdest = dist / "data" / "paradise-lost" / "glossary.json"
    gdest.parent.mkdir(parents=True, exist_ok=True)
    gdest.write_text(json.dumps(compact_glossary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # Planned scene list from art-inventory.json
    planned_scenes: dict[int, list[str]] = defaultdict(list)
    for item in art_inv:
        if item.get("category") == "production scene":
            parts = str(item.get("path", "")).split("/")
            if len(parts) >= 3 and parts[1].startswith("book"):
                try:
                    bn = int(parts[1][4:])
                    planned_scenes[bn].append(_scene_label_from_filename(parts[-1]))
                except ValueError:
                    pass

    gen_sections = _parse_md_sections((ddir / "intros" / "intro-general.md").read_text(encoding="utf-8"))
    ed_sections = _parse_md_sections((ddir / "intros" / "edition-matter.md").read_text(encoding="utf-8"))

    books_meta: list[dict] = manifest["books"]
    playlist_id = manifest.get("playlist_id", "")
    playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else ""
    live_video_count = sum(1 for b in books_meta if b.get("video_id"))

    roots = [*sdirs, ddir]
    book_cards: list[str] = []
    pages_written = 0
    books_with_text = 0
    books_with_art = 0
    books_with_audio = 0
    books_with_timing = 0
    total_lines = 0
    total_duration_s = 0.0
    total_images = 0

    def book_jump_strip(current: int | None = None) -> str:
        items = []
        for bm in books_meta:
            n = bm["book"]
            cls = "pl-jchip is-cur" if n == current else "pl-jchip"
            aria = ' aria-current="page"' if n == current else ""
            items.append(
                f'<a class="{cls}" href="/paradise-lost/book-{n}/"{aria} '
                f'title="Book {bm["roman"]}: {escape(bm["tagline"])}">{bm["roman"]}</a>'
            )
        return (
            '<nav class="pl-jumpbar" aria-label="Books of Paradise Lost">'
            '<a class="pl-jall" href="/paradise-lost/">All 12 Books</a>'
            f'<div class="pl-jlist">{"".join(items)}</div>'
            f'<a class="pl-jgloss" href="/paradise-lost/glossary/">Glossary ({len(entries)})</a>'
            "</nav>"
        )

    for bm in books_meta:
        bn = bm["book"]
        roman = bm["roman"]
        tagline = bm["tagline"]
        vid = (bm.get("video_id") or "").strip()

        intro_md = (ddir / "intros" / f"intro-book{bn:02d}.md").read_text(encoding="utf-8")
        sec_map = _parse_md_sections(intro_md)
        print_paras = _paragraphs(sec_map.get("Print version", ""))
        arg_paras = _paragraphs(sec_map.get("The Argument", ""))

        book_entries = sorted(
            [e for e in entries if str(bn) in (e.get("books") or {})],
            key=lambda e: (
                int(((e.get("books") or {}).get(str(bn)) or {}).get("first_line") or 99999),
                e["name"].lower(),
            ),
        )
        matcher, vmap = _build_term_matcher(entries, book_num=bn)

        poem_lines = _find_book_text(bn, roots)
        cover_url, staged_scenes = _find_and_stage_art(bn, roots, dist)
        timings_url, duration_s, line_to_sent, sent_ends = _find_and_stage_timing(bn, roots, dist)
        audio_url = _find_and_stage_audio(bn, roots, dist)
        if poem_lines:
            books_with_text += 1
            total_lines += len(poem_lines)
        if cover_url or staged_scenes:
            books_with_art += 1
            total_images += (1 if cover_url else 0) + len(staged_scenes)
        if audio_url:
            books_with_audio += 1
        if timings_url:
            books_with_timing += 1
        if duration_s:
            total_duration_s += duration_s
        dur_label = _fmt_duration(duration_s)

        arg_preview = arg_paras[0] if arg_paras else ""
        if len(arg_preview) > 190:
            arg_preview = arg_preview[:187].rsplit(" ", 1)[0].rstrip(".,;:") + "\u2026"
        card_media = _cover_plate_html(bn, roman, tagline, cover_url, vid)
        card_badges: list[str] = []
        if poem_lines:
            card_badges.append(f"{len(poem_lines):,} lines")
        if dur_label:
            card_badges.append(dur_label)
        card_badges.append(f"{len(book_entries)} notes")
        card_badges.append("Video live" if vid else "Video arriving")

        book_cards.append(
            f'<article class="pl-card">'
            f'<a class="pl-card-link" href="/paradise-lost/book-{bn}/">'
            f'<div class="pl-card-art">{card_media}<span class="pl-card-num">Book {escape(roman)}</span></div>'
            f'<div class="pl-card-body">'
            f"<h3>{escape(tagline)}</h3>"
            f'<p class="pl-card-arg">{escape(arg_preview)}</p>'
            f'<p class="pl-card-meta">{" · ".join(escape(x) for x in card_badges)}</p>'
            f'<span class="pl-card-cta">Open Book {escape(roman)} &rarr;</span>'
            f"</div></a></article>"
        )

        if vid:
            poster = cover_url or f"https://i.ytimg.com/vi/{escape(vid)}/maxresdefault.jpg"
            theater_html = (
                '<section class="pl-theater" aria-label="Framed video reading">'
                f'<div class="pl-video-shell" data-yt="{escape(vid)}" '
                f'data-title="Paradise Lost, Book {escape(roman)} \u2014 Framed Reading">'
                f'<img class="pl-video-poster" src="{escape(poster)}" '
                f'alt="Paradise Lost Book {escape(roman)}: {escape(tagline)}">'
                f'<button type="button" class="pl-play-btn" '
                f'aria-label="Play Book {escape(roman)} framed video reading on YouTube">'
                '<span class="pl-play-tri" aria-hidden="true"></span>'
                f'<span class="pl-play-lbl">Watch Book {escape(roman)} Reading</span>'
                "</button></div>"
                '<p class="pl-theater-cap">Framed read-along video with spoken introduction, custom artwork, '
                f'and closed captions. <a href="https://www.youtube.com/watch?v={escape(vid)}" '
                'target="_blank" rel="noopener">Open on YouTube</a></p></section>'
            )
        else:
            pl_link = (
                f' <a href="{escape(playlist_url)}" target="_blank" rel="noopener">View the YouTube playlist</a>.'
                if playlist_url
                else ""
            )
            pending_badge = (
                '<span class="pl-pending-badge">Framed video reading arriving soon</span>'
                if cover_url
                else ""
            )
            pending_visual = (
                f'<img class="pl-video-poster" src="{escape(cover_url)}" '
                f'alt="Paradise Lost Book {escape(roman)}: {escape(tagline)}">'
                if cover_url
                else _cover_plate_html(bn, roman, tagline, None, "")
            )
            theater_html = (
                f'<section class="pl-theater" aria-label="Book {escape(roman)} artwork">'
                f'<div class="pl-video-shell is-pending">{pending_visual}{pending_badge}</div>'
                f'<p class="pl-theater-cap">The framed video reading for Book {escape(roman)} is being finalized now.{pl_link}</p>'
                "</section>"
            )

        audio_html = ""
        if audio_url:
            t_attr = f' data-timings="{escape(timings_url)}"' if timings_url else ""
            audio_html = (
                f'<section class="pl-audio-bar" data-pl-audio{t_attr} aria-label="Audiobook player">'
                f'<div class="pl-audio-head"><strong>Listen to Book {escape(roman)}</strong>'
                '<span class="pl-audio-sub">Standalone audiobook · follows the page</span></div>'
                f'<audio controls preload="metadata" src="{escape(audio_url)}"></audio>'
                "</section>"
            )

        arg_html = "".join(f"<p>{_link_terms(p, matcher, vmap, names_by_id)}</p>" for p in arg_paras)
        intro_html = "".join(f"<p>{_link_terms(p, matcher, vmap, names_by_id)}</p>" for p in print_paras)

        if poem_lines:
            plate_hint = f" · {len(staged_scenes)} paintings" if staged_scenes else ""
            reading_html = (
                f'<section class="pl-reading-sec" aria-label="Book {escape(roman)} poem text">'
                '<div class="pl-sec-head">'
                f"<h2>Book {escape(roman)} \u2014 Modern English Text</h2>"
                f'<p class="pl-sec-hint">{len(poem_lines):,} lines{plate_hint} · Tap any dotted name for its definition</p>'
                "</div>"
                f"{_render_poem_lines(poem_lines, staged_scenes, matcher, vmap, names_by_id, line_to_sent=line_to_sent, sent_ends=sent_ends)}"
                "</section>"
            )
        else:
            scene_names = planned_scenes.get(bn) or []
            scene_list_html = ""
            if staged_scenes:
                figs = "".join(
                    f'<figure class="pl-scene-card"><img src="{escape(u)}" alt="{escape(cap)}" loading="lazy">'
                    f"<figcaption>{escape(cap)}</figcaption></figure>"
                    for u, cap in staged_scenes
                )
                scene_list_html = f'<div class="pl-scene-grid">{figs}</div>'
            elif scene_names:
                items = "".join(
                    f'<li><span class="pl-sc-idx">{idx:02d}</span><span>{escape(sn)}</span></li>'
                    for idx, sn in enumerate(scene_names, 1)
                )
                scene_list_html = f'<div class="pl-scenes-plan"><h3>Illustrated Scenes in Book {escape(roman)}</h3><ol class="pl-sc-list">{items}</ol></div>'
            reading_html = (
                f'<section class="pl-reading-sec pl-text-bridge" aria-label="Book {escape(roman)} text status">'
                "<h2>Full Modern-English Text</h2>"
                f"<p>The line-for-line modern-English reading text for Book {escape(roman)} is being staged for this web reader. "
                f"Watch the complete framed reading above, read the full Argument and Introduction, and tap any of the "
                f"{len(book_entries)} names and places in Book {escape(roman)} beside you.</p>"
                f"{scene_list_html}</section>"
            )

        rail_items = []
        for e in book_entries:
            etype = TYPE_LABELS.get(e.get("type", ""), e.get("type", ""))
            first_line = ((e.get("books") or {}).get(str(bn)) or {}).get("first_line")
            lmeta = f"l. {first_line}" if first_line else ""
            fl_attr = f' data-first-line="{int(first_line)}"' if first_line else ""
            rail_items.append(
                f'<li data-name="{escape(e["name"].lower())}">'
                f'<button type="button" class="pl-rail-term pl-term" data-term="{escape(e["id"])}"{fl_attr} aria-expanded="false">'
                f'<span class="pl-rt-name">{escape(e["name"])}</span>'
                f'<span class="pl-rt-meta">{escape(etype)}{(" · " + lmeta) if lmeta else ""}</span>'
                "</button></li>"
            )
        rail_html = (
            f'<aside class="pl-rail" aria-label="Book {escape(roman)} guide">'
            '<section class="pl-rail-box">'
            '<div class="pl-rail-head">'
            f"<h2>Names in Book {escape(roman)}</h2>"
            f'<span class="pl-rail-count">{len(book_entries)}</span>'
            "</div>"
            f'<label class="vh" for="pl-rail-q">Filter names in Book {escape(roman)}</label>'
            f'<input id="pl-rail-q" class="pl-rail-q" type="search" placeholder="Filter names in Book {escape(roman)}\u2026" autocomplete="off">'
            f'<ul class="pl-rail-list" data-pl-rail-list>{"".join(rail_items)}</ul>'
            f'<p class="pl-rail-foot"><a href="/paradise-lost/glossary/?book={bn}">Open all {len(book_entries)} in full Glossary &rarr;</a></p>'
            "</section></aside>"
        )

        prev_html = (
            f'<a class="pn prev" href="/paradise-lost/book-{bn - 1}/">&larr; Book {ROMAN[bn - 1]}</a>'
            if bn > 1
            else '<span class="pn prev"></span>'
        )
        next_html = (
            f'<a class="pn next" href="/paradise-lost/book-{bn + 1}/">Book {ROMAN[bn + 1]} &rarr;</a>'
            if bn < 12
            else '<span class="pn next"></span>'
        )
        pager_html = (
            '<nav class="section-nav pl-pager" aria-label="Book navigation">'
            f'{prev_html}<a class="pn toc" href="/paradise-lost/">All 12 Books</a>{next_html}</nav>'
        )

        meta_bits: list[str] = []
        if poem_lines:
            meta_bits.append(f"{len(poem_lines):,} lines")
        if dur_label:
            meta_bits.append(f"{dur_label} read-along")
        meta_bits.append(f"{len(book_entries)} names &amp; places defined")
        meta_bits.append("Framed video live" if vid else "Framed video arriving")

        book_body = (
            f'<div class="pl-page" data-pl-book="{bn}" data-pl-title="Book {escape(roman)}: {escape(tagline)}">'
            f"{book_jump_strip(bn)}"
            '<header class="pl-book-head">'
            '<p class="eyebrow"><a href="/paradise-lost/">Paradise Lost</a> · John Milton (1674)</p>'
            f'<h1><span class="pl-book-num">Book {escape(roman)}</span> {escape(tagline)}</h1>'
            f'<p class="pl-book-meta">{" · ".join(meta_bits)}</p>'
            "</header>"
            f"{theater_html}{audio_html}"
            '<div class="pl-grid">'
            f"{rail_html}"
            '<div class="pl-main">'
            '<section class="pl-argument" aria-label="The Argument">'
            '<p class="pl-kicker">The Argument</p>'
            f"{arg_html}</section>"
            '<details class="pl-intro-box" open>'
            f'<summary><span class="pl-intro-sum">Introduction to Book {escape(roman)}</span>'
            '<span class="pl-intro-sub">Background &amp; what to listen for</span></summary>'
            f'<div class="pl-intro-body">{intro_html}</div></details>'
            f"{reading_html}{pager_html}"
            "</div></div></div>"
            '<div class="pl-popover" id="pl-popover" role="dialog" aria-modal="false" aria-labelledby="pl-pop-title" hidden>'
            '<div class="pl-pop-head">'
            '<div><h3 id="pl-pop-title"></h3><span class="pl-pop-type" id="pl-pop-type"></span></div>'
            '<button type="button" class="pl-pop-close" aria-label="Close definition">&times;</button>'
            "</div>"
            '<p class="pl-pop-def" id="pl-pop-def"></p>'
            '<p class="pl-pop-note" id="pl-pop-note"></p>'
            '<button type="button" class="pl-pop-jump" id="pl-pop-jump" hidden></button>'
            '<p class="pl-pop-books" id="pl-pop-books"></p>'
            "</div>"
        )

        book_desc = (
            f"Paradise Lost Book {roman} ({tagline}) in modern English: introduction, Argument, "
            f"{len(book_entries)} glossary entries, and framed reading on Via Patrum."
        )
        write(
            dist / "paradise-lost" / f"book-{bn}" / "index.html",
            layout(
                f"Paradise Lost, Book {roman}: {tagline}",
                book_body,
                crumb=[("Home", "/"), ("Paradise Lost", "/paradise-lost/"), (f"Book {roman}", "")],
                active="works",
                description=book_desc,
                styles=["/assets/paradise-lost.css"],
                scripts=["/assets/paradise-lost.js"],
                og_type="article",
            ),
        )
        pages_written += 1

    # Series Hub (/paradise-lost/)
    gen_blocks = []
    for idx, heading in enumerate(("The poem", "The poet", "The world of the poem", "Why this edition", "How to read and listen")):
        paras = _paragraphs(gen_sections.get(heading, ""))
        if not paras:
            continue
        phtml = "".join(
            f'<p{" class=\"pl-dropcap\"" if idx == 0 and pi == 0 else ""}>{escape(p)}</p>'
            for pi, p in enumerate(paras)
        )
        gen_blocks.append(f'<section class="pl-essay-sec"><h3>{escape(heading)}</h3>{phtml}</section>')

    about_paras = "".join(f"<p>{escape(p)}</p>" for p in _paragraphs(ed_sections.get("About this edition", "")))
    credits_paras = "".join(f"<p>{escape(p)}</p>" for p in _paragraphs(ed_sections.get("Credits", "")))

    playlist_btn = (
        f'<a class="pl-btn pl-btn-ghost" href="{escape(playlist_url)}" target="_blank" rel="noopener">'
        f"Watch playlist</a>"
        if playlist_url
        else ""
    )

    # The single complete recording is an alternate edition, never a thirteenth book.
    for video in youtube_catalog.work_videos("paradise-lost"):
        if video.get("part_label") == "Complete poem" and video.get("playlist_id") == playlist_id:
            playlist_btn += (
                f'<a class="pl-btn pl-btn-ghost" href="{escape(youtube_catalog.watch_url(video["id"]))}" '
                f'target="_blank" rel="noopener">Watch the complete poem · {escape(video["duration"])}</a>'
            )
            break

    atlas_bits = []
    if total_lines:
        atlas_bits.append(f"{total_lines:,} lines")
    if total_duration_s:
        atlas_bits.append(_fmt_duration(total_duration_s))
    if total_images:
        atlas_bits.append(f"{total_images} original paintings")
    atlas_bits.append(f"{live_video_count} of 12 framed videos live")
    atlas_hint = " · ".join(atlas_bits)

    hub_body = (
        '<div class="pl-page pl-hub">'
        '<header class="pl-hero">'
        '<p class="pl-hero-eyebrow">John Milton · 1674 · Twelve Books</p>'
        "<h1>Paradise Lost</h1>"
        '<p class="pl-hero-sub">Retold in Modern English, Line for Line</p>'
        '<p class="pl-hero-lede">Milton\u2019s twelve-book epic at full strength \u2014 every line, image, speech, '
        "and argument preserved, with archaic grammar untangled for reading and listening. Free forever on Via Patrum.</p>"
        '<div class="pl-hero-actions">'
        '<a class="pl-btn pl-btn-primary" href="/paradise-lost/book-1/">Start Book I</a>'
        f"{playlist_btn}"
        f'<a class="pl-btn pl-btn-ghost" href="/paradise-lost/glossary/">Glossary ({len(entries)} names)</a>'
        "</div>"
        '<p class="pl-resume" id="pl-resume" hidden></p>'
        "</header>"
        '<section class="pl-atlas" aria-labelledby="pl-atlas-head">'
        '<div class="pl-sec-head">'
        '<h2 id="pl-atlas-head">The Twelve Books</h2>'
        f'<p class="pl-sec-hint">{escape(atlas_hint)}</p>'
        "</div>"
        f'<div class="pl-card-grid">{"".join(book_cards)}</div>'
        "</section>"
        '<section class="pl-essay" aria-labelledby="pl-gen-head">'
        '<div class="pl-essay-head">'
        '<p class="pl-kicker">General Introduction</p>'
        '<h2 id="pl-gen-head">Reading Milton Today</h2>'
        "</div>"
        f'<div class="pl-essay-body">{"".join(gen_blocks)}</div>'
        "</section>"
        '<details class="pl-edition-box" id="edition-notes">'
        '<summary><span class="pl-intro-sum">About This Edition &amp; Credits</span>'
        '<span class="pl-intro-sub">Method, style rules, and acknowledgments</span></summary>'
        '<div class="pl-edition-cols">'
        f"<div><h3>About this edition</h3>{about_paras}</div>"
        f"<div><h3>Credits</h3>{credits_paras}</div>"
        "</div></details></div>"
    )

    write(
        dist / "paradise-lost" / "index.html",
        layout(
            TITLE,
            hub_body,
            crumb=[("Home", "/"), ("Paradise Lost", "")],
            active="works",
            description=DESCRIPTION,
            styles=["/assets/paradise-lost.css"],
            scripts=["/assets/paradise-lost.js"],
        ),
    )
    pages_written += 1

    # Full Glossary (/paradise-lost/glossary/)
    type_counts: dict[str, int] = defaultdict(int)
    letters: set[str] = set()
    gloss_cards: list[str] = []
    for e in sorted(entries, key=lambda x: x["name"].lower()):
        t = e.get("type", "other")
        type_counts[t] += 1
        letter = e["name"][0].upper() if e["name"] else "#"
        letters.add(letter)
        bnums = sorted(int(b) for b in (e.get("books") or {}))
        blinks = "".join(
            f'<a class="pl-gbook" href="/paradise-lost/book-{b}/">Book {ROMAN[b]}</a>'
            for b in bnums
        )
        variants = [v for v in (e.get("variants") or []) if v != e["name"]]
        var_html = f'<p class="pl-gvar">Also: {escape(", ".join(variants[:6]))}</p>' if variants else ""
        note_html = f'<p class="pl-gnote"><strong>In the poem:</strong> {escape(e.get("poem_note", ""))}</p>' if e.get("poem_note") else ""
        search_blob = " ".join([e["name"], *variants, e.get("definition", ""), e.get("poem_note", "")]).lower()
        gloss_cards.append(
            f'<article class="pl-gentry" id="term-{escape(e["id"])}" data-letter="{escape(letter)}" '
            f'data-type="{escape(t)}" data-books="{",".join(str(b) for b in bnums)}" data-q="{escape(search_blob)}">'
            f'<div class="pl-ghead"><h3>{escape(e["name"])}</h3>'
            f'<span class="pl-gtype">{escape(TYPE_LABELS.get(t, t))}</span></div>'
            f'{var_html}<p class="pl-gdef">{escape(e.get("definition", ""))}</p>{note_html}'
            f'<div class="pl-gbooks">{blinks}</div></article>'
        )

    type_pills = [
        f'<button type="button" class="pl-fpill" data-gtype="all" aria-pressed="true">All ({len(entries)})</button>'
    ]
    for t in ("place", "being", "person", "people", "thing"):
        if type_counts.get(t):
            type_pills.append(
                f'<button type="button" class="pl-fpill" data-gtype="{t}" aria-pressed="false">'
                f"{TYPE_PLURALS[t]} ({type_counts[t]})</button>"
            )
    book_opts = ['<option value="all">All 12 books</option>'] + [
        f'<option value="{b["book"]}">Book {b["roman"]} \u2014 {escape(b["tagline"])}</option>'
        for b in books_meta
    ]
    alpha_links = "".join(
        f'<button type="button" class="pl-alpha" data-gletter="{lt}" aria-pressed="false">{lt}</button>'
        for lt in sorted(letters)
    )

    gloss_body = (
        '<div class="pl-page pl-gloss-page" data-pl-glossary>'
        f"{book_jump_strip(None)}"
        '<header class="pl-book-head">'
        '<p class="eyebrow"><a href="/paradise-lost/">Paradise Lost</a> · Reference</p>'
        "<h1>Names &amp; Places Glossary</h1>"
        f'<p class="pl-book-meta">{len(entries)} entries · Plain-language definitions for every biblical, '
        "classical, angelic, and geographical name in Milton\u2019s twelve books</p>"
        "</header>"
        '<section class="pl-gcontrols" aria-label="Filter glossary">'
        '<div class="pl-gsearch-row">'
        '<label class="vh" for="pl-gloss-q">Search glossary</label>'
        f'<input id="pl-gloss-q" class="pl-gloss-q" type="search" placeholder="Search {len(entries)} names, places, or definitions\u2026" autocomplete="off">'
        '<label class="vh" for="pl-gloss-book">Filter by book</label>'
        f'<select id="pl-gloss-book" class="pl-gloss-book">{"".join(book_opts)}</select>'
        "</div>"
        f'<div class="pl-gfilter-row" role="group" aria-label="Category">{"".join(type_pills)}</div>'
        '<div class="pl-alpha-row" role="group" aria-label="First letter">'
        '<button type="button" class="pl-alpha" data-gletter="all" aria-pressed="true">A\u2013Z</button>'
        f"{alpha_links}</div>"
        f'<p class="pl-gstatus" id="pl-gstatus" role="status">Showing {len(entries)} of {len(entries)} entries</p>'
        "</section>"
        f'<section class="pl-ggrid" id="pl-ggrid" aria-label="Glossary entries">{"".join(gloss_cards)}</section>'
        '<p class="pl-gempty" id="pl-gempty" hidden>No matching names or places. Try clearing a filter.</p>'
        "</div>"
    )

    write(
        dist / "paradise-lost" / "glossary" / "index.html",
        layout(
            "Paradise Lost Glossary \u2014 489 Names & Places",
            gloss_body,
            crumb=[("Home", "/"), ("Paradise Lost", "/paradise-lost/"), ("Glossary", "")],
            active="works",
            description=f"Plain-language glossary of all {len(entries)} names, places, angels, and references in John Milton\u2019s Paradise Lost.",
            styles=["/assets/paradise-lost.css"],
            scripts=["/assets/paradise-lost.js"],
        ),
    )
    pages_written += 1

    return {
        "pages": pages_written,
        "books": len(books_meta),
        "glossary": len(entries),
        "live_videos": live_video_count,
        "books_with_text": books_with_text,
        "books_with_art": books_with_art,
        "books_with_audio": books_with_audio,
        "books_with_timing": books_with_timing,
        "total_lines": total_lines,
        "total_images": total_images,
    }
