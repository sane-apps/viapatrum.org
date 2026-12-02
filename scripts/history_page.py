"""Did Christ die for all? A history of the question (/history/christ-died-for-all/).

Owner approved 2026-10-27 (preview first; going live needs his own yes).
Built from the draft at /workspace/viapatrum/christ-died-for-all-history-DRAFT-2026-10-27.md.

Rules kept here:
* A quotation is shown only if the draft marks it VERIFIED (exact match to a
  public-domain text, or matched to a scanned page). The nine quotations the
  draft marks as needing verification are not in data/history/*.json at all.
  Where a whole topic depends on them, the page says "Under review" instead.
* On 2026-12-02 the owner chose to publish the Saumur and Formula Consensus
  quotations (Cameron, Amyraut, canons 13 and 16) with their qualifications,
  on the strength of the follow-up verification pass of 2026-12-01:
  Cameron's own sufficient/efficient gloss, the Synod of Alençon's ban on
  "equally", and the Formula's "impossible condition" all print with the
  quotations. Daillé's own passage and Beza's Montbéliard wording remain
  unquoted, and the claim that Beza's 1558 Confession uses Lombard's
  formula stays out: the Confession was read in full and it is not there.
* The words are copied from the draft and never edited. The quotations are from
  public-domain English texts. None is copied from @RefRetrieval.
* No em dashes and no en dashes anywhere on the page (owner rule 2026-10-27).
* The fairness box says what the page claims and does not claim.

Called from build_site.py as build(dist, layout, write); the page sits under the
Timeline (crumbs Home / Timeline / Did Christ die for all?) with no nav item.
"""
import json
from html import escape
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "history" / "christ-died-for-all-quotes.json"
SLUG = "christ-died-for-all"
URL = f"/history/{SLUG}/"
TITLE = "Did Christ die for all?"
SUBTITLE = "A history of the question"
# Under the 158-character snippet limit, so it never ends in "...".
DESCRIPTION = ("How Christians have answered it: Scripture, the early Church, the Reformers and "
               "the Reformed debate, with quotes in their own words and a short timeline.")
OG_CARD = SLUG

# Scripture is the King James Version (public domain). Text copied from the draft.
WIDE = [
    ("John 3:16", "For God so loved the world, that he gave his only begotten Son, that whosoever believeth in him should not perish, but have everlasting life."),
    ("1 John 2:1-2", "And if any man sin, we have an advocate with the Father, Jesus Christ the righteous: And he is the propitiation for our sins: and not for ours only, but also for the sins of the whole world."),
    ("2 Corinthians 5:14-15", "For the love of Christ constraineth us; because we thus judge, that if one died for all, then were all dead: And that he died for all, that they which live should not henceforth live unto themselves, but unto him which died for them, and rose again."),
    ("1 Timothy 2:3-6", "For this is good and acceptable in the sight of God our Saviour; Who will have all men to be saved, and to come unto the knowledge of the truth. For there is one God, and one mediator between God and men, the man Christ Jesus; Who gave himself a ransom for all, to be testified in due time."),
    ("1 Timothy 4:10", "...we trust in the living God, who is the Saviour of all men, specially of those that believe."),
    ("Hebrews 2:9", "But we see Jesus, who was made a little lower than the angels for the suffering of death, crowned with glory and honour; that he by the grace of God should taste death for every man."),
    ("2 Peter 2:1", "...false teachers among you, who privily shall bring in damnable heresies, even denying the Lord that bought them, and bring upon themselves swift destruction."),
]
WIDE_ALSO = "Also often cited: John 1:29 (\u201cthe Lamb of God, which taketh away the sin of the world\u201d), Romans 5:18, Titus 2:11 and 2 Peter 3:9."
PARTICULAR = [
    ("John 10:11 and 10:26-28", "\u201cI am the good shepherd: the good shepherd giveth his life for the sheep.\u201d ... \u201cBut ye believe not, because ye are not of my sheep... And I give unto them eternal life; and they shall never perish.\u201d"),
    ("Ephesians 5:25", "\u201c...Christ also loved the church, and gave himself for it.\u201d"),
    ("Matthew 1:21", "\u201c...thou shalt call his name JESUS: for he shall save his people from their sins.\u201d"),
    ("Matthew 20:28", "\u201c...to give his life a ransom for many.\u201d"),
    ("John 17:9", "\u201cI pray for them: I pray not for the world, but for them which thou hast given me.\u201d"),
    ("Acts 20:28 and Romans 8:32-34", "The church \u201cwhich he hath purchased with his own blood\u201d; \u201cHe that spared not his own Son, but delivered him up for us all... Who shall lay any thing to the charge of God's elect?\u201d"),
    ("Isaiah 53:12 and Hebrews 9:28", "\u201che bare the sin of many\u201d; \u201cChrist was once offered to bear the sins of many.\u201d"),
]

# Timeline. Dates come from the quotation headings, from the site's own author and
# creed pages (data/author-dates.json, data/explore/creeds.json) or are lifespans.
# Nothing the draft marks as needing verification is listed.
TIMELINE = [
    ("Late 1st century", "Clement of Rome writes to the church at Corinth", "#quotes-before"),
    ("2nd century", "Justin Martyr writes his Dialogue with Trypho", "#quotes-before"),
    ("300s and early 400s", "Athanasius, Ambrose and John Chrysostom write", "#quotes-before"),
    ("354 to 430", "Augustine of Hippo", "#augustine"),
    ("428 or 429", "Augustine writes On the Predestination of the Saints", "#augustine"),
    ("1225 to 1274", "Thomas Aquinas, author of the Summa Theologiae", "#aquinas"),
    ("1509 to 1564", "John Calvin", "#calvin"),
    ("1563", "The Heidelberg Catechism", "#heidelberg"),
    ("1566", "The Second Helvetic Confession", "#helvetic"),
    ("1592", "The Saxon Visitation Articles (Lutheran)", "#lutherans"),
    ("1610", "The Remonstrance, the five points of Arminius's followers", "#dort"),
    ("1618 to 1619", "The Synod of Dort answers them", "#dort"),
    ("1634", "Amyraut's Brief traité at Saumur, in France", "#saumur"),
    ("1643 to 1649", "The Westminster Assembly; the Confession is completed in 1646", "#westminster"),
    ("1647", "John Owen publishes The Death of Death in the Death of Christ", "#owen"),
    ("1650", "John Davenant's Two Dissertations are printed at Cambridge", "#dort"),
    ("1675", "The Formula Consensus Helvetica in Switzerland", "#formula"),
]

# Reusable visual timeline metadata (no em dashes or en dashes anywhere).
TIMELINE_ERAS = [
    ("early", "Early Church", "95 to 430", ("95", "200", "430")),
    ("medieval", "Middle Ages", "1225 to 1274", ("1225", "1274")),
    ("reformation", "Reformation", "1509 to 1592", ("1509", "1563", "1592")),
    ("debate", "Reformed debate", "1610 to 1675", ("1610", "1634", "1675")),
]

TIMELINE_VIEWS = [
    ("universal", "Christ died for all", "Universal reach or offer to every person", "var(--hp-univ)"),
    ("sufficient", "Sufficient for all, efficient for elect", "Universal worth alongside particular saving purpose", "var(--hp-suff)"),
    ("limited", "Strict limited atonement", "Christ died solely for the elect", "var(--hp-lim)"),
]

# Each point maps one TIMELINE milestone onto (era, view, kind, short_label, year_tag, summary).
TIMELINE_POINTS = [
    {"id": "clement-95", "era": "early", "view": "universal", "kind": "writer",
     "short": "Clement of Rome", "yr": "c. 95", "when": "Late 1st century",
     "title": "Clement of Rome writes to the church at Corinth", "href": "#quotes-before",
     "summary": "Speaks of Christ's blood shed for our salvation, bringing the grace of repentance to the whole world."},
    {"id": "justin-155", "era": "early", "view": "universal", "kind": "writer",
     "short": "Justin Martyr", "yr": "2nd c.", "when": "2nd century",
     "title": "Justin Martyr writes his Dialogue with Trypho", "href": "#quotes-before",
     "summary": "Testifies that Christ endured suffering for the whole human race."},
    {"id": "fathers-365", "era": "early", "view": "universal", "kind": "writer",
     "short": "Athanasius, Ambrose, Chrysostom", "yr": "300s to 400s", "when": "300s and early 400s",
     "title": "Athanasius, Ambrose and John Chrysostom write", "href": "#quotes-before",
     "summary": "Major Eastern and Western Fathers speak plainly of Christ offering himself and dying for all."},
    {"id": "augustine-395", "era": "early", "view": "sufficient", "kind": "writer",
     "short": "Augustine of Hippo", "yr": "354 to 430", "when": "354 to 430",
     "title": "Augustine of Hippo", "href": "#augustine",
     "summary": "Uses universal language for Christ's ransom while teaching God's sovereign grace for those who are saved."},
    {"id": "augustine-429", "era": "early", "view": "sufficient", "kind": "writer",
     "short": "On Predestination", "yr": "428/429", "when": "428 or 429",
     "title": "Augustine writes On the Predestination of the Saints", "href": "#augustine",
     "summary": "Presses God's particular purpose for the elect in his late writings while keeping the call open to all."},
    {"id": "aquinas-1268", "era": "medieval", "view": "sufficient", "kind": "writer",
     "short": "Thomas Aquinas", "yr": "1225 to 1274", "when": "1225 to 1274",
     "title": "Thomas Aquinas, author of the Summa Theologiae", "href": "#aquinas",
     "summary": "Sets out the classic formula in the Summa: Christ's passion is sufficient for all, efficient for those joined to him."},
    {"id": "calvin-1545", "era": "reformation", "view": "sufficient", "kind": "writer",
     "short": "John Calvin", "yr": "1509 to 1564", "when": "1509 to 1564",
     "title": "John Calvin", "href": "#calvin",
     "summary": "Uses wide language in his commentaries while affirming particular election; historians still debate how he held both."},
    {"id": "heidelberg-1563", "era": "reformation", "view": "universal", "kind": "creed",
     "short": "Heidelberg Catechism", "yr": "1563", "when": "1563",
     "title": "The Heidelberg Catechism", "href": "#heidelberg",
     "summary": "Confesses in Question 37 that Christ sustained the wrath of God against the sin of the whole human race."},
    {"id": "helvetic-1566", "era": "reformation", "view": "universal", "kind": "creed",
     "short": "Second Helvetic", "yr": "1566", "when": "1566",
     "title": "The Second Helvetic Confession", "href": "#helvetic",
     "summary": "Confesses Christ as Saviour of the world and calls the church to preach forgiveness to all nations."},
    {"id": "saxon-1592", "era": "reformation", "view": "universal", "kind": "creed",
     "short": "Saxon Visitation", "yr": "1592", "when": "1592",
     "title": "The Saxon Visitation Articles (Lutheran)", "href": "#lutherans",
     "summary": "Lutheran articles affirm directly that Christ died for all people without exception."},
    {"id": "remonstrance-1610", "era": "debate", "view": "universal", "kind": "creed",
     "short": "The Remonstrance", "yr": "1610", "when": "1610",
     "title": "The Remonstrance, the five points of Arminius's followers", "href": "#dort",
     "summary": "Five articles teaching that Christ obtained reconciliation for every person, though believers alone enjoy forgiveness."},
    {"id": "dort-1619", "era": "debate", "view": "sufficient", "kind": "creed",
     "short": "Synod of Dort", "yr": "1618 to 1619", "when": "1618 to 1619",
     "title": "The Synod of Dort answers them", "href": "#dort",
     "summary": "Canons II.3 and II.8 affirm both a death of infinite worth enough for the whole world and saving purpose for the elect and those only."},
    {"id": "saumur-1634", "era": "debate", "view": "sufficient", "kind": "writer",
     "short": "Saumur (Amyraut)", "yr": "1634", "when": "1634",
     "title": "Amyraut's Brief traité at Saumur, in France", "href": "#saumur",
     "summary": "Teaches Christ died for all on condition of faith while keeping unconditional election; French synods acquitted him with strict wording limits."},
    {"id": "westminster-1646", "era": "debate", "view": "limited", "kind": "creed",
     "short": "Westminster", "yr": "1643 to 1649", "when": "1643 to 1649",
     "title": "The Westminster Assembly; the Confession is completed in 1646", "href": "#westminster",
     "summary": "The Confession states Christ purchased redemption for the elect, while floor minutes show delegates like Calamy still argued for wider reach."},
    {"id": "owen-1647", "era": "debate", "view": "limited", "kind": "writer",
     "short": "John Owen", "yr": "1647", "when": "1647",
     "title": "John Owen publishes The Death of Death in the Death of Christ", "href": "#owen",
     "summary": "Makes the classic sustained case that Christ died strictly and solely for the elect."},
    {"id": "davenant-1650", "era": "debate", "view": "sufficient", "kind": "writer",
     "short": "John Davenant", "yr": "1650", "when": "1650",
     "title": "John Davenant's Two Dissertations are printed at Cambridge", "href": "#dort",
     "summary": "English delegate at Dort argues that Christ's universal remedy stands alongside his special saving purpose for the elect."},
    {"id": "formula-1675", "era": "debate", "view": "limited", "kind": "creed",
     "short": "Formula Consensus", "yr": "1675", "when": "1675",
     "title": "The Formula Consensus Helvetica in Switzerland", "href": "#formula",
     "summary": "Swiss Reformed confession rejects Saumur's conditional universalism and defines Christ's death strictly for the elect."},
]


def render_visual_timeline(
    eras: list[tuple[str, str, str, tuple[str, ...]]],
    views: list[tuple[str, str, str, str]],
    points: list[dict],
) -> str:
    """Render an interactive, reusable at-a-glance swimlane timeline for any /history/ page."""
    view_map = {vk: (vlabel, vdesc, vcolor) for vk, vlabel, vdesc, vcolor in views}
    counts = {vk: sum(1 for p in points if p["view"] == vk) for vk, _, _, _ in views}

    pills = [
        f'<button type="button" class="hp-vtl-pill" data-filter="all" aria-pressed="true">'
        f'All views <span class="hp-ct">{len(points)}</span></button>'
    ]
    for vk, vlabel, _vdesc, vcolor in views:
        pills.append(
            f'<button type="button" class="hp-vtl-pill" data-filter="{escape(vk)}" aria-pressed="false" style="--c:{escape(vcolor)}">'
            f'<span class="hp-sw" aria-hidden="true"></span>{escape(vlabel)} <span class="hp-ct">{counts[vk]}</span></button>'
        )

    era_headers = "".join(
        f'<div class="hp-vtl-era-h"><strong>{escape(elabel)}</strong><span>{escape(espan)}</span></div>'
        for _ek, elabel, espan, _ticks in eras
    )

    grid_rows = []
    for vk, vlabel, vdesc, vcolor in views:
        grid_rows.append(
            f'<div class="hp-vtl-lane-label" data-lane="{escape(vk)}" style="--c:{escape(vcolor)}">'
            f'<strong>{escape(vlabel)}</strong><small>{escape(vdesc)}</small></div>'
        )
        for ek, _elabel, _espan, _ticks in eras:
            cell_pts = [(idx, p) for idx, p in enumerate(points) if p["view"] == vk and p["era"] == ek]
            cls = "hp-vtl-cell" + (" is-empty" if not cell_pts else "")
            btns = []
            for idx, p in cell_pts:
                shape = "hp-shape-creed" if p["kind"] == "creed" else "hp-shape-writer"
                btns.append(
                    f'<button type="button" class="hp-node" style="--c:{escape(vcolor)}" '
                    f'data-id="{escape(p["id"])}" data-order="{idx}" data-view="{escape(vk)}" '
                    f'data-view-label="{escape(vlabel)}" data-kind="{escape(p["kind"])}" '
                    f'data-when="{escape(p["when"])}" data-title="{escape(p["title"])}" '
                    f'data-summary="{escape(p["summary"])}" data-href="{escape(p["href"])}" '
                    f'aria-pressed="false">'
                    f'<span class="hp-shape {shape}" aria-hidden="true"></span>'
                    f'<span>{escape(p["short"])}</span>'
                    f'<span class="hp-node-yr">{escape(p["yr"])}</span></button>'
                )
            grid_rows.append(
                f'<div class="{cls}" data-lane="{escape(vk)}" style="--c:{escape(vcolor)}">{"".join(btns)}</div>'
            )

    axis_cells = "".join(
        '<div class="hp-vtl-axis-cell">' + "".join(f'<span>{escape(t)}</span>' for t in ticks) + "</div>"
        for _ek, _elabel, _espan, ticks in eras
    )

    default_pt = next((p for p in points if p["id"] == "dort-1619"), points[0])
    d_label, _d_desc, d_color = view_map[default_pt["view"]]
    d_shape = "hp-shape-creed" if default_pt["kind"] == "creed" else "hp-shape-writer"
    d_idx = points.index(default_pt) + 1

    return f"""<div class="hp-vtl" data-hp-vtl>
  <p class="hp-vtl-lead">Follow how the question moved across 1,600 years at a glance. Pick a view to filter the lanes, hover or tap any writer or confession to inspect it, or click twice to jump straight to the verified quotes.</p>
  <div class="hp-vtl-bar">
    <div class="hp-vtl-filters" role="group" aria-label="Filter timeline by view">{"".join(pills)}</div>
    <div class="hp-vtl-key" aria-label="Marker shapes">
      <span><i class="hp-shape hp-shape-writer" aria-hidden="true"></i> Writer</span>
      <span><i class="hp-shape hp-shape-creed" aria-hidden="true"></i> Creed or synod</span>
    </div>
  </div>
  <p class="hp-vtl-swipe">Swipe across the board to explore all four eras &rarr;</p>
  <div class="hp-vtl-scroll" tabindex="0" aria-label="Doctrine through time from 95 AD to 1675">
    <div class="hp-vtl-board">
      <div class="hp-vtl-corner">Position / Era</div>{era_headers}
      {"".join(grid_rows)}
      <div class="hp-vtl-axis-label">Timeline (AD)</div>{axis_cells}
    </div>
  </div>
  <div class="hp-vtl-card" style="--c:{escape(d_color)}" aria-live="polite">
    <div class="hp-vtl-card-top">
      <div class="hp-vtl-card-meta">
        <span class="hp-vtl-card-when" data-card-when>{escape(default_pt["when"])}</span>
        <span class="hp-vtl-badge"><i class="hp-shape {d_shape}" data-card-shape aria-hidden="true"></i><span data-card-badge>{escape(d_label)}</span></span>
      </div>
      <div class="hp-vtl-card-nav">
        <button type="button" class="hp-vtl-step" data-step="prev" aria-label="Previous milestone">&lsaquo; Prev</button>
        <span class="hp-vtl-pos" data-card-pos>{d_idx} of {len(points)}</span>
        <button type="button" class="hp-vtl-step" data-step="next" aria-label="Next milestone">Next &rsaquo;</button>
      </div>
    </div>
    <p class="hp-vtl-card-title" data-card-title>{escape(default_pt["title"])}</p>
    <p class="hp-vtl-card-body" data-card-body>{escape(default_pt["summary"])}</p>
    <div class="hp-vtl-card-foot">
      <a class="hp-vtl-jump" data-card-jump href="{escape(default_pt["href"])}">Jump to the verified quotes &darr;</a>
      <span class="hp-vtl-hint">Use left and right arrow keys to step through time</span>
    </div>
  </div>
</div>"""


# Short plain notes where a topic waits on checking. They name no position.
REVIEW = {
    "early": ("Two early debates are still being checked against the original Latin: Prosper of Aquitaine "
              "and the monks of southern Gaul in the fifth century, and the dispute over Gottschalk in the ninth. "
              "We do not quote them yet."),
    "medieval": ("Peter Lombard's own wording of the \u201csufficient for all\u201d saying, in his Sentences (about the 1150s), "
                 "is being checked against a printed edition, so we do not quote it."),
    "luther": ("Martin Luther, Philip Melanchthon, Heinrich Bullinger, Martin Bucer and Girolamo Zanchi: we are "
               "checking their own words and the translations before we quote or summarise them."),
    "reformed": ("Theodore Beza (Calvin's successor in Geneva): we are checking his own words before we say what he taught."),
    "daille": ("Jean Daillé's own words, in his Apologia (1655) for the synods that dealt with Saumur, are still "
               "being checked against the Latin. We do not quote him yet."),
    "dominant": ("Why the strict view became the main one in many churches: the reasons historians give are still being checked."),
}


def load_quotes(path: Path = DATA) -> dict[str, dict]:
    qs = json.loads(path.read_text(encoding="utf-8"))["quotes"]
    for q in qs:
        assert q["draft_tag"].startswith("VERIFIED ("), q["id"]
        assert q["url"].startswith("https://"), q["id"]
    return {q["id"]: q for q in qs}


def ext(href: str, label: str) -> str:
    assert href.startswith("https://"), href
    return f'<a href="{escape(href)}" rel="noopener">{escape(label)}</a>'


def quote(q: dict, dist: Path, note: str = "") -> str:
    au = escape(q["author"])
    if q["author_slug"] and (dist / "authors" / q["author_slug"] / "index.html").is_file():
        au = f'<a href="/authors/{escape(q["author_slug"])}/">{au}</a>'
    where = ", ".join(escape(x) for x in (q["work"], q["loc"]) if x)
    ed = escape(q["edition"])
    scan = " Checked against a scan of the printed book." if q["check"] == "scan" else ""
    extra = f" {escape(note)}" if note else ""
    return (f'<figure class="hp-quote" id="{escape(q["id"])}"><blockquote>{escape(q["text"])}</blockquote>'
            f'<figcaption>{au}, <cite>{where}</cite>. {ed}.{scan}{extra} {ext(q["url"], "Read the source")}</figcaption></figure>')


def review(key: str) -> str:
    return f'<aside class="hp-review"><p><strong>Under review.</strong> {escape(REVIEW[key])}</p></aside>'


def passages(rows: list[tuple[str, str]], quoted: bool = False) -> str:
    """Each row is (reference, text). KJV rows are wrapped in quotation marks here;
    the particular-people rows already carry theirs."""
    wrap = (lambda t: "\u201c" + t + "\u201d") if quoted else (lambda t: t)
    return '<ul class="hp-verses">' + "".join(
        f"<li><strong>{escape(ref)}.</strong> {escape(wrap(t))}</li>" for ref, t in rows) + "</ul>"


def build_body(qs: dict[str, dict], dist: Path) -> str:
    def Q(*ids, note=""):
        return "".join(quote(qs[i], dist, note if k == 0 else "") for k, i in enumerate(ids))

    def link_if(path: str, href: str, label: str) -> str:
        return f'<a href="{href}">{escape(label)}</a>' if (dist / path.strip("/") / "index.html").is_file() else escape(label)

    timeline = "".join(
        f'<li><span class="hp-when">{escape(w)}</span><a class="hp-what" href="{href}">{escape(what)}</a></li>'
        for w, what, href in TIMELINE)
    visual_timeline = render_visual_timeline(TIMELINE_ERAS, TIMELINE_VIEWS, TIMELINE_POINTS)

    davenant_work = link_if("/works/davenant-dissertationes-duae/", "/works/davenant-dissertationes-duae/",
                            "Davenant\u2019s Two Dissertations (1650)")
    davenant_related = link_if("/works/davenant-dissertationes-duae/", "/works/davenant-dissertationes-duae/",
                               "Davenant\u2019s Two Dissertations (1650): the opening chapters in modern English")
    related = [
        link_if("/topics/atonement-recapitulation/", "/topics/atonement-recapitulation/", "Christ Undoes Adam\u2019s Fall: what the early Fathers taught about Christ\u2019s work"),
        link_if("/topics/salvation-by-christ/", "/topics/salvation-by-christ/", "Salvation in Christ"),
        link_if("/topics/universal-call/", "/topics/universal-call/", "The gospel call to everyone, and why some turn it down"),
        link_if("/explore/god-want-everyone-saved/", "/explore/god-want-everyone-saved/", "Does God want everyone to be saved? What the early writers said"),
        link_if("/explore/god-choose-will-saved-before/", "/explore/god-choose-will-saved-before/", "Does God choose who will be saved before they are born?"),
        link_if("/creeds/", "/creeds/#c-dort-1619", "The Canons of Dort on the Creeds and churches page"),
        link_if("/creeds/", "/creeds/#c-westminster-1646", "The Westminster Confession on the Creeds and churches page"),
        link_if("/creeds/", "/creeds/#c-heidelberg-1563", "The Heidelberg Catechism on the Creeds and churches page"),
        davenant_related,
    ]
    related_html = "".join(f"<li>{r}</li>" for r in related)

    return f"""
<header class="hp-head">
  <p class="eyebrow">Timeline</p>
  <h1>{escape(TITLE)}</h1>
  <p class="hp-sub">{escape(SUBTITLE)}</p>
  <p class="intro">This page follows one question through church history: for whom did Christ die? It has four parts: Scripture, the early Church, the Reformers, and the Reformed debate after 1550. Each quotation names its author, its work and the place in the work, and links to the text it was checked against.</p>
  <nav class="hp-jump" aria-label="On this page"><a href="#fair">What this page claims</a><a href="#timeline">Short timeline</a><a href="#scripture">1. Scripture</a><a href="#early">2. The early Church</a><a href="#reformers">3. The Reformers</a><a href="#debate">4. The Reformed debate</a><a href="#supports">What the history shows</a></nav>
</header>

<section class="hp-fair" id="fair" aria-labelledby="fair-h">
  <h2 id="fair-h">What this page claims, and what it does not</h2>
  <p><strong>It claims</strong> that many respected Christian teachers, including many Reformed theologians, taught that Christ died for all people in some real sense. They said this while holding that only some are finally saved. Their wording differs, and some of it is careful and technical.</p>
  <p><strong>It does not claim:</strong></p>
  <ul>
    <li>that every Reformed theologian rejected strict limited atonement. Many held it, and it became the main Reformed view;</li>
    <li>that the Synod of Dort (1618 to 1619) or the Westminster Assembly (1643 to 1649) rejected unconditional election or any other of the five points. They kept election, and the Canons of Dort say plainly that Christ&#8217;s saving work was for the elect &#8220;and those only&#8221; (Canons II.8, quoted in Part 4);</li>
    <li>that the writers quoted here were Arminians. Most were not. Several wrote against Arminius.</li>
  </ul>
  <p>The question traced here is narrow. It is about how far Christ&#8217;s death reaches and what God meant by it. It is not about whether election is unconditional.</p>
  <p class="hp-fine">Scripture is quoted from the King James Version. Chapter and section numbers follow the online public-domain texts named under each quotation. Quotations still being checked are left out and marked &#8220;Under review.&#8221;</p>
</section>

<section class="hp-section" id="timeline" aria-labelledby="timeline-h">
  <h2 id="timeline-h">Short timeline</h2>
  {visual_timeline}
  <div class="hp-chron-wrap"><details class="hp-chron">
    <summary>Full date list (all {len(TIMELINE)} milestones in order)</summary>
    <ol class="hp-timeline">{timeline}</ol>
  </details></div>
</section>

<section class="hp-section" id="scripture" aria-labelledby="scripture-h">
  <h2 id="scripture-h"><span>Part 1</span> Scripture</h2>
  <h3>Two questions that are easy to confuse</h3>
  <ol class="hp-two">
    <li><strong>Reach.</strong> Did Christ die in some real sense for every person, so that forgiveness is truly offered to every person on the ground of his death?</li>
    <li><strong>Purpose.</strong> Did Christ die with the aim of actually saving every person, or only those whom God has chosen?</li>
  </ol>
  <p>Almost no one in this history says that Christ&#8217;s death saves every person automatically. Nearly everyone agrees that his death has great worth, enough for the whole world. The disagreement is mostly about purpose: what God and Christ meant to accomplish by the cross.</p>

  <h3>Passages that speak of the whole world or all people</h3>
  <p>These are the passages most often cited by those who say Christ died for all.</p>
  {passages(WIDE, quoted=True)}
  <p class="hp-fine">{escape(WIDE_ALSO)}</p>

  <h3>Passages that speak of a particular people</h3>
  <p>These are the passages most often cited by those who say Christ died with the purpose of saving a chosen people.</p>
  {passages(PARTICULAR)}

  <h3>How each side reads the other&#8217;s passages</h3>
  <div class="hp-sides">
    <div><h4>Christ died for all</h4><p>Those who say this point out that &#8220;world&#8221; and &#8220;all&#8221; appear often, that 2 Corinthians 5:14-15 reasons from &#8220;one died for all,&#8221; and that the offer of the gospel to everyone seems to need something real to offer. They answer the particular passages by saying that Christ may die for the whole world and also love his church in a special way. Scripture says the shepherd lays down his life for the sheep, but it does not say he laid it down for the sheep only. Davenant&#8217;s argument in Part 4 is of this kind: the special benefit for the elect is added to the universal remedy.</p></div>
    <div><h4>Christ died for the elect</h4><p>Those who say this point out that the same death is said to secure salvation, to justify and to reconcile, and that it would be strange for Christ to die for people who are in the end lost. They answer the universal passages by saying that &#8220;world&#8221; can mean people from every nation, and &#8220;all&#8221; can mean all kinds of people. Augustine reads 1 Timothy 2:4 this way, and Calvin does too (Parts 2 and 3). John Owen takes up the main texts one by one in <em>The Death of Death</em>.</p></div>
  </div>
  <p>Both sides agree on this: the gospel is to be preached to everyone, and no one who comes in faith will be turned away.</p>
</section>

<section class="hp-section" id="early" aria-labelledby="early-h">
  <h2 id="early-h"><span>Part 2</span> The early Church</h2>
  <p class="hp-summary">In the samples below, the earliest writers use wide language: Christ died &#8220;for all,&#8221; for &#8220;the whole world,&#8221; for &#8220;every man.&#8221; They do not stop to ask whether this includes people who will be lost. The question becomes sharp in the fifth century, because of Augustine&#8217;s teaching on predestination. Augustine is not easy to place. He wrote some of the widest statements and some of the narrowest. Both are given below.</p>

  <h3 id="quotes-before">Before Augustine</h3>
  {Q("q1", "q2", "q3", "q4", "q5")}
  <p>Ambrose has another line, in a different work, that is often used for the opposite view:</p>
  {Q("q6")}
  <p>Both lines are Ambrose&#8217;s. In context the second is spoken to a person who hears the gospel and will not believe it. How to fit the two together is part of the long debate.</p>
  <p class="hp-fine">These are samples, not a full survey of the second to fourth centuries. Irenaeus, Origen and others are still to be added. For what the early writers taught about Christ&#8217;s work, see the related pages at the end.</p>

  <h3 id="augustine">Augustine</h3>
  <p>Augustine matters most here, because later writers on both sides appeal to him.</p>
  <h4>Augustine&#8217;s wide statements</h4>
  {Q("q7", "q8", note="He is arguing against the Donatists, who confined the church to Africa.")}
  {Q("q9")}
  <h4>Augustine&#8217;s narrow statements</h4>
  <p>In his writings against the Pelagians, Augustine reads the universal texts in a limited way. The clearest example is his reading of 1 Timothy 2:4:</p>
  {Q("q10")}
  <p>He goes on to give another sense:</p>
  {Q("q11")}
  <p>He gives the same reading again in <em>On Rebuke and Grace</em>:</p>
  {Q("q12")}
  <p>In his commentary on John 17 he separates two meanings of &#8220;the world&#8221;:</p>
  {Q("q13")}
  <h4>What can be said fairly</h4>
  <p>In <em>On the Spirit and the Letter</em> Augustine says that God truly wishes all men to be saved. In the <em>Enchiridion</em> and <em>On Rebuke and Grace</em> he says the same words in 1 Timothy 2:4 mean that all the predestined are saved, from every kind of person. Readers differ on how these fit together. What the sources do show is that Augustine does not state the later doctrine of &#8220;limited atonement&#8221; in those words. He is speaking mainly about predestination, the gift of grace, and what 1 Timothy 2:4 means.</p>
  {review("early")}
</section>

<section class="hp-section" id="reformers" aria-labelledby="reformers-h">
  <h2 id="reformers-h"><span>Part 3</span> The Middle Ages and the Reformers</h2>

  <h3>&#8220;Sufficient for all, effective for the elect&#8221;</h3>
  <p>Teachers in the Middle Ages summed up the matter in a short saying: Christ&#8217;s death is enough for all, and it actually saves the elect. Calvin knew the saying (see his comment on 1 John 2:2 below) and so did Ursinus. Davenant describes how it spread:</p>
  {Q("q18")}
  {review("medieval")}

  <h3 id="aquinas">Thomas Aquinas</h3>
  <p>Aquinas is a good example of how medieval writers hold the two sides together.</p>
  {Q("q19", "q20", "q21")}
  <p>On the saying that God &#8220;wills all men to be saved&#8221; (1 Timothy 2:4), Aquinas gives three readings. One is Augustine&#8217;s, one is &#8220;all kinds,&#8221; and the third is that God wills it by an <em>antecedent</em> will, a conditional way of willing that is not the last word:</p>
  {Q("q22")}

  <h3>Luther and other early Reformers</h3>
  {review("luther")}

  <h3 id="helvetic">The Second Helvetic Confession</h3>
  <p>The Second Helvetic Confession is Reformed and very firm on election. It also asks us not to judge anyone:</p>
  {Q("q28")}

  <h3 id="heidelberg">The Heidelberg Catechism and Ursinus</h3>
  <p>The Heidelberg Catechism says of Christ&#8217;s suffering:</p>
  {Q("q29")}
  <p>Zacharias Ursinus, traditionally credited as one of its two writers, explained in his commentary how he read it. He uses the same saying, and he is clear that he believes in particular redemption in the matter of effectiveness:</p>
  {Q("q30", "q31")}
  <p>So Ursinus holds both parts together. Christ&#8217;s death is enough for all and is truly offered to all. Its saving effect belongs to the elect. This is the pattern at the heart of Reformed teaching before Dort: <em>sufficient for all, effective for the elect</em>. The disagreements after Dort are about how to read the word &#8220;sufficient.&#8221;</p>

  <h3 id="calvin">Calvin: a disputed case</h3>
  <p>Scholars still disagree about what Calvin believed on the extent of the atonement. This page does not try to settle it. Here is the evidence on both sides, in Calvin&#8217;s own words.</p>
  <h4>Passages used to show that Calvin spoke of Christ dying for all</h4>
  {Q("q32", "q33", "q34", "q35")}
  <h4>Passages used to show that Calvin held Christ&#8217;s work was for the elect</h4>
  {Q("q36", "q37", "q38")}
  <p>In the 1 John 2:2 passage Calvin says the old saying is true, but he does not think it fits John&#8217;s words. He reads &#8220;the whole world&#8221; there as the whole church, believers scattered across the earth. In 1 Timothy 2:4 he reads &#8220;all&#8221; as all ranks and kinds, not each individual. These are choices about how to read a text. The sentences on the other side (John 3:16, Romans 5:18, Mark 14:24) stand in his commentaries too.</p>
  <p>A fair summary is this. Calvin often speaks as if Christ&#8217;s death is offered to and for the world, and he also teaches a strong, particular election. After him, the question had to be settled by others.</p>

  <h3 id="lutherans">The Lutherans, for comparison</h3>
  <p>The Lutheran churches said plainly that Christ died for all. The Saxon Visitation Articles put it first among the points of the &#8220;pure and true doctrine&#8221; on predestination:</p>
  {Q("q39")}
</section>

<section class="hp-section" id="debate" aria-labelledby="debate-h">
  <h2 id="debate-h"><span>Part 4</span> The Reformed debate</h2>
  {review("reformed")}

  <h3 id="dort">The Arminian challenge, and Dort</h3>
  <p>In 1610 the Remonstrants, followers of Arminius, put their views in five articles. The second said:</p>
  {Q("q40")}
  <p>The Synod of Dort (1618 to 1619) answered with the <em>Canons</em>. The Second Head of Doctrine deals with the death of Christ. It holds two things together:</p>
  {Q("q41", "q42", "q43")}
  <p>And on God&#8217;s purpose, the Canons are firm that it is particular:</p>
  {Q("q44")}
  <p>This is the fact to keep in view: <strong>the Canons of Dort teach both a death of infinite worth, enough for the whole world, and a saving purpose that is for the elect &#8220;and those only.&#8221;</strong> They do not say the first is false.</p>

  <h4>John Davenant</h4>
  <p>The Church of England sent delegates to Dort. One was John Davenant (1572 to 1641), a Cambridge theologian and later Bishop of Salisbury. Davenant held that Christ died for all in a sense, and he argued that the Canons allowed this. He explained his view in his <em>Dissertation on the Death of Christ</em>:</p>
  {Q("q45", "q46")}
  <p>Davenant did not deny that Christ had a special purpose for the elect. His point was that this is <em>in addition to</em> the universal remedy, not in place of it. The library holds the opening chapters of his later <em>Two Dissertations</em> in modern English. Read {davenant_work}.</p>
  <p><strong>The point to be fair about.</strong> Whether the Canons allow Davenant&#8217;s view is itself disputed. Davenant said they did. Others said they did not. This page leaves the Canons&#8217; intent open. It reports that Dort kept unconditional election, and also taught that Christ&#8217;s death is enough for the whole world.</p>

  <h3 id="saumur">Saumur in France</h3>
  <p>In France the question was taken up at the academy of Saumur. John Cameron (about 1579 to 1625), a Scotsman who taught there, wrote to Louis Cappel on 15 December 1611. He used a picture first: the sun shines on all, but it does not shine on a man who is asleep or who shuts his own eyes, and the fault is not the sun&#8217;s. Then he said of Christ:</p>
  {Q("q55", note="Latin: “Ita Christus pro omnibus mortuus est, sed eo demum illa mors facit beatos qui vera fide eam complectuntur.”")}
  <p>Cameron&#8217;s student Moïse Amyraut (1596 to 1664) set the teaching out in his <em>Brief traité de la prédestination</em> (1634). God, he wrote, wills the salvation of all men on one condition:</p>
  {Q("q57", note="French: “Dieu veut le salut de tous les hommes [...] pourveu qu'ils croyent. S'ils ne croyent point, il ne le veut pas ; cette volonté de rendre la grâce du salut universelle et commune à tous les humains, étant tellement conditionnelle, que, sans l'accomplissement de la condition, elle est entierement inefficacieuse.”")}
  <p>Two qualifications belong with these quotations, and fairness requires both. The first is Cameron&#8217;s own. When Cappel objected to the sentence, Cameron answered on 16 May 1612 that he had never hidden the old distinction of the schools:</p>
  {Q("q56", note="Latin: “docent enim Christum pro omnibus sufficienter, pro fidelibus duntaxat efficaciter esse mortuum: quod nec ego dissimulavi.”")}
  <p>The second is the French churches&#8217; own. The national Synod of Alençon (1637) examined Amyraut and his colleague Testard and acquitted them, and the Synod of Charenton (1645) did not condemn them. But Alençon would not allow their way of putting it: Christ was not to be said to have died &#8220;equally&#8221; for all, the language of a conditional decree was banned, and silence was imposed on the dispute. Jean Daillé defended both synods, and the Saumur teachers with them, in his <em>Apologia</em> of 1655.</p>
  {review("daille")}
  <p>The Saumur teachers kept unconditional election, as Davenant did. Their question was Davenant&#8217;s question: whether the universal remedy stands alongside God&#8217;s special purpose for the elect, or is taken up into it.</p>

  <h3 id="westminster">The Westminster Assembly</h3>
  <p>At the Westminster Assembly (1643 to 1649), English and Scottish ministers drew up the Confession of Faith. It says:</p>
  {Q("q47", "q48", "q49")}
  <p>On the Assembly floor the question was argued. Edmund Calamy, a leading member, said he held the same view as the British at Dort. As recorded by the editor of the Minutes:</p>
  {Q("q50")}
  <p>The editor, Alexander Mitchell, asks whether the ministers left room in the Confession&#8217;s wording for this view. His answer is careful:</p>
  {Q("q51")}

  <h3 id="owen">John Owen, 1647</h3>
  <p>In 1647 John Owen published <em>The Death of Death in the Death of Christ</em>, the fullest defence of strict particular redemption. His best-known argument is a three-way choice:</p>
  {Q("q52")}
  <p>If Christ died for all the sins of all men, Owen says, no one would be lost. If for some sins of all men, everyone would still have sins to answer for. So he concludes that Christ bore all the sins of some. Many have used this argument since.</p>
  <p>Owen also says plainly that Christ&#8217;s death is enough for all:</p>
  {Q("q53")}
  <p>At the same time, he rejects the old saying as it is commonly used:</p>
  {Q("q54")}
  <p>Owen is fair about what he denies. He says the blood of Christ was worth enough, but was not <em>a ransom</em> for those who are lost, since a ransom means a price paid for particular people. This is a main point of difference with Davenant, who held that the price was paid for all on the condition of faith.</p>

  <h3 id="formula">Later Reformed statements</h3>
  <p>The strict view was also written into a confession. In 1675 the Reformed churches of Switzerland adopted the Formula Consensus Helvetica. Its canons 13 to 16 answer the Saumur teaching directly. Canon 13 says that Christ, by the Father&#8217;s counsel and his own intention:</p>
  {Q("q58")}
  <p>Canon 14 adds that, for those in whose stead he died, Christ also merited the means of salvation, above all the regenerating Spirit and the heavenly gift of faith, and actually confers them. Canon 15 counts the obedience of Christ&#8217;s whole life, and not his sufferings only, in the satisfaction, and says that redemption is named from his death because it was completed there. Canon 16 then refuses the Saumur way of putting it:</p>
  {Q("q59")}
  <p>Fairness requires two notes here as well. The Formula does not deny that Christ&#8217;s death is sufficient in itself; its quarrel is with intention and application, with the claim that Christ died for all and each on condition of faith. And the Formula was a Swiss settlement: it was never the confession of the whole Reformed world.</p>
  {review("dominant")}
</section>

<section class="hp-section" id="supports" aria-labelledby="supports-h">
  <h2 id="supports-h">What this history shows</h2>
  <p>It supports these statements:</p>
  <ol>
    <li>Many respected Christian teachers, from Clement and Ambrose to Aquinas, Ursinus, Davenant, Calamy and others, said that Christ died for all in a sense, or that his death is enough for all, or that the gospel is a real offer to all. Calvin&#8217;s view is disputed, and both sides are shown above.</li>
    <li>Many of those same writers also taught that Christ&#8217;s saving work, in what it actually accomplishes, is for the elect. This was the usual shape of the teaching, not an exception.</li>
    <li>In the early seventeenth century, Reformed teachers disagreed in good faith about whether Dort and the Westminster Confession allowed a universal intention. Some believed they did, and some believed they did not.</li>
    <li>The strict form of limited atonement, as Owen defended it, was one of several Reformed views, and became the main one in many churches.</li>
    <li>Rejecting strict limited atonement was not only an Arminian view. Davenant, for one, defended Christ&#8217;s death for all within a Calvinist frame.</li>
  </ol>
  <p>It does <strong>not</strong> support these statements:</p>
  <ul>
    <li>that all Reformed theologians rejected limited atonement;</li>
    <li>that Dort or Westminster rejected unconditional election, or any other of the five points;</li>
    <li>that Calvin plainly taught a universal atonement. His views are disputed.</li>
  </ul>
</section>

<section class="hp-section" id="related" aria-labelledby="related-h">
  <h2 id="related-h">More on this site</h2>
  <ul class="hp-related">{related_html}</ul>
  <p class="hp-fine">This page is a history of what people taught. It does not rank the churches or tell you what to believe.</p>
</section>
"""


def build(dist: Path, layout, write, data_path: Path = DATA) -> int:
    qs = load_quotes(data_path)
    body = build_body(qs, dist)
    write(dist / "history" / SLUG / "index.html",
          layout(TITLE + " A history", body,
                 crumb=[("Home", "/"), ("Timeline", "/explore/"), (TITLE, "")],
                 active="explore", styles=["/assets/history.css"], scripts=["/assets/history.js"], og_image=OG_CARD,
                 description=DESCRIPTION))
    return len(qs)
