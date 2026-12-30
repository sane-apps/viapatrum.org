#!/usr/bin/env python3
"""Reading calendar: one Bible reading and one fitting Church Fathers quote for every day of the year.

What it is, in one line: 366 dated rows, each with that day's chapters from the M'Cheyne one-year plan (1842,
public domain) and one quote cut WORD FOR WORD from a published Via Patrum work that cites a verse in those chapters.

    reading_calendar.py plan        check the plan table (data/reading-plan-mcheyne.json) against the BSB, verse by verse
    reading_calendar.py candidates  list, per day, the passages in the published works that cite that day's reading
    reading_calendar.py judge       ask a model to rank each day's candidates by fit (it returns ids only, never text)
    reading_calendar.py build       choose one quote per day (no repeats) and write data/reading-calendar.json
    reading_calendar.py keep        save the rankings and grades in use to data/reading-calendar-ranks.json (tracked)
    reading_calendar.py audit       second opinion on the chosen quotes: can each be understood alone? (letters only);
                                    build then passes over a quote graded C when the day has another. Run build, audit,
                                    build until audit finds nothing new.
    reading_calendar.py check       prove the calendar: every quote is in its cited section word for word, every
                                    reading opens in the BSB, no repeats. Exit 1 on any failure.
    reading_calendar.py publish     write the file the app and the home page read (dist/data/reading-calendar.json),
                                    after the same proof. A day whose source paragraph was re-edited since gets the
                                    next proven quote for that day, so a book revision never breaks the build.
    reading_calendar.py report      the 20-day fit spot-check sheet (every 18th day), as Markdown

The published works are read from the site build's app export (dist/app/v1, or --app DIR). Nothing here writes a
quote: text only ever comes out of a work file, by position.
"""
import argparse
import collections
import datetime
import gzip
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PLAN = DATA / "reading-plan-mcheyne.json"
CAL = DATA / "reading-calendar.json"
WORK = ROOT / "outputs" / "reading-calendar"
# The rankings and second-reader grades the published calendar was built from. They came from model calls, so they
# cannot be recomputed; `keep` writes them here and they are tracked in git. Files in WORK (untracked) win over them.
KEPT = DATA / "reading-calendar-ranks.json"
PLAN_NAME = "M’Cheyne plan"
LEAP_READINGS = ["Psalm 90"]          # 29 February is not in the 1842 plan; ours: "teach us to number our days"
LAST_FATHER_YEAR = 950                # the corpus also holds later writers (Milton, Wesley...); they are not Fathers
# Writers whose works the library holds but whose words do not go on the daily page: each was condemned by name by
# the ancient Church for his teaching on Christ or on grace, and is not read today as a spiritual teacher.
# (Origen, Didymus, Evagrius and Tertullian stay: the standard anthologies of the Fathers carry them.)
NOT_DAILY = {"julian-of-eclanum", "apollinaris-of-laodicea", "marcellus-of-ancyra", "theodore-of-heraclea", "philostorgius"}
BOOK_PUBLIC = {"Psalm": "Psalms"}     # the site's Scripture pages say /scripture/psalms/ (build_site.py BIBLE_PUBLIC)
BOOK_FIX = {"Psalms": "Psalm", "Song of Songs": "Song of Solomon"}
NT = {"Matthew", "Mark", "Luke", "John", "Acts", "Romans", "1 Corinthians", "2 Corinthians", "Galatians", "Ephesians",
      "Philippians", "Colossians", "1 Thessalonians", "2 Thessalonians", "1 Timothy", "2 Timothy", "Titus", "Philemon",
      "Hebrews", "James", "1 Peter", "2 Peter", "1 John", "2 John", "3 John", "Jude", "Revelation"}


# ---------- Bible ----------

def load_bsb():
    return json.load(gzip.open(DATA / "bibles" / "bsb.json.gz"))["books"]


def parse_reading(text, bsb):
    """'Genesis 9-10', 'Luke 1:1-38', 'Exodus 11:1-12:21' -> [(book, chapter, first verse, last verse), ...]."""
    many = re.fullmatch(r"((?:\d )?[A-Za-z ]+?) (\d+(?:, ?\d+)+)", text.strip())
    if many:                                         # "Jeremiah 36, 45": two separate chapters on one day
        return [seg for c in re.split(r", ?", many.group(2)) for seg in parse_reading("%s %s" % (many.group(1), c), bsb)]
    m = re.fullmatch(r"((?:\d )?[A-Za-z ]+?) (\d+)(?::(\d+))?(?:-(\d+)(?::(\d+))?)?", text.strip())
    if not m:
        raise ValueError("cannot read %r" % text)
    book = BOOK_FIX.get(m.group(1), m.group(1))
    if book not in bsb:
        raise ValueError("no such book in the BSB: %r" % book)
    c1, v1, x, y = int(m.group(2)), m.group(3), m.group(4), m.group(5)

    def last(ch):
        if str(ch) not in bsb[book]:
            raise ValueError("no chapter %s %s in the BSB" % (book, ch))
        return bsb[book][str(ch)][-1][0]

    if v1 is None:                                   # whole chapters: "Genesis 9" or "Genesis 9-10"
        c2 = int(x) if x else c1
        return [(book, c, 1, last(c)) for c in range(c1, c2 + 1)]
    v1 = int(v1)
    if y is None:                                    # "Luke 1:1-38"
        v2 = int(x)
        if not (1 <= v1 <= v2 <= last(c1)):
            raise ValueError("verses out of range in %r" % text)
        return [(book, c1, v1, v2)]
    c2, v2 = int(x), int(y)                          # "Exodus 11:1-12:21"
    if not (c2 > c1 and v1 <= last(c1) and v2 <= last(c2)):
        raise ValueError("verses out of range in %r" % text)
    return [(book, c1, v1, last(c1))] + [(book, c, 1, last(c)) for c in range(c1 + 1, c2)] + [(book, c2, 1, v2)]


def dates_of_year():
    """The 366 month-day keys in order, with the plan day (1-365) or None for 29 February."""
    out, n, d = [], 0, datetime.date(2024, 1, 1)
    while d.year == 2024:
        key = d.strftime("%m-%d")
        if key == "02-29":
            out.append((key, None))
        else:
            n += 1
            out.append((key, n))
        d += datetime.timedelta(days=1)
    return out


def load_plan(bsb):
    rows = json.loads(PLAN.read_text(encoding="utf-8"))["days"]
    if len(rows) != 365 or any(len(r) != 4 for r in rows):
        raise ValueError("the plan must have 365 days of 4 readings")
    return rows


def readings_for(key, day, plan):
    return LEAP_READINGS if day is None else plan[day - 1]


def cmd_plan(_):
    bsb = load_bsb()
    plan = load_plan(bsb)
    seen = collections.Counter()
    for row in plan:
        for r in row:
            for book, ch, v1, v2 in parse_reading(r, bsb):
                for v in range(v1, v2 + 1):
                    seen[(book, ch, v)] += 1
    bad = []
    total = 0
    for book, chapters in bsb.items():
        want = 2 if (book in NT or book == "Psalm") else 1
        for ch, verses in chapters.items():
            for v, _text in verses:
                total += 1
                if seen[(book, int(ch), v)] != want:
                    bad.append("%s %s:%s read %d times, expected %d" % (book, ch, v, seen[(book, int(ch), v)], want))
    extra = [k for k in seen if str(k[1]) not in bsb[k[0]]]
    print("plan: 365 days, %d readings; BSB verses checked: %d; Old Testament once, New Testament and Psalms twice" % (
        sum(len(r) for r in plan), total))
    print("verses read the wrong number of times: %d%s" % (len(bad), "" if not bad else " e.g. " + "; ".join(bad[:8])))
    print("readings outside the BSB: %d" % len(extra))
    return 1 if bad or extra else 0


# ---------- the published works ----------

REF = re.compile(r"((?:\d )?[A-Za-z ]+?) (\d+)(?::(.+))?$")


def parse_label(label):
    """'Psalm 45:17', 'Romans 8:28–30', 'John 3:5,8' -> (book, chapter, [verses]) ; chapter-only -> verses None."""
    m = REF.match(label.strip())
    if not m:
        return None
    book, ch, vs = m.group(1), int(m.group(2)), m.group(3)
    if vs is None:
        return book, ch, None
    verses = []
    for part in re.split(r",\s*", vs):
        nums = re.findall(r"\d+", part.split(":")[0] if ":" in part and "–" not in part else part)
        if "–" in part or "-" in part:
            a = re.match(r"\s*(\d+)\s*[–-]\s*(\d+)(?::(\d+))?", part)
            if a and not a.group(3):
                lo, hi = int(a.group(1)), int(a.group(2))
                verses.extend(range(lo, min(hi, lo + 60) + 1))
                continue
            if a:                                     # "5:20–6:2": keep the start verse
                verses.append(int(a.group(1)))
                continue
        if nums:
            verses.append(int(nums[0]))
    return (book, ch, verses) if verses else None


def sentences(t, spans):
    """Start offsets of sentences in t. A bracketed reference right after a full stop stays with that sentence."""
    starts = [0]
    for m in re.finditer(r"[.!?]['\"”’)\]]*\s+", t):
        i = m.end()
        if i >= len(t):
            break
        if t[i] == "(" and any(s == i + 1 for s, _e in spans):   # "...generation.' (Psalm 45:17) For he who"
            depth, j = 0, i
            while j < len(t):
                depth += t[j] == "("
                depth -= t[j] == ")"
                j += 1
                if depth == 0:
                    break
            while j < len(t) and t[j] in " ;,":
                j += 1
            i = j
            if i >= len(t):
                break
        if re.match(r"['\"“‘(\[]?[A-Z]", t[i:i + 2]) and t[max(0, m.start() - 3):m.start() + 1] not in ("cf.", " St.", " vs."):
            if i > starts[-1]:
                starts.append(i)
    return starts


def display(q, t, start, spans):
    """The quote as shown: the bracketed Bible references the site adds inside the text are left out.
    q is t[start:start+len(q)]; spans are the reference label positions in t."""
    cut = []
    for s, e in spans:
        if s - 1 < start or e >= start + len(q) or t[s - 1] != "(":
            continue
        depth, j = 0, s - 1
        while j < len(t):
            depth += t[j] == "("
            depth -= t[j] == ")"
            j += 1
            if depth == 0:
                break
        if j <= start + len(q):
            a = s - 1
            while a > start and t[a - 1] == " ":
                a -= 1
            cut.append((a - start, j - start))
    out, at = "", 0
    for a, b in sorted(cut):
        if a < at:
            continue
        out += q[at:a]
        at = b
    out += q[at:]
    return re.sub(r"\s{2,}", " ", out).strip()


DANGLING = re.compile(r"^(For|But|And|Therefore|Hence|So|Now|Thus|Moreover|Again|Then|Yet|Or|Nor|Wherefore|Accordingly|"
                      r"This|These|That|Those|It|They|He|She|Which|Whence|Here|There|Such|Likewise|Also|Besides)\b")


def corpus(app):
    cat = json.loads((app / "catalog.json").read_text(encoding="utf-8"))
    authors = {a["slug"]: a for a in cat["authors"]}
    for w in cat["works"]:
        a = authors.get(w["author"])
        if not a or not (0 < a["year"] <= LAST_FATHER_YEAR):
            continue
        f = app / "works" / (w["slug"] + ".json")
        if not f.exists():
            continue
        for sec in json.loads(f.read_text(encoding="utf-8"))["sections"]:
            for pi, p in enumerate(sec["p"]):
                if p.get("r"):
                    yield w, a, sec, pi, p


def windows(p):
    """Candidate quotes from one paragraph: (start, text, label, display, number of references inside)."""
    t = p["t"]
    spans = [(r[0], r[1]) for r in p["r"]]
    st = sentences(t, spans) + [len(t)]
    out = []
    for r in p["r"]:
        k = max(i for i in range(len(st) - 1) if st[i] <= r[0])
        best = None
        for a, b in ((k, k + 1), (k, k + 2), (k - 1, k + 1), (k, k + 3), (k - 1, k + 2)):
            if a < 0 or b > len(st) - 1:
                continue
            q = t[st[a]:st[b]].strip()
            start = t.index(q, st[a])
            d = display(q, t, start, spans)
            if not (130 <= len(d) <= 440):
                continue
            inside = sum(1 for s, e in spans if start <= s and e <= start + len(q))
            score = 100 - abs(len(d) - 250) / 4 - 22 * max(0, inside - 1)
            score -= 0 if re.match(r"['\"“‘]?[A-Z]", d) else 25
            score -= 12 if DANGLING.match(d.lstrip("'\"“‘")) else 0
            score -= 0 if re.search(r"[.!?]['\"”’)]*$", d) else 25
            score -= 30 if re.search(r"[\[\]…§]|\d{3,}", d) else 0
            score -= 8 if "(" in d else 0
            if best is None or score > best[0]:
                best = (score, start, q, d, inside)
        if best:
            out.append((best[0], best[1], best[2], r[2], best[3], best[4]))
    return out


def candidates(app, bsb, plan, top):
    """Per date key: up to `top` passages that cite a verse of the day's reading, best first by rule."""
    by_chapter = collections.defaultdict(list)       # (book, chapter) -> [(date key, v1, v2)]
    days = dates_of_year()
    for key, day in days:
        for r in readings_for(key, day, plan):
            for book, ch, v1, v2 in parse_reading(r, bsb):
                by_chapter[(book, ch)].append((key, v1, v2))
    cands = collections.defaultdict(list)
    n = 0
    for w, a, sec, pi, p in corpus(app):
        if a["slug"] in NOT_DAILY:
            continue
        for score, start, q, label, d, inside in windows(p):
            if not_fit_to_print(d):
                continue
            ref = parse_label(label)
            if not ref or (ref[0], ref[1]) not in by_chapter or ref[0] not in bsb:
                continue
            book, ch, verses = ref
            if verses and any(v not in {x[0] for x in bsb[book][str(ch)]} for v in verses[:1]):
                continue                              # the label names a verse the BSB chapter does not have
            for key, v1, v2 in by_chapter[(book, ch)]:
                if verses is not None and not any(v1 <= v <= v2 for v in verses):
                    continue
                n += 1
                cands[key].append({
                    "id": "%s|%s|%d|%d" % (w["slug"], sec["id"], pi, start), "score": round(score + (12 if verses else 0), 1),
                    "work": w["slug"], "section": sec["id"], "para": pi, "start": start, "q": q, "qd": d, "label": label,
                    "author": a["name"], "author_slug": a["slug"], "year": a["year"], "dates": a.get("dates") or "", "title": w["title"], "n": sec.get("n") or sec["id"],
                })
    out = {}
    for key, _day in days:
        rows = sorted(cands[key], key=lambda c: -c["score"])
        keep, per_work, per_author, texts = [], collections.Counter(), collections.Counter(), set()
        for c in rows:
            if per_work[c["work"]] >= 2 or per_author[c["author_slug"]] >= 3 or c["qd"] in texts:
                continue
            keep.append(c)
            per_work[c["work"]] += 1
            per_author[c["author_slug"]] += 1
            texts.add(c["qd"])
            if len(keep) == top:
                break
        out[key] = keep
    return out, n


def cmd_candidates(args):
    bsb = load_bsb()
    out, n = candidates(pathlib.Path(args.app), bsb, load_plan(bsb), args.top)
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "candidates.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    sizes = sorted(len(v) for v in out.values())
    print("candidate passages matched to days: %d; kept up to %d a day" % (n, args.top))
    print("days with no candidate: %d; fewest: %d; median: %d" % (sum(1 for s in sizes if s == 0), sizes[0], sizes[len(sizes) // 2]))
    return 0


# ---------- judge (ids only) ----------

JUDGE = """You are helping build a daily page for a Christian Bible-reading app. For each day below you get the
day's Bible reading and numbered passages from the Church Fathers. Each passage cites a verse from that day's reading
(shown with it). For EACH day, rank the THREE passages that best fit the reading. A good pick: speaks directly about
the cited verse or its plain meaning; is complete and understandable when read alone, with no missing context; is
devout and worth reading; is the Father's own thought, not only a string of Bible quotations. Reject a passage that
is cut off, obscure, mere name-calling against opponents, or that does not really speak about its cited verse.
Reply with JSON only, one key per day, exactly in this shape:
{{"01-01": {{"rank": [numbers, best first, up to 3], "fit": "strong" or "ok" or "weak"}}, ...}}
"fit" grades your first pick. If no passage of a day is fit to print, give that day {{"rank": [], "fit": "weak"}}.

{days}"""


def cmd_judge(args):
    """Ranks candidates by number only; no model text ever reaches the calendar. Several days go in one call
    because the Gemini key is capped at 50 calls a day by the provider guard."""
    sys.path.insert(0, args.plan_calls)
    import plan_calls  # noqa: E402  (the house router: budgets, provider guard)
    bsb = load_bsb()
    plan = load_plan(bsb)
    cands = json.loads((WORK / "candidates.json").read_text(encoding="utf-8"))
    part, parts = (int(x) for x in args.part.split("/"))
    out_f = WORK / ("judged-%d.json" % part)
    judged = json.loads(out_f.read_text(encoding="utf-8")) if out_f.exists() else {}
    skip = set(args.skip.split(","))
    todo = [(k, d) for k, d in dates_of_year() if k not in judged and cands.get(k) and k not in skip]

    def block(key, day):
        items = []
        for i, c in enumerate(cands[key], 1):
            book, ch, verses = parse_label(c["label"])
            verse = " ".join(t for v, t in bsb[book][str(ch)] if v in verses[:3]) if verses else ""
            items.append("%d. [%s, %s] cites %s%s\n   %s" % (i, c["author"], c["title"], c["label"], (": " + verse) if verse else "", c["qd"]))
        return "=== Day %s. Reading: %s\n%s" % (key, "; ".join(readings_for(key, day, plan)), "\n".join(items))

    def prompt(group):
        return [{"role": "user", "content": JUDGE.format(days="\n\n".join(block(k, d) for k, d in group))}]

    # The house content screen refuses some inputs before they are sent (a few Bible passages read to it like harm to
    # children). Ask it first and group the days so that no call is refused; a day it refuses alone is left for a reader.
    groups, cur, held = [], [], []
    for item in todo:
        if plan_calls.will_not_send(args.model, prompt([item])):
            held.append(item[0])
        elif len(cur) < args.batch and not plan_calls.will_not_send(args.model, prompt(cur + [item])):
            cur.append(item)
        else:
            if cur:
                groups.append(cur)
            cur = [item]
    if cur:
        groups.append(cur)
    print("to rank: %d days in %d calls; held back by the content screen: %s" % (len(todo) - len(held), len(groups), ", ".join(held) or "none"), flush=True)
    groups = [g for i, g in enumerate(groups) if i % parts == part]
    if args.dry:
        return 0
    calls = 0
    for group in groups:
        if args.limit and calls >= args.limit:
            break
        calls += 1
        r = plan_calls.chat(args.model, prompt(group), max_tokens=24000, direct=True)  # the default 8192 cut two replies off: the model's reasoning counts against it
        text = r.get("content") or ""
        m = re.search(r"\{.*\}", text, re.S)
        try:
            ans = json.loads(m.group(0)) if m else None
        except ValueError:
            ans = None
        if not isinstance(ans, dict):
            print(group[0][0], "no usable answer:", (r.get("error") or text)[:200], flush=True)
            continue
        got = 0
        for key, _day in group:
            a = ans.get(key)
            if not isinstance(a, dict) or not isinstance(a.get("rank"), list):
                continue
            ranks = [int(x) for x in a["rank"] if str(x).isdigit() and 1 <= int(x) <= len(cands[key])]
            judged[key] = {"rank": [cands[key][i - 1]["id"] for i in ranks], "fit": a.get("fit") if a.get("fit") in ("strong", "ok", "weak") else "ok"}
            got += 1
        out_f.write_text(json.dumps(judged, ensure_ascii=False), encoding="utf-8")
        print("%s..%s: %d of %d days ranked (%s s)" % (group[0][0], group[-1][0], got, len(group), r.get("ms", 0) // 1000), flush=True)
    print("part %s done: %d days ranked in this part" % (args.part, len(judged)))
    return 0


# ---------- build and check ----------

def verse_text(bsb, label):
    """Every BSB verse the label names, whole. None for a chapter-only label or a range the BSB does not have."""
    book, ch, verses = parse_label(label)
    if not verses:
        return None
    if re.search(r":\d+\s*[–-]\s*[\d:]+$", label) and "," not in label:   # one range, which may run into the next chapter
        try:
            segs = parse_reading(re.sub(r"\s*[–-]\s*", "-", label), bsb)
        except ValueError:
            return None
        got = [t for b, c, v1, v2 in segs for v, t in bsb[b][str(c)] if v1 <= v <= v2]
    else:
        got = [t for v, t in bsb[book][str(ch)] if v in verses]
    return " ".join(got) or None


def kept(part):
    return json.loads(KEPT.read_text(encoding="utf-8")).get(part, {}) if KEPT.exists() else {}


def load_judged():
    judged = kept("judged")
    for f in sorted(WORK.glob("judged-*.json")):
        judged.update(json.loads(f.read_text(encoding="utf-8")))
    return judged


QUOTED = re.compile(r"\u201c[^\u201d]*\u201d|\"[^\"]*\"|\u2018[^\u2019]{12,}?\u2019(?![A-Za-z])|(?<![A-Za-z])'[^']{12,}?'(?![A-Za-z])")


# "In this way, ...", "Of these, it is said ...", "Through this too, ...": the reader cannot know what is meant.
POINTS_OUTSIDE = re.compile(r"^[\"'\u201c\u2018]?(Of|About|Concerning|From|In|By|For|To|With|On|After|Before|Because of|Through) "
                            r"(these|this|those|that|which|whom|them|him|it)\b[^.]{0,12},", re.I)
TRAILS_OFF = re.compile(r"and the following until|and what follows|and the rest[.:,]|and so on[.:,]|\betc\.", re.I)


def not_fit_to_print(text):
    """Why a passage cannot stand alone on the daily page, or None. Plain rules, applied to every pick."""
    if re.search(r"Gapped|\.\.\.|\u2026|[\u00ab\u00bb\[\]]", text):
        return "it has a gap or an editor's mark"
    if text.count('"') % 2:
        return "a quotation in it is cut in half"
    first_open = re.search(r"[\u201c\u2018]", text)
    first_close = re.search(r"\u201d|\u2019(?=[\s.,;:!?)]|$)(?<![a-z]s\u2019)", text)
    if first_close and (not first_open or first_close.start() < first_open.start()):
        return "it starts inside a quotation"
    if text.count("\u201c") != text.count("\u201d"):
        return "a quotation in it is cut in half"
    if POINTS_OUTSIDE.search(text):
        return "it opens by pointing at something outside the passage"
    if TRAILS_OFF.search(text):
        return "it trails off into the rest of a Bible text"
    inside = sum(len(m.group(0)) for m in QUOTED.finditer(text))
    if inside > 0.72 * len(text):
        return "it is nearly all a Bible quotation, not the Father's own words"
    return None


def make_row(key, day, pick, plan, bsb, fit=None):
    book, ch, _v = parse_label(pick["label"])
    rd = []
    for r in readings_for(key, day, plan):
        seg = parse_reading(r, bsb)
        rd.append({"ref": r, "book": seg[0][0], "chapter": seg[0][1]})
    return {
        "date": key, "day": day, "readings": rd, "id": pick["id"],
        "q": pick["q"], "qd": pick["qd"], "a": pick["author"], "d": pick.get("dates") or "",
        "c": "%s \u00a7%s" % (pick["title"], pick["n"]),
        "work": pick["work"], "section": pick["section"], "para": pick["para"],
        "sr": pick["label"], "sch": "%s %d" % (book, ch), "sv": verse_text(bsb, pick["label"]), "fit": fit,
    }


AUDIT = """Each numbered passage below is a quotation from a Church Father. It will be printed alone, with no other
context, on a daily page under the Bible verse it cites. Grade each with one letter:
A = a reader can understand it alone, and it plainly speaks about the verse or its teaching;
B = a reader can understand it alone, but it is only loosely tied to the verse;
C = NOT fit to print alone: it opens by pointing at something outside the passage (an "it", "this", "these things" or
    "he" with no clue what or who is meant), or it breaks off or changes subject at the end, or the English is garbled,
    or it is mainly an attack on opponents.
Be strict about C. Reply with JSON only, one key per number: {{"1": "A", "2": "C", ...}}

{items}"""


def load_audit():
    f = WORK / "audited.json"
    audited = kept("audited")
    audited.update(json.loads(f.read_text(encoding="utf-8")) if f.exists() else {})
    return audited


def cmd_keep(_):
    """Write the rankings and grades in use to the tracked file, so the calendar can be rebuilt from a fresh checkout."""
    out = {"about": "Fit rankings (three best passages a day) and second-reader grades (A, B, C) behind "
                    "data/reading-calendar.json. Made by model calls and, where a day says so, by reading. "
                    "Rebuild: reading_calendar.py candidates, then build.",
           "judged": load_judged(), "audited": load_audit()}
    KEPT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("kept %d ranked days and %d grades in %s" % (len(out["judged"]), len(out["audited"]), KEPT.name))
    return 0


def cmd_audit(args):
    sys.path.insert(0, args.plan_calls)
    import plan_calls  # noqa: E402
    rows = json.loads(CAL.read_text(encoding="utf-8"))["days"]
    audited = load_audit()
    todo = [r for r in rows if r["id"] not in audited]
    for at in range(0, len(todo), args.batch):
        group = todo[at:at + args.batch]
        items = "\n\n".join("%d. Verse: %s%s\n   Passage (%s): %s" % (i, r["sr"], (" \u2014 " + r["sv"]) if r["sv"] else "", r["a"], r["qd"])
                             for i, r in enumerate(group, 1))
        msg = [{"role": "user", "content": AUDIT.format(items=items)}]
        if plan_calls.will_not_send(args.audit_model, msg):
            print(group[0]["date"], "held back by the content screen; left ungraded", flush=True)
            continue
        r = plan_calls.chat(args.audit_model, msg, max_tokens=2000)
        m = re.search(r"\{.*\}", r.get("content") or "", re.S)
        try:
            ans = json.loads(m.group(0)) if m else {}
        except ValueError:
            ans = {}
        got = 0
        for i, row in enumerate(group, 1):
            g = str(ans.get(str(i), "")).strip().upper()[:1]
            if g in ("A", "B", "C"):
                audited[row["id"]] = g
                got += 1
        (WORK / "audited.json").write_text(json.dumps(audited, ensure_ascii=False), encoding="utf-8")
        print("%s..%s: %d of %d graded (%s)" % (group[0]["date"], group[-1]["date"], got, len(group), (r.get("error") or "ok")[:80]), flush=True)
    now = collections.Counter(audited.get(r["id"], "?") for r in rows)
    print("audit of the %d chosen quotes: %s; graded C: %s" % (len(rows), dict(now), ", ".join(r["date"] for r in rows if audited.get(r["id"]) == "C") or "none"))
    return 0


def pick_order(pool, rank, audited):
    """The order a day's passages are tried in, as (passages, most per book, most per writer) steps.
    Fit first: a passage the ranking chose beats variety, up to a generous share for one book or one writer. Then the
    rule order under tighter shares (so no writer crowds the year), then whatever is left. A passage the second
    reader graded C (cannot be understood alone) is tried only when the day has nothing else."""
    byid = {c["id"]: c for c in pool}
    last_resort = [c for c in pool if audited.get(c["id"]) == "C"]
    ranked_c = [byid[i] for i in rank if i in byid and byid[i] not in last_resort]
    rule_c = [c for c in pool if c not in ranked_c and c not in last_resort]
    return ((ranked_c, 10, 70), (rule_c, 3, 45), (ranked_c, 99, 999), (rule_c, 6, 80), (rule_c, 99, 999), (last_resort, 99, 999))


def cmd_build(_):
    bsb = load_bsb()
    plan = load_plan(bsb)
    cands = json.loads((WORK / "candidates.json").read_text(encoding="utf-8"))
    judged = load_judged()
    audited = load_audit()
    used_para, used_text, per_work, per_author = set(), set(), collections.Counter(), collections.Counter()
    rows, how = [], collections.Counter()
    for key, day in dates_of_year():
        pool = [c for c in cands.get(key, []) if c["author_slug"] not in NOT_DAILY and not not_fit_to_print(c["qd"])]
        pick = None
        for group, limit_work, limit_author in pick_order(pool, judged.get(key, {}).get("rank", []), audited):
            for c in group:
                if (c["work"], c["section"], c["para"]) in used_para or c["qd"] in used_text:
                    continue
                if per_work[c["work"]] >= limit_work or per_author[c["author_slug"]] >= limit_author:
                    continue
                pick = c
                break
            if pick:
                break
        if not pick:
            raise SystemExit("no quote left for %s" % key)
        ranked = judged.get(key, {}).get("rank", [])
        how["model pick %d" % (ranked.index(pick["id"]) + 1) if pick["id"] in ranked else "rule pick"] += 1
        used_para.add((pick["work"], pick["section"], pick["para"]))
        used_text.add(pick["qd"])
        per_work[pick["work"]] += 1
        per_author[pick["author_slug"]] += 1
        rows.append(make_row(key, day, pick, plan, bsb, judged.get(key, {}).get("fit") if pick["id"] in ranked[:1] else None))
    CAL.write_text(json.dumps({"plan": PLAN_NAME, "plan_days": 365, "bible": "BSB", "days": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote %s: %d days; %s" % (CAL.name, len(rows), dict(how)))
    print("writers used: %d; most used: %s" % (len(per_author), per_author.most_common(6)))
    return 0


def refresh_citations(app, rows):
    """Name each row's section as the site numbers it now. Section ids are stable but their numbers follow the reading
    order, so a renumbered work must not cost a day its chosen quote. A row whose quote has changed is left alone."""
    titles = {w["slug"]: w["title"] for w in json.loads((app / "catalog.json").read_text(encoding="utf-8"))["works"]}
    out, bodies = [], {}
    for r in rows:
        if r["work"] in titles and r["work"] not in bodies:
            bodies[r["work"]] = {s["id"]: s for s in json.loads((app / "works" / (r["work"] + ".json")).read_text(encoding="utf-8"))["sections"]}
        sec = bodies.get(r["work"], {}).get(r["section"])
        if sec and r["para"] < len(sec["p"]) and r["q"] in sec["p"][r["para"]]["t"]:
            r = dict(r, c="%s §%s" % (titles[r["work"]], sec.get("n") or sec["id"]))
        out.append(r)
    return out


def check(app, rows=None):
    """All problems found in the calendar, as a list of plain sentences, each starting with its date (empty = proven)."""
    bsb = load_bsb()
    plan = load_plan(bsb)
    if rows is None:
        rows = json.loads(CAL.read_text(encoding="utf-8"))["days"]
    cat = json.loads((app / "catalog.json").read_text(encoding="utf-8"))
    authors = {a["slug"]: a for a in cat["authors"]}
    works = {w["slug"]: w for w in cat["works"]}
    bad = []
    want = dates_of_year()
    if [r["date"] for r in rows] != [k for k, _ in want]:
        bad.append("the dates are not the 366 days of a year, in order")
    seen_q, seen_p, bodies = {}, {}, {}
    for r, (key, day) in zip(rows, want):
        tag = r["date"]
        if r["day"] != day:
            bad.append("%s: plan day %r, expected %r" % (tag, r["day"], day))
        exp = readings_for(key, day, plan)
        if [x["ref"] for x in r["readings"]] != exp:
            bad.append("%s: readings differ from the plan" % tag)
        covered = set()
        for x in r["readings"]:
            try:
                seg = parse_reading(x["ref"], bsb)
            except ValueError as e:
                bad.append("%s: %s" % (tag, e))
                continue
            if (x["book"], x["chapter"]) != (seg[0][0], seg[0][1]):
                bad.append("%s: %s does not open at %s %s" % (tag, x["ref"], x["book"], x["chapter"]))
            for book, ch, v1, v2 in seg:
                covered.update((book, ch, v) for v in range(v1, v2 + 1))
        w = works.get(r["work"])
        if not w:
            bad.append("%s: work %s is not published" % (tag, r["work"]))
            continue
        a = authors[w["author"]]
        if a["slug"] in NOT_DAILY:
            bad.append("%s: %s is on the list of writers kept off the daily page" % (tag, a["name"]))
        if a["name"] != r["a"] or (a.get("dates") or "") != r["d"] or not (0 < a["year"] <= LAST_FATHER_YEAR):
            bad.append("%s: writer %r or dates do not match the catalogue, or the writer is later than %d" % (tag, r["a"], LAST_FATHER_YEAR))
        if r["work"] not in bodies:
            bodies[r["work"]] = {s["id"]: s for s in json.loads((app / "works" / (r["work"] + ".json")).read_text(encoding="utf-8"))["sections"]}
        sec = bodies[r["work"]].get(r["section"])
        if not sec or r["para"] >= len(sec["p"]):
            bad.append("%s: section %s / paragraph %s is not in %s" % (tag, r["section"], r["para"], r["work"]))
            continue
        p = sec["p"][r["para"]]
        at = p["t"].find(r["q"])
        if at < 0:
            bad.append("%s: the quote is NOT word for word in %s §%s" % (tag, r["work"], r["section"]))
            continue
        if r["c"] != "%s §%s" % (w["title"], sec.get("n") or sec["id"]):
            bad.append("%s: citation %r does not name the work and section" % (tag, r["c"]))
        spans = [(x[0], x[1]) for x in p.get("r") or []]
        if display(r["q"], p["t"], at, spans) != r["qd"]:
            bad.append("%s: the shown form is not the quote minus its bracketed references" % tag)
        inside = [x[2] for x in p.get("r") or [] if at <= x[0] and x[1] <= at + len(r["q"])]
        if r["sr"] not in inside:
            bad.append("%s: %s is not cited inside the quote" % (tag, r["sr"]))
        ref = parse_label(r["sr"])
        if not ref or ref[0] not in bsb or str(ref[1]) not in bsb[ref[0]]:
            bad.append("%s: %s does not open in the BSB" % (tag, r["sr"]))
        else:
            verses = ref[2] or [v for (b, c, v) in covered if (b, c) == (ref[0], ref[1])]
            if not any((ref[0], ref[1], v) in covered for v in verses):
                bad.append("%s: %s is not in the day's reading" % (tag, r["sr"]))
            if r["sv"] != verse_text(bsb, r["sr"]):
                bad.append("%s: the verse text is not the BSB text of %s" % (tag, r["sr"]))
            if r["sch"] != "%s %d" % (ref[0], ref[1]):
                bad.append("%s: chapter link %r is wrong" % (tag, r["sch"]))
        why = not_fit_to_print(r["qd"])
        if why:
            bad.append("%s: the quote cannot stand alone: %s" % (tag, why))
        if r["qd"] in seen_q:
            bad.append("%s: same quote as %s" % (tag, seen_q[r["qd"]]))
        seen_q[r["qd"]] = tag
        k = (r["work"], r["section"], r["para"])
        if k in seen_p:
            bad.append("%s: same paragraph as %s" % (tag, seen_p[k]))
        seen_p[k] = tag
    return rows, bad


def cmd_check(args):
    rows, bad = check(pathlib.Path(args.app))
    print("calendar days: %d; quotes found word for word in their cited section: %d; problems: %d" % (
        len(rows), len(rows) - sum(1 for b in bad if "word for word" in b), len(bad)))
    for b in bad[:40]:
        print("  FAIL", b)
    return 1 if bad or len(rows) != 366 else 0


PUBLIC = ("date", "day", "readings", "a", "d", "c", "work", "section", "sr", "sch", "sv")


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def chapter_href(dist, book, chapter, verse=None):
    """The site's Scripture page for a chapter, only if this build wrote it."""
    path = "scripture/%s/%d" % (_slug(BOOK_PUBLIC.get(book, book)), chapter)
    page = dist / path / "index.html"
    if not page.exists():
        return None
    if verse and ('id="v%d"' % verse) in page.read_text(encoding="utf-8"):
        return "/%s/#v%d" % (path, verse)
    return "/%s/" % path


def section_href(dist, work, section, para=0):
    """Link to the quoted paragraph in the right volume, keeping the section as a fallback."""
    base = dist / "works" / work
    anchor = f"s{section}"
    paragraph = f"p{section}:{para + 1}"
    for page in [base / "index.html"] + sorted(base.glob("*/index.html")):
        if not page.exists():
            continue
        html = page.read_text(encoding="utf-8")
        if f'id="{anchor}"' in html:
            target = paragraph if para and f'id="{paragraph}"' in html else anchor
            return f"/{page.parent.relative_to(dist).as_posix()}/#{target}"
    return "/works/%s/" % work if (base / "index.html").exists() else None


def publish(dist, quiet=False):
    """Write dist/data/reading-calendar.json from data/reading-calendar.json, proven against this build's own text.
    Returns (days, healed). Raises SystemExit only if a day has no provable quote at all."""
    dist = pathlib.Path(dist)
    app = dist / "app" / "v1"
    src = json.loads(CAL.read_text(encoding="utf-8"))
    rows, bad = check(app, refresh_citations(app, src["days"]))
    healed = sorted({b.split(":")[0] for b in bad if re.match(r"\d\d-\d\d:", b)})
    if bad and not healed:
        raise SystemExit("BLOCKED: reading calendar: " + bad[0])
    if healed:
        bsb = load_bsb()
        plan = load_plan(bsb)
        cands, _n = candidates(app, bsb, plan, 12)
        days = dict(dates_of_year())
        keep = [r for r in rows if r["date"] not in healed]
        used_p = {(r["work"], r["section"], r["para"]) for r in keep}
        used_q = {r["qd"] for r in keep}
        fresh = {}
        for key in healed:
            pick = next((c for c in cands.get(key, []) if c["author_slug"] not in NOT_DAILY and not not_fit_to_print(c["qd"])
                         and (c["work"], c["section"], c["para"]) not in used_p and c["qd"] not in used_q), None)
            if not pick:
                raise SystemExit("BLOCKED: reading calendar: no provable quote left for %s" % key)
            used_p.add((pick["work"], pick["section"], pick["para"]))
            used_q.add(pick["qd"])
            fresh[key] = make_row(key, days[key], pick, plan, bsb)
        rows = [fresh.get(r["date"], r) for r in rows]
        _rows, still = check(app, rows)
        if still:
            raise SystemExit("BLOCKED: reading calendar: " + still[0])
    days_out = []
    for r in rows:
        d = dict({k: r[k] for k in PUBLIC}, q=r["qd"])
        d["readings"] = [dict(x, **({"h": h} if h else {})) for x in r["readings"] for h in [chapter_href(dist, x["book"], x["chapter"])]]
        rh = section_href(dist, r["work"], r["section"], r["para"])
        ref = parse_label(r["sr"])
        sh = chapter_href(dist, ref[0], ref[1], ref[2][0] if ref[2] else None)
        if rh:
            d["rh"] = rh
        if sh:
            d["sh"] = sh
        days_out.append(d)
    out = {"plan": src["plan"], "plan_days": src["plan_days"], "bible": src["bible"], "days": days_out}
    (dist / "data").mkdir(parents=True, exist_ok=True)
    (dist / "data" / "reading-calendar.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if not quiet:
        print("reading calendar: %d days published, every quote word for word in its cited section%s" % (
            len(rows), "" if not healed else "; %d day(s) re-picked because their source text changed: %s (run reading_calendar.py build to save)" % (len(healed), ", ".join(healed))), flush=True)
    return len(rows), healed


def cmd_publish(args):
    publish(pathlib.Path(args.app).parent.parent)
    return 0


def how_chosen(row, judged, audited):
    """One plain line: where this day's pick came from and what the second reader said of it."""
    j = judged.get(row["date"], {})
    rank = j.get("rank", [])
    if row.get("id") in rank:
        n = rank.index(row["id"]) + 1
        first = "ranked %s of the day\u2019s candidates for fit%s" % (
            {1: "first", 2: "second", 3: "third"}.get(n, "number %d" % n), " by Claude, by reading" if j.get("by") else " by the ranking model")
    else:
        first = "next in rule order (no ranked passage was left for this day)"
    second = {"A": "clear alone and plainly about the verse", "B": "clear alone, loosely tied to the verse",
              "C": "not clear alone (kept only because the day had nothing else)"}.get(audited.get(row.get("id")), "not graded")
    return "%s; second reader: %s" % (first, second)


def cmd_report(args):
    """Every 18th day from 9 January: the reading, the cited verse in the BSB, and the quote, for a human read."""
    rows = json.loads(CAL.read_text(encoding="utf-8"))["days"]
    judged = load_judged()
    audited = load_audit()
    names = "January February March April May June July August September October November December".split()
    out = []
    for r in rows[8::18][:20]:
        m, d = r["date"].split("-")
        out.append("### %d %s%s\n\n- Reading: %s\n- Verse cited: **%s** (BSB): %s\n- Quote: \u201c%s\u201d\n- From: %s, %s (%s)\n- How it was chosen: %s\n- Fit (read by Claude): \n" % (
            int(d), names[int(m) - 1], "" if r["day"] is None else " \u00b7 plan day %d" % r["day"],
            "; ".join(x["ref"] for x in r["readings"]), r["sr"], r["sv"] or "(whole chapter)", r["qd"], r["a"], r["c"], r["d"],
            how_chosen(r, judged, audited)))
    print("\n".join(out))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["plan", "candidates", "judge", "build", "audit", "keep", "check", "publish", "report"])
    ap.add_argument("--app", default=str(ROOT / "dist" / "app" / "v1"), help="the site build's app export folder")
    ap.add_argument("--top", type=int, default=12, help="candidates: passages kept per day")
    ap.add_argument("--limit", type=int, default=0, help="judge: stop after this many model calls")
    ap.add_argument("--batch", type=int, default=10, help="judge: days per model call")
    ap.add_argument("--dry", action="store_true", help="judge: only say how the days would be grouped; send nothing")
    ap.add_argument("--skip", default="", help="judge: date keys to leave out, comma-separated")
    ap.add_argument("--part", default="0/1", help="judge only every n-th day: 'i/n' (several can run side by side)")
    ap.add_argument("--model", default="gemini-api/gemini-3.8-flash")
    ap.add_argument("--audit-model", default="local/gemma4:26b", help="audit: the second reader (a free local model)")
    ap.add_argument("--plan-calls", default=str(pathlib.Path.home() / "SaneApps/clients/translations/scripts"))
    args = ap.parse_args()
    return {"plan": cmd_plan, "candidates": cmd_candidates, "judge": cmd_judge, "build": cmd_build, "audit": cmd_audit, "keep": cmd_keep, "check": cmd_check,
            "publish": cmd_publish, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
