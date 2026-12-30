"""Art for the shared page. The two immersive readers already follow the passage."""
import hashlib
import json
from html import escape
import re
from functools import cache
from pathlib import Path

SCENES = Path(__file__).resolve().parents[1] / "assets" / "scenes"
# Opening view, then companion views on the indexes.
FRONTS = {
    "": "quill",
    "scripture": "galilee sinai garden",
    "works": "library scriptorium desert",
    "authors": "alexandria council desert",
    "topics": "font vineyard council",
    "ask": "conversation scriptorium library",
    "explore": "rome harbor council",
    "creeds": "council font choir",
    "charts": "harbor rome alexandria",
    "history": "desert council rome",
    "listen": "choir harp watch",
    "podcast": "harp choir vineyard",
    "brownsville": "revival choir harp",
    "games": "chess library rose",
    "downloads": "scriptorium library alexandria",
    "zwi": "seal library scriptorium",
    "shakespeare": "rose harp library",
    "paradise-lost": "creation garden watch",
    "e": "scriptorium desert library",
    "about": "pastures desert first-light",
    "contribute": "vineyard pastures scriptorium",
    "changes": "first-light quill library",
    "methodology": "translators scriptorium alexandria",
    "privacy": "watch library desert",
    "404.html": "desert pastures first-light",
}


def scripture(book, chapter):
    resurrection = {"matthew": 28, "mark": 16, "luke": 24, "john": 20}.get(book)
    if resurrection:
        number = int(chapter) if chapter.isdigit() else 0
        if book == "john" and number == 21:
            return "galilee first-light garden"
        if number >= resurrection:
            return "garden first-light galilee"
        if number >= resurrection - 2:
            return "watch jerusalem garden"
        if number >= {"matthew": 21, "mark": 11, "luke": 19, "john": 12}[book]:
            return "jerusalem vineyard watch"
        if book in ("matthew", "luke") and number in (1, 2):
            return "bethlehem first-light jerusalem"
        if (book in ("matthew", "luke") and number in (3, 4)) or (book == "mark" and number == 1):
            return "wilderness galilee first-light"
        if book == "matthew" and 5 <= number <= 7:
            return "mount galilee pastures"
        return "galilee vineyard watch"
    if book == "genesis":
        return "creation garden first-light"
    if book == "revelation":
        return "watch creation first-light"
    if book in ("exodus", "leviticus", "numbers", "deuteronomy", "joshua"):
        return "sinai wilderness watch"
    if book in ("1-samuel", "2-samuel"):
        return "harp pastures jerusalem" if book == "1-samuel" else "jerusalem harp watch"
    if book in ("1-kings", "2-kings", "1-chronicles", "2-chronicles", "ezra", "nehemiah", "lamentations"):
        return "jerusalem watch scriptorium"
    if book == "jonah":
        return "harbor watch first-light"
    if book in ("isaiah", "jeremiah", "ezekiel", "daniel", "zechariah"):
        return "watch jerusalem first-light"
    if book == "psalms":
        if chapter in ("23", "65", "104"):
            return "pastures harp first-light"
        if chapter in ("8", "19", "148"):
            return "creation watch harp"
        if chapter in ("42", "63"):
            return "wilderness watch first-light"
        if chapter in ("46", "48", "87", "122", "137"):
            return "jerusalem harp watch"
        return "harp pastures first-light"
    if book in ("proverbs", "ecclesiastes", "song-of-solomon", "job", "ruth"):
        return "pastures harp vineyard"
    if book in ("acts", "romans", "1-corinthians", "2-corinthians", "galatians", "ephesians",
                "philippians", "colossians", "1-thessalonians", "2-thessalonians", "1-timothy",
                "2-timothy", "titus", "philemon", "hebrews", "james", "1-peter", "2-peter",
                "1-john", "2-john", "3-john", "jude"):
        return "rome scriptorium galilee"
    return "watch vineyard sinai"


@cache
def image(name):
    path = SCENES / (name + ".webp")
    return f"/assets/scenes/{path.name}?v={hashlib.sha256(path.read_bytes()).hexdigest()[:10]}"


# Each stop names the first verse, line or section where a painting belongs.
ILLUSTRATIONS = json.loads(Path(__file__).with_name("illustrations.json").read_text(encoding="utf-8"))
DAILY = ILLUSTRATIONS.pop("/")


def stops_for(route):
    stops = ILLUSTRATIONS.get(route, {})
    # A section has both a permanent link and a place in its full book.
    if route.startswith("/works/") and route.count("/") == 4:
        book, section = route.rstrip("/").rsplit("/", 1)
        stops = {k: v for k, v in ILLUSTRATIONS.get(book + "/", {}).items()
                 if k.partition(":")[0] == "s" + section}
    return {key: image(name) for key, name in stops.items()}


def daily_art():
    # Exact references only. A nearby scene can tell a different story.
    return {ref: [image(name), side] for ref, (name, side) in DAILY.items()}


def attribute(name, entries):
    value = escape(json.dumps(entries, separators=(",", ":")))
    return f' data-{name}="{value}"'


def scene(route, html=""):
    if route in ("/scripture/john/1/read/", "/paradise-lost/book-1/"):
        return ""
    parts = route.strip("/").split("/")
    section = parts[0]
    names = FRONTS.get(section, FRONTS["works"])
    # Stable crop and light on reload, including individual chapters of a work.
    seed = hashlib.sha256(route.encode()).digest()
    # Belief pages share the question URLs until timeline_page moves them.
    if section == "explore" and (parts[1:2] == ["churches"] or "/assets/beliefs.css" in html):
        names = "jerusalem council choir" if route in ("/explore/", "/explore/churches/") else "council choir conversation"
    elif section == "scripture" and len(parts) > 1:
        names = scripture(parts[1], parts[2] if len(parts) > 2 else "")
    elif len(parts) > 1 and section in ("topics", "works", "authors", "e", "explore"):
        rotate = section == "works" and len(parts) > 2
        for subject, related in (
            ("baptis|baptiz|lavacr", "font galilee first-light"),
            ("martyr|passion-of-perpetua|persecut", "watch rome first-light"),
            ("resurrect|pasch|[-/_]passion|-rise", "garden watch first-light"),
            ("eucharist|communion|thanksgiving|bread", "vineyard pastures choir"),
            ("pray|liturgy|oratione(?!s)|psalm|worship", "harp choir desert"),
            ("hermit|monk|monach|monast|anthony|fasting", "desert watch scriptorium"),
            ("sermon-on-the-mount|beatitudes", "mount galilee pastures"),
            ("incarnation|virgin-birth|jesus-born|[-/_]mary-", "bethlehem first-light jerusalem"),
            ("genesim|genesis|one-god-creator|make-world", "creation garden first-light"),
            ("matthew|four-gospels|apostolic-mission", "galilee mount jerusalem"),
            ("canon|scripture|bible|testament|lxx-", "translators scriptorium library"),
            ("heaven|judgment|millennium|after-death", "watch creation first-light"),
            ("letters|epistul|to-florus", "quill library scriptorium"),
            ("theses|dissertationes|controversias|contra-", "conversation library scriptorium"),
            ("alexandr|origen|athanasi", "alexandria desert scriptorium"),
            ("[-/_]rome[-/_]|roman(?!um)|justin|hippolyt", "rome conversation scriptorium"),
            ("council|bishop|synod|creed|heresy|schism", "council conversation font"),
        ):
            if re.search(subject, route):
                names = related
                break
        else:
            rotate = True
            if section == "topics":
                names = "conversation library council"
        # A single work can have thousands of sections. Vary its opening scene.
        if rotate:
            views = names.split()
            offset = seed[0] % len(views)
            names = " ".join(views[offset:] + views[:offset])
    stops = stops_for(route)
    extra = ""
    if route == "/":
        extra = attribute("daily-art", daily_art())
    if section == "paradise-lost":
        stops = dict(re.findall(r'<figure class="pl-scene-fig" id="(plate-\d+)"><img src="(/assets/paradise-lost/book-\d+/scene-[\w.-]+)"', html))
    if stops:
        extra = attribute("stops", stops)
    # A reader can linger at a passage. Only browse pages cycle on a timer.
    reading = len(parts) > 1 and section in ("works", "scripture", "shakespeare", "paradise-lost", "e")
    urls = [image(n) for n in names.split()[:1 if reading else None]]
    if stops:
        first = next(iter(stops))
        opening = first in {"v1", "l1", "plate-1"}
        if section == "works":
            # Some works open with a preface or use non-numeric section ids.
            if len(parts) > 2:
                start = "s" + parts[2]
            else:
                marker = re.search(r'<a class="vnum" id="([^"]+)"', html)
                start = marker[1] if marker else ""
            opening = first in (start, start + ":1")
        if opening:
            urls = [stops[first]]
    x = 15 + int.from_bytes(seed[1:5], 'big') * 70 / 2**32
    y = 20 + int.from_bytes(seed[5:9], 'big') * 60 / 2**32
    focus = f"--focus-x:{x:.4f}%;--focus-y:{y:.4f}%"
    if len(parts) > 1 and not stops:
        # Vary the frame even when a screen matches the painting's aspect ratio.
        focus += f";--framing:{1.04 + seed[9] * 0.10 / 255:.4f}"
    else:
        focus = "--focus-x:50%;--focus-y:50%"
    img = f'<img src="{urls[0]}" alt="" decoding="async" fetchpriority="high">'
    return (f'<div class="vp-art" style="{focus}" data-views="{" ".join(urls[1:])}"{extra}>'
            f'<div class="vp-view" aria-hidden="true">{img}</div>'
            f'<div class="vp-panorama" aria-hidden="true">{img}</div>'
            '<button type="button" class="vp-art-toggle" hidden aria-label="Pause artwork" title="Pause artwork">'
            '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
            '<path d="M6 5h4v14H6zm8 0h4v14h-4z"/><path d="M7 4v16l12-8z"/></svg></button></div>')
