"""Via Patrum YouTube catalog — maps live @viapatrums videos and playlists to works and Fathers."""

from __future__ import annotations

from functools import lru_cache
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "youtube.json"
CHANNEL_URL = "https://www.youtube.com/@viapatrums"


@lru_cache(maxsize=4)
def load_catalog(path: Path | None = None) -> dict:
    p = path or DATA_PATH
    if not p.is_file():
        return {"channel_url": CHANNEL_URL, "playlists": [], "videos": []}
    return json.loads(p.read_text(encoding="utf-8"))


def watch_url(video_id: str, playlist_id: str | None = None) -> str:
    base = f"https://www.youtube.com/watch?v={video_id}"
    return f"{base}&list={playlist_id}" if playlist_id else base


def playlist_url(playlist_id: str) -> str:
    return f"https://www.youtube.com/playlist?list={playlist_id}"


@lru_cache(maxsize=4)
def _indexes(path: Path | None = None) -> tuple[dict[str, list[dict]], dict[str, dict], dict[str, list[dict]], dict[str, dict]]:
    cat = load_catalog(path)
    by_work: dict[str, list[dict]] = {}
    by_author: dict[str, list[dict]] = {}
    playlists_by_id: dict[str, dict] = {}
    playlists_by_author: dict[str, dict] = {}
    for pl in cat.get("playlists") or []:
        playlists_by_id[pl["id"]] = pl
        for a in pl.get("author_slugs") or []:
            playlists_by_author.setdefault(a, pl)
    for v in cat.get("videos") or []:
        ws = v.get("work_slug")
        if ws:
            by_work.setdefault(ws, []).append(v)
        aus = v.get("author_slug")
        if aus:
            by_author.setdefault(aus, []).append(v)
    for lst in by_work.values():
        lst.sort(key=lambda x: (int(x.get("part_order") or 0), x["id"]))
    for lst in by_author.values():
        lst.sort(key=lambda x: (x.get("work_slug") or "zzz", int(x.get("part_order") or 0), x["id"]))
    return by_work, playlists_by_author, by_author, playlists_by_id


def work_videos(slug: str, *, path: Path | None = None) -> list[dict]:
    if not slug:
        return []
    return list(_indexes(path)[0].get(slug) or ())


def has_video(slug: str, *, path: Path | None = None) -> bool:
    return bool(work_videos(slug, path=path))


def author_playlist(author_slug: str, *, path: Path | None = None) -> dict | None:
    if not author_slug:
        return None
    return _indexes(path)[1].get(author_slug)


def author_videos(author_slug: str, *, path: Path | None = None) -> list[dict]:
    if not author_slug:
        return []
    return list(_indexes(path)[2].get(author_slug) or ())


def author_extra_videos(author_slug: str, published_slugs: set[str], *, path: Path | None = None) -> list[dict]:
    """Videos for an author not already shown on a published work page (compilations or unpublished works)."""
    out = []
    for v in author_videos(author_slug, path=path):
        ws = v.get("work_slug")
        if v.get("kind") == "author_compilation" or (ws and ws not in published_slugs):
            out.append(v)
    return out


def documentaries(*, path: Path | None = None) -> list[dict]:
    cat = load_catalog(path)
    return [v for v in (cat.get("videos") or []) if v.get("kind") == "documentary"]


def video_badge_html(slug: str, *, path: Path | None = None) -> str:
    return '<span class="yt-mark">video</span>' if has_video(slug, path=path) else ""


def _parts_menu(vids: list[dict], label: str, path: Path | None, *, listening: bool = False) -> str:
    """Offer the very same chapters in a work and in the listening index."""
    pls_by_id = _indexes(path)[3]
    links = []
    pl_id = next((v.get("playlist_id") for v in vids if v.get("playlist_id")), None)
    for idx, v in enumerate(vids, 1):
        lbl = v.get("part_label") or f"Part {idx}"
        dur = f' <span class="fmt-dur">{escape(v["duration"])}</span>' if v.get("duration") else ""
        href = watch_url(v["id"], v.get("playlist_id"))
        links.append(
            f'<a class="fmt-part" href="{escape(href)}" target="_blank" rel="noopener">'
            f'{escape(lbl)}{dur} <span class="fmt-ext" aria-hidden="true">↗</span></a>'
        )
    if pl_id and pl_id in pls_by_id:
        pl = pls_by_id[pl_id]
        link_class = "ls-watch fmt-part fmt-playlist" if listening else "fmt-part fmt-playlist"
        name = f'{escape(pl["title"])} playlist'
        link_text = "View playlist" if listening else name
        links.append(
            f'<a class="{link_class}" aria-label="{name}" href="{escape(playlist_url(pl_id))}" target="_blank" rel="noopener">'
            f'{link_text} <span class="fmt-ext" aria-hidden="true">↗</span></a>'
        )
    return (
        f'<details class="fmt-watch-menu">'
        f'<summary class="fmt-pill fmt-watch"><span class="fmt-play" aria-hidden="true">▶</span> '
        f'{escape(label)}</summary>'
        f'<div class="fmt-watch-panel">{"".join(links)}</div>'
        f'</details>'
    )


def work_format_bar_html(
    slug: str,
    *,
    has_audio: bool,
    author_slug: str = "",
    read_href: str = "#read",
    path: Path | None = None,
) -> str:
    """Single-row Read / Listen / Watch format strip for work reader headers."""
    vids = work_videos(slug, path=path)
    if not has_audio and not vids:
        return ""
    parts: list[str] = [
        f'<a class="fmt-pill fmt-read" href="{escape(read_href)}">Read below</a>'
    ]
    if has_audio:
        parts.append(
            f'<a class="fmt-pill fmt-listen" href="{escape(read_href)}" data-jump-audio>'
            f'<span class="fmt-ic" aria-hidden="true">♪</span> Listen (read-along)</a>'
        )
    if len(vids) == 1:
        v = vids[0]
        href = watch_url(v["id"], v.get("playlist_id"))
        dur = f' · {escape(v["duration"])}' if v.get("duration") else ""
        parts.append(
            f'<a class="fmt-pill fmt-watch" href="{escape(href)}" target="_blank" rel="noopener">'
            f'<span class="fmt-play" aria-hidden="true">▶</span> Watch on YouTube{dur}'
            f' <span class="fmt-ext" aria-hidden="true">↗</span></a>'
        )
    elif len(vids) > 1:
        parts.append(_parts_menu(vids, f"Watch on YouTube ({len(vids)} parts)", path))
    return f'<div class="work-formats" role="group" aria-label="Formats for this work">{"".join(parts)}</div>'


def author_youtube_fact(author_slug: str, *, path: Path | None = None) -> tuple[str, str] | None:
    """Returns ("YouTube", html_link) for an author page <dl class="fa-facts">, or None."""
    pl = author_playlist(author_slug, path=path)
    if pl:
        n = int(pl.get("count") or 0)
        suffix = f" ({n} video{'s' if n != 1 else ''})" if n else ""
        return (
            "YouTube",
            f'<a class="fa-yt-link" href="{escape(playlist_url(pl["id"]))}" target="_blank" rel="noopener">'
            f'Watch {escape(pl["title"])} playlist{suffix} ↗</a>',
        )
    vids = author_videos(author_slug, path=path)
    if len(vids) == 1:
        v = vids[0]
        dur = f' ({escape(v["duration"])})' if v.get("duration") else ""
        return (
            "YouTube",
            f'<a class="fa-yt-link" href="{escape(watch_url(v["id"]))}" target="_blank" rel="noopener">'
            f'Watch on YouTube{dur} ↗</a>',
        )
    if len(vids) > 1:
        return (
            "YouTube",
            f'<a class="fa-yt-link" href="{escape(CHANNEL_URL)}" target="_blank" rel="noopener">'
            f'{len(vids)} videos on YouTube ↗</a>',
        )
    return None


def author_extra_videos_html(author_slug: str, published_slugs: set[str], *, path: Path | None = None) -> str:
    """Compact YouTube list on a Father page for compilations or works not yet published as text."""
    extras = author_extra_videos(author_slug, published_slugs, path=path)
    if not extras:
        return ""
    lis = []
    for v in extras:
        title = v["title"]
        if " — " in title:
            title = title.split(" — ", 1)[1]
        dur = f'<span class="work-count">{escape(v["duration"])}</span>' if v.get("duration") else ""
        href = watch_url(v["id"], v.get("playlist_id"))
        lis.append(
            f'<li><a href="{escape(href)}" target="_blank" rel="noopener">'
            f'<span class="work-title">{escape(title)}</span> {dur}'
            f'<span class="yt-mark">video ↗</span></a></li>'
        )
    return f'<div class="fa-yt-extras"><h2><span>Also on YouTube</span><span>{len(extras)}</span></h2><ul class="card-list author-works">{"".join(lis)}</ul></div>'


def listen_watch_link_html(slug: str, work_title: str = "", *, path: Path | None = None) -> str:
    """Inline Watch link beside a work row on /listen/."""
    vids = work_videos(slug, path=path)
    if not vids:
        return ""
    if len(vids) > 1:
        return _parts_menu(vids, f"Watch ({len(vids)})", path, listening=True)
    v0 = vids[0]
    href = watch_url(v0["id"], v0.get("playlist_id"))
    aria = f"Watch {work_title} on YouTube" if work_title else "Watch on YouTube"
    return (
        f'<a class="ls-watch" href="{escape(href)}" target="_blank" rel="noopener" '
        f'aria-label="{escape(aria)}"><span aria-hidden="true">▶</span> Watch ↗</a>'
    )


def listen_extra_groups_html(published_slugs: set[str], *, path: Path | None = None) -> str:
    """Extra /listen/ groups for Paradise Lost (12 books) and other YouTube-only readings/essays."""
    cat = load_catalog(path)
    groups: list[str] = []

    pl_vids = work_videos("paradise-lost", path=path)
    if pl_vids:
        watch = _parts_menu(pl_vids, f"Watch ({len(pl_vids)})", path, listening=True)
        groups.append(
            f'<section class="ls-group" data-has-video="1">'
            f'<h2><a href="/paradise-lost/">John Milton</a> <span class="author-dates">AD 1674</span></h2>'
            f'<ul class="ls-list">'
            f'<li class="ls-row" data-has-video="1">'
            f'<a class="ls-work" href="/paradise-lost/"><span class="t">Paradise Lost, in Modern English</span>'
            f'<span class="c">12 books</span></a>'
            f'{watch}'
            f'</li></ul></section>'
        )

    extras: list[dict] = []
    for v in cat.get("videos") or []:
        ws = v.get("work_slug")
        kind = v.get("kind")
        if kind == "paradise_lost":
            continue
        if kind in ("documentary", "author_compilation") or (ws and ws not in published_slugs):
            extras.append(v)
    if extras:
        lis = []
        for v in extras:
            href = watch_url(v["id"], v.get("playlist_id"))
            dur = f'<span class="c">{escape(v["duration"])}</span>' if v.get("duration") else ""
            lis.append(
                f'<li class="ls-row" data-has-video="1">'
                f'<a class="ls-work" href="{escape(href)}" target="_blank" rel="noopener">'
                f'<span class="t">{escape(v["title"])}</span>{dur}</a>'
                f'<a class="ls-watch" href="{escape(href)}" target="_blank" rel="noopener" '
                f'aria-label="Watch {escape(v["title"])} on YouTube"><span aria-hidden="true">▶</span> Watch ↗</a>'
                f'</li>'
            )
        groups.append(
            f'<section class="ls-group ls-group-yt" data-has-video="1">'
            f'<h2><a href="{escape(CHANNEL_URL)}" target="_blank" rel="noopener">More on YouTube ↗</a> '
            f'<span class="author-dates">{len(extras)} videos</span></h2>'
            f'<ul class="ls-list">{"".join(lis)}</ul></section>'
        )

    return "".join(groups)


if __name__ == "__main__":
    cat = load_catalog()
    vids = cat.get("videos") or []
    pls = cat.get("playlists") or []
    ids = [v["id"] for v in vids]
    assert len(ids) == len(set(ids)), "duplicate video ids"
    assert all(len(i) == 11 for i in ids), "invalid video id length"
    print(f"youtube_catalog ok: {len(vids)} videos, {len(pls)} playlists")
