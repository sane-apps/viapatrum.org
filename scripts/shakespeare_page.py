"""Shakespeare's Sonnets, in Modern English (/shakespeare/).

The sonnets that passed review, rewritten in fully modern English, keeping each sonnet's
argument and the ABAB CDCD EFEF GG rhyme scheme. The modern text is the main
text; Shakespeare's original sits underneath in a dropdown. Each page has a
plain title, a one-line intro, and read-along narration with word highlighting
when a recording exists.

Data: data/shakespeare/sonnets.json (only sonnets that passed the quality gate),
data/shakespeare/audio/sonnet-NNN.mp3 and sonnet-NNN.timings.json.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "shakespeare"
URL = "/shakespeare/"
TITLE = "Shakespeare's Sonnets, in Modern English"


def roman(n: int) -> str:
    vals = [(100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


def load() -> list[dict]:
    p = DATA / "sonnets.json"
    if not p.is_file():
        return []
    items = json.loads(p.read_text(encoding="utf-8"))
    return sorted(items, key=lambda d: d["n"])


def shelf_item(items: list[dict]) -> str:
    return (
        f'<li><a href="{URL}"><span class="t">{escape(TITLE)}</span>'
        f'<span class="s">William Shakespeare · 1564–1616 AD · {len(items)} sonnets</span>'
        '</a></li>'
    )


def _recording(n: int) -> tuple[Path, Path]:
    stem = DATA / "audio" / f"sonnet-{n:03d}"
    return stem.with_suffix(".mp3"), stem.with_suffix(".timings.json")


def source_days(items: list[dict]) -> dict[str, str]:
    """Date the shared text and each published recording, never the rebuilt HTML."""
    if not items:
        return {}
    text = (DATA / "sonnets.json").stat().st_mtime
    hero = DATA / "art" / "hero.webp"
    latest = max(text, hero.stat().st_mtime) if hero.is_file() else text
    days = {}
    for item in items:
        n = item["n"]
        mp3, tim = _recording(n)
        modified = text
        if mp3.is_file() and tim.is_file():
            modified = max(text, mp3.stat().st_mtime, tim.stat().st_mtime)
        days[f"{URL}{n}/"] = date.fromtimestamp(modified).isoformat()
        latest = max(latest, modified)
    days[URL] = date.fromtimestamp(latest).isoformat()
    return days


def _audio(n: int) -> tuple[str, str]:
    mp3, tim = _recording(n)
    if mp3.is_file() and tim.is_file():
        base = "/assets/shakespeare/audio/"
        version = hashlib.sha256(mp3.read_bytes() + tim.read_bytes()).hexdigest()[:12]
        return f"{base}{mp3.name}?v={version}", f"{base}{tim.name}?v={version}"
    return "", ""


def _words(text: str, start: int) -> str:
    return " ".join(f'<span class="sh-w" data-w="{start + i}">{escape(w)}</span>' for i, w in enumerate(text.split()))


def _lines_html(lines: list[str], cls: str, mark: bool, start: int = 0) -> str:
    out = []
    k = start
    for i, line in enumerate(lines):
        words = line.split()
        if mark:
            spans = []
            for w in words:
                spans.append(f'<span class="sh-w" data-w="{k}">{escape(w)}</span>')
                k += 1
            inner = " ".join(spans)
        else:
            inner = escape(line)
        stanza = " sh-break" if (i in (4, 8, 12) or (len(lines) == 15 and i == 1) or (len(lines) == 15 and i in (5, 9, 13))) else ""
        out.append(f'<span class="sh-line{stanza}">{inner}</span>')
    return f'<p class="{cls}">' + "\n".join(out) + "</p>"


def _nav(items: list[dict], cur: int | None) -> str:
    chips = []
    for d in items:
        n = d["n"]
        c = " is-cur" if n == cur else ""
        aria = ' aria-current="page"' if n == cur else ""
        chips.append(f'<a class="sh-chip{c}" href="{URL}{n}/"{aria} title="Sonnet {n}: {escape(d["title"])}">{n}</a>')
    return ('<nav class="sh-jump" aria-label="All sonnets"><a class="sh-all" href="/shakespeare/">All sonnets</a>'
            '<div class="sh-chips">' + "".join(chips) + "</div></nav>")


CSS = "/assets/shakespeare.css"
JS = "/assets/shakespeare.js"


def hub(items: list[dict], layout) -> str:
    hero_art = ""
    if (DATA / "art" / "hero.webp").is_file():
        hero_art = '<img class="sh-hero-art" src="/assets/shakespeare/hero.webp" alt="A writing desk by a window at dawn, with a quill and an open book of poems" width="1365" height="768">'
    cards = []
    for d in items:
        first = escape(d["lines"][0])
        cards.append(
            f'<a class="sh-card" href="{URL}{d["n"]}/"><span class="sh-card-num">{roman(d["n"])}</span>'
            f'<span class="sh-card-title">{escape(d["title"])}</span>'
            f'<span class="sh-card-first">{first}</span></a>')
    body = f"""<div class="sh-page">
<header class="sh-hero">{hero_art}<div class="sh-hero-text"><p class="sh-eyebrow">William Shakespeare · 1609</p>
<h1>Shakespeare's Sonnets,<br>in Modern English</h1>
<p class="sh-lede">{len(items)} of the 154 sonnets, rewritten in the English we speak today, keeping each poem's argument and its rhyme. {"Press play and follow the words as they are read." if any(_audio(d["n"])[0] for d in items) else "Open any sonnet to read it, with Shakespeare's original underneath."}</p></div></header>
<div class="sh-grid">{"".join(cards)}</div>
<p class="sh-note">Each sonnet opens with its modern version. Shakespeare's original words are one tap away, underneath.</p>
</div>"""
    return layout(TITLE, body, description="Shakespeare's sonnets rewritten in modern English, with read-along narration and the original text.",
                  styles=[CSS], scripts=[JS], canonical=URL)


def page(d: dict, items: list[dict], layout) -> str:
    n = d["n"]
    nums = [x["n"] for x in items]
    i = nums.index(n)
    prev = items[i - 1] if i > 0 else None
    nxt = items[i + 1] if i + 1 < len(items) else None
    # Spencer reads the title and poem. The editorial introduction stays on screen.
    mp3, tim = _audio(n)
    player = ""
    if mp3:
        player = (f'<section class="sh-player" data-timings="{tim}" aria-label="Listen to Sonnet {n}">'
                  f'<audio controls preload="none" src="{mp3}"></audio>'
                  f'<p class="sh-player-hint">Press play. Each word lights up as it is read.</p></section>')
    orig = d.get("original") or []
    orig_html = "".join(f'<span class="sh-line{" sh-break" if j in (4, 8, 12) else ""}">{escape(l.strip())}</span>' for j, l in enumerate(orig))
    pn = []
    if prev:
        pn.append(f'<a class="sh-prev" href="{URL}{prev["n"]}/"><span>Previous</span>Sonnet {prev["n"]}: {escape(prev["title"])}</a>')
    else:
        pn.append("<span></span>")
    if nxt:
        pn.append(f'<a class="sh-next" href="{URL}{nxt["n"]}/"><span>Next</span>Sonnet {nxt["n"]}: {escape(nxt["title"])}</a>')
    body = f"""<div class="sh-page sh-sonnet">
{_nav(items, n)}
<article class="sh-sheet">
<p class="sh-eyebrow">Sonnet {roman(n)}</p>
<h1>{_words(d["title"], 0) if mp3 else escape(d["title"])}</h1>
<p class="sh-intro">{escape(d["intro"])}</p>
{player}
<div class="sh-read">{_lines_html(d["lines"], "sh-poem", bool(mp3), len(d["title"].split()))}</div>
<details class="sh-original"><summary>Shakespeare's original</summary><div class="sh-original-body">{orig_html}</div></details>
</article>
<nav class="sh-pn" aria-label="Previous and next sonnet">{"".join(pn)}</nav>
</div>"""
    return layout(f'Sonnet {n}: {d["title"]} · {TITLE}', body, description=d["intro"], styles=[CSS], scripts=[JS],
                  canonical=f"{URL}{n}/")


def build(dist: Path, layout, write, items: list[dict] | None = None) -> dict:
    if items is None:
        items = load()
    if not items:
        return {"pages": 0}
    adir = dist / "assets" / "shakespeare"
    adir.mkdir(parents=True, exist_ok=True)
    if (DATA / "art" / "hero.webp").is_file():
        shutil.copy2(DATA / "art" / "hero.webp", adir / "hero.webp")
    if (DATA / "audio").is_dir():
        (adir / "audio").mkdir(exist_ok=True)
        for f in (DATA / "audio").iterdir():
            if f.suffix in (".mp3", ".json"):
                shutil.copy2(f, adir / "audio" / f.name)
    for name in ("shakespeare.css", "shakespeare.js"):
        src = ROOT / "assets" / name
        if src.is_file():
            shutil.copy2(src, dist / "assets" / name)
    write(dist / "shakespeare" / "index.html", hub(items, layout))
    for d in items:
        write(dist / "shakespeare" / str(d["n"]) / "index.html", page(d, items, layout))
    return {"pages": 1 + len(items)}
