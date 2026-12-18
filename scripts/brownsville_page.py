"""Attach only the reviewed public edition, never private production material."""
from pathlib import Path
from shutil import copyfile
import re
import json
from html import escape

FILES = ("index.html", "01.mp3", "03.mp3", "05.mp3", "10.mp3", "sermon.jpg", "worship.jpg",
         "sermon.mp4", "worship.mp4", "sermon.vtt")


def attach_brownsville(dist):
    source = Path(__file__).resolve().parents[1] / "data" / "brownsville"
    target = Path(dist) / "brownsville"
    target.mkdir(exist_ok=True)
    for name in FILES:
        copyfile(source / name, target / name)
    home = Path(dist) / "index.html"
    html = home.read_text()
    html = html.replace("Listen to the Brownsville Revival", "Brownsville Revival · Watch &amp; listen").replace("Brownsville Revival audio archive", "Brownsville Revival archive")
    anchor = '<li><a href="/about/">About Via Patrum</a></li>'
    link = '<li><a href="/brownsville/">Brownsville Revival archive</a></li>'
    feature = ('<a class="brownsville-feature" href="/brownsville/" '
               'style="display:flex;align-items:center;justify-content:center;gap:.55em;'
               'width:fit-content;max-width:100%;padding:.55em 1.1em;'
               'border:1px solid var(--rule);border-radius:2rem;background:var(--leaf);'
               'color:var(--lapis);font:600 1.08rem/1.3 var(--font-body)">'
               '<span aria-hidden="true" style="color:var(--rubric)">▶</span>'
               'Brownsville Revival · Watch &amp; listen</a>')
    focus = '<ul class="vp-focus"'
    if feature not in html:
        if html.count(focus) != 1:
            raise ValueError("Missing homepage shortcuts")
        html = html.replace(focus, feature + "\n  " + focus)
    listen = Path(dist) / "listen" / "index.html"
    audio = listen.read_text()
    audio = audio.replace("Listen to the Brownsville Revival", "Brownsville Revival · Watch &amp; listen")
    if feature not in audio:
        if audio.count("</h1>") != 1:
            raise ValueError("Missing Listen heading")
        audio = audio.replace("</h1>", "</h1>" + feature)
    listen.write_text(audio)
    if link not in html:
        if html.count(anchor) != 1:
            raise ValueError("Check the Brownsville link in the homepage footer")
        html = html.replace(anchor, anchor + link)
    home.write_text(html)
    page = target / "index.html"
    version = re.search(r"/assets/site.css[?]v=([a-z0-9]+)", html)[1]
    header = html[html.index('<a class="skip"'):html.index('</header>') + 9]
    footer = html[html.index('<footer class="site-footer">'):html.index('</footer>') + 9]
    footer += f'<script src="/assets/site.js?v={version}" defer></script></body></html>'
    template = page.read_text()
    catalogue = source / "published.json"
    if catalogue.exists():
        template = render_full(template, json.loads(catalogue.read_text()))
    page.write_text(template.replace("VP_VERSION", version)
                    .replace("<!--VP_HEADER-->", header).replace("<!--VP_FOOTER-->", footer))


def render_full(template, records):
    seen = set()
    for key, record in sorted(records.items()):
        vid = record["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid) or vid in seen:
            raise ValueError("Invalid or repeated YouTube ID")
        seen.add(vid)
        title = escape(record["title"])
        intro = escape(record["description"].split("\n")[0])
        duration = int(record["seconds"])
        label = f"{duration // 60}:{duration % 60:02d}"
        url = "https://www.youtube.com/watch?v=" + vid
        full = f'<p><a href="{url}">Watch full video on YouTube · {label}</a></p>'
        if key in ("sermon", "worship"):
            start = template.index(f'src="{key}.mp4"')
            end = template.index('</div></article>', start)
            template = template[:end] + full + template[end:]
        else:
            end = template.index('</div>\n<div id="listen"')
            template = template[:end] + f'<article class="film"><div class="caption"><h2>{title}</h2><p>{intro}</p>{full}</div></article>' + template[end:]
    return template


if __name__ == "__main__":
    attach_brownsville("dist")
