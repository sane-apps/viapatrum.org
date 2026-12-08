#!/usr/bin/env python3
"""Check every generated local link and fragment after building."""
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
import concurrent.futures
import hashlib
import re
import json
import argparse
import sys
import time
from urllib.request import HTTPError, Request, urlopen

ROOT = Path(__file__).resolve().parents[1] / 'dist'
class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()
        self.duplicates = set()
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            if attrs['id'] in self.ids:
                self.duplicates.add(attrs['id'])
            self.ids.add(attrs['id'])
        if tag in ('a', 'link', 'script', 'img'):
            href = attrs.get('href') or attrs.get('src')
            if href:
                self.links.append(href)

def default_quality(root):
    """The build's own quality receipt (dist -> dist.catalogue-quality.json),
    or the shared outputs/ copy that older builds wrote."""
    own = root.parent / (root.name + ".catalogue-quality.json")
    return own if own.is_file() else Path(__file__).resolve().parents[1] / "outputs/catalogue-quality.json"


def _parse_html(path: Path):
    page = Page()
    page.feed(path.read_text())
    return path.resolve(), page


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", metavar="ORIGIN", help="check the deployed site at ORIGIN instead of local links")
    parser.add_argument("--root", type=Path, default=ROOT, help="built site to check or compare against (default dist/)")
    parser.add_argument("--quality", type=Path, default=None,
                        help="catalogue-quality receipt with held_works (default: the one next to --root)")
    args = parser.parse_args()
    ROOT = args.root.resolve()
    if args.live:
        live_origin(args.live.rstrip("/"), ROOT, args.quality or default_quality(ROOT))
        return
    html_files = list(ROOT.rglob('*.html'))
    pages = {}
    if len(html_files) >= 64:
        with concurrent.futures.ProcessPoolExecutor(max_workers=6) as ex:
            for resolved, page in ex.map(_parse_html, html_files, chunksize=64):
                pages[resolved] = page
    else:
        for path in html_files:
            resolved, page = _parse_html(path)
            pages[resolved] = page
    errors = Counter()
    checked = 0
    # /dl/<key> is served from R2 by functions/dl; it must name an uploaded file.
    lib_path = ROOT / 'data' / 'library-files.json'
    library = json.loads(lib_path.read_text()) if lib_path.is_file() else {}
    for path, page in pages.items():
        for duplicate in page.duplicates:
            errors[f'Duplicate id {path.relative_to(ROOT)}#{duplicate}'] += 1
        for href in page.links:
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            checked += 1
            if url.path.startswith('/dl/'):
                if url.path[4:] not in library:
                    errors[f'Download not uploaded {url.path}'] += 1
                continue
            target = (ROOT / url.path.lstrip('/') if url.path.startswith('/') else path.parent / url.path).resolve() if url.path else path
            if target.is_dir():
                target /= 'index.html'
            if not target.exists():
                errors[f'Missing destination {url.path}'] += 1
            elif url.fragment and target in pages and unquote(url.fragment) not in pages[target].ids:
                errors[f'Missing fragment {url.path}#{url.fragment}'] += 1
    print(f'{len(pages)} pages; {checked} local links; {len(errors)} failures')
    for error, count in errors.most_common(20):
        print(f'{count} × {error}')
    if not pages or errors:
        raise SystemExit(1)

def live_origin(origin, site, quality):
    """Bounded production check: current bytes and every withheld work URL.

    site is the folder that was uploaded (ship.sh passes its stage), and
    quality is that build's receipt, so a test build run during the ship
    cannot change what this compares against.
    """
    root = Path(__file__).resolve().parents[1]
    receipt = {"origin": origin, "site": str(site), "quality": str(quality), "checks": [], "held": 0}
    held = json.loads(Path(quality).read_text())["held_works"]
    paths = ["/", "/works/", "/data/search/manifest.json"]
    expected = {p: hashlib.sha256((site / p.lstrip("/") / ("index.html" if p.endswith("/") else "")).read_bytes()).hexdigest()
                for p in paths}
    css = next((p for p in (site / "assets").glob("site.css")), None)
    js = next((p for p in (site / "assets").glob("site.js")), None)
    # Fetch the versioned URL pages actually load; the bare path can sit in the edge cache.
    home = (site / "index.html").read_text(encoding="utf-8")
    for asset in (css, js):
        if asset:
            ver = re.search(r"/assets/" + re.escape(asset.name) + r"\?v=([0-9a-f]+)", home)
            paths.append("/assets/" + asset.name + (f"?v={ver.group(1)}" if ver else ""))
            expected[paths[-1]] = hashlib.sha256(asset.read_bytes()).hexdigest()
    paths.extend("/works/" + w["slug"] + "/" for w in held)
    receipt["held"] = len(held)
    def fetch(path):
        req = Request(origin + path, headers={"User-Agent": "fathers-live-gate/1"})
        try:
            with urlopen(req, timeout=12) as response:
                body = response.read()
                status = response.status
                headers = dict(response.headers.items())
        except HTTPError as exc:
            try:
                body = exc.read()
            except Exception as read_exc:  # noqa: BLE001 - a slow 404 body is a miss for the retry loop below
                return {"path": path, "error": f"HTTP {exc.code}, body read failed: {read_exc}"}
            status = exc.code
            headers = dict(exc.headers.items())
        except Exception as exc:
            return {"path": path, "error": str(exc)}
        # Cloudflare Web Analytics and Search for Agents inject tags into HTML responses at the edge.
        body = re.sub(rb"<!-- Cloudflare Pages Analytics -->|<script[^>]*static\.cloudflareinsights\.com/beacon[^>]*></script>(<!-- Cloudflare Pages Analytics -->)?\n?", b"", body)
        body = re.sub(rb'<meta name="agent:(?:instructions|endpoint|method|documentation)"[^>]*>', b"", body)
        row = {"path": path, "status": status, "sha256": hashlib.sha256(body).hexdigest(),
               "cache": headers.get("cf-cache-status"), "age": headers.get("age")}
        if path.startswith("/works/") and path.endswith("/") and path not in ("/works/",):
            row["ok"] = status == 404 and b"Page unavailable" in body and not any(x in body.decode("utf-8", "ignore") for x in ("Lemma-led open", "Rem early", "Rem mid", "Rem CLOSEOUT"))
        else:
            row["ok"] = status == 200 and row["sha256"] == expected[path]
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        rows = list(pool.map(fetch, paths))
    failed = [r for r in rows if not r.get("ok")]
    # Custom domain bytes can lag the Pages deployment. Retry the misses only.
    for attempt in range(1, 19):
        if not failed:
            break
        time.sleep(10)
        again = {}
        for row in failed:
            if "path" not in row:
                continue
            again[row["path"]] = fetch(row["path"])
        rows = [again.get(row.get("path"), row) if not row.get("ok") else row for row in rows]
        failed = [r for r in rows if not r.get("ok")]
        print("live retry %d failed %d" % (attempt, len(failed)), flush=True)
    receipt["checks"] = rows
    (root / "outputs/catalogue-live.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"origin": origin, "checked": len(rows), "held": len(held), "failed": len(failed)}), flush=True)
    if failed:
        for row in failed[:20]:
            print(json.dumps(row), file=sys.stderr)
        raise SystemExit(1)
if __name__ == '__main__':
    main()
