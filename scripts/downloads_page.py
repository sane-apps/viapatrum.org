"""Downloads: the free library shelf and each work's "Keep this book" links
(owner 2026-10-22: every EPUB, PDF, Word for Logos file and audiobook is a free
download; gifts go through GitHub Sponsors. The $50 pass of 2026-10-05 is gone,
which also lets the Scripture reader use the YouVersion licences, which forbid
paywalls).

Data: outputs/downloads/library.json from scripts/library_sync.py. Only files
marked uploaded are linked, and only when the upload ledger next to it
(uploaded.json, R2 key -> sha256 the bucket confirmed) holds the same sha256
as library.json: a file rebuilt after its upload, or a library.json older or
newer than the ledger, is never listed as the current file. A file
library_sync marked "dirty" (it failed the worksheet-note gate) is left out;
the work's other formats stay. An
audiobook that leaves sections out says which ones. Copy states real
counts: "every" only where every work on the shelf has that format. functions/dl
serves any listed file; assets/downloads.js runs the shelf search.
"""
import json
import re
import shutil
from html import escape
from pathlib import Path

import logos_guide

SPONSORS = "https://github.com/sponsors/MrSaneApps"

LABEL = {"epub": "EPUB", "pdf": "PDF", "word": "Word", "audio": "Audiobook"}
NAME = {"epub": "EPUB", "pdf": "PDF", "word": "Word for Logos", "audio": "audiobooks"}
KINDS = ("epub", "pdf", "word", "audio")

ICONS = {
    "epub": '<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H18v15H6.5A1.5 1.5 0 0 0 5 19.5z"/><path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19"/><path d="M9 7h6M9 10h4"/>',
    "pdf": '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M10 12h5M10 15h5M10 18h3"/>',
    "word": '<path d="M4 6l8-3 8 3v12l-8 3-8-3z"/><path d="M8 9l1.5 6L12 10l2.5 5L16 9"/>',
    "audio": '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/>',
}


def icon(name: str, cls: str = "dl-ic") -> str:
    return (f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def size(n: int) -> str:
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f} GB"
    if n >= 1 << 20:
        return f"{n / (1 << 20):.1f} MB" if n < 10 << 20 else f"{round(n / (1 << 20))} MB"
    return f"{max(1, round(n / 1024))} KB"


def join(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    return items[0] if len(items) == 1 else (", ".join(items[:-1]) + " and " + items[-1]) if items else ""


def plural(n: int, one: str, many: str = "") -> str:
    """'1 work', '2 works', '1,203 hours'."""
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


# Translators' worksheet shorthand (library_sync.WORKSHEET) and book.yml's
# internal "Complete as transmitted..." scope notes never print on the shelf.
_NOT_PUBLIC = re.compile(r"(?i:^\s*complete\b|\btip\b)|CLOSEOUT|Pass [AB]\b|True OET|Melito skipped|PD\.TN"
                         r"|\bUnit \d+ rem\b|\.json\b|Machine draft|Locked Greek")


def part_only(w: dict) -> str:
    """The reader-facing 'Part only' line for a partial work, or ''. Reads only
    the dedicated part_only field (never book.yml's scope) and drops any value
    that is not plain reader text."""
    v = " ".join(str(w.get("part_only") or "").split())
    return "" if not v or _NOT_PUBLIC.search(v) else v


def counts(works) -> dict[str, int]:
    return {k: sum(1 for w in works if k in w["files"]) for k in KINDS}


def hours(sec: float) -> str:
    m = round((sec or 0) / 60)
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h {m % 60:02d} min" if m % 60 else f"{m // 60} h"


OLDER_TEXT = "narrated from an earlier wording; the text on the site is newer"


def short_audio(f: dict) -> str:
    """'§ 18 and 90 not narrated yet' for an audiobook that leaves sections
    out, or ''. The shelf must not show only the length of a partial
    recording (2026-10-06 audit: 12 audiobooks on the shelf were short)."""
    if f.get("older_text"):  # build_audiobooks "text_mismatch": kept on the shelf, said plainly
        return OLDER_TEXT
    total, done = int(f.get("sections") or 0), int(f.get("narrated") or 0)
    if not total or done >= total:
        return ""
    marks = [str(m) for m in f.get("missing") or []]
    if not marks:  # a library.json from before the list was kept
        return f"{done} of {total} sections narrated"
    shown = marks if len(marks) <= 6 else marks[:5] + [f"{len(marks) - 5} more"]
    return f"§ {join(shown)} not narrated yet"


class Library:
    def __init__(self, path: Path):
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        ledger_path = path.with_name("uploaded.json")
        try:
            self.ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else {}
        except (OSError, json.JSONDecodeError):
            self.ledger = {}  # unreadable ledger: list nothing rather than guess
        # Files that failed the worksheet-note gate stay off the site: kind ->
        # held slugs. An older list form names whole formats.
        dirty = self.data.get("dirty") or {}
        self.dirty = {k: None for k in dirty} if isinstance(dirty, list) else {k: set(v or ()) for k, v in dirty.items()}
        self.by_slug = {}
        for w in self.data.get("works") or []:
            files = {k: f for k, f in (w.get("files") or {}).items() if self.current(f) and not self.held(k, w["slug"])}
            if files:
                self.by_slug[w["slug"]] = {**w, "files": files}

    def current(self, f: dict) -> bool:
        """Uploaded, and the bucket holds this exact file: the ledger's sha256
        for the key equals the one library.json lists (2026-10-07: the shelf
        must never link a stale file as the current one)."""
        digest = f.get("sha256")
        return bool(f.get("uploaded") and digest and self.ledger.get(f.get("key")) == digest)

    def held(self, kind: str, slug: str) -> bool:
        if kind not in self.dirty:
            return False
        return self.dirty[kind] is None or slug in self.dirty[kind]

    def bundles(self) -> list[dict]:
        # library_sync builds each bundle without the held files; an older
        # list form held the whole format, bundle included.
        return [b for b in self.data.get("bundles") or [] if self.current(b) and self.dirty.get(b.get("kind"), ()) is not None]

    def has_audio(self) -> bool:
        return any("audio" in w["files"] for w in self.by_slug.values())

    def audio_count(self) -> int:
        """Works with a downloadable audiobook (at least 80% narrated)."""
        return sum(1 for w in self.by_slug.values() if "audio" in w["files"])

    def __bool__(self) -> bool:
        # Live once files are uploaded; downloads are free (2026-10-22).
        return bool(self.by_slug)

    def pitch(self) -> str:
        """One honest line: "every" only for formats every listed work has."""
        works = list(self.by_slug.values())
        n = counts(works)
        full = [NAME[k] for k in ("epub", "pdf", "word") if n[k] and n[k] == len(works)]
        some = [NAME[k] for k in ("epub", "pdf", "word", "audio") if n[k] and NAME[k] not in full]
        if full:
            line = "Every book as " + join(full) + (", plus " + join(some) if some else "")
        else:
            # No format covers every work: give each format its own count and
            # never pair len(works) with a format that has fewer files
            # (2026-10-07: "332 books as EPUB, PDF..." when 322 had EPUB).
            groups: list[tuple[int, list[str]]] = []
            for k in ("epub", "pdf", "word"):
                if n[k]:
                    if groups and groups[-1][0] == n[k]:
                        groups[-1][1].append(NAME[k])
                    else:
                        groups.append((n[k], [NAME[k]]))
            bits = [(plural(c, "book") if i == 0 else f"{c:,}") + " as " + " and ".join(names)
                    for i, (c, names) in enumerate(groups)]
            if n["audio"]:
                bits.append(plural(n["audio"], "audiobook"))
            line = (", ".join(bits[:-1]) + " and " + bits[-1] if len(bits) > 1 else bits[0]) if bits else "Every download"
        return line + ". Free to download."

    def work_block(self, slug: str) -> str:
        """Rail block on a work page: the formats this work comes in, each a free download."""
        w = self.by_slug.get(slug) if self else None
        if not w:
            return ""
        links = "".join(
            f'<li><a class="keep-f" href="/dl/{escape(f["key"])}" data-kind="{k}">{icon(k)}<span>{LABEL[k]}</span>'
            f'<small>{escape(hours(f["duration_s"]) if k == "audio" else size(f["bytes"]))}</small></a></li>'
            for k in KINDS if (f := w["files"].get(k)))
        part = part_only(w)
        scope = f'<p class="keep-scope">Part only: {escape(part)}</p>' if part else ""
        gap = short_audio(w["files"].get("audio") or {})
        if gap:
            scope += f'<p class="keep-scope">Audiobook: {escape(gap)}.</p>'
        return (f'<section class="keep" aria-labelledby="keep-h"><h2 id="keep-h">Keep this book <br><span class="keep-sub">free to download</span></h2>'
                f'{scope}<ul>{links}</ul>'
                f'<p><a href="/downloads/">See the whole shelf.</a></p></section>')


def _row(w: dict, who: str = "") -> str:
    """One work, one row. who: the writer's name and dates, when this is the
    writer's only work and the row stands in for the whole group."""
    files = []
    for k in KINDS:
        f = w["files"].get(k)
        if not f:
            continue
        meta = hours(f["duration_s"]) if k == "audio" else size(f["bytes"])
        part = ""
        if k == "audio" and short_audio(f) and not f.get("older_text"):
            part = f' title="Narrated: {f["narrated"]} of {f["sections"]} sections"'
        files.append(f'<a class="dl-f" href="/dl/{escape(f["key"])}" data-kind="{k}"{part}>'
                     f'{LABEL[k]} <span>{escape(meta)}</span></a>')
    notes = []
    if part_only(w):
        notes.append(f"Part only: {part_only(w)}")
    if short_audio(w["files"].get("audio") or {}):
        notes.append(f'Audiobook: {short_audio(w["files"]["audio"])}')
    scope = "".join(f'<span class="dl-scope">{escape(t)}</span>' for t in notes)
    q = f'{w["title"]} {w.get("subtitle") or ""} {w.get("author") or ""}'.lower()
    return (f'<li class="dl-w{" dl-solo" if who else ""}" data-q="{escape(q)}"{" data-audio" if "audio" in w["files"] else ""}>'
            f'<div class="dl-wt">{who}<a class="dl-title" href="/works/{escape(w["slug"])}/">{escape(w["title"])}</a>{scope}</div>'
            f'<div class="dl-files">{"".join(files)}</div></li>')


# Shelf eras (2026-10-06 sketch item 6): the same breaks as the audiobook era
# zips in library_sync.AUDIO_ZIPS. (end year, heading, span)
ERAS = ((325, "Before Nicaea", "to 325 AD"), (451, "Nicaea to Chalcedon", "325 to 451 AD"),
        (1500, "After Chalcedon", "451 to 1500 AD"), (None, "Later writers who read the Fathers", "from 1500 AD"))


def era_of(year) -> str:
    for end, name, _ in ERAS:
        if end is None or (year is not None and year < end):
            return name
    return ERAS[-1][1]


def shelf(works: list[dict], author_dates, year_of) -> str:
    """Era headings, then writers, earliest first. A writer with several works
    is a closed <details>; a writer with one work is that work's row.
    downloads.js opens the writers a search matches."""
    groups: list[tuple[str, str, list[dict]]] = []  # (era, author, works), works already in order
    for w in works:
        who = w.get("author") or "Unknown writer"
        if groups and groups[-1][1] == who:
            groups[-1][2].append(w)
        else:
            groups.append((era_of(year_of(w)), who, [w]))
    for _, _, ws in groups:  # "Against Celsus, Preface" goes before its Book I, on this page only
        ws.sort(key=lambda w: re.sub(r", (preface|prologue)$", ", ", w["title"].casefold()))
    out = []
    for i, (_, era, span) in enumerate(ERAS):
        rows = []
        for g_era, who, ws in groups:
            if g_era != era:
                continue
            dates = ws[0].get("author_dates") or author_dates(who, None) or ""
            name = f'<span class="dl-gn">{escape(who)}</span>' + (f' <span class="dl-gd">{escape(dates)}</span>' if dates else "")
            if len(ws) == 1:
                rows.append(_row(ws[0], f'<span class="dl-who">{name}</span>'))
            else:
                rows.append(f'<li class="dl-g"><details><summary>{name} <span class="dl-gc">{plural(len(ws), "work")}</span></summary>'
                            f'<ul class="dl-list">{"".join(_row(w) for w in ws)}</ul></details></li>')
        if rows:
            out.append(f'<section class="dl-era" data-era="{i}" aria-labelledby="era-{i}"><h3 id="era-{i}">{escape(era)} '
                       f'<span>{escape(span)}</span></h3><ul class="dl-list">{"".join(rows)}</ul></section>')
    return "".join(out)


# Era zips: (first year in the zip, what follows "All other writers" or
# "All writers" in the table). Every other audiobook zip holds one writer and sits
# in that writer's era under its own label.
ERA_ZIPS = {"before-nicaea": (0, ""), "nicaea-to-chalcedon": (325, ", 325 to 400 AD"),
            "nicaea-to-chalcedon-late": (400, ", 400 to 451 AD"), "after-chalcedon": (451, ""), "later-writers": (1500, "")}


def audio_zip_table(zips: list[dict], works: list[dict], year_of) -> str:
    """The audiobook zips under the shelf's eras: named writers in time order,
    then the zips that hold everyone else. A zip
    whose writer is not on the shelf still gets its row, in a last group."""
    years = {w["author"]: year_of(w) for w in works if w.get("author")}
    groups: dict[str, list[tuple]] = {name: [] for _, name, _ in ERAS} | {"More audiobooks": []}
    for i, b in enumerate(zips):
        label = b.get("label") or "Audiobooks"
        if b.get("era") in ERA_ZIPS:
            year = ERA_ZIPS[b["era"]][0]
        else:
            year = next((y for who, y in years.items() if label.startswith(who.split(" (")[0])), None)
            if b.get("era") == "cyril-alexandria":  # his On Worship is the next row
                label += ", other works"
        groups["More audiobooks" if year is None else era_of(year)].append((year or 0, i, label, b))
    out = []
    for era, rows in groups.items():
        if not rows:
            continue
        split = any(b.get("era") not in ERA_ZIPS for *_, b in rows)
        trs = []
        for _, _, label, b in sorted(rows, key=lambda r: (r[3].get("era") in ERA_ZIPS, *r[:2])):
            if b.get("era") in ERA_ZIPS:
                label = ("All other writers" if split else "All writers") + ERA_ZIPS[b["era"]][1]
            trs.append(f'<tr><td><a href="/dl/{escape(b["key"])}" data-kind="audio">{escape(label)}</a></td>'
                       f'<td>{b["count"]}</td><td>{size(b["bytes"])}</td></tr>')
        out.append(f'<tbody><tr><th scope="rowgroup" colspan="3">{escape(era)}</th></tr>{"".join(trs)}</tbody>')
    return ('<table class="dl-zips"><caption>Audiobooks, one zip per row. Large files, best on Wi-Fi.</caption>'
            '<thead><tr><th scope="col">Writers</th><th scope="col">Audiobooks</th><th scope="col">Size</th></tr></thead>'
            + "".join(out) + "</table>") if out else ""


def lede(works: list[dict], n: dict[str, int], total_h: int, site_works: int = 0) -> str:
    """'334 works as EPUB and PDF, 252 also as Word for Logos, and 226
    audiobooks, 150 hours in all.' Counts, never 'every', for partial formats.
    When the shelf has fewer works than the site, it says so first:
    "347 of the site's 372 works: 343 as EPUB and PDF, ..." (2026-10-23: the
    lede hid 25 live works with no files)."""
    have = len(works)
    gap = site_works > have
    full = [NAME[k] for k in ("epub", "pdf", "word") if n[k] and n[k] == have]
    whom = f"{have:,} of the site's {plural(site_works, 'work')}" if gap else plural(have, "work")
    if full:
        bits = [f"{whom} as {join(full)}"]
        bits += [f"{n[k]:,} also as {NAME[k]}" for k in ("epub", "pdf", "word") if n[k] and NAME[k] not in full]
    else:
        groups: list[tuple[int, list[str]]] = []  # equal counts share one bit: "343 as EPUB and PDF"
        for k in ("epub", "pdf", "word"):
            if n[k]:
                if groups and groups[-1][0] == n[k]:
                    groups[-1][1].append(NAME[k])
                else:
                    groups.append((n[k], [NAME[k]]))
        bits = [f"{c:,} as {' and '.join(names)}" if gap or i else f"{plural(c, 'work')} as {' and '.join(names)}"
                for i, (c, names) in enumerate(groups)]
    if n["audio"]:
        bits.append(f"{plural(n['audio'], 'audiobook')}, {plural(total_h, 'hour')} in all")
    # Each bit may hold its own "and" (EPUB and PDF), so bits join with ", and".
    text = (bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + ", and " + bits[-1]) if bits else ""
    return f"{whom}: {text}" if gap and not full else text


def build(dist: Path, lib: Library, layout, write, *, covers_dir: Path, sort_key, author_dates,
          published=None) -> int:
    """Write /downloads/ and the Logos guide. Returns the number of works listed.

    published: the slugs this site build put on /works/ (a set, or a dict
    slug -> title). A work held or retired after the last library_sync
    assemble leaves the shelf in the same build, so no row links a missing page."""
    data = lib.data
    if not lib:
        return 0
    works = sorted((w for w in lib.by_slug.values() if published is None or w["slug"] in published), key=sort_key)
    if not works:
        return 0
    # Image for search results: a fan of sample book covers.
    product_img = covers_dir.parent / "marketing" / "ls-product.jpg"
    image = "https://viapatrum.org/assets/og/home.png"
    if product_img.is_file():
        (dist / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(product_img, dist / "assets" / "downloads-covers.jpg")
        image = "https://viapatrum.org/assets/downloads-covers.jpg"
    # File names for Content-Disposition (functions/dl reads this map).
    (dist / "data").mkdir(parents=True, exist_ok=True)
    (dist / "data" / "library-files.json").write_text(json.dumps(
        {f["key"]: f["name"] for w in works for f in w["files"].values()}
        | {b["key"]: b["name"] for b in lib.bundles()}, ensure_ascii=False), encoding="utf-8")
    n = counts(works)
    total_h = round(sum(w["files"]["audio"].get("duration_s", 0) for w in works if "audio" in w["files"]) / 3600)
    site_works = len(published) if published is not None else 0
    bundles = lib.bundles()

    def bundle_label(b: dict) -> str:
        name = NAME.get(b["kind"], b["kind"])
        if b["kind"] == "word":
            if b["count"] >= len(works):
                return "Every book for Logos (Word)"
            # The page's first line already counts the Word files.
            return "All Word books for Logos" if b["count"] == n["word"] else f"All {b['count']} Word books for Logos"
        return f"Every book as {name}" if b["count"] >= len(works) else f"All {b['count']} books as {name}"

    book_zips = "".join(
        f'<li><a href="/dl/{escape(b["key"])}" data-kind="{escape(b["kind"])}">{escape(bundle_label(b))}</a> '
        f'<span>{size(b["bytes"])}</span></li>' for b in bundles if b["kind"] != "audio")

    def year_of(w: dict):
        # build_site's sort_key starts with author_sort_year (the site's
        # chronology); library.json's own year can lag until the next assemble.
        k = sort_key(w)
        return k[0] if isinstance(k, tuple) and k and isinstance(k[0], int) else w.get("year")

    audio_zips = audio_zip_table([b for b in bundles if b["kind"] == "audio"], works, year_of)
    everything = "" if not (book_zips or audio_zips) else f"""
<section class="dl-all" id="everything" aria-labelledby="dl-all-h">
  <h2 id="dl-all-h">Download everything</h2>
  {f'<ul class="dl-books">{book_zips}</ul>' if book_zips else ""}
  {audio_zips}
</section>"""
    older = any((w["files"].get("audio") or {}).get("older_text") for w in works)
    formats = "".join(f"<div><dt>{name}</dt><dd>{text}</dd></div>" for k, name, text in (
        ("epub", "EPUB", "For Apple Books, Kobo, Google Play Books and Kindle. To put one on a Kindle, use Amazon's Send to Kindle "
                         "(the app, the website, or email)."),
        ("pdf", "PDF", "A printed-book layout, 6 by 9 inches, with contents and page numbers. Good for study and printing."),
        ("word", "Word for Logos", "Unzip a book, then in Logos open Tools, Personal Books, Add book, and choose the Word file. The cover, "
                 'description and Scripture links are included. <a href="/downloads/logos/">The Logos guide</a> covers adding the whole '
                 "collection, or letting an AI assistant do it."
                 + (" A work has no Word file until it has a linked Bible reference, because Logos needs at least one." if n["word"] < len(works) else "")),
        ("audio", "Audiobook", "One file per work with chapters, for Apple Books, BookPlayer and VLC."
                  + (" A few audiobooks were narrated from an earlier wording; the shelf marks each one." if older else ""))) if n[k])
    era_options = "".join(f'<option value="{i}">{escape(name.split(" who ")[0])}</option>' for i, (_, name, _) in enumerate(ERAS))
    body = f"""
<div class="dl-page">
<header class="dl-top">
  <h1>{"Books and audiobooks" if n["audio"] else "Books"} to keep</h1>
  <p>{lede(works, n, total_h, site_works)}. All of it is free.{' <a href="#everything">Download everything at once</a>' if everything else ""}</p>
</header>

<section class="dl-shelf" id="shelf" aria-labelledby="dl-shelf-h">
  <h2 class="vh" id="dl-shelf-h">The shelf</h2>
  <form class="dl-tools" role="search" aria-label="The shelf">
    <label class="vh" for="dl-q">Find a work or writer</label>
    <input id="dl-q" name="q" type="search" placeholder="Find a work or writer" autocomplete="off">
    <label class="vh" for="dl-era">Era</label>
    <select id="dl-era" name="era"><option value="">All eras</option>{era_options}</select>
    {'<label class="dl-check"><input id="dl-audio" name="audio" type="checkbox" value="1"> With audiobook</label>' if n["audio"] else ""}
    <p class="dl-count" role="status" data-count></p>
  </form>
  {shelf(works, author_dates, year_of)}
  <p class="dl-empty" hidden>No work matches. Try fewer letters, or <button type="button" class="dl-textbtn" data-clear>show the whole shelf</button>.</p>
</section>
{everything}

<section class="dl-help" aria-labelledby="dl-help-h">
  <h2 id="dl-help-h">Which format do I need?</h2>
  <dl>{formats}</dl>
  <div class="dl-qa"><div><h3>Is this the same English as the site?</h3>
  <p>Yes. Each file is made from the modern English translations on this site, from the Greek and Latin with AI help and checked against the source. It names its source edition and has no copy protection.</p></div>
  <div><h3>How do I know my copy is the newest?</h3>
  <p>When we correct a text here, we rebuild its files, so a fresh download has the latest wording. Each file names its edition date on its title page (an audiobook, in its description) and links to its page here, which shows the date of the newest edition. <a href="/changes/">What changed</a> lists every correction, day by day.</p></div></div>
  <p class="dl-give"><a href="{SPONSORS}" rel="noopener">Give on GitHub Sponsors</a>. Gifts go to SaneApps LLC and fund Via Patrum, SaneCite and SaneApps development.</p>
</section>

</div>

"""
    write(dist / "downloads" / "index.html",
          layout("Downloads", body, crumb=[("Home", "/"), ("Downloads", "")], active="downloads",
                 styles=["/assets/downloads.css"], scripts=["/assets/downloads.js"],
                 head_extra="<noscript><style>.dl-tools{display:none!important}</style></noscript>\n",
                 description=f"{lede(works, n, total_h, site_works)}. Free to download.",
                 jsonld=[{"@type": "Collection", "name": "Via Patrum library",
                          "description": f"{lede(works, n, total_h)}, free to download.",
                          "url": "https://viapatrum.org/downloads/", "image": image,
                          "isAccessibleForFree": True}]))
    if n["word"]:
        word_zip = next((bundle_label(b) for b in bundles if b["kind"] == "word"), "")
        write(dist / "downloads" / "logos" / "index.html",
              layout("Add Via Patrum to Logos", logos_guide.page_body(n["word"], word_zip),
                     crumb=[("Home", "/"), ("Downloads", "/downloads/"), ("Logos guide", "")], active="downloads",
                     styles=["/assets/downloads.css"], scripts=["/assets/logos-guide.js"],
                     description="How to build the Via Patrum Word files as Logos Personal Books: one book, "
                                 "the whole collection, or with an AI assistant."))
    return len(works)
