// End-to-end check of the free downloads shelf (downloads page and /dl/).
//
//   node scripts/downloads_e2e.cjs <base-url> <out-dir>
//
// Safe on live: it reads pages and asks /dl/ for headers and the check box
// only, never a whole file. Checks the shelf lists works with its writers
// closed, search, filters, the back button, the keyboard, #shelf and a visit
// without JavaScript, the phone layout has no sideways scroll, HEAD /dl/<file> stays open
// (size checks), and a GET without the human-check cookie gets the Turnstile
// box (403), or the file when the check is switched off (no TURNSTILE_SECRET).
// The library pass and its unlock flow are retired (2026-10-22).
// Headless Brave on the Mac, Playwright's own Chromium elsewhere; screenshots
// in <out-dir>.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");

const [base, out] = process.argv.slice(2);
if (!base || !out) { console.error("usage: downloads_e2e.cjs <base> <out-dir>"); process.exit(2); }
fs.mkdirSync(out, { recursive: true });
const BRAVE = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser";
const results = [];
const ok = (name) => { results.push({ name, ok: true }); console.log("PASS", name); };

(async () => {
  const browser = await chromium.launch({ executablePath: fs.existsSync(BRAVE) ? BRAVE : undefined, headless: true });
  const errors = [];
  try {
    const shot = async (page, name) => page.screenshot({ path: path.join(out, name), fullPage: false });
    const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, colorScheme: "dark" });
    const page = await ctx.newPage();
    // The /dl/ probe below expects a 403, which the browser also logs as an error.
    page.on("console", (m) => { if (m.type() === "error" && !(m.location().url.includes("/dl/") && m.text().includes("403"))) errors.push(m.text()); });
    page.on("pageerror", (e) => errors.push(String(e)));

    await page.goto(base + "/downloads/", { waitUntil: "networkidle" });
    await shot(page, "01-hero-dark.png");
    const total = await page.locator(".dl-w").count();
    assert.ok(total > 50, "shelf lists works");
    assert.equal(await page.locator(".dl-g details[open]").count(), 0, "writers start closed");
    assert.ok(await page.locator("#dl-q").evaluate((e) => e.getBoundingClientRect().bottom < 400), "search box is at the top");
    assert.equal(await page.locator("[data-buy], .lemonsqueezy-button, [data-open-key]").count(), 0, "no checkout or key entry");
    ok(`shelf lists ${total} works, no checkout`);
    const shown = () => page.locator(".dl-w:visible").count();
    const count = () => page.locator("[data-count]").innerText();
    for (const name of ["Polycarp", "Origen"]) {
      await page.fill("#dl-q", name);
      const hits = await page.locator(".dl-w:not([hidden])").count();
      assert.ok(hits >= 1 && hits < total);
      assert.equal(await shown(), hits, "search opens the writers it matches");
      assert.equal(await count(), hits === 1 ? "1 work" : `${hits} works`);
      ok(`search ${name}: ${hits} of ${total}`);
    }
    await shot(page, "04-searched-dark.png");
    // The view survives a visit to a reading page.
    const before = await shown();
    await page.goto(base + "/downloads/logos/");
    await page.goBack({ waitUntil: "networkidle" });
    assert.equal(await page.inputValue("#dl-q"), "Origen");
    assert.equal(await shown(), before);
    ok("back button returns to the same search");
    await page.fill("#dl-q", "zzzznotawork");
    assert.equal(await page.locator(".dl-empty").isVisible(), true);
    await page.click("[data-clear]");
    assert.equal(await page.locator(".dl-empty").isVisible(), false);
    assert.equal(await page.locator(".dl-w:not([hidden])").count(), total);
    assert.equal(await page.locator(".dl-g details[open]").count(), 0, "clearing closes the writers again");
    assert.equal(new URL(page.url()).search, "");
    ok("nothing found says so, and one button brings the shelf back");

    let sum = 0;
    const listed = page.locator(".dl-w:not([hidden])");
    for (const era of await page.locator(".dl-era").evaluateAll((s) => s.map((e) => e.dataset.era))) {
      await page.selectOption("#dl-era", era);
      assert.equal(await page.locator(".dl-era:visible").count(), 1);
      const inEra = await listed.count();
      sum += inEra;
      await page.check("#dl-audio");
      const heard = await listed.count();
      assert.ok(heard > 0 && heard <= inEra);
      assert.equal(await page.locator(".dl-w:not([hidden]):not([data-audio])").count(), 0);
      await page.uncheck("#dl-audio");
    }
    assert.equal(sum, total, "the eras hold every work once");
    await page.selectOption("#dl-era", "");
    ok("era and audiobook filters");

    await page.focus("#dl-q");
    for (const id of ["dl-era", "dl-audio"]) {
      await page.keyboard.press("Tab");
      assert.equal(await page.evaluate(() => document.activeElement.id), id);
    }
    const writer = page.locator(".dl-g summary").first();
    await writer.focus();
    await page.keyboard.press("Enter");
    assert.equal(await page.locator(".dl-g details[open]").count(), 1);
    await page.keyboard.press("Tab");
    const focus = await page.evaluate(() => {
      const e = document.activeElement, r = e.getBoundingClientRect(), bar = document.querySelector(".dl-tools").getBoundingClientRect();
      return { title: e.className, line: getComputedStyle(e).outlineStyle, clear: r.top >= bar.bottom || bar.top > r.bottom };
    });
    assert.deepEqual(focus, { title: "dl-title", line: "solid", clear: true });
    assert.deepEqual(await page.locator(".dl-tools :is(input, select)").evaluateAll((es) => es.map((e) => e.labels.length)), [1, 1, 1]);
    ok("keyboard: toolbar, writer and work in order, focus shown and labelled");

    await page.goto("about:blank");
    await page.goto(base + "/downloads/#shelf", { waitUntil: "networkidle" });
    const land = await page.evaluate(() => {
      const y = (s) => document.querySelector(s).getBoundingClientRect();
      return y(".dl-tools").top - y(".site-header").bottom;
    });
    assert.ok(Math.abs(land) < 3, `#shelf lands under the header (off by ${land}px)`);
    await page.evaluate(() => scrollBy({ top: 1200, behavior: "instant" }));
    assert.ok(await page.locator("#dl-q").evaluate((e) => { const r = e.getBoundingClientRect(); return r.top > 0 && r.bottom < 200; }), "toolbar stays in reach");
    ok("#shelf lands on the shelf and the toolbar stays while scrolling");

    const plain = await browser.newContext({ viewport: { width: 1360, height: 900 }, javaScriptEnabled: false });
    const np = await plain.newPage();
    await np.goto(base + "/downloads/");
    assert.equal(await np.locator(".dl-tools").isVisible(), false);
    const many = np.locator(".dl-g").first();
    assert.equal(await many.locator(".dl-f:visible").count(), 0);
    await many.locator("summary").click();
    assert.ok(await many.locator(".dl-f:visible").count() > 0);
    ok("without JavaScript: writers open and every file is a plain link");
    await plain.close();

    // The smallest file on the shelf, so a check-off GET costs next to nothing.
    const href = await page.locator('.dl-f[data-kind="epub"]').first().getAttribute("href");
    const probe = await page.evaluate(async (h) => {
      const head = await fetch(h, { method: "HEAD" });
      const ctl = new AbortController();
      const get = await fetch(h, { signal: ctl.signal, credentials: "omit" });
      const type = get.headers.get("content-type") || "";
      const text = type.startsWith("text/html") ? await get.text() : "";
      ctl.abort();
      return { head: head.status, len: head.headers.get("content-length"), get: get.status, box: /cf-turnstile/.test(text) };
    }, href);
    assert.equal(probe.head, 200);
    assert.ok(Number(probe.len) > 0, "HEAD names the size");
    ok(`HEAD ${href} is open (${probe.len} bytes)`);
    assert.ok((probe.get === 403 && probe.box) || probe.get === 200, `GET without the cookie: ${probe.get}`);
    ok(probe.get === 403 ? "GET without the cookie gets the Turnstile box" : "human check is off (no TURNSTILE_SECRET): the file serves");

    const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: "light", deviceScaleFactor: 2 });
    const pp = await phone.newPage();
    await pp.goto(base + "/downloads/", { waitUntil: "networkidle" });
    const overflow = await pp.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.equal(overflow, 0, "no sideways scroll on phone");
    await pp.screenshot({ path: path.join(out, "02-phone-light.png") });
    await pp.locator("#shelf").scrollIntoViewIfNeeded();
    await pp.screenshot({ path: path.join(out, "03-phone-shelf-light.png") });
    ok("phone layout, no horizontal overflow");
    await phone.close();

    assert.deepEqual(errors, [], "no console errors: " + errors.join(" | "));
    ok("no console errors");
  } catch (e) {
    results.push({ name: String(e && e.message || e), ok: false });
    console.error("FAIL", e);
    process.exitCode = 1;
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(out, "results.json"), JSON.stringify(results, null, 1));
  }
})();
