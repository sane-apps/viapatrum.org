"""Build the public recording cards only from the channel's verified catalogue."""
import json
import re
from html import escape
import sys
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "brownsville"
FILES = ("index.html", "01.mp3", "03.mp3", "05.mp3", "10.mp3", "sermon.jpg", "worship.jpg",
         "sermon.mp4", "worship.mp4", "sermon.vtt")
FEATURE = """<a class="brownsville-feature" href="/brownsville/"><span class="bv-photo" aria-hidden="true"></span><span class="bv-label"><strong>Brownsville Revival</strong><span>Sermons &amp; worship</span></span><span class="bv-go"><svg aria-hidden="true" width="14" height="16" viewBox="0 0 14 16"><path fill="currentColor" d="M1 1v14l12-7z"/></svg>Watch videos</span></a>"""
FEATURE_CSS = """<style id="bv-invitation">
h1 + a.brownsville-feature{margin-bottom:1.35rem}
a.brownsville-feature{display:flex;align-items:center;text-align:left;width:min(38rem,100%);min-width:0;box-sizing:border-box;overflow:hidden;border-radius:.7rem;background:var(--leaf);border:1px solid var(--rule);color:var(--ink);gap:1rem;padding-right:1rem;text-decoration:none;transition:border-color .15s}
.brownsville-feature .bv-photo{align-self:stretch;width:6rem;min-height:5.25rem;flex:none;background:#48231d url(/brownsville/worship.jpg) no-repeat right 42% / auto 129%}
.bv-label{display:grid;gap:.16rem;padding:.6rem 0;flex:1;min-width:0}
.bv-label strong{font:600 clamp(1.35rem,3.2vw,1.94rem)/1.05 var(--font-display);letter-spacing:-.025em}
.bv-label>span{font:1rem/1.25 var(--font-body);color:var(--ink-soft)}
.bv-go{display:flex;align-items:center;gap:.45rem;padding:.72rem 1rem;background:var(--rubric);color:var(--leaf);border-radius:2rem;font:600 1rem/1.05 var(--font-body)}
a.brownsville-feature:is(:hover,:focus-visible){border-color:var(--rubric);text-decoration:none}
a.brownsville-feature:focus-visible{outline:3px solid var(--lapis);outline-offset:3px}
a.brownsville-feature:hover .bv-go{background:var(--ink)}
@media(max-width:600px){
 .home .vp-hero{grid-template-columns:minmax(0,1fr)}
 a.brownsville-feature{display:grid;grid-template-columns:min(26%,6rem) minmax(0,1fr);gap:0 .85rem;padding-right:.35rem}
 .brownsville-feature .bv-photo{grid-row:span 2;width:100%;background-size:auto 142%}
 .bv-label{padding:.7rem 0 .3rem}.bv-label strong{font-size:clamp(1.21rem,6vw,1.65rem)}
 .bv-label>span{font-size:.96rem}
 .bv-go{padding:.15rem 0 .7rem;background:none;color:var(--rubric);font-size:.98rem}
 a.brownsville-feature:hover .bv-go{background:none;text-decoration:underline}
 .bv-go svg{width:.7rem}
}
</style>"""
PLAYER_CSS = """<style id="bv-films">
.bv .film .screen{position:relative;background:#151413;isolation:isolate}
.bv .screen,.bv .screen iframe,.bv .launch{width:100%;aspect-ratio:16/9;min-height:200px}
.bv .launch,.bv .screen iframe{display:block;border:0;padding:0}
.bv .launch{cursor:pointer;text-align:left;position:relative;background:none;overflow:hidden;border-radius:0}
.bv .launch img{position:absolute;inset:0;display:block;width:100%;height:100%;object-fit:cover;object-position:left center}
.bv .launch span{display:flex;align-items:center;gap:.55rem;position:absolute;right:.9rem;bottom:.9rem;padding:.7rem 1rem;border-radius:2rem;background:#fffaf0;color:#241914;box-shadow:0 2px 12px #0006;font:600 1rem/1 var(--font-body)}
@media(max-width:359px){.bv .launch img{object-fit:contain}.bv .launch span{bottom:.35rem;right:.45rem;padding:.5rem .75rem}}
.bv .launch svg{color:#aa281d;width:.85rem}
.bv .launch:is(:hover,:focus-visible) span{background:#a3291f;color:white}
.bv .launch:is(:hover,:focus-visible) svg{color:inherit}
.bv .launch:focus-visible{outline:3px solid white;outline-offset:-6px}
.bv .caption h2{font-size:clamp(1.85rem,3.25vw,2.4rem);text-wrap:balance}
.bv .caption{overflow-wrap:anywhere}
.bv .film .bv-credit{margin:.42rem 0 .7rem;font-weight:600;color:var(--ink)}
.bv .film .bv-blurb{font:1rem/1.55 var(--font-read)}
.bv .film{scroll-margin-top:5.2rem}
</style>"""
PLAYER_JS = """<script id="bv-play">
(()=>{
 const list=document.getElementById("watch");
 let active=null;
 function stopFilm(){
   if(!active)return;
   active.frame.remove();
   active.button.hidden=false;
   active=null;
 }
 list.addEventListener("click",e=>{
   const button=e.target.closest("button.launch");
   if(!button || button.hidden)return;
   stopFilm();
   document.querySelectorAll(".bv audio,.bv video").forEach(a=>a.pause());
   const frame=button.parentNode.querySelector("template").content.firstElementChild.cloneNode(true);
   button.hidden=true;
   button.parentNode.appendChild(frame);
   active={button,frame};
   frame.focus({preventScroll:true});
 });
 new MutationObserver(()=>{if(list.hidden)stopFilm()}).observe(list,{attributes:true,attributeFilter:["hidden"]});
 document.addEventListener("play",e=>{if(e.target.matches(".bv audio,.bv video"))stopFilm()},true);
 window.addEventListener("pagehide",stopFilm);
})();
</script>"""
WATCH = '<div class="grid" id="watch">'
END = '<div id="listen" hidden>'
LINK = '<li><a href="/brownsville/">Brownsville Revival archive</a></li>'


def one(html, marker, replacement):
    if html.count(marker) != 1:
        raise ValueError("Missing or repeated archive anchor " + marker[:60])
    return html.replace(marker, replacement, 1)


def styled(html, name, sheet):
    start = '<style id="' + name + '">'
    if start in html:
        a = html.index(start)
        b = html.index('</style>', a) + len('</style>')
        return one(html, html[a:b], sheet)
    return one(html, '</head>', sheet + '\n</head>')


def feature(html, home):
    # The full build and the incremental delivery job use this same transformation.
    old = re.findall(r'<a class="brownsville-feature"\s[^>]*>.*?</a>', html, re.S)
    if old:
        if len(old) != 1 or 'href="/brownsville/"' not in old[0]:
            raise ValueError("Unexpected invitation")
        html = one(html, old[0], FEATURE)
    elif home:
        anchor = '<ul class="vp-focus"'
        html = one(html, anchor, FEATURE + "\n  " + anchor)
    else:
        html = one(html, '</h1>', '</h1>' + FEATURE)
    if home and LINK not in html:
        anchor = '<li><a href="/about/">About Via Patrum</a></li>'
        html = one(html, anchor, anchor + LINK)
    return styled(html, 'bv-invitation', FEATURE_CSS)


def runtime(seconds):
    if type(seconds) is not int or not 0 < seconds <= 86400:
        raise ValueError("Invalid running time")
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def film(key, row):
    vid = row['id']
    if not re.fullmatch(r'(sermon|worship|edit-[a-z0-9-]+)', key):
        raise ValueError("Missing approved recording type")
    duration = runtime(row["seconds"])
    title, _, byline = row['title'].partition(' | ')
    title = escape(title.strip())
    blurb = escape(row["description"].strip().split('\n')[0])
    if not title or not blurb:
        raise ValueError("Missing film title or introduction")
    poster = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    category = 'Sermon'
    if key == 'sermon':
        byline, poster = "Steve Hill · January 21, 1998", "sermon.jpg"
    elif key == 'worship':
        category, byline, poster = "Worship", "Brownsville congregation · August 10, 1996", "worship.jpg"
    if '(partial recording)' in title.lower():
        category = 'Sermon excerpt'
    credit = f'<p class="bv-credit">{escape(byline)}</p>' if byline else ''
    # Only instantiate the privacy-enhanced iframe on a deliberate play gesture.
    # Each card contains its own immutable ID. Avoid an index-based fallback.
    return f"""<article class="film" data-video="{vid}" id="recording-{vid}">
<div class="screen"><button type="button" class="launch" aria-label="Play {title}, {duration} on this page"><img src="{poster}" width="1280" height="720" alt="" loading="lazy" referrerpolicy="no-referrer"><span><svg aria-hidden="true" width="14" height="16" viewBox="0 0 14 16"><path fill="currentColor" d="M1 1v14l12-7z"/></svg>Play · {duration}</span></button>
<template><iframe title="{title}" src="https://www.youtube-nocookie.com/embed/{vid}?autoplay=1&amp;playsinline=1&amp;rel=0" referrerpolicy="strict-origin-when-cross-origin" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe></template></div>
<div class="caption"><p class="eyebrow">{category} · {duration}</p><h2>{title}</h2>{credit}<p class="bv-blurb">{blurb}</p></div></article>"""


def ordered_keys(records):
    if not isinstance(records, dict) or not {"sermon","worship"} <= records.keys():
        raise ValueError("Incomplete public catalogue")
    ids = [record['id'] for record in records.values()]
    if any(not re.fullmatch(r'[a-zA-Z0-9_-]{11}', v) for v in ids) or len(ids) != len(set(ids)):
        raise ValueError("Invalid or repeated YouTube ID")
    # New rows append in publication order. Keep the two original pilots together.
    keys = [k for k in reversed(records) if k.startswith("edit-")] + ["sermon", "worship"]
    if len(keys) != len(records):
        raise ValueError("Unrecognized release key")
    return keys


def render_full(template, records):
    cards = "\n".join(film(k, records[k]) for k in ordered_keys(records))
    if template.count(WATCH) != 1 or template.count(END) != 1:
        raise ValueError("Unexpected Watch section")
    a = template.index(WATCH)
    b = template.index(END, a)
    html = template[:a] + WATCH + "\n" + cards + "\n</div>\n" + PLAYER_JS + "\n" + template[b:]
    return styled(html, 'bv-films', PLAYER_CSS)


def catalogue():
    return json.loads((SOURCE / "published.json").read_text())


def attach_brownsville(dist):
    base = Path(dist)
    target = base / "brownsville"
    home, listen = base / "index.html", base / "listen/index.html"
    html = feature(home.read_text(), True)
    audio = feature(listen.read_text(), False)
    version = re.search(r"/assets/site.css[?]v=([a-z0-9]+)", html)[1]
    header = html[html.index('<a class="skip"'):html.index('</header>') + 9]
    footer = html[html.index('<footer class="site-footer">'):html.index('</footer>') + 9]
    footer += f'<script src="/assets/site.js?v={version}" defer></script></body></html>'
    template = render_full((SOURCE / "index.html").read_text(), catalogue())
    rendered = template.replace("VP_VERSION", version).replace("<!--VP_HEADER-->", header).replace("<!--VP_FOOTER-->", footer)
    target.mkdir(exist_ok=True)
    for name in FILES[1:]:
        copyfile(SOURCE / name, target / name)
    home.write_text(html)
    listen.write_text(audio)
    (target / "index.html").write_text(rendered)


PAGES = ("index.html", "listen/index.html", "brownsville/index.html")


def check_documents(pages, records):
    for name in PAGES[:2]:
        doc = pages[name]
        if doc.count(FEATURE) != 1 or FEATURE_CSS not in doc:
            raise ValueError("Missing video invitation on " + name)
    html = pages[PAGES[-1]]
    if PLAYER_CSS not in html or html.count(PLAYER_JS) != 1:
        raise ValueError("Missing playback code")
    if re.search(r'href=["\x27]https?://(?:www\.)?(?:youtube\.com/watch|youtu\.be/)', html, re.I):
        raise ValueError("External watch links are not embedded films")
    # Compare complete cards, including their individual play controls, titles and IDs.
    # Ignore order here because JSON stores may reorder keys between runs.
    section = html[html.index(WATCH):html.index(END)]
    if (section.count('<iframe ') != len(records) or section.count('<article ') != len(records)
            or '<video' in section):
        raise ValueError("Unexpected recording count or preview replacing a full recording")
    for key in ordered_keys(records):
        if section.count(film(key, records[key])) != 1:
            raise ValueError("Missing full player for " + key)


def verify_dist(dist):
    pages = {name: (Path(dist) / name).read_text() for name in PAGES}
    records = catalogue()
    check_documents(pages, records)
    print(f"Brownsville homepage, Listen and {len(records)} embedded recordings verified")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        verify_dist(ROOT / "dist")
    elif not sys.argv[1:]:
        attach_brownsville(ROOT / "dist")
    else:
        raise SystemExit("Usage: brownsville_page.py [--check]")
