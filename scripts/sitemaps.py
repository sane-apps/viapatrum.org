"""One sitemap per section, joined by an index on the canonical host."""
from collections import defaultdict
from functools import cache
from html import escape
from pathlib import Path

HEADER = '<?xml version="1.0" encoding="UTF-8"?>\n'
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def _lastmod_tag(day: str) -> str:
    return f"<lastmod>{day}</lastmod>" if day else ""


def write_sitemaps(dist: Path, origin: str, noncanonical, *, work_day, page_days: dict[str, str]) -> None:
    # HTML mtimes all equal the build date. Leave lastmod out for unknown sources.
    cached_work_day = cache(work_day)
    groups = defaultdict(list)
    for page in dist.rglob("*.html"):
        rel = page.relative_to(dist).as_posix()
        if page.name == "404.html" or rel.startswith("assets/"):
            continue
        url = "/" + rel.removesuffix("index.html")
        if url in noncanonical:
            continue
        with page.open(encoding="utf-8") as f:
            if '<meta name="robots" content="noindex' in f.read(6000):
                continue
        head, _, rest = url.strip("/").partition("/")
        group = head if head in {"works", "e", "scripture", "topics", "authors"} else "pages"
        day = cached_work_day(rest.split("/", 1)[0]) if head == "works" and rest else page_days.get(url, "")
        groups["passages" if group == "e" else group].append((url, day))

    index = []
    for name, entries in sorted(groups.items()):
        filename = f"sitemap-{name}.xml"
        (dist / filename).write_text(
            HEADER + f'<urlset xmlns="{NS}">\n'
            + "".join(f"  <url><loc>{origin}{escape(url)}</loc>{_lastmod_tag(day)}</url>\n"
                      for url, day in sorted(entries))
            + "</urlset>\n",
            encoding="utf-8",
        )
        latest = max(day for _, day in entries)
        index.append(f"  <sitemap><loc>{origin}/{filename}</loc>{_lastmod_tag(latest)}</sitemap>\n")
    (dist / "sitemap.xml").write_text(
        HEADER + f'<sitemapindex xmlns="{NS}">\n' + "".join(index) + "</sitemapindex>\n",
        encoding="utf-8",
    )
