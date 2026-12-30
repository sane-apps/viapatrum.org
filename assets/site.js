(() => {
  const art = document.querySelector(".vp-art");
  let showDailyArt;
  if (art && window.matchMedia && "decode" in Image.prototype) {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const button = art.querySelector("button");
    const frames = art.querySelectorAll(".vp-view, .vp-panorama");
    const opening = frames[0].firstElementChild.getAttribute("src");
    const views = [opening, ...art.dataset.views.split(" ").filter(Boolean)];
    let index = 0, timer, paused = false, wanted = opening;
    try { paused = localStorage.getItem("vp-art-paused") === "yes"; } catch {}
    const still = () => motion.matches || navigator.connection?.saveData;
    const moving = () => !document.hidden && !still() && !paused;
    async function paint(src, automatic = false) {
      if (src === wanted) return;
      wanted = src;
      const next = new Image();
      next.alt = "";
      next.src = src;
      try {
        await next.decode();
      } catch {
        // Leave a readable page even offline. A previous day's scene is misleading.
        if (wanted === src && art.dataset.dailyArt && src !== opening) return paint(opening);
        return;
      }
      if (src !== wanted || (automatic && !moving())) return;
      for (const frame of frames) {
        const previous = frame.lastElementChild;
        if (previous.getAttribute("src") === src) continue;
        if (!moving() || art.classList.contains("is-waiting")) frame.replaceChildren(next.cloneNode());
        else {
          frame.append(next.cloneNode());
          setTimeout(() => previous.remove(), 1900);
        }
      }
    }
    const schedule = () => {
      clearTimeout(timer);
      if (views.length > 1 && moving()) timer = setTimeout(rotate, 36000);
    };
    async function rotate() {
      index = (index + 1) % views.length;
      await paint(views[index], true);
      schedule();
    }
    const refreshArt = () => {
      button.hidden = !!still();
      button.title = paused ? "Resume artwork" : "Pause artwork";
      button.setAttribute("aria-label", button.title);
      art.classList.toggle("is-paused", paused);
      art.classList.toggle("is-moving", moving());
      schedule();
    };
    button.addEventListener("click", () => {
      paused = !paused;
      try { localStorage.setItem("vp-art-paused", paused ? "yes" : "no"); } catch {}
      refreshArt();
    });
    motion.addEventListener?.("change", refreshArt);
    document.addEventListener("visibilitychange", refreshArt);
    refreshArt();

    if (art.dataset.dailyArt) {
      const daily = JSON.parse(art.dataset.dailyArt);
      // The printed picture belongs to no day. Keep it out of sight until the day's own is ready.
      art.classList.add("is-waiting");
      showDailyArt = (ref) => {
        const [src, side] = daily[ref] || [opening, ""];
        art.dataset.side = side;
        paint(src).then(() => { art.classList.remove("is-waiting"); });
      };
    }
    if (art.dataset.stops) {
      // A work's section number can name several paragraphs on the same page.
      const stops = [];
      for (const [key, src] of Object.entries(JSON.parse(art.dataset.stops))) {
        const [id, paragraph] = key.split(":");
        let el = document.getElementById(id);
        if (paragraph) {
          el = el?.closest("p") || document.querySelector(".sec-main > .body > p");
          for (let i = 1; el && i < Number(paragraph); i++) el = el.nextElementSibling;
        }
        if (el) stops.push({ el, src });
      }
      // Direct links, narration and selections can land below the scroll threshold.
      let pinned, pending = false;
      function pointTo(target) {
        pinned = target;
        let src = opening;
        for (const stop of stops) {
          if (stop.el !== target && !(stop.el.compareDocumentPosition(target) & Node.DOCUMENT_POSITION_FOLLOWING)) break;
          src = stop.src;
        }
        paint(src);
      }
      function onScroll() {
        pending = false;
        if (pinned) {
          const box = pinned.getBoundingClientRect();
          if (box.bottom > 0 && box.top < innerHeight) return;
          pinned = null;
        }
        let src = opening;
        for (const stop of stops) {
          if (stop.el.getBoundingClientRect().top > innerHeight * 0.35) break;
          src = stop.src;
        }
        paint(src);
      }
      const queue = () => {
        if (!pending) requestAnimationFrame(onScroll);
        pending = true;
      };
      const jump = () => {
        const target = document.getElementById(location.hash.slice(1));
        if (target) pointTo(target);
        else { pinned = null; queue(); }
      };
      const release = () => { pinned = null; };
      window.addEventListener("wheel", release, { passive: true });
      window.addEventListener("touchmove", release, { passive: true });
      window.addEventListener("keydown", (event) => {
        if (["ArrowDown", "ArrowUp", "PageDown", "PageUp", "Home", "End", " "].includes(event.key)) release();
      });
      window.addEventListener("hashchange", jump);
      window.addEventListener("scroll", queue, { passive: true });
      window.addEventListener("resize", queue);
      jump();
      // Each reader already marks the exact word, verse or line it is playing.
      new MutationObserver((changes) => {
        for (const { target } of changes) {
          if (target.matches(".v.lv-on, .v.is-on, .rdl-on, .pl-line.is-speaking, .sh-w.is-now, .book-find-here")) pointTo(target);
        }
      }).observe(document.querySelector("main"), { subtree: true, attributeFilter: ["class"] });
    }
  }

  const toggle = document.querySelector(".nav-toggle");
  const nav = document.querySelector("#site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    // The phone Menu closes on Escape (focus back on the button) and on a tap outside it.
    const closeMenu = (refocus) => {
      if (!nav.classList.contains("is-open")) return;
      nav.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
      if (refocus) toggle.focus();
    };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeMenu(nav.contains(document.activeElement) || document.activeElement === toggle);
    });
    document.addEventListener("click", (e) => {
      if (!nav.contains(e.target) && !toggle.contains(e.target)) closeMenu(false);
    });
  }

  // A link to a folded row (/authors/x/#series-..., /topics/x/#filed-more) opens it.
  const openFromHash = () => {
    let el = null;
    try { el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch (e) { el = null; }
    if (!el) return;
    const box = el.matches("details") ? el : el.querySelector(":scope > details");
    for (let d = box || el.closest("details"); d; d = d.parentElement && d.parentElement.closest("details")) d.open = true;
    if (box && el.scrollIntoView) el.scrollIntoView({ block: "start" });
  };
  openFromHash();
  window.addEventListener("hashchange", openFromHash);

  // A reader opened at a passage (/works/x/#s6.3, from Today's "Keep reading this book") must end up on that
  // passage. The browser's long animated scroll aims at where the passage sat before the fonts arrived and can
  // stop past it, hiding its first lines; so jump there at once, and again when the fonts and the page have
  // settled, unless the reader has started to scroll or tap in the meantime.
  const landOnPassage = () => {
    let el = null;
    try { el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch (e) { el = null; }
    if (!el || !el.scrollIntoView || !el.closest(".reader-sec, .pl-line")) return;
    const hash = location.hash;
    let touched = false;
    ["wheel", "touchstart", "keydown", "pointerdown"].forEach((t) =>
      window.addEventListener(t, () => { touched = true; }, { once: true, passive: true, capture: true }));
    const land = () => { if (!touched && location.hash === hash) el.scrollIntoView({ behavior: "instant", block: "start" }); };
    land();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(land);
    const settled = () => { land(); setTimeout(land, 400); };
    if (document.readyState === "complete") settled(); else window.addEventListener("load", settled, { once: true });
  };
  landOnPassage();

  // Home Ask field: the hint inside it turns through a few topics (owner 2026-10-18).
  // The field's name stays fixed (aria-label); the hint holds still while the field
  // has focus or text, while the tab is hidden, and always under reduced motion.
  const askQ = document.querySelector("#home-q[data-hints]");
  if (askQ) {
    let hints = [];
    try { hints = JSON.parse(askQ.dataset.hints || "[]"); } catch (e) { hints = []; }
    const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (hints.length > 1 && !still) {
      let i = 0;
      setInterval(() => {
        if (document.hidden || document.activeElement === askQ || askQ.value) return;
        i = (i + 1) % hints.length;
        askQ.placeholder = hints[i];
      }, 2800);
    }
  }

  // Night reading: follow the system until the reader picks; remember the pick.
  const themeBtn = document.querySelector(".theme-toggle");
  if (themeBtn) {
    const root = document.documentElement;
    const isDark = () =>
      root.dataset.theme === "dark" ||
      (!root.dataset.theme && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    // Browser bar colour follows a manual pick (the page ships one meta per system theme).
    const PAPER = { light: "#f8f6f0", dark: "#15120e" };
    const barColour = () => {
      const picked = root.dataset.theme;
      if (picked !== "light" && picked !== "dark") return;
      document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", PAPER[picked]));
    };
    const paint = () => {
      const dark = isDark();
      themeBtn.textContent = dark ? "☀" : "☾";
      themeBtn.removeAttribute("aria-pressed");
      themeBtn.setAttribute("aria-label", dark ? "Use light reading" : "Use dark reading");
      themeBtn.setAttribute("title", dark ? "Use light reading" : "Use dark reading");
      barColour();
    };
    themeBtn.addEventListener("click", () => {
      const next = isDark() ? "light" : "dark";
      root.dataset.theme = next;
      try {
        localStorage.setItem("vp-theme", next);
      } catch {
        /* private mode: the choice lasts for this page only */
      }
      paint();
    });
    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      if (mq.addEventListener) mq.addEventListener("change", paint);
    }
    paint();
  }

  // Home: the day's verse and the Father who quotes it. The page ships one pair at rest; swap in today's.
  const dailyCard = document.querySelector("[data-daily]");
  if (dailyCard) {
    const set = (sel, text) => {
      const el = dailyCard.querySelector(sel);
      if (el) el.textContent = text;
    };
    const link = (sel, href) => {
      const el = dailyCard.querySelector(sel);
      if (el) el.setAttribute("href", href);
    };
    const hide = (sel, off) => {
      const el = dailyCard.querySelector(sel);
      if (el) el.hidden = off;
    };
    // Text that opens or ends with its own quote mark drops both outer marks (as the builder does).
    const quote = (sel, text) => {
      set(sel, text);
      const el = dailyCard.querySelector(sel);
      const own = /^\s*["“‘]|["”’]\s*$/.test(text || "");
      el?.closest(".vp-quote")?.classList.toggle("vp-long", (text || "").length > 440);
      if (el) el.parentElement.querySelectorAll(".vp-qm").forEach((m) => (m.hidden = own));
    };
    let shown = "";
    const dayKey = (d) => String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    const show = (r, now) => {
      set(".vp-sc-label", now.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }));
      set(".vp-sc-r", r.sr || "Scripture");
      link(".vp-sc-h", r.sh || "/scripture/");
      quote(".vp-sc-v", r.sv || "");
      hide(".vp-sc-q", !r.sr || !r.sv);
      hide(".vp-bsb", !r.sr || !r.sv);
      showDailyArt?.(r.sh);
      set(".vp-daily-a", r.a);
      quote(".vp-daily-q", r.q);
      set(".vp-daily-h", r.c);
      link(".vp-daily-h", r.rh || r.h); // into the whole book at the passage when it is in the library
      set(".vp-daily-d", r.d);
      shown = dayKey(now);
    };
    // The reading calendar (scripts/reading_calendar.py): today's Bible reading from the one-year plan and a
    // quote from the Fathers that cites a verse of it, by the reader's own month and day. The app shows the same row.
    const fromCalendar = (cal) => {
      const now = new Date();
      const r = cal && Array.isArray(cal.days) && cal.days.length === 366 ? cal.days.find((d) => d.date === dayKey(now)) : null;
      if (!r || !r.rh) return false;
      show(r, now);
      set(".vp-daily-topic", r.day
        ? "Today\u2019s chapters, with the Fathers \u00b7 " + cal.plan + ", day " + r.day + " of " + cal.plan_days
        : "Today\u2019s chapter, with the Fathers");
      // The verse above already opens what the other Fathers said about it.
      hide(".vp-daily-th", true);
      const list = dailyCard.querySelector("[data-daily-rd]");
      if (list) {
        list.replaceChildren(...r.readings.map((x) => {
          const li = document.createElement("li");
          const el = document.createElement(x.h ? "a" : "span");
          if (x.h) el.setAttribute("href", x.h);
          el.textContent = x.ref.replace(/-/g, "\u2013");
          li.appendChild(el);
          return li;
        }));
        list.hidden = false;
      }
      return true;
    };
    const fromDaily = () => fetch("/data/daily.json").then((r) => (r.ok ? r.json() : [])).then((rows) => {
      if (!rows.length) return;
      const now = new Date();
      const day = Math.floor(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86400000);
      const r = rows[day % rows.length];
      show(r, now);
      set(".vp-daily-topic", r.t);
      link(".vp-daily-th", r.th);
      hide(".vp-daily-th", false);
      hide("[data-daily-rd]", true);
    }).catch(() => {
      /* keep the passage the page shipped with */
    });
    const fillDaily = () => fetch("/data/reading-calendar.json").then((r) => (r.ok ? r.json() : null)).then((cal) => {
      if (!fromCalendar(cal)) return fromDaily();
    }).catch(fromDaily);
    const region = dailyCard.closest(".vp-daily");
    region?.setAttribute("aria-busy", "true");
    document.documentElement.classList.remove("vp-pending");
    fillDaily().finally(() => {
      region?.removeAttribute("aria-busy");
      if (!shown) showDailyArt?.(dailyCard.querySelector(".vp-sc-h")?.getAttribute("href"));
    });
    // A tab left open overnight turns to the new day when the reader comes back to it.
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && shown !== dayKey(new Date())) fillDaily();
    });
  }

  // Scripture reader: select a verse to open what the Fathers said about it.
  const bx = document.querySelector("[data-bx]");
  if (bx) {
    const desk = bx.querySelector(".bx-desk");
    const study = bx.querySelector(".bx-study");
    const home = desk && desk.querySelector('[data-for="chapter"]');
    const sections = desk ? Array.from(desk.querySelectorAll(".desk-verse")) : [];
    const text = bx.querySelector(".bx-text");
    // One short line for screen readers; the desk itself is not a live region.
    const status = desk && desk.querySelector("#desk-status");
    let lastV = null;
    const show = (v, opts = {}) => {
      if (!desk) return;
      const target = v ? sections.find((sec) => sec.dataset.for === String(v)) : null;
      const wasOpen = desk.classList.contains("is-open");
      const open = !!target || !!opts.chapter;
      if (study) {
        desk.hidden = !open;
        study.setAttribute("aria-expanded", String(open));
      }
      sections.forEach((sec) => (sec.hidden = sec !== target));
      if (home) home.hidden = !!target;
      desk.classList.toggle("is-open", open);
      bx.querySelectorAll(".v.is-on").forEach((el) => el.classList.remove("is-on"));
      if (target) {
        lastV = String(v);
        const verse = bx.querySelector(`.v[data-v="${v}"]`);
        if (verse) {
          verse.classList.add("is-on");
          // The new panel may cover the verse or narrow the reading column.
          verse.scrollIntoView?.({ block: "nearest", behavior: "instant" });
        }
        if (opts.push !== false) history.replaceState(null, "", `#v${v}`);
        if (!opts.focus && status && opts.push !== false) {
          const h2 = target.querySelector("h2");
          const count = target.querySelector(".desk-count");
          status.textContent = [h2 && h2.textContent, count && count.textContent].filter(Boolean).join(", ");
        }
      } else {
        if (status) status.textContent = "";
        if (opts.push !== false) history.replaceState(null, "", location.pathname + location.search);
        // Return to the control that opened the commentary.
        const lost = document.activeElement?.contains(bx) || desk.contains(document.activeElement);
        if (wasOpen && !open && lost) {
          const origin = lastV ? bx.querySelector(`.v-open[data-v="${lastV}"]`) : study;
          origin?.focus({ preventScroll: true });
        }
        lastV = null;
      }
      if (open) {
        desk.scrollTop = 0;
        const heading = (target || home)?.querySelector("h2");
        if (opts.focus && heading) {
          heading.setAttribute("tabindex", "-1");
          heading.focus({ preventScroll: true });
        }
      }
    };
    if (study && desk) {
      study.hidden = false;
      desk.hidden = true;
      study.addEventListener("click", () => show(null, { chapter: desk.hidden, focus: true }));
    }
    bx.addEventListener("click", (e) => {
      const open = e.target.closest(".v-open");
      if (open) return show(open.dataset.v, { focus: true });
      const verse = e.target.closest(".v.cited");
      if (verse) return show(verse.dataset.v);
      const jump = e.target.closest(".desk-jump");
      if (jump) {
        // The jump button sits in the chapter list that show() hides: move focus with it.
        return show(jump.dataset.v, { focus: true });
      }
      const tab = e.target.closest(".cm-tab");
      if (tab) return pickTab(tab);
      if (e.target.closest(".desk-back, .desk-close")) show(null);
    });
    // Commentary tabs on a verse (Selected / Complete / All passages): one panel at a time.
    const pickTab = (tab, focus = false) => {
      const list = tab.closest('[role="tablist"]');
      if (!list) return;
      list.querySelectorAll(".cm-tab").forEach((t) => {
        const on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        if (on) t.removeAttribute("tabindex");
        else t.setAttribute("tabindex", "-1");
        const panel = document.getElementById(t.getAttribute("aria-controls"));
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
    };
    bx.addEventListener("keydown", (e) => {
      const tab = e.target.closest && e.target.closest(".cm-tab");
      if (tab && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
        const tabs = Array.from(tab.closest('[role="tablist"]').querySelectorAll(".cm-tab"));
        const i = tabs.indexOf(tab);
        const next = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1
          : (i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
        e.preventDefault();
        return pickTab(tabs[next], true);
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && desk?.classList.contains("is-open") &&
          (e.target.contains(bx) || bx.contains(e.target))) show(null);
    });
    const fromHash = () => {
      const m = location.hash.match(/^#v(\d+)/);
      if (m) show(m[1], { push: false });
    };
    fromHash();
    window.addEventListener("hashchange", fromHash);

    // Translation switch: BSB ships in the page; others load per chapter.
    const trButtons = Array.from(bx.querySelectorAll("button[data-tr]"));
    const more = bx.querySelector("[data-tr-more]");
    const srcOf = (key) => trButtons.find((b) => b.dataset.tr === key) || (more && Array.from(more.options).find((o) => o.value === key));
    const yvKey = (bx.querySelector("[data-yv-key]") || {}).dataset?.yvKey || "";
    // YouVersion: one chapter per request; the version's notice comes from the API (cached per page).
    const yvNotices = new Map();
    const yvGet = (path) =>
      fetch(`https://api.youversion.com/v1/${path}`, { headers: { "X-YVP-App-Key": yvKey } }).then((r) => {
        if (!r.ok) throw new Error("missing");
        return r.json();
      });
    // DOMParser gives an inert document: nothing in the API's HTML runs or loads.
    const yvText = (html) =>
      new DOMParser().parseFromString(html.replace(/<\/(div|p)>|<br\s*\/?>/g, " "), "text/html").body.textContent.replace(/\u00b6/g, "").replace(/\s+/g, " ").trim();
    const yvChapter = async (id) => {
      const body = await yvGet(`bibles/${id}/passages/${text.dataset.usfm}.${text.dataset.chap}?format=html&include_headings=false&include_notes=false`);
      const parts = String(body.content || "").replace(/<span class="yv-vlbl">[^<]*<\/span>/g, "").split(/<span class="yv-v" v="(\d+)"><\/span>/);
      const rows = [];
      for (let i = 1; i < parts.length; i += 2) {
        const t = yvText(parts[i + 1] || "");
        if (!t) continue;
        const last = rows[rows.length - 1];
        if (last && last[0] === parts[i]) last[1] += " " + t;
        else rows.push([parts[i], t]);
      }
      if (!rows.length) throw new Error("missing");
      return rows;
    };
    const yvNotice = async (id) => {
      if (!yvNotices.has(id)) {
        yvNotices.set(id, yvGet(`bibles/${id}`).then((v) => {
          const c = yvText(v.copyright || "");
          return c && c.toLowerCase() !== "public domain" ? c : `${v.title}. Public domain.`;
        }).catch(() => { yvNotices.delete(id); return ""; }));
      }
      return yvNotices.get(id);
    };
    const original = text ? Array.from(text.querySelectorAll(".v")).map((el) => [el.dataset.v, el.querySelector(".vt").textContent]) : [];
    const originalMap = new Map(original);
    // Count citations only for verses in the displayed text.
    const cited = desk && desk.querySelector("[data-cited]");
    const total = desk && desk.querySelector("[data-verses]");
    const also = desk && desk.querySelector("[data-also]");
    const count = (map) => {
      if (cited && total) {
        cited.textContent = cited.dataset.cited.split(" ").filter((v) => map.has(v)).length;
        total.textContent = map.size;
      }
      if (also) also.hidden = also.dataset.also.split(" ").every((v) => map.has(v));
    };
    // Start from the BSB each time so no verse keeps a third version's words.
    // `whole` (the versions read aloud): exactly that version's verses. One the BSB
    // leaves out (John 5:4) can still have commentary in the desk.
    const paint = (rows, whole = false) => {
      const map = new Map(rows.map(([v, t]) => [String(v), t]));
      text.querySelectorAll(".v-added").forEach((el) => el.remove());
      text.querySelectorAll(".v").forEach((el) => {
        const t = map.get(el.dataset.v) || (whole ? "" : originalMap.get(el.dataset.v));
        el.hidden = whole && !t;
        if (t) el.querySelector(".vt").textContent = t;
      });
      count(whole ? map : originalMap);
      if (!whole) return;
      let last = null;
      rows.forEach(([v, t]) => {
        let el = text.querySelector(`.v[data-v="${v}"]`);
        if (!el) {
          el = document.createElement("span");
          el.className = "v v-added";
          el.id = `v${v}`;
          el.dataset.v = v;
          const num = document.createElement("sup");
          num.textContent = v;
          const words = document.createElement("span");
          words.className = "vt";
          words.textContent = t;
          el.append(num, words);
          const section = sections.find((sec) => sec.dataset.for === String(v));
          if (section) {
            el.classList.add("cited");
            el.classList.toggle("is-on", !section.hidden);
            const open = document.createElement("button");
            open.type = "button";
            open.className = "v-open vh";
            open.dataset.v = v;
            open.setAttribute("aria-controls", "desk");
            open.textContent = `Verse ${v}: read what the Fathers said`;
            el.append(open);
          }
          if (last) last.after(el);
          else text.querySelector(".v").before(el);
        }
        last = el;
      });
    };
    // Latest click wins: a slow earlier fetch must not repaint over a later pick.
    let trSeq = 0;
    // The Listen bar (bx-listen.js) follows the text: "bx:tr" says a version was
    // picked (phase "start") and which one is on the page now (phase "done").
    bx.dataset.tr = "bsb";
    const told = (detail) => bx.dispatchEvent(new CustomEvent("bx:tr", { detail }));
    const credit = bx.querySelector(".bx-tr-credit");
    // A failed load is said next to the pills, where the reader is looking.
    let trNote = null;
    const noteTr = (msg) => {
      if (!trNote && msg) {
        const tools = bx.querySelector(".bx-tools") || (trButtons[0] && trButtons[0].parentElement);
        if (!tools) return;
        trNote = document.createElement("p");
        trNote.className = "bx-tr-credit bx-tr-note";
        trNote.setAttribute("role", "status");
        tools.insertAdjacentElement("afterend", trNote);
      }
      if (trNote) {
        trNote.textContent = msg || "";
        trNote.hidden = !msg;
      }
    };
    const press = (key) => {
      trButtons.forEach((b) => b.setAttribute("aria-pressed", b.dataset.tr === key ? "true" : "false"));
      if (more) {
        more.value = Array.from(more.options).some((o) => o.value === key) ? key : "";
        more.classList.toggle("is-on", more.value !== "");
      }
    };
    const useTr = async (key) => {
      if (!text) return;
      const my = ++trSeq;
      const btn = srcOf(key);
      press(key);
      noteTr("");
      told({ key, phase: "start" });
      if (key === "bsb") delete bx.dataset.loading;
      else bx.dataset.loading = key;
      try {
        let notice = "";
        if (key === "bsb") paint(original);
        else if (btn && btn.dataset.yv) {
          const [rows, n] = await Promise.all([yvChapter(btn.dataset.yv), yvNotice(btn.dataset.yv)]);
          if (my !== trSeq) return;
          if (!n) throw new Error("no notice");
          paint(rows);
          notice = n;
        } else if (btn && btn.dataset.remote) {
          const r = await fetch(`https://bolls.life/get-text/${btn.dataset.remote}/${text.dataset.booknum}/${text.dataset.chap}/`);
          if (my !== trSeq) return;
          if (!r.ok) throw new Error("missing");
          const rows = await r.json();
          if (my !== trSeq) return;
          paint(
            rows.map((x) => [
              x.verse,
              String(x.text || "")
                .replace(/<sup>[\s\S]*?<\/sup>/g, "")
                .replace(/<[^>]+>/g, "")
                .replace(/[\u24d0-\u24e9]/g, "")
                .replace(/\s+/g, " ")
                .trim(),
            ])
          );
        } else {
          const r = await fetch(`/data/bible/${key}/${text.dataset.book}/${text.dataset.chap}.json`);
          if (my !== trSeq) return;
          if (!r.ok) throw new Error("missing");
          const rows = await r.json();
          if (my !== trSeq) return;
          paint(rows, key === "kjv" || key === "web");
        }
        delete bx.dataset.loading;
        bx.dataset.tr = key;
        text.lang = key === "vul" ? "la" : "en";
        told({ key, phase: "done" });
        if (credit) {
          // Hosted versions are credited in the note below; loaded or Latin versions show their own notice.
          credit.textContent = notice || (btn && btn.dataset.credit) || "";
          credit.hidden = !credit.textContent;
        }
        try {
          localStorage.setItem("vp-bible", key);
        } catch {
          /* remembered for this page only */
        }
      } catch {
        if (my !== trSeq) return;
        delete bx.dataset.loading;
        paint(original);
        press("bsb");
        bx.dataset.tr = "bsb";
        text.lang = "en";
        told({ key: "bsb", failed: key, phase: "done" });
        if (credit) {
          credit.textContent = "";
          credit.hidden = true;
        }
        noteTr(`Could not load ${(btn && btn.textContent.trim()) || key.toUpperCase()}. Showing BSB.`);
      }
    };
    trButtons.forEach((b) => b.addEventListener("click", () => useTr(b.dataset.tr)));
    if (more) more.addEventListener("change", () => useTr(more.value || "bsb"));
    try {
      const saved = localStorage.getItem("vp-bible");
      if (saved && saved !== "bsb" && srcOf(saved)) useTr(saved);
    } catch {
      /* default translation */
    }
  }

  // Reader source panels: Greek/Latin load when opened (one file per work).
  const srcCache = new Map();
  document.addEventListener(
    "toggle",
    async (e) => {
      const d = e.target;
      if (!(d instanceof HTMLDetailsElement) || !d.open || !d.classList.contains("src-lazy") || d.dataset.loaded) return;
      const body = d.querySelector(".src-body");
      try {
        const url = d.dataset.src;
        if (!srcCache.has(url)) srcCache.set(url, fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(r.status))));
        const data = await srcCache.get(url);
        const kind = d.dataset.kind;
        const pairs = (d.dataset.secs || "").split(",").filter(Boolean).map((x) => x.split("|"));
        const frag = document.createDocumentFragment();
        for (const [sid, shown] of pairs) {
          const paras = (data[sid] && data[sid][kind]) || [];
          if (!paras.length) continue;
          if (pairs.length > 1) {
            const m = document.createElement("p");
            m.className = "src-sec";
            m.textContent = "\u00a7" + shown;
            frag.appendChild(m);
          }
          for (const t of paras) {
            const p = document.createElement("p");
            p.className = "src";
            p.textContent = t;
            frag.appendChild(p);
          }
        }
        body.replaceChildren(frag);
        d.dataset.loaded = "1";
        linkifySource(body, d.getAttribute("lang") || (kind === "l" ? "la" : "grc"));
      } catch {
        /* keep the links to each section page */
      }
    },
    true
  );

  // B2: Logeion dictionary links on Greek/Latin source words when a source panel opens.
  const GREEK_WORD_RE = /[\u0370-\u03ff\u1f00-\u1fff]+/g;
  const LATIN_WORD_RE = /[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff\u0100-\u017f]{2,}/g;
  const linkifySource = (root, lang) => {
    if (!root || root.dataset.logeion === "1") return;
    const isGreek = lang === "grc";
    const isLatin = lang === "la";
    if (!isGreek && !isLatin) return;
    const re = isGreek ? GREEK_WORD_RE : LATIN_WORD_RE;
    const paras = root.querySelectorAll("p.src");
    if (!paras.length) return;
    const hint = document.createElement("p");
    hint.className = "src-hint";
    hint.textContent = "Select any word to open its entry in Logeion (University of Chicago).";
    paras[0].parentNode.insertBefore(hint, paras[0]);
    paras.forEach((p) => {
      const txt = p.textContent || "";
      const frag = document.createDocumentFragment();
      let last = 0;
      re.lastIndex = 0;
      let m;
      while ((m = re.exec(txt)) !== null) {
        if (m.index > last) frag.appendChild(document.createTextNode(txt.slice(last, m.index)));
        const word = m[0];
        const a = document.createElement("a");
        a.className = "src-w";
        a.href = "https://logeion.uchicago.edu/" + encodeURIComponent(word);
        a.target = "_blank";
        a.rel = "noopener";
        a.title = "Look up in Logeion";
        a.textContent = word;
        frag.appendChild(a);
        last = m.index + word.length;
      }
      if (last < txt.length) frag.appendChild(document.createTextNode(txt.slice(last)));
      p.replaceChildren(frag);
    });
    root.dataset.logeion = "1";
  };

  // Inline source panels on section/cite pages (not .src-lazy).
  document.addEventListener(
    "toggle",
    (e) => {
      const d = e.target;
      if (!(d instanceof HTMLDetailsElement) || !d.open || d.classList.contains("src-lazy")) return;
      const lang = d.getAttribute("lang") || "";
      if (lang === "grc" || lang === "la") linkifySource(d, lang);
    },
    true
  );

  // Auto-open About this text when clicking Details in the check-status strip.
  document.addEventListener("click", (e) => {
    const a = e.target && e.target.closest && e.target.closest("a[href=\"#about-this-text\"]");
    if (!a) return;
    const box = document.getElementById("about-this-text");
    if (box instanceof HTMLDetailsElement) box.open = true;
  });

  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const el = document.querySelector(btn.getAttribute("data-copy") || "");
      if (!el) return;
      try {
        await navigator.clipboard.writeText(el.innerText);
        const old = btn.textContent;
        btn.textContent = "Copied";
        window.setTimeout(() => {
          btn.textContent = old;
        }, 1500);
      } catch {
        btn.textContent = "Select the prompt and copy";
      }
    });
  });

  // Compact /works/ author catalog: sort, filter, find.
  const browse = document.querySelector("[data-works-browse]");
  if (browse) {
    const list = browse.querySelector("#works-list");
    const status = browse.querySelector("#works-status");
    const q = browse.querySelector("#works-q");
    const empty = browse.querySelector("#works-empty");
    const emptyHtml = empty ? empty.innerHTML : "";
    const passageHits = browse.querySelector("#passage-hits");
    const passageResults = browse.querySelector("#passage-results");
    const meaningHits = browse.querySelector("#meaning-hits");
    const meaningResults = browse.querySelector("#meaning-results");
    // Search results run: Matching works, By meaning, Passages, Writers.
    const titleHits = browse.querySelector("#title-hits");
    const titleResults = browse.querySelector("#title-results");
    const titleMore = browse.querySelector("#title-more");
    const titleTemplate = browse.querySelector("#works-by-title");
    const passageNote = browse.querySelector("#passage-note");
    const passageNoteText = passageNote ? passageNote.textContent : "";
    const writersH = browse.querySelector("#writers-h");
    const TITLE_CAP = 20;
    let titleEntries = null;
    let titleBySlug = null;
    let entryHits = new Map();
    let titleCount = 0;
    let titleExpanded = false;
    let titleHtml = "";
    let wasSearching = false;
    let meaningTimer = 0;
    let meaningSeq = 0;
    let meaningCount = 0;
    let meaningPending = false;
    const workCount = Number(browse.getAttribute("data-work-count") || "0");
    const authorCount = Number(browse.getAttribute("data-author-count") || "0");
    let sort = "chrono";
    let filter = "all";
    // Passage index: shards load as a word needs them. Several MB, not on page load.
    let searchIndex = null;
    let indexFailed = false;
    let indexPromise = null;
    let manifest = null;
    let manifestPromise = null;
    const loadedShards = new Map();
    // Word index (manifest.words, build_site.write_search_words): vocabulary,
    // one row per passage, and postings buckets. A one-word search reads these
    // (a few hundred KB) instead of the text shards (about 20 MB).
    let words = null;
    let wordsPromise = null;
    const WORD_TERM = /^[a-z0-9]+$/;
    let failedTerm = "";
    let passageCount = 0;
    // The term the passage list was last built for; until it equals the
    // typed term (debounce, index loading), the status says "Searching…".
    let passageTerm = null;
    let lastTerm = "";
    let lastShown = "";

    const items = () => Array.from(list.querySelectorAll(":scope > li.author-entry"));
    const inFilter = (li, f) => {
      if (f === "all") return true;
      if (f === "oet") return li.getAttribute("data-oet") === "1";
      return (li.getAttribute("data-era") || "").split(/\s+/).includes(f);
    };
    const plural = (n, one, many) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

    // Shards listed in data/search/manifest.json. Each shard carries a bitset
    // of a–z trigrams (build_site.search_trigrams); a word skips shards that
    // cannot contain it. Shards with no bitset are all loaded. There is no
    // single-file index. Each row's search text is lowercased once here.
    const readJson = (url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
    // Word search starts only for 3 or more letters, after the typing pause.
    // Two letters still match titles and writers from the page (2026-10-06 audit).
    const PASSAGE_MIN = 3;
    const b64bytes = (b64) => {
      const bin = atob(b64);
      const out = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
      return out;
    };
    // Same bit order as build_site.search_grams_cover. No bitset, or no 3-letter
    // run, means the shard cannot be skipped.
    const gramsCover = (grams, term) => {
      if (!grams) return true;
      const runs = String(term || "").toLowerCase().match(/[a-z]{3,}/g);
      if (!runs) return true;
      const raw = b64bytes(grams);
      const has = (i) => ((raw[i >> 3] || 0) & (1 << (i & 7))) !== 0;
      for (const run of runs) {
        for (let i = 0; i <= run.length - 3; i++) {
          const a = run.charCodeAt(i) - 97;
          const b = run.charCodeAt(i + 1) - 97;
          const c = run.charCodeAt(i + 2) - 97;
          if (a < 0 || b < 0 || c < 0 || a > 25 || b > 25 || c > 25) return true;
          if (!has((a * 26 + b) * 26 + c)) return false;
        }
      }
      return true;
    };
    const shardPlan = (man) => {
      const raw = Array.isArray(man) ? man : man && (man.shards || man.files);
      if (!Array.isArray(raw) || !raw.length) return null;
      const plan = [];
      for (const s of raw) {
        const file = typeof s === "string" ? s : s && (s.file || s.path || s.href || s.url);
        if (typeof file !== "string" || !file) return null;
        const grams = s && typeof s === "object" && typeof s.grams === "string" ? s.grams : "";
        plan.push({ url: file.startsWith("/") ? file : `/data/search/${file}`, grams });
      }
      return plan;
    };
    const useWords = (term) =>
      !!(manifest && manifest.words && Array.isArray(manifest.words.buckets) && WORD_TERM.test(term));
    // Vocabulary entries that contain term, and the buckets holding their postings.
    let wordHitsFor = "";
    let wordHitsCache = null;
    const wordHits = (term) => {
      if (wordHitsFor === term && wordHitsCache) return wordHitsCache;
      const hits = [];
      const buckets = new Set();
      const firsts = words.buckets;
      for (let i = 0; i < words.vocab.length; i++) {
        if (!words.vocab[i].includes(term)) continue;
        let lo = 0;
        let hi = firsts.length - 1;
        while (lo < hi) {
          const mid = (lo + hi + 1) >> 1;
          if (firsts[mid].first <= i) lo = mid;
          else hi = mid - 1;
        }
        hits.push([i, lo]);
        buckets.add(lo);
      }
      wordHitsFor = term;
      wordHitsCache = { hits, buckets: [...buckets] };
      return wordHitsCache;
    };
    // Rows whose search text contains term, in shard order.
    const matchRows = (term) => {
      if (!useWords(term)) return (searchIndex || []).filter((row) => row._b.includes(term));
      const mark = new Uint8Array(words.docs.length);
      for (const [wi, bi] of wordHits(term).hits) {
        const list = words.loaded.get(bi)[wi - words.buckets[bi].first] || "";
        let id = -1;
        for (const gap of list.split(",")) {
          id += parseInt(gap, 36);
          if (id >= 0 && id < mark.length) mark[id] = 1;
        }
      }
      const rows = [];
      for (let id = 0; id < mark.length; id++) if (mark[id]) rows.push(words.docs[id]);
      return rows;
    };
    const indexReady = () => !!searchIndex || !!words;
    const termCovered = (term) => {
      if (!manifest) return false;
      if (useWords(term)) return !!words && wordHits(term).buckets.every((b) => words.loaded.has(b));
      const plan = shardPlan(manifest);
      if (!plan) return false;
      return plan.every((p) => !gramsCover(p.grams, term) || loadedShards.has(p.url));
    };
    const loadIndex = (term) => {
      if (indexPromise) return indexPromise;
      indexPromise = (async () => {
        if (!manifest) {
          if (!manifestPromise) {
            manifestPromise = readJson("/data/search/manifest.json").catch((err) => {
              manifestPromise = null;
              throw err;
            });
          }
          manifest = await manifestPromise;
        }
        if (useWords(term)) {
          if (!words) {
            const w = manifest.words;
            if (!wordsPromise) {
              wordsPromise = Promise.all([readJson(w.vocab), readJson(w.docs)]).catch((err) => {
                wordsPromise = null;
                throw err;
              });
            }
            const [vocab, docs] = await wordsPromise;
            if (!Array.isArray(vocab) || !Array.isArray(docs)) throw new Error("bad word index");
            words = {
              vocab,
              docs: docs.map(([kind, title, author, href]) => ({ kind, title, author, href })),
              buckets: w.buckets.map((b) => ({ url: b.file, first: Number(b.first) || 0 })),
              loaded: new Map(),
            };
          }
          const need = wordHits(term).buckets.filter((b) => !words.loaded.has(b));
          const parts = await Promise.all(need.map((b) => readJson(words.buckets[b].url)));
          if (!parts.every(Array.isArray)) throw new Error("bad word bucket");
          need.forEach((b, i) => words.loaded.set(b, parts[i]));
          indexFailed = false;
          return;
        }
        const plan = shardPlan(manifest);
        if (!plan) throw new Error("bad manifest");
        const missing = plan.filter((p) => gramsCover(p.grams, term) && !loadedShards.has(p.url));
        if (missing.length) {
          const parts = await Promise.all(missing.map((p) => readJson(p.url)));
          if (!parts.every(Array.isArray)) throw new Error("bad shard");
          missing.forEach((p, i) => {
            for (const row of parts[i]) {
              row._b = `${row.title || ""} ${row.author || ""} ${row.text || ""}`.toLowerCase();
              delete row.text;
            }
            loadedShards.set(p.url, parts[i]);
          });
        }
        const rows = [];
        for (const part of loadedShards.values()) rows.push(...part);
        searchIndex = rows;
        indexFailed = false;
      })().catch(() => {
        // Keep the failure for the status line; the next new term retries.
        indexFailed = true;
        failedTerm = lastTerm;
        searchIndex = [];
        manifest = null;
      }).finally(() => {
        indexPromise = null;
      });
      indexPromise.then(() => {
        passageTerm = null;
        if (lastTerm.length >= PASSAGE_MIN) apply();
      });
      return indexPromise;
    };

    const writeStatus = (term, visible) => {
      if (!status) return;
      if (term.length < 2) {
        const sortLabel = sort === "author" ? "author name" : "era (earliest first)";
        const lead = filter === "all" ? `${authorCount} authors` : `${visible.length} of ${authorCount} authors`;
        status.textContent = `${lead} · ${workCount} works · sorted by ${sortLabel}`;
        return;
      }
      const writers = visible.length ? ` · ${plural(visible.length, "writer", "writers")}` : "";
      const long = term.length >= PASSAGE_MIN;
      if (long && (!indexReady() || passageTerm !== term)) status.textContent = "Searching…";
      else if (long && indexFailed)
        status.textContent = titleCount
          ? `${plural(titleCount, "work matches", "works match")} “${lastShown}” by title or writer. Word search did not load; try again later.`
          : `Word search did not load. Try again later.${writers}`;
      else {
        // "N works and M passages match"; a part that is 0 is left out.
        const parts = [];
        if (titleCount) parts.push(plural(titleCount, "work", "works"));
        if (passageCount) parts.push(plural(passageCount, "passage", "passages"));
        const verb = parts.length > 1 || titleCount + passageCount > 1 ? "match" : "matches";
        status.textContent = parts.length
          ? `${parts.join(" and ")} ${verb} “${lastShown}”`
          : long
          ? `No works or passages match “${lastShown}”${writers}`
          : `No work titles match “${lastShown}”${writers}. Passages are searched from ${PASSAGE_MIN} letters.`;
      }
    };

    // Rows of the Title template, one per work (a series in books is one
    // row); read once, on the first search.
    const readTitles = () => {
      if (titleEntries) return titleEntries;
      titleEntries = [];
      titleBySlug = new Map();
      const lis = titleTemplate && titleTemplate.content ? titleTemplate.content.querySelectorAll("li.title-entry") : [];
      lis.forEach((li, order) => {
        const a = li.querySelector("a");
        const title = (li.querySelector(".work-title") || {}).textContent || "";
        const meta = (li.querySelector(".meta") || {}).textContent || "";
        const e = { order, href: a ? a.getAttribute("href") : "", title, meta, lc: title.toLowerCase(), find: `${title} ${meta}`.toLowerCase() };
        titleEntries.push(e);
        for (const s of (li.getAttribute("data-slug") || "").split(/\s+/)) if (s) titleBySlug.set(s, e);
      });
      return titleEntries;
    };
    // A work's passage row ("/works/<slug>/<section>/") -> its title row.
    const titleForRow = (row) => {
      const slug = String(row.href || "").split("/")[2];
      if (!slug) return null;
      readTitles();
      let e = titleBySlug.get(slug);
      if (!e) {
        // Not in the template: title from the row ("Title §3: head").
        const title = String(row.title || slug).split(" §")[0];
        const meta = row.author || "";
        e = { order: titleEntries.length, href: `/works/${slug}/`, title, meta, lc: title.toLowerCase(), find: `${title} ${meta}`.toLowerCase() };
        titleEntries.push(e);
        titleBySlug.set(slug, e);
      }
      return e;
    };

    // Matching works: title or writer matches at once; works whose passages
    // match join once the passage scan for this term has run. Title matches
    // first, then most matching passages, then A–Z.
    const renderTitles = (term, searching) => {
      if (!titleHits || !titleResults) return;
      let html = "";
      titleCount = 0;
      if (searching) {
        const counted = passageTerm === term;
        const hits = [];
        for (const e of readTitles()) {
          const n = counted ? entryHits.get(e) || 0 : 0;
          if (n || e.find.includes(term)) hits.push({ e, n, t: e.lc.includes(term) ? 1 : 0 });
        }
        hits.sort((a, b) => b.t - a.t || b.n - a.n || a.e.order - b.e.order);
        titleCount = hits.length;
        html = (titleExpanded ? hits : hits.slice(0, TITLE_CAP))
          .map(
            ({ e, n }) =>
              `<li><a href="${escapeHtml(sitePath(e.href))}"><strong class="work-title">${escapeHtml(e.title)}</strong><span>${escapeHtml(
                e.meta
              )}${n ? ` · ${plural(n, "matching passage", "matching passages")}` : ""}</span></a></li>`
          )
          .join("");
      }
      // Rewrite only on change, so a focused row keeps focus.
      if (html !== titleHtml) {
        titleResults.innerHTML = html;
        titleHtml = html;
      }
      titleHits.hidden = titleCount === 0;
      if (titleMore) {
        titleMore.hidden = titleExpanded || titleCount <= TITLE_CAP;
        titleMore.textContent = `Show all ${titleCount} works`;
      }
    };

    // The empty note shows only when nothing at all is listed.
    const updateEmpty = (term, visible) => {
      if (!empty) return;
      const searching = term.length >= 2;
      let show = false;
      if (visible.length === 0) {
        if (!searching) show = true;
        // Not when word search failed: "nothing matches" is not known then.
        else
          show =
            // Short terms search titles only: no "nothing matches" yet.
            term.length >= PASSAGE_MIN &&
            indexReady() &&
            !indexFailed &&
            passageTerm === term &&
            passageCount === 0 &&
            titleCount === 0 &&
            meaningCount === 0 &&
            !meaningPending;
      }
      if (show && !searching) empty.textContent = "No writers in this group yet.";
      else if (show)
        empty.innerHTML = `Nothing in the library matches “${escapeHtml(lastShown)}”. You can also try <a href="/topics/">Topics</a> or <a href="/scripture/">Scripture</a>.`;
      else if (empty.innerHTML !== emptyHtml) empty.innerHTML = emptyHtml;
      empty.hidden = !show;
    };

    // Semantic search (/api/search): debounced, latest answer wins, hidden
    // on error so exact-word results still stand alone. Each call costs a
    // model run, so it waits for 4 letters and a 600 ms pause (2026-10-23).
    // When the API says it is paused, the block says so instead of hiding.
    const meaningNote = meaningHits && meaningHits.querySelector("p.meta");
    const meaningNoteText = meaningNote ? meaningNote.textContent : "";
    const meaningPaused = (paused) => {
      if (meaningNote)
        meaningNote.textContent = paused ? "Search by meaning is paused for now. The word search below still works." : meaningNoteText;
    };
    const meaningSearch = (term) => {
      if (!meaningHits || !meaningResults) return;
      clearTimeout(meaningTimer);
      if (term.length < 4) {
        ++meaningSeq;
        meaningCount = 0;
        meaningPending = false;
        meaningHits.hidden = true;
        meaningResults.innerHTML = "";
        return;
      }
      meaningPending = true;
      // Bump on scheduling, so an answer already in flight for an older
      // term is dropped.
      const seq = ++meaningSeq;
      meaningTimer = setTimeout(() => {
        fetch(`/api/search?q=${encodeURIComponent(term)}&n=20`)
          .then((r) => (r.ok || r.status === 503 ? r.json().catch(() => ({ results: [] })) : { results: [] }))
          .then((data) => {
            if (seq !== meaningSeq) return;
            const paused = Boolean(data && data.paused);
            const rows = (!paused && data && data.results) || [];
            meaningPending = false;
            meaningCount = rows.length;
            meaningPaused(paused);
            meaningHits.hidden = rows.length === 0 && !paused;
            meaningResults.innerHTML = rows
              .map(
                (h) =>
                  `<li><a href="${escapeHtml(sitePath(h.href))}"><strong>${escapeHtml(h.title)}</strong><span>${escapeHtml(
                    h.author || ""
                  )}</span><em class="meaning-snippet">${escapeHtml(h.snippet || "")}</em></a></li>`
              )
              .join("");
            refresh();
          })
          .catch(() => {
            if (seq !== meaningSeq) return;
            meaningPending = false;
            meaningCount = 0;
            meaningHits.hidden = true;
            refresh();
          });
      }, 600);
    };

    let lastVisible = [];
    const refresh = () => {
      writeStatus(lastTerm, lastVisible);
      updateEmpty(lastTerm, lastVisible);
    };

    // scan=false filters the writer list only (cheap, on every keystroke);
    // the passage scan runs on the debounced call.
    const apply = (scan = true) => {
      const term = (q && q.value ? q.value : "").trim().toLowerCase();
      const termChanged = term !== lastTerm;
      lastTerm = term;
      lastShown = (q && q.value ? q.value : "").trim();
      const searching = term.length >= 2;
      browse.classList.toggle("searching", searching);
      if (termChanged) titleExpanded = false;
      // A new search looks in every era: the era chips are hidden while a
      // term is in the box, so a leftover era must not narrow the results.
      if (searching && !wasSearching && filter !== "all") {
        filter = "all";
        browse.querySelectorAll("[data-filter]").forEach((b) => {
          b.setAttribute("aria-pressed", b.getAttribute("data-filter") === "all" ? "true" : "false");
        });
      }
      wasSearching = searching;
      // After a failed load, the next new term (debounced) tries once more.
      const wordSearch = term.length >= PASSAGE_MIN;
      if (scan && wordSearch && indexFailed && !indexPromise && term !== failedTerm) {
        searchIndex = null;
        indexFailed = false;
      }
      if (scan && wordSearch && !indexFailed && !termCovered(term) && !indexPromise) loadIndex(term);
      let visible = items().filter((li) => {
        if (!inFilter(li, filter)) return false;
        if (searching) {
          const blob = li.getAttribute("data-blob") || "";
          if (!blob.includes(term)) return false;
        }
        return true;
      });
      visible.sort((a, b) => {
        if (sort === "author") {
          return (a.getAttribute("data-author") || "").localeCompare(
            b.getAttribute("data-author") || "",
            undefined,
            { sensitivity: "base" }
          );
        }
        const ya = Number(a.getAttribute("data-year") || "9999");
        const yb = Number(b.getAttribute("data-year") || "9999");
        if (ya !== yb) return ya - yb;
        return (a.getAttribute("data-author") || "").localeCompare(
          b.getAttribute("data-author") || "",
          undefined,
          { sensitivity: "base" }
        );
      });
      // Touch only rows that change, and move rows only when the order
      // changes, so a focused row keeps focus when a later pass runs.
      const all = items();
      const shown = new Set(visible);
      all.forEach((li) => {
        const hide = !shown.has(li);
        if (li.hidden !== hide) li.hidden = hide;
      });
      const inDom = all.filter((li) => shown.has(li));
      if (!inDom.every((li, i) => li === visible[i])) visible.forEach((li) => list.appendChild(li));
      if (termChanged) meaningSearch(term);
      if (scan && passageTerm !== term) scanPassages(term, wordSearch);
      renderTitles(term, searching);
      if (writersH) writersH.hidden = !(searching && visible.length);
      lastVisible = visible;
      refresh();
    };

    const scanPassages = (term, searching) => {
      const ready = !searching || (termCovered(term) && !indexFailed);
      passageCount = 0;
      entryHits = new Map();
      passageTerm = !searching || ready || indexFailed ? term : null;
      if (passageHits && passageResults) {
        if (searching && ready) {
          const hits = [];
          for (const row of matchRows(term)) {
            passageCount++;
            if (hits.length < 40) hits.push(row);
            if (row.kind === "work") {
              const e = titleForRow(row);
              if (e) entryHits.set(e, (entryHits.get(e) || 0) + 1);
            }
          }
          passageHits.hidden = hits.length === 0;
          if (passageNote)
            passageNote.textContent =
              passageCount > 40 ? `${passageNoteText} The first 40 of ${passageCount.toLocaleString("en-US")} are listed.` : passageNoteText;
          passageResults.innerHTML = hits
            .map(
              (h) =>
                `<li><a href="${escapeHtml(sitePath(h.href))}"><strong>${escapeHtml(h.title)}</strong><span>${escapeHtml(
                  h.author || h.kind || ""
                )}</span></a></li>`
            )
            .join("");
        } else {
          passageHits.hidden = true;
          passageResults.innerHTML = "";
        }
      }
    };

    // Era chips with nothing in them are hidden (build count, else the list).
    browse.querySelectorAll("[data-filter]").forEach((btn) => {
      const f = btn.getAttribute("data-filter") || "all";
      if (f === "all") return;
      const n = btn.hasAttribute("data-count")
        ? Number(btn.getAttribute("data-count"))
        : items().filter((li) => inFilter(li, f)).length;
      if (!n) btn.hidden = true;
    });

    browse.querySelectorAll("[data-sort]").forEach((btn) => {
      btn.addEventListener("click", () => {
        sort = btn.getAttribute("data-sort") || "chrono";
        browse.querySelectorAll("[data-sort]").forEach((b) => {
          b.setAttribute("aria-pressed", b === btn ? "true" : "false");
        });
        apply();
      });
    });
    browse.querySelectorAll("[data-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        filter = btn.getAttribute("data-filter") || "all";
        browse.querySelectorAll("[data-filter]").forEach((b) => {
          b.setAttribute("aria-pressed", b === btn ? "true" : "false");
        });
        apply();
      });
    });
    if (titleMore) {
      titleMore.addEventListener("click", () => {
        titleExpanded = true;
        renderTitles(lastTerm, lastTerm.length >= 2);
        const next = titleResults && titleResults.children[TITLE_CAP];
        if (next) next.querySelector("a")?.focus();
      });
    }
    if (q) {
      let inputTimer = 0;
      q.addEventListener("input", () => {
        clearTimeout(inputTimer);
        apply(false);
        inputTimer = setTimeout(apply, 150);
      });
      // Header and home search land here as /works/?q=…
      try {
        const term = new URLSearchParams(window.location.search).get("q");
        if (term) q.value = term;
      } catch {
        /* no query string */
      }
    }

    apply();
  }

  // Links from data are site paths only ("/works/..."), never another scheme
  // or host (the same rule as assets/ask.js).

  // Work reader: search inside this book. Finds the paragraphs of this page that hold the words
  // (case and accents ignored), lists them in reading order, and a click lands on the paragraph.
  const bookFind = document.querySelector("[data-book-find]");
  if (bookFind) {
    const fold = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    const paras = [];
    document.querySelectorAll("section.reader-sec").forEach((sec) => {
      const range = sec.querySelector(".range")?.textContent.trim() || "";
      const title = sec.querySelector(".reader-title")?.textContent.trim() || "";
      sec.querySelectorAll("p").forEach((p) => {
        if (p.closest("details, .rdl-player") || p.matches(".reader-note, .src-note")) return;
        let text = "";
        p.childNodes.forEach((n) => {
          if (!(n.nodeType === 1 && n.classList.contains("vnum"))) text += n.textContent;
        });
        text = text.replace(/\s+/g, " ").trim();
        if (text) paras.push({ p, text, folded: fold(text), range, title });
      });
    });
    if (paras.length) {
      bookFind.hidden = false;
      // Phones: the rail sits under the text, so a link at the top of the page leads to the box.
      document.querySelectorAll("[data-book-find-link]").forEach((a) => {
        a.hidden = false;
        a.addEventListener("click", (e) => {
          e.preventDefault();
          bookFind.scrollIntoView({ behavior: "instant", block: "start" });
          bookFind.querySelector("input").focus({ preventScroll: true });
        });
      });
      const input = bookFind.querySelector("input");
      const count = bookFind.querySelector(".book-find-count");
      const list = bookFind.querySelector(".book-find-hits");
      const LIMIT = 60;
      let marked = null;
      // Cut about `n` letters at a word boundary, from the end (lead) or the start (tail) of `t`.
      const lead = (t, n) => (t.length <= n ? t : "…" + t.slice(t.length - n).replace(/^\S*\s/, ""));
      const tail = (t, n) => (t.length <= n ? t : t.slice(0, n).replace(/\s\S*$/, "") + "…");
      const run = () => {
        const q = fold(input.value.replace(/\s+/g, " ").trim());
        list.textContent = "";
        if (q.length < 2) {
          count.textContent = "";
          return;
        }
        // Only where a word starts: "arrow" finds "arrows", never the middle of "marrow" (the app does the same).
        const inWord = /[\p{L}\p{N}]/u;
        const wordStart = (hay, needle) => {
          let at = hay.indexOf(needle);
          while (at > 0 && inWord.test(hay[at - 1])) at = hay.indexOf(needle, at + 1);
          return at;
        };
        let hits = paras.map((x) => ({ x, at: wordStart(x.folded, q), len: q.length })).filter((h) => h.at >= 0);
        const words = q.split(" ").filter((w) => w.length >= 2);
        if (!hits.length && words.length > 1) {
          hits = paras.filter((x) => words.every((w) => wordStart(x.folded, w) >= 0))
            .map((x) => ({ x, at: wordStart(x.folded, words[0]), len: words[0].length }));
        }
        count.textContent = !hits.length ? "Nothing in this book matches."
          : `${hits.length > LIMIT ? "First " + LIMIT + " of " + hits.length : hits.length} ${hits.length === 1 ? "passage" : "passages"}, in reading order`;
        hits.slice(0, LIMIT).forEach(({ x, at, len }) => {
          // Folding drops accents only, so positions in the folded text match the text closely enough for a snippet.
          const li = document.createElement("li");
          const a = document.createElement("button");
          a.type = "button";
          const where = document.createElement("span");
          where.className = "book-find-where";
          where.textContent = [x.range, x.title].filter(Boolean).join(" · ");
          const snip = document.createElement("span");
          snip.className = "book-find-snip";
          const hit = document.createElement("mark");
          hit.textContent = x.text.slice(at, at + len);
          snip.append(lead(x.text.slice(0, at), 40), hit, tail(x.text.slice(at + len), 80));
          a.append(where, snip);
          a.addEventListener("click", () => {
            if (marked) marked.classList.remove("book-find-here");
            marked = x.p;
            x.p.classList.add("book-find-here");
            x.p.scrollIntoView({ behavior: "instant", block: "center" });
          });
          li.append(a);
          list.append(li);
        });
      };
      let timer = 0;
      input.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(run, 150);
      });
      bookFind.addEventListener("submit", (e) => {
        e.preventDefault();
        run();
      });
    }
  }

  // Work reader: "Listen (read-along)" scrolls straight to the first audio player.
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-jump-audio]");
    if (!btn) return;
    const player = document.querySelector(".rdl-player");
    if (!player) return;
    e.preventDefault();
    player.scrollIntoView({ behavior: "smooth", block: "center" });
    player.querySelector(".rdl-play")?.focus({ preventScroll: true });
  });

  // /listen/: filter between all audio works and works with YouTube video.
  const lsFilters = document.querySelector(".ls-filters");
  if (lsFilters) {
    const btns = [...lsFilters.querySelectorAll("button[data-ls-filter]")];
    const groups = [...document.querySelectorAll(".ls-group")];
    const applyListen = (mode) => {
      btns.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lsFilter === mode)));
      groups.forEach((g) => {
        const rows = [...g.querySelectorAll("li.ls-row")];
        let shown = 0;
        rows.forEach((li) => {
          const ok = mode !== "video" || li.dataset.hasVideo === "1";
          li.hidden = !ok;
          if (ok) shown += 1;
        });
        g.hidden = mode === "video" && shown === 0;
      });
    };
    btns.forEach((b) => b.addEventListener("click", () => applyListen(b.dataset.lsFilter || "all")));
  }

  function sitePath(h) {
    h = String(h || "");
    return h.charAt(0) === "/" && h.charAt(1) !== "/" ? h : "/works/";
  }

  // Zero-login reading progress, bookmarks, and JSON backup/restore (local-only, never sent to a server).
  (() => {
    const KEY = "vp-reading-v1";
    const MAX_BOOKMARKS = 200;
    const MAX_IMPORT_BYTES = 256 * 1024;
    const SAFE_PREFIX = /^\/(?:works|scripture|explore|e|paradise-lost|topics|history)\//;

    const cleanStr = (v, max) => String(v == null ? "" : v).replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim().slice(0, max);
    const safeHref = (v) => {
      const s = cleanStr(v, 300);
      if (!SAFE_PREFIX.test(s) || /^\/{2,}|[\s"'<>]/.test(s)) return null;
      return s;
    };
    const cleanEntry = (e) => {
      if (!e || typeof e !== "object") return null;
      const href = safeHref(e.href);
      const work = safeHref(e.work) || (href ? href.split("#")[0] : null);
      if (!href || !work) return null;
      const title = cleanStr(e.title, 180) || work;
      const sec = cleanStr(e.sec, 32);
      const at = Number.isFinite(Number(e.at)) && Number(e.at) > 0 ? Math.floor(Number(e.at)) : Date.now();
      return { href, work, title, sec, at };
    };
    const sanitize = (raw) => {
      if (!raw || typeof raw !== "object") return { v: 1, last: null, bookmarks: [] };
      const last = cleanEntry(raw.last);
      const seen = new Set();
      const bookmarks = [];
      for (const item of Array.isArray(raw.bookmarks) ? raw.bookmarks : []) {
        const c = cleanEntry(item);
        if (!c || seen.has(c.work)) continue;
        seen.add(c.work);
        bookmarks.push(c);
        if (bookmarks.length >= MAX_BOOKMARKS) break;
      }
      return { v: 1, last, bookmarks };
    };
    const loadState = () => {
      try {
        const raw = localStorage.getItem(KEY);
        if (!raw) return { v: 1, last: null, bookmarks: [] };
        return sanitize(JSON.parse(raw));
      } catch {
        return { v: 1, last: null, bookmarks: [] };
      }
    };
    const saveState = (st) => {
      const clean = sanitize(st);
      try {
        localStorage.setItem(KEY, JSON.stringify(clean));
        return true;
      } catch {
        return false;
      }
    };
    const clearState = () => {
      try { localStorage.removeItem(KEY); } catch { /* ignore */ }
    };

    // 1. Work reader page: auto-save current work + section and wire Bookmark button.
    const mast = document.querySelector(".reader-mast");
    const workPath = location.pathname;
    if (mast && SAFE_PREFIX.test(workPath)) {
      const title = cleanStr(mast.querySelector("h1")?.textContent || document.title, 180);
      const secs = [...document.querySelectorAll("section.reader-sec")].map((el, idx) => {
        const range = cleanStr(el.querySelector(".range")?.textContent || "", 32);
        const anchor = el.id || el.querySelector("[id]")?.id || "";
        return { el, range: range || (idx === 0 ? "" : `§${idx + 1}`), anchor };
      });
      let currentSec = "";
      let currentAnchor = location.hash ? location.hash.slice(1) : "";
      const makeEntry = () => ({
        href: currentAnchor ? `${workPath}#${encodeURIComponent(currentAnchor).replace(/%3A/g, ":")}` : workPath,
        work: workPath,
        title,
        sec: currentSec,
        at: Date.now(),
      });
      const persistLast = () => {
        const st = loadState();
        st.last = makeEntry();
        saveState(st);
      };
      persistLast();

      let scrollTimer = 0;
      const updateSection = () => {
        scrollTimer = 0;
        if (!secs.length) return;
        const cut = 140;
        let hit = secs[0];
        for (const s of secs) {
          if (s.el.getBoundingClientRect().top <= cut) hit = s;
          else break;
        }
        if (hit && (hit.range !== currentSec || hit.anchor !== currentAnchor)) {
          currentSec = hit.range;
          currentAnchor = hit.anchor;
          persistLast();
        }
      };
      window.addEventListener("scroll", () => {
        if (!scrollTimer) scrollTimer = setTimeout(updateSection, 250);
      }, { passive: true });
      window.addEventListener("hashchange", () => {
        currentAnchor = location.hash ? location.hash.slice(1) : "";
        persistLast();
      });

      const formats = mast.querySelector(".work-formats");
      if (formats && !formats.querySelector(".fmt-save")) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "fmt-pill fmt-save";
        const paintBtn = () => {
          const st = loadState();
          const saved = st.bookmarks.some((b) => b.work === workPath);
          btn.setAttribute("aria-pressed", saved ? "true" : "false");
          btn.textContent = saved ? "★ Bookmarked" : "☆ Bookmark";
        };
        btn.addEventListener("click", () => {
          const st = loadState();
          const idx = st.bookmarks.findIndex((b) => b.work === workPath);
          if (idx >= 0) st.bookmarks.splice(idx, 1);
          else st.bookmarks.unshift(makeEntry());
          saveState(st);
          paintBtn();
        });
        paintBtn();
        formats.appendChild(btn);
      }
    }

    // 2. Home and /works/: show compact Continue Reading + Bookmarks + Backup bar when non-empty.
    const homeRoot = document.querySelector(".vp-home");
    const worksAnchor = document.querySelector(".vp-shelf") || document.querySelector(".works-browse");
    const mountParent = homeRoot ? homeRoot : worksAnchor?.parentElement;
    if (mountParent && (homeRoot || location.pathname === "/works/" || location.pathname === "/works")) {
      const bar = document.createElement("section");
      bar.className = "vp-reading-bar";
      bar.setAttribute("aria-label", "Your saved reading");
      bar.hidden = true;
      if (worksAnchor && worksAnchor.parentElement === mountParent) {
        mountParent.insertBefore(bar, worksAnchor);
      } else {
        mountParent.prepend(bar);
      }

      const renderBar = (statusMsg) => {
        const st = loadState();
        const hasAny = Boolean(st.last || st.bookmarks.length);
        if (!hasAny && !statusMsg) {
          bar.hidden = true;
          bar.replaceChildren();
          return;
        }
        bar.hidden = false;
        bar.replaceChildren();

        const row = document.createElement("div");
        row.className = "vp-rb-row";

        if (st.last) {
          const cont = document.createElement("div");
          cont.className = "vp-rb-cont";
          const lbl = document.createElement("span");
          lbl.className = "vp-rb-label";
          lbl.textContent = "Continue reading";
          const a = document.createElement("a");
          a.className = "vp-rb-link";
          a.href = st.last.href;
          a.textContent = st.last.sec ? `${st.last.title} (${st.last.sec}) \u2192` : `${st.last.title} \u2192`;
          cont.append(lbl, a);
          row.append(cont);
        }

        const tools = document.createElement("div");
        tools.className = "vp-rb-tools";

        if (st.bookmarks.length) {
          const bmDet = document.createElement("details");
          bmDet.className = "vp-rb-menu";
          const bmSum = document.createElement("summary");
          bmSum.textContent = `Bookmarks (${st.bookmarks.length})`;
          const ul = document.createElement("ul");
          ul.className = "vp-rb-list";
          st.bookmarks.forEach((b) => {
            const li = document.createElement("li");
            const link = document.createElement("a");
            link.href = b.href;
            link.textContent = b.sec ? `${b.title} (${b.sec})` : b.title;
            const rm = document.createElement("button");
            rm.type = "button";
            rm.className = "vp-rb-rm";
            rm.textContent = "Remove";
            rm.setAttribute("aria-label", `Remove bookmark ${b.title}`);
            rm.addEventListener("click", () => {
              const cur = loadState();
              cur.bookmarks = cur.bookmarks.filter((x) => x.work !== b.work);
              saveState(cur);
              renderBar("Bookmark removed.");
            });
            li.append(link, rm);
            ul.append(li);
          });
          bmDet.append(bmSum, ul);
          tools.append(bmDet);
        }

        const bkDet = document.createElement("details");
        bkDet.className = "vp-rb-menu";
        const bkSum = document.createElement("summary");
        bkSum.textContent = "Backup";
        const bkPanel = document.createElement("div");
        bkPanel.className = "vp-rb-panel";

        const note = document.createElement("p");
        note.className = "vp-rb-note";
        note.textContent = "Saved only in this browser, with no account. Export a file to move or keep a copy.";

        const actions = document.createElement("div");
        actions.className = "vp-rb-actions";

        const expBtn = document.createElement("button");
        expBtn.type = "button";
        expBtn.className = "vp-rb-btn";
        expBtn.textContent = "Export backup (.json)";
        expBtn.addEventListener("click", () => {
          const payload = JSON.stringify(loadState(), null, 2);
          const blob = new Blob([payload], { type: "application/json" });
          const url = URL.createObjectURL(blob);
          const dl = document.createElement("a");
          dl.href = url;
          dl.download = "viapatrum-reading-backup.json";
          document.body.appendChild(dl);
          dl.click();
          dl.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          renderBar("Backup exported.");
        });

        const impLabel = document.createElement("label");
        impLabel.className = "vp-rb-btn";
        impLabel.textContent = "Restore backup";
        const impInput = document.createElement("input");
        impInput.type = "file";
        impInput.accept = ".json,application/json";
        impInput.className = "vh";
        impInput.setAttribute("aria-label", "Restore reading backup JSON file");
        impInput.addEventListener("change", () => {
          const file = impInput.files && impInput.files[0];
          impInput.value = "";
          if (!file) return;
          if (!/\.json$/i.test(file.name) && file.type !== "application/json") {
            renderBar("Please choose a Via Patrum .json backup file.");
            return;
          }
          if (file.size > MAX_IMPORT_BYTES) {
            renderBar("Backup file is too large (max 256 KB).");
            return;
          }
          const reader = new FileReader();
          reader.onload = () => {
            try {
              const parsed = JSON.parse(String(reader.result || ""));
              if (!parsed || typeof parsed !== "object" || parsed.v !== 1 || (!parsed.last && !Array.isArray(parsed.bookmarks))) {
                renderBar("That file is not a valid Via Patrum reading backup.");
                return;
              }
              const restored = sanitize(parsed);
              if (!restored.last && !restored.bookmarks.length) {
                renderBar("That backup file contained no valid Via Patrum links.");
                return;
              }
              saveState(restored);
              renderBar(`Restored progress and ${restored.bookmarks.length} bookmark${restored.bookmarks.length === 1 ? "" : "s"}.`);
            } catch {
              renderBar("Could not read that backup file.");
            }
          };
          reader.onerror = () => renderBar("Could not read that backup file.");
          reader.readAsText(file);
        });
        impLabel.append(impInput);

        const clrBtn = document.createElement("button");
        clrBtn.type = "button";
        clrBtn.className = "vp-rb-btn vp-rb-danger";
        clrBtn.textContent = "Clear all";
        clrBtn.addEventListener("click", () => {
          clearState();
          renderBar("Saved reading progress cleared.");
        });

        actions.append(expBtn, impLabel, clrBtn);
        bkPanel.append(note, actions);
        bkDet.append(bkSum, bkPanel);
        tools.append(bkDet);

        row.append(tools);
        bar.append(row);

        if (statusMsg) {
          const stEl = document.createElement("p");
          stEl.className = "vp-rb-status";
          stEl.setAttribute("role", "status");
          stEl.setAttribute("aria-live", "polite");
          stEl.textContent = statusMsg;
          bar.append(stEl);
        }
      };

      renderBar("");
    }
  })();

  /* Site-wide kinetic timelines & data presentation (#over-time, /history/, /creeds/, /explore/churches/). */
  (() => {
    const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const overTime = document.getElementById("over-time");
    if (overTime) {
      const rows = Array.from(overTime.querySelectorAll(".tl-row"));
      rows.forEach((row) => {
        row.querySelectorAll(".tl-pt").forEach((pt, idx) => {
          pt.style.setProperty("--vi", String(Math.min(idx, 20)));
        });
      });

      const tip = document.createElement("p");
      tip.className = "vp-tl-tip";
      tip.setAttribute("aria-live", "polite");
      tip.textContent = "Point at any dot to inspect that witness, or select it to jump to the passage.";
      const anchor = overTime.querySelector(".tl-pos, .tl-lanes");
      if (anchor) anchor.insertAdjacentElement("afterend", tip);
      else overTime.appendChild(tip);

      const clearFocus = () => {
        overTime.classList.remove("has-focus");
        rows.forEach((r) => r.classList.remove("is-active"));
        tip.textContent = "Point at any dot to inspect that witness, or select it to jump to the passage.";
      };

      overTime.querySelectorAll(".tl-pt").forEach((pt) => {
        const show = () => {
          const row = pt.closest(".tl-row");
          if (row) {
            overTime.classList.add("has-focus");
            rows.forEach((r) => r.classList.toggle("is-active", r === row));
          }
          const label = pt.getAttribute("title") || pt.getAttribute("aria-label") || pt.textContent.trim();
          if (label) tip.innerHTML = `<strong>${escapeHtml(label)}</strong>`;
        };
        pt.addEventListener("mouseenter", show);
        pt.addEventListener("focus", show);
      });
      overTime.addEventListener("mouseleave", clearFocus);
      overTime.addEventListener("focusout", (e) => { if (!overTime.contains(e.relatedTarget)) clearFocus(); });

      if (!reduceMotion) {
        if ("IntersectionObserver" in window) {
          const oio = new IntersectionObserver((es) => {
            es.forEach((e) => { if (e.isIntersecting) { overTime.classList.add("vp-in"); oio.disconnect(); } });
          }, { threshold: 0.14 });
          oio.observe(overTime);
        } else {
          overTime.classList.add("vp-in");
        }
      }
    }

    if (!reduceMotion && "IntersectionObserver" in window) {
      const revealEls = Array.from(document.querySelectorAll(".hp-timeline li, .cr-item, .bpos"));
      if (revealEls.length) {
        revealEls.forEach((el, i) => { el.style.setProperty("--vi", String(i % 6)); });
        const rio = new IntersectionObserver((es) => {
          es.forEach((e) => {
            if (e.isIntersecting) { e.target.classList.add("vp-in"); rio.unobserve(e.target); }
          });
        }, { threshold: 0.12 });
        revealEls.forEach((el) => rio.observe(el));
      }
    }
  })();

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }
})();
