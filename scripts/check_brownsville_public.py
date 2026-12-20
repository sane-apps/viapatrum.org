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
    assert not card.locator('img, button.launch, video, template').count()
    frame = card.locator("iframe")
    frame.wait_for(state="visible")
    frame.scroll_into_view_if_needed()
    src = frame.get_attribute("src")
    assert src.startswith("https://www.youtube-nocookie.com/embed/" + vid + "?")
    assert 'autoplay=1' not in src and frame.get_attribute('loading') == 'lazy'
    assert p.url.split("#")[0] == URL
    bounds = frame.bounding_box()
    assert bounds["height"] >= 200 and bounds['x'] + bounds['width'] <= p.viewport_size['width']
    assert bounds['width'] <= card.bounding_box()['width']
    player = frame.element_handle().content_frame()
    # Inspect YouTube's own poster and play control. The background check never presses play.
    player.wait_for_function("""id => {
        const visible = el => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0;
        const matches = url => url.includes('ytimg.com/') && url.includes('/' + id + '/');
        return [...document.querySelectorAll('img,[style*="ytimg.com"],.ytp-cued-thumbnail-overlay-image,.ytmVideoCoverThumbnail')]
           .some(el=>visible(el) && (matches(el.currentSrc||'') || matches(getComputedStyle(el).backgroundImage)));
    }""",arg=vid,timeout=20000)
    button = player.locator('button[aria-label="Play video"]:visible,button.ytp-large-play-button:visible').first
    button.wait_for(state="visible",timeout=15000)
    print("native YouTube thumbnail and play control", vid)
    shot("poster-" + vid)
    if delivery:
        assert player.evaluate("!Array.from(document.querySelectorAll('video')).some(v=>!v.paused)")
        return
    if keyboard:
        button.focus()
        button.press("Enter")
    else:
        button.click()
    player.wait_for_function(
        """() => Array.from(document.querySelectorAll('video')).some(
            a => a.readyState >= 2 && a.currentTime > .25 && a.videoWidth > 0 && !a.paused)""", timeout=22000)
    movie = player.locator("video").first
    seconds = movie.evaluate("v=>v.duration")
    assert abs(seconds - duration) < 1.2, (vid, seconds, duration)
    print("embedded playback", vid, seconds)
    shot('playing-' + vid)
    for other in p.locator('.screen iframe').all():
        if other.get_attribute('src') == src:
            continue
        peer = other.element_handle().content_frame()
        if peer and peer.url.startswith('https://www.youtube-nocookie.com/'):
            peer.wait_for_function("!Array.from(document.querySelectorAll('video')).some(v=>!v.paused)", timeout=7000)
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
            errors = []
            p.on("pageerror", lambda error: errors.append(str(error)))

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
                assert p.locator('#watch iframe').count() == len(records)
                if proof:
                    # A document load event can precede the native YouTube poster by several frames.
                    for frame in p.locator('#watch iframe').all()[:2 if width > 740 else 1]:
                        yt = frame.element_handle().content_frame()
                        yt.locator('button[aria-label="Play video"]:visible,button.ytp-large-play-button:visible').first.wait_for(timeout=20000)
                        yt.wait_for_function("""() => [...document.querySelectorAll('img,[style*="ytimg.com"],.ytp-cued-thumbnail-overlay-image,.ytmVideoCoverThumbnail')]
                            .some(n => (n.currentSrc||getComputedStyle(n).backgroundImage).includes('ytimg.com/vi'))""",timeout=15000)
                    p.wait_for_timeout(450)
                shot("watch-" + theme)
                if route:
                    p.locator("a.brand").click()
                    p.wait_for_url(ORIGIN)
                print(width, route or "home", theme, "passed")
            if preview:
                p.unroute_all()
            assert not p.locator('.screen video,button.launch').count()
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
            p.wait_for_function("document.querySelectorAll('#watch iframe').length===0")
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
            p.wait_for_function("n=>document.querySelectorAll('#watch iframe').length===n", arg=len(ids))
            assert p.locator(".film iframe:visible").count() == len(ids)
            for vid in ids:
                assert ('/embed/' + vid + '?') in p.locator(f'article[data-video="{vid}"] iframe').get_attribute("src")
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
    args.add_argument('--delivery', action='store_true', help='Check site and YouTube thumbnails without starting playback')
    opt = args.parse_args()
    verify(opt.preview, opt.proof_dir, opt.all_films, opt.delivery)
