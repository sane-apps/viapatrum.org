"""Verify exact site delivery, the real YouTube player, navigation and each audio scene."""
import argparse
import hashlib
import json
from pathlib import Path
from subprocess import check_output
from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright
from brownsville_page import FILES, ROOT, PAGES, catalogue, check_documents

ORIGIN = "https://viapatrum.org/"
URL = ORIGIN + "brownsville/"


def fetch(url):
    return check_output(["curl", "-fsS", "--max-time", "30", url])


def verify_bytes():
    # The main builder recreates dist/ during its run. Only compare to a verified
    # deployment and reject a snapshot that changes while downloading the files.
    snapshot = ROOT / "outputs/ship-last"
    receipt = snapshot / "receipt.json"
    pinned = receipt.read_bytes()
    if json.loads(pinned).get('verified') is not True:
        raise ValueError("No confirmed live release")
    pages = {name: fetch(ORIGIN + name[:-10]).decode() for name in PAGES}
    check_documents(pages, catalogue())
    for name in FILES:
        expected = (snapshot / "dist/brownsville" / name).read_bytes()
        actual = pages[PAGES[-1]].encode() if name == "index.html" else fetch(URL + name)
        # Cloudflare prepends these four search discovery tags before canonical.
        if name == "index.html":
            actual = actual.replace(b'<meta name="agent:instructions" content="Use this search API to find relevant content across this site with keywords or natural-language queries, instead of crawling individual pages. Results are returned in Markdown."><meta name="agent:endpoint" content="https://viapatrum.org/.well-known/search?q={query}"><meta name="agent:method" content="GET"><meta name="agent:documentation" content="https://developers.cloudflare.com/ai-search/how-to/search-for-agents/">', b"", 1)
        assert actual == expected, name
        print(name, hashlib.sha256(actual).hexdigest()[:12])
    if receipt.read_bytes() != pinned:
        raise ValueError("Release changed during verification")


def verify_film(p, vid, duration, keyboard, failures, shot, delivery):
    card = p.locator(f'article[data-video="{vid}"]')
    button = card.locator("button.launch")
    assert button.is_visible()
    button.scroll_into_view_if_needed()
    button.locator("img").evaluate("img=>img.decode()")
    if keyboard:
        button.focus()
        button.press("Enter")
    else:
        button.click()
    frame = card.locator("iframe")
    frame.wait_for(state="visible")
    assert frame.get_attribute("src").startswith("https://www.youtube-nocookie.com/embed/" + vid + "?")
    assert p.locator("iframe").count() == 1 and p.url.split("#")[0] == URL
    assert frame.bounding_box()["height"] >= 200
    if delivery:
        print('iframe target verified without a YouTube play request', vid)
        return
    player = frame.element_handle().content_frame()
    player.wait_for_function(
        """() => Array.from(document.querySelectorAll('video')).some(
            a => a.readyState >= 2 && a.currentTime > .25 && a.videoWidth > 0 && !a.paused)""", timeout=22000)
    movie = player.locator("video").first
    seconds = movie.evaluate("v=>v.duration")
    assert abs(seconds - duration) < 1.2, (vid, seconds, duration)
    print("embedded playback", vid, seconds)
    shot('playing-' + vid)
    target = int(seconds * .6)
    # Exercise the embedded player's own seek UI. Direct currentTime writes can
    # leave its streaming buffer on the previous chunk.
    box = frame.bounding_box()
    p.mouse.move(box["x"] + box["width"] * .6, box["y"] + box["height"] - 52)
    bar = player.locator('[role="slider"][aria-label*="Seek" i]').first
    bounds = bar.bounding_box(timeout=4500)
    p.mouse.click(bounds["x"] + bounds["width"] * .60, bounds["y"] + bounds["height"] * .5)
    margin = max(3, seconds * 3 / bounds["width"])
    try:
        player.wait_for_function(
            """([t,m])=>{let a=document.querySelector('video');return !a.paused && !a.seeking
            && a.readyState >= 2 && Math.abs(a.currentTime-t)<m}""", arg=[target, margin], timeout=30000)
        landed = movie.evaluate("v=>v.currentTime")
        player.wait_for_function("t=>document.querySelector('video').currentTime>t+.2", arg=landed, timeout=9000)
    except BrowserTimeout:
        # Keep testing the remaining recordings and navigation. A stall still fails the run.
        failures.append((vid, "long seek stalled", target))
        print("provider check failed", failures[-1])
        return
    assert player.url.startswith("https://www.youtube-nocookie.com/embed/" + vid + "?")
    print("played on page", vid, seconds, "seek passed", target)


def verify(preview=False, proof=None, all_films=False, delivery=False):
    records = catalogue()
    if preview:
        from brownsville_refresh import changes
        _, pages = changes(ROOT / "outputs/ship-last", ROOT / "dist", records, check_tree=False)
    else:
        verify_bytes()
    failures = []
    with sync_playwright() as w:
        browser = w.chromium.launch(channel="chrome", args=["--mute-audio"])
        for width in (375, 1240):
            p = browser.new_page(locale="en-US", viewport={"width": width, "height": 850})
            if preview:
                for name in PAGES:
                    p.route(ORIGIN + name[:-10], lambda r, request, n=name: r.fulfill(
                        status=200, body=pages[n], content_type="text/html; charset=utf-8"))
            errors, embeds = [], []
            p.on("pageerror", lambda error: errors.append(str(error)))
            p.on("request", lambda req: embeds.append(req.url) if 'youtube-nocookie.com/embed/' in req.url else None)

            def shot(name):
                if proof:
                    p.screenshot(path=proof / f"{'preview' if preview else 'live'}-{name}-{width}.jpg", quality=82)

            for route, theme, paper in (
                ("listen/", "dark", "rgb(21, 18, 14)"),
                ("", "light", "rgb(248, 246, 240)"),
            ):
                p.goto(ORIGIN + route, wait_until="load")
                p.evaluate("value => {localStorage.setItem('vp-theme', value);document.documentElement.dataset.theme=value}", theme)
                p.evaluate("document.fonts.ready")
                feature = p.locator(".brownsville-feature")
                box = feature.bounding_box()
                assert box and 0 <= box["y"] < 745 and box["x"] + box["width"] <= width + 1, box
                assert "Watch videos" in feature.inner_text() and box["height"] >= 70
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), route
                shot("listen" if route else "home")
                feature.click()
                p.wait_for_url(URL)
                p.evaluate("document.fonts.ready")
                assert p.evaluate("document.documentElement.dataset.theme") == theme
                assert p.evaluate("getComputedStyle(document.body).backgroundColor") == paper
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                p.locator('#watch img').first.evaluate('img=>img.decode()')
                shot("watch-" + theme)
                if route:
                    p.locator("a.brand").click()
                    p.wait_for_url(ORIGIN)
                print(width, route or "home", theme, "passed")
            if preview:
                p.unroute_all()
            if delivery:
                # Exercise the site's click handlers without generating artificial views.
                # This is a delivery check only. Default (manual) mode tests actual streaming.
                p.route('https://www.youtube-nocookie.com/embed/**',
                        lambda r: r.fulfill(status=200, content_type="text/html", body="<title>Delivery test</title>"))
            assert not embeds and not p.locator("iframe,video").count(), "Unexpected preloaded player"
            ids = p.locator("article.film").evaluate_all("a=>a.map(v=>v.dataset.video)")
            expected = {v["id"]: v["seconds"] for v in records.values()}
            assert len(ids) == len(expected) and set(ids) == set(expected)
            assert not p.locator('a[href*="youtube.com/watch"]').count()
            # Check the newest recording plus the original sermon and worship every time.
            # Validate every card statically even on large collections.
            sample = dict.fromkeys(ids if all_films else [ids[0], records["sermon"]["id"], records["worship"]["id"]])
            for i, vid in enumerate(sample):
                verify_film(p, vid, expected[vid], keyboard=(i == 0), failures=failures, shot=shot, delivery=delivery)
            p.locator('.bv nav a[href="#speakers"]').click()
            p.locator("iframe").wait_for(state="detached")
            assert p.locator("details").count() == 12
            p.locator("#speakers input").fill("cooley")
            assert p.locator("details:visible").count() == 1
            p.locator("#speakers input").fill("")
            assert p.locator("details:visible").count() == 12
            for key in ("history", "listen"):
                p.locator(f'.bv nav a[href="#{key}"]').click()
                assert p.locator("#" + key).is_visible()
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert p.locator("#buttons button").count() == 4
            for i, name in enumerate(f for f in FILES if f.endswith(".mp3")):
                p.locator("#buttons button").nth(i).click()
                p.wait_for_function("""name => {
                    const a = document.querySelector('audio');
                    return a.currentSrc.endsWith('/' + name) && !a.paused &&
                        a.currentTime > .1 && a.duration > 29;
                }""", arg=name)
                print(width, name, p.locator("audio").evaluate("a=>a.duration"))
            p.locator("#buttons button").first.click()
            p.wait_for_function("document.querySelector('audio').readyState>2")
            p.locator("audio").evaluate("e=>e.currentTime=e.duration-.2")
            p.wait_for_function("document.querySelector('#title').textContent.includes('sings')")
            p.locator('.bv nav a[href="#watch"]').click()
            assert p.locator("audio").evaluate("e=>e.paused")
            assert p.locator("button.launch:visible").count() == len(ids)
            assert len(p.context.pages) == 1 and not errors, errors
            p.close()
        browser.close()
    if failures:
        raise RuntimeError(f"Unresolved playback checks {failures}")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--preview", action="store_true")
    args.add_argument("--proof-dir", type=Path)
    args.add_argument("--all-films", action="store_true")
    args.add_argument('--delivery', action='store_true', help='Check live site and iframe targets without playing YouTube')
    opt = args.parse_args()
    verify(opt.preview, opt.proof_dir, opt.all_films, opt.delivery)
