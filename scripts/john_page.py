"""The painted John 1 reader (/scripture/john/1/read/): the text over five painted scenes, read aloud word by word.

Two versions: the King James Version with the Deep Dive Bible recording the chapter page already plays, and the
World English Bible (?version=web) with our own Amazon Polly reading. The Vulgate is text only.

Data: data/john-1/ (reader.html, paintings, fonts, the WEB recording and its word times). Everything else comes
from the Scripture, commentary and author pages this build has just written, so build() runs after them.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
from pathlib import Path

import audio_r2

DATA = Path(__file__).resolve().parents[1] / "data" / "john-1"
URL = "/scripture/john/1/read/"
FONTS = {"DM Mono": "dmmono", "Gentium Book Plus": "gentiumbookplus",
         "Instrument Sans": "instrumentsans", "Instrument Serif": "instrumentserif"}
AUDIO_PENDING: list[dict] = []
# fill: paper opacity over that painting; darker paintings need more
SECTIONS = [dict(a=1, b=18, t="The Word Became Flesh", fill=.48),
            dict(a=19, b=28, t="John the Baptist’s Witness", fill=.43),
            dict(a=29, b=34, t="Behold the Lamb of God", fill=.34),
            dict(a=35, b=42, t="The First Disciples", fill=.43),
            dict(a=43, b=51, t="Philip and Nathanael", fill=.46)]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_times(rows: list[dict], text: dict[int, str]) -> None:
    """One rising start time for every displayed word of all 51 verses."""
    assert [r["v"] for r in rows] == list(range(1, 52)), "John 1 needs all 51 verses timed"
    assert all(len(r["w"]) == len(text[r["v"]].split()) for r in rows), "a word has no time"
    starts = [s for r in rows for s in r["w"]]
    assert starts == sorted(starts), "word times run backwards"
    assert all(r["s"] == r["w"][0] and r["w"][-1] <= r["e"] for r in rows), "a verse ends before its last word"


def web_times(raw: bytes, mp3: bytes, times: dict) -> list[dict]:
    """The WEB word times, refused unless the page text and the recording are the ones they were made from."""
    assert times["text"] == sha(raw), "the World English Bible text of John 1 changed; its recording no longer matches"
    assert times["audio"] == sha(mp3), "the World English Bible recording changed; align it again"
    return times["verses"]


def build(dist: Path, write) -> int:
    """Write the page; returns its verse count, or 0 when this build has no King James audio."""
    # The shared reader and catalogues use the same local fonts even without narration.
    shutil.copytree(DATA / "fonts", dist / "assets/fonts/john-1", dirs_exist_ok=True)
    listen = dist / "data/listen/kjv/john/1.json"
    if not listen.is_file():
        return 0
    load = lambda p: json.loads((dist / p).read_text(encoding="utf-8"))
    text = {t: dict(load(f"data/bible/{t}/john/1.json")) for t in ("kjv", "web", "vul")}
    mp3 = DATA / "john1-web-spencer.mp3"
    times = {"kjv": load("data/listen/kjv/john/1.json")["verses"],
             "web": web_times((dist / "data/bible/web/john/1.json").read_bytes(), mp3.read_bytes(),
                              json.loads((DATA / "john1-web-spencer.timings.json").read_text(encoding="utf-8")))}
    for t, rows in times.items():
        check_times(rows, text[t])
    verses = [dict(v=v, **{t: text[t][v] for t in text},
                   times={t: {k: rows[v - 1][k] for k in "sew"} for t, rows in times.items()}) for v in range(1, 52)]

    key = audio_r2.file_key(mp3, "web/JHN", "1")
    AUDIO_PENDING[:] = [{"src": str(mp3), "key": key}]
    base = (os.environ.get("AUDIO_BASE") or "https://audio.viapatrum.org").rstrip("/")
    chapter = (dist / "scripture/john/1/index.html").read_text(encoding="utf-8")
    audio = {"kjv": html.unescape(re.search('data-audio="(.*?)"', chapter)[1]), "web": f"{base}/{key}"}

    # The authors page has every date in the house style; author-dates.json lacks four of these writers.
    dates = dict(re.findall(r'<strong>([^<]+)</strong><span class="author-dates">([^<]+)</span>',
                            (dist / "authors/index.html").read_text(encoding="utf-8")))
    comments = [dict(a=c["verse_start"], b=c["verse_end"], author=c["author"], dates=html.unescape(dates[c["author"]]),
                     capsule=c["capsule"], text=c["comment"], work=c["work"], url=c["url"])
                for c in load("data/commentary/john.json")["comments"] if c["chapter"] == 1]

    books = []
    index = (dist / "scripture/index.html").read_text(encoding="utf-8")
    for slug in dict.fromkeys(re.findall(r'href="/scripture/([a-z0-9-]+)/"', index)):
        chapters = [int(p.name) for p in (dist / "scripture" / slug).iterdir() if p.name.isdigit()]
        assert len(chapters) == max(chapters), slug
        books.append([slug, slug.replace("-", " ").title().replace(" Of ", " of "), max(chapters)])
    assert len(books) == 66

    art = dist / "assets/john-1"
    art.mkdir(parents=True, exist_ok=True)
    fill = {}
    for name in ("jordan", "illumination"):
        src = DATA / f"{name}.webp"
        shutil.copy2(src, art / src.name)
        fill[name] = f"/assets/john-1/{src.name}?v={sha(src.read_bytes())[:10]}"
    fill["fonts"] = "\n".join(
        f'@font-face{{font-family:"{n}";src:url(/assets/fonts/john-1/{f}.ttf) format("truetype");font-display:block}}'
        for n, f in FONTS.items())
    fill["data"] = json.dumps(dict(sections=SECTIONS, verses=verses, comments=comments, books=books, audio=audio),
                              ensure_ascii=False).replace("</", "<\\/")
    page = (DATA / "reader.html").read_text(encoding="utf-8")
    for name, value in fill.items():
        assert page.count(f"@{name}@") == 1, name
        page = page.replace(f"@{name}@", value)
    write(dist / "scripture/john/1/read/index.html", page)
    return len(verses)


def write_pending(path: Path) -> int:
    """Put the WEB recording on the R2 upload list ship.sh syncs and checks before it deploys."""
    with open(path, "a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in AUDIO_PENDING)
    return len(AUDIO_PENDING)
