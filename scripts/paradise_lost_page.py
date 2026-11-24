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
import re
import shutil
from collections import defaultdict
from html import escape
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "paradise-lost"
STAGE_DEFAULT = Path("/Volumes/SaneBulk/viapatrum/paradise-lost-2026-11-24")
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


def _find_book_text(book_num: int, roots: list[Path]) -> list[str] | None:
    """Auto-discover modern-English poem lines for Book N from staging or data/."""
    names = [
        f"text/book{book_num:02d}.txt", f"text/book{book_num}.txt",
        f"text/book{book_num:02d}.md", f"text/book{book_num}.md",
        f"text/book{book_num:02d}.json", f"text/book{book_num}.json",
        f"book{book_num:02d}.txt", f"book{book_num}.txt",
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


def _find_and_stage_art(book_num: int, roots: list[Path], dist: Path) -> tuple[str | None, list[tuple[str, str]]]:
    """Copy staged cover + production scene artwork into dist/assets/paradise-lost/book-N/ if present."""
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
                    shutil.copy2(cpath, dest_dir / cpath.name)
                    cover_url = f"/assets/paradise-lost/book-{book_num}/{cpath.name}"
                    break
            seen_stems: set[str] = set()
            for sp in sorted(adir.glob("scene-*")):
                if sp.suffix.lower() not in {".webp", ".jpg", ".jpeg", ".png"} or sp.stem in seen_stems:
                    continue
                seen_stems.add(sp.stem)
                shutil.copy2(sp, dest_dir / sp.name)
                scenes.append((f"/assets/paradise-lost/book-{book_num}/{sp.name}", _scene_label_from_filename(sp.name)))
            if cover_url or scenes:
                return cover_url, scenes
    return cover_url, scenes


def _find_and_stage_audio(book_num: int, roots: list[Path], dist: Path) -> tuple[str | None, str | None]:
    """Auto-discover audiobook MP3 (and optional timings JSON) for Book N."""
    audio_url: str | None = None
    timings_url: str | None = None
    for base in roots:
        if not base or not base.exists():
            continue
        for rel in (
            f"audio/book{book_num:02d}.mp3",
            f"audio/book{book_num}.mp3",
            f"audio/paradise-lost-book-{book_num:02d}.mp3",
        ):
            ap = base / rel
            if ap.is_file():
                dest = dist / "assets" / "paradise-lost" / "audio" / f"book-{book_num:02d}.mp3"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ap, dest)
                audio_url = f"/assets/paradise-lost/audio/book-{book_num:02d}.mp3"
                break
        for trel in (f"audio/book{book_num:02d}-timings.json", f"audio/book{book_num}-timings.json"):
            tp = base / trel
            if tp.is_file():
                dest = dist / "data" / "paradise-lost" / f"book-{book_num:02d}-timings.json"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tp, dest)
                timings_url = f"/data/paradise-lost/book-{book_num:02d}-timings.json"
                break
        if audio_url:
            break
    return audio_url, timings_url


def _render_poem_lines(
    lines: list[str],
    scenes: list[tuple[str, str]],
    matcher,
    variant_to_id: dict[str, str],
    names_by_id: dict[str, str],
) -> str:
    """Render blank-verse lines with 5-line margin numbering, sentence spans, tap-to-define terms, and scene art."""
    total = len(lines)
    scene_at: dict[int, tuple[str, str]] = {}
    if scenes and total >= 20:
        step = max(1, total // (len(scenes) + 1))
        for idx, sc in enumerate(scenes):
            pos = min(total - 1, (idx + 1) * step)
            scene_at[pos] = sc

    sent_id = 1
    out = ['<div class="pl-poem" data-pl-poem><ol class="pl-lines">']
    for i, line in enumerate(lines, 1):
        linked = _link_terms(line, matcher, variant_to_id, names_by_id)
        mark = i == 1 or i % 5 == 0
        num_cls = "pl-lnum is-mark" if mark else "pl-lnum"
        num_txt = str(i) if mark else ""
        out.append(
            f'<li class="pl-line" id="l{i}" data-line="{i}" data-sent="{sent_id}">'
            f'<span class="{num_cls}" aria-hidden="true">{num_txt}</span>'
            f'<span class="pl-ltxt">{linked}</span></li>'
        )
        if re.search(r'[.!?]["\u201d\'\u2019)]*$', line.strip()):
            sent_id += 1
        if i in scene_at:
            s_url, s_cap = scene_at[i]
            out.append("</ol>")
            out.append(
                f'<figure class="pl-scene-fig"><img src="{escape(s_url)}" alt="{escape(s_cap)}" loading="lazy">'
                f"<figcaption>{escape(s_cap)}</figcaption></figure>"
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
    sdir = stage_dir if stage_dir is not None else STAGE_DEFAULT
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

    roots = [sdir, ddir]
    book_cards: list[str] = []
    pages_written = 0
    books_with_text = 0
    books_with_art = 0
    books_with_audio = 0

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
        audio_url, timings_url = _find_and_stage_audio(bn, roots, dist)
        if poem_lines:
            books_with_text += 1
        if cover_url or staged_scenes:
            books_with_art += 1
        if audio_url:
            books_with_audio += 1

        arg_preview = arg_paras[0] if arg_paras else ""
        if len(arg_preview) > 190:
            arg_preview = arg_preview[:187].rsplit(" ", 1)[0].rstrip(".,;:") + "\u2026"
        card_media = _cover_plate_html(bn, roman, tagline, cover_url, vid)
        card_badges = [f"{len(book_entries)} glossary notes"]
        if poem_lines:
            card_badges.append(f"{len(poem_lines):,} lines")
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
            theater_html = (
                f'<section class="pl-theater" aria-label="Book {escape(roman)} artwork">'
                f'<div class="pl-video-shell is-pending">{_cover_plate_html(bn, roman, tagline, cover_url, "")}</div>'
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
            reading_html = (
                f'<section class="pl-reading-sec" aria-label="Book {escape(roman)} poem text">'
                '<div class="pl-sec-head">'
                f"<h2>Book {escape(roman)} \u2014 Modern English Text</h2>"
                f'<p class="pl-sec-hint">{len(poem_lines):,} lines · Tap any dotted name for its definition</p>'
                "</div>"
                f"{_render_poem_lines(poem_lines, staged_scenes, matcher, vmap, names_by_id)}"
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
            rail_items.append(
                f'<li data-name="{escape(e["name"].lower())}">'
                f'<button type="button" class="pl-rail-term pl-term" data-term="{escape(e["id"])}" aria-expanded="false">'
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

        meta_bits = [f"{len(book_entries)} names &amp; places defined"]
        if poem_lines:
            meta_bits.append(f"{len(poem_lines):,} lines")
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
        f"Watch Playlist ({live_video_count} of 12)</a>"
        if playlist_url
        else ""
    )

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
        f'<p class="pl-sec-hint">{live_video_count} of 12 framed video readings live · Tap any book to read, watch, and explore its names</p>'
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
    }
