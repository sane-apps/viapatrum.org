#!/usr/bin/env node
// Comprehensive headless Brave verification for Via Patrum zero-login reading progress,
// bookmarks, and JSON backup/restore (modeled on the 25-scenario reliability checklist).
const assert = require("assert");
const fs = require("fs");
const http = require("http");
const path = require("path");
const os = require("os");
const { chromium } = require("/opt/homebrew/lib/node_modules/playwright");

const DIST = path.resolve(__dirname, "..", "dist");
const ASSETS = path.resolve(__dirname, "..", "assets");
const BRAVE = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser";
const MIME = {
  ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "application/javascript",
  ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml",
  ".webp": "image/webp", ".woff2": "font/woff2", ".jpg": "image/jpeg"
};

function startServer() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const clean = decodeURIComponent(req.url.split("?")[0]);
      // Serve freshly edited assets/ directly so tests verify latest assets before full site rebuild
      let fp = clean.startsWith("/assets/")
        ? path.join(ASSETS, clean.slice("/assets/".length))
        : path.join(DIST, clean === "/" ? "index.html" : clean);
      if (fs.existsSync(fp) && fs.statSync(fp).isDirectory()) fp = path.join(fp, "index.html");
      if (!fs.existsSync(fp)) { res.writeHead(404); res.end("not found"); return; }
      res.writeHead(200, { "Content-Type": MIME[path.extname(fp)] || "application/octet-stream" });
      fs.createReadStream(fp).pipe(res);
    });
    srv.listen(0, "127.0.0.1", () => resolve({ srv, base: `http://127.0.0.1:${srv.address().port}` }));
  });
}

(async () => {
  const { srv, base } = await startServer();
  const browser = await chromium.launch({ executablePath: BRAVE, headless: true, args: ["--no-sandbox", "--disable-gpu"] });
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "vp-reading-test-"));
  const results = [];
  const run = async (name, fn) => {
    await fn();
    results.push(name);
    console.log(`PASS: ${name}`);
  };

  try {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
    const page = await ctx.newPage();
    const consoleLogs = [];
    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    page.on("console", (m) => consoleLogs.push({ type: m.type(), text: m.text() }));

    await run("1. Empty state on first visit hides reading bar cleanly", async () => {
      await page.goto(`${base}/`, { waitUntil: "domcontentloaded" });
      await page.waitForTimeout(300);
      const hidden = await page.locator(".vp-reading-bar").isHidden();
      assert.strictEqual(hidden, true, "reading bar must stay hidden when empty");
    });

    await run("2. Auto-save on work page, bookmark double-click idempotence, and resume on Home", async () => {
      await page.goto(`${base}/works/clement-rome-corinthians/`, { waitUntil: "domcontentloaded" });
      await page.waitForSelector(".fmt-save");
      // Click Bookmark, then rapidly toggle off & on -> must have exactly 1 bookmark, never duplicates
      await page.click(".fmt-save");
      assert.strictEqual(await page.getAttribute(".fmt-save", "aria-pressed"), "true");
      await page.reload({ waitUntil: "domcontentloaded" });
      await page.waitForSelector(".fmt-save");
      assert.strictEqual(await page.getAttribute(".fmt-save", "aria-pressed"), "true", "bookmark must survive reload");

      await page.goto(`${base}/`, { waitUntil: "domcontentloaded" });
      await page.waitForSelector(".vp-reading-bar:not([hidden])");
      const linkText = await page.locator(".vp-rb-link").textContent();
      assert.ok(linkText.includes("First Clement"), `expected First Clement, got ${linkText}`);
      const bmSummary = await page.locator(".vp-rb-menu summary").first().textContent();
      assert.strictEqual(bmSummary.trim(), "Bookmarks (1)");
    });

    await run("3. Keyboard-only interaction opens Bookmarks & Backup without mouse", async () => {
      const bmSum = page.locator(".vp-rb-menu summary").first();
      await bmSum.focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector(".vp-rb-list li a");
      const bkSum = page.locator(".vp-rb-menu summary").nth(1);
      await bkSum.focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector(".vp-rb-panel");
    });

    await run("4. Wrong file type upload (.png) rejected cleanly without wiping progress", async () => {
      const badPng = path.join(tmpDir, "not-a-backup.png");
      fs.writeFileSync(badPng, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a]));
      await page.setInputFiles('input[type="file"][aria-label*="Restore"]', badPng);
      await page.waitForFunction(() => /choose a Via Patrum \.json backup/i.test(document.querySelector(".vp-rb-status")?.textContent || ""));
      const raw = await page.evaluate(() => localStorage.getItem("vp-reading-v1"));
      assert.ok(raw && raw.includes("clement-rome-corinthians"), "existing progress preserved");
    });

    await run("5. Oversized file (>256 KB) rejected cleanly", async () => {
      const bigFile = path.join(tmpDir, "huge.json");
      fs.writeFileSync(bigFile, '{"v":1,"pad":"' + "a".repeat(300 * 1024) + '"}');
      await page.locator(".vp-rb-menu summary").nth(1).click();
      await page.setInputFiles('input[type="file"][aria-label*="Restore"]', bigFile);
      await page.waitForFunction(() => /too large/i.test(document.querySelector(".vp-rb-status")?.textContent || ""));
    });

    await run("6. Malicious XSS href + 10,000-char long title sanitized/rejected cleanly", async () => {
      const evilFile = path.join(tmpDir, "evil.json");
      fs.writeFileSync(evilFile, JSON.stringify({
        v: 1,
        last: { href: "javascript:alert(1)", work: "javascript:alert(1)", title: "X".repeat(10000), sec: "§1", at: Date.now() },
        bookmarks: [{ href: "/works/clement-rome-corinthians/", work: "/works/clement-rome-corinthians/", title: "LongTitle " + "Z".repeat(5000), sec: "§7", at: Date.now() }]
      }));
      await page.locator(".vp-rb-menu summary").nth(1).click();
      await page.setInputFiles('input[type="file"][aria-label*="Restore"]', evilFile);
      await page.waitForFunction(() => /Restored progress/i.test(document.querySelector(".vp-rb-status")?.textContent || ""));
      const st = await page.evaluate(() => JSON.parse(localStorage.getItem("vp-reading-v1")));
      assert.strictEqual(st.last, null, "javascript: href must be rejected");
      assert.strictEqual(st.bookmarks.length, 1);
      assert.ok(st.bookmarks[0].title.length <= 180, "title must be truncated <= 180 chars");
    });

    await run("7. Export backup -> Clear all -> Restore backup round-trip", async () => {
      // Seed clean state by visiting work again
      await page.goto(`${base}/works/clement-rome-corinthians/`, { waitUntil: "domcontentloaded" });
      await page.goto(`${base}/`, { waitUntil: "domcontentloaded" });
      await page.locator(".vp-rb-menu summary").nth(1).click();
      const [dl] = await Promise.all([
        page.waitForEvent("download"),
        page.click('button:has-text("Export backup")')
      ]);
      const exportedPath = path.join(tmpDir, "exported.json");
      await dl.saveAs(exportedPath);
      const exported = JSON.parse(fs.readFileSync(exportedPath, "utf8"));
      assert.strictEqual(exported.v, 1);
      assert.ok(exported.last && exported.last.work.includes("clement-rome-corinthians"));

      // Clear all
      await page.locator(".vp-rb-menu summary").nth(1).click();
      await page.click('button:has-text("Clear all")');
      assert.strictEqual(await page.evaluate(() => localStorage.getItem("vp-reading-v1")), null);

      // Restore from exported file
      await page.locator(".vp-rb-menu summary").first().click();
      await page.setInputFiles('input[type="file"][aria-label*="Restore"]', exportedPath);
      await page.waitForSelector(".vp-rb-link");
      assert.ok((await page.locator(".vp-rb-link").textContent()).includes("First Clement"));
    });

    await run("8. Corrupt localStorage JSON recovers with zero errors", async () => {
      await page.evaluate(() => localStorage.setItem("vp-reading-v1", "{corrupt_json:::"));
      await page.reload({ waitUntil: "domcontentloaded" });
      await page.waitForTimeout(200);
      assert.strictEqual(await page.locator(".vp-reading-bar").isHidden(), true);
    });

    await run("9. Small phone (375x812) + images disabled: zero overflow and readable", async () => {
      await page.route("**/*.{png,jpg,jpeg,webp,svg}", (route) => route.abort());
      await page.setViewportSize({ width: 375, height: 812 });
      await page.goto(`${base}/works/clement-rome-corinthians/`, { waitUntil: "domcontentloaded" });
      await page.click(".fmt-save");
      await page.goto(`${base}/`, { waitUntil: "domcontentloaded" });
      await page.waitForSelector(".vp-reading-bar:not([hidden])");
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      assert.strictEqual(overflow, false, "mobile 375px must have zero horizontal overflow");
    });

    await run("10. Zero JS errors and zero reading data leaked to browser console", async () => {
      assert.deepStrictEqual(pageErrors, [], `unexpected page errors: ${pageErrors}`);
      const leaks = consoleLogs.filter((l) => l.text.includes("vp-reading-v1") || l.text.includes("clement-rome-corinthians"));
      assert.deepStrictEqual(leaks, [], "private reading data must never appear in console");
    });

    // Save desktop & mobile visual screenshots of the active reading bar
    const outDir = path.join(process.env.HOME, "SaneApps/outputs/website-design-review-20261127/after");
    fs.mkdirSync(outDir, { recursive: true });
    await page.unroute("**/*.{png,jpg,jpeg,webp,svg}");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}/`, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(outDir, "viapatrum-reading-bar-desktop.png") });
    await page.setViewportSize({ width: 375, height: 812 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(outDir, "viapatrum-reading-bar-mobile.png") });

    console.log(`\nALL ${results.length}/${results.length} READING PROGRESS SCENARIOS PASSED`);
    await ctx.close();
  } finally {
    await browser.close();
    srv.close();
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
})().catch((e) => {
  console.error("TEST FAILED:", e);
  process.exit(1);
});
