"""Check the published route against the reviewed edition and exercise each scene."""
import hashlib
from pathlib import Path
from subprocess import check_output
from playwright.sync_api import sync_playwright
from brownsville_page import FILES

ROOT = Path(__file__).resolve().parents[1]
URL = "https://viapatrum.org/brownsville/"


def fetch(url):
    return check_output(["curl", "-fsS", "--max-time", "30", url])


def verify():
    assert b'href="/brownsville/"' in fetch("https://viapatrum.org/"), "Missing library link"
    for name in FILES:
        expected = (ROOT / "dist/brownsville" / name).read_bytes()
        actual = fetch(URL + ("" if name == "index.html" else name))
        # Cloudflare prepends these four search discovery tags before canonical.
        if name == "index.html":
            actual = actual.replace(b'<meta name="agent:instructions" content="Use this search API to find relevant content across this site with keywords or natural-language queries, instead of crawling individual pages. Results are returned in Markdown."><meta name="agent:endpoint" content="https://viapatrum.org/.well-known/search?q={query}"><meta name="agent:method" content="GET"><meta name="agent:documentation" content="https://developers.cloudflare.com/ai-search/how-to/search-for-agents/">', b"", 1)
        assert actual == expected, name
        print(name, hashlib.sha256(actual).hexdigest()[:12])
    with sync_playwright() as w:
        browser = w.chromium.launch(channel="chrome", args=["--mute-audio"])
        for width in (375, 1240):
            p = browser.new_page(viewport={"width": width, "height": 850})
            errors = []
            p.on("pageerror", lambda error: errors.append(str(error)))
            for route, theme, paper in (
                ("listen/", "dark", "rgb(21, 18, 14)"),
                ("", "light", "rgb(248, 246, 240)"),
            ):
                p.goto("https://viapatrum.org/" + route, wait_until="domcontentloaded")
                p.evaluate("value => localStorage.setItem('vp-theme', value)", theme)
                feature = p.locator(".brownsville-feature")
                box = feature.bounding_box()
                assert box and 0 <= box["y"] < 745 and box["x"] + box["width"] <= width + 1
                feature.click()
                p.wait_for_url(URL)
                p.evaluate("document.fonts.ready")
                assert p.evaluate("document.documentElement.dataset.theme") == theme
                assert p.evaluate("getComputedStyle(document.body).backgroundColor") == paper
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if route:
                    p.locator("a.brand").click()
                    p.wait_for_url("https://viapatrum.org/")
                print(width, route or "home", theme, "passed")
            assert p.locator("video").count() == 2
            for i, duration in enumerate((177, 218)):
                video = p.locator("video").nth(i)
                video.evaluate("a=>{a.muted=true;return a.play()}")
                p.wait_for_function("i=>document.querySelectorAll('video')[i].currentTime>.25", arg=i)
                assert abs(video.evaluate("a=>a.duration") - duration) < 0.2
                video.evaluate("a=>a.currentTime=60")
                p.wait_for_function("i=>document.querySelectorAll('video')[i].currentTime>60.1", arg=i)
                print(width, i, "video and seek passed")
            p.locator('.bv nav a[href="#speakers"]').click()
            assert p.locator("details").count() == 12
            assert p.evaluate("Array.from(document.querySelectorAll('video')).every(a=>a.paused)")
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
            assert not errors, errors
            p.close()
        browser.close()


if __name__ == "__main__":
    verify()
