/* Paradise Lost interactive layer: tap-to-define glossary, lazy YouTube facade,
   rail & full-glossary filters, resume-reading memory, and audio sentence sync. */
(function () {
  "use strict";

  const ROMAN = { 1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII" };
  const TYPES = { person: "Person", place: "Place", being: "Being", people: "People", thing: "Thing" };

  // 1. Resume-reading memory
  const bookRoot = document.querySelector("[data-pl-book]");
  if (bookRoot) {
    try {
      localStorage.setItem(
        "vp-pl-last",
        JSON.stringify({ book: bookRoot.dataset.plBook, title: bookRoot.dataset.plTitle || "" })
      );
    } catch {
      /* storage unavailable */
    }
  }
  const resumeEl = document.getElementById("pl-resume");
  if (resumeEl) {
    try {
      const saved = JSON.parse(localStorage.getItem("vp-pl-last") || "null");
      if (saved && saved.book) {
        const a = document.createElement("a");
        a.href = `/paradise-lost/book-${saved.book}/`;
        a.textContent = `Continue where you left off: ${saved.title || "Book " + saved.book} \u2192`;
        resumeEl.replaceChildren(a);
        resumeEl.hidden = false;
      }
    } catch {
      /* ignore */
    }
  }

  // 2. Lazy privacy-enhanced YouTube embed (loads zero YouTube JS until play)
  document.querySelectorAll(".pl-video-shell[data-yt]").forEach((shell) => {
    const btn = shell.querySelector(".pl-play-btn");
    if (!btn) return;
    btn.addEventListener("click", () => {
      const id = shell.dataset.yt;
      if (!id) return;
      const iframe = document.createElement("iframe");
      iframe.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&rel=0`;
      iframe.title = shell.dataset.title || "Paradise Lost video reading";
      iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture";
      iframe.allowFullscreen = true;
      shell.replaceChildren(iframe);
      shell.closest("dialog")?.addEventListener("close", () => shell.replaceChildren(btn), { once: true });
    });
  });

  // 3. Tap-to-define glossary popover (shared across Argument, Intro, Poem, and Rail)
  const pop = document.getElementById("pl-popover");
  if (pop) {
    let glossaryPromise = null;
    let activeBtn = null;
    const popTitle = document.getElementById("pl-pop-title");
    const popType = document.getElementById("pl-pop-type");
    const popDef = document.getElementById("pl-pop-def");
    const popNote = document.getElementById("pl-pop-note");
    const popJump = document.getElementById("pl-pop-jump");
    const popBooks = document.getElementById("pl-pop-books");
    const closeBtn = pop.querySelector(".pl-pop-close");
    const curBookNum = bookRoot ? Number(bookRoot.dataset.plBook) : 0;

    const jumpToLine = (lineNum) => {
      const target = document.getElementById(`l${lineNum}`);
      if (!target) return false;
      document.querySelector(".pl-guide[open]")?.close();
      if (resume) {
        pauseFollow();
        if (location.hash !== "#" + target.id) history.pushState(null, "", "#" + target.id);
      }
      target.scrollIntoView({ behavior: resume ? "instant" : "smooth", block: "center" });
      target.classList.remove("is-flash");
      void target.offsetWidth;
      target.classList.add("is-flash");
      setTimeout(() => target.classList.remove("is-flash"), 2400);
      return true;
    };

    const loadGlossary = () => {
      if (!glossaryPromise) {
        glossaryPromise = fetch("/data/paradise-lost/glossary.json").then((r) =>
          r.ok ? r.json() : Promise.reject(r.status)
        );
      }
      return glossaryPromise;
    };

    const closePop = (restoreFocus) => {
      pop.hidden = true;
      if (activeBtn) {
        activeBtn.setAttribute("aria-expanded", "false");
        if (restoreFocus) activeBtn.focus();
        activeBtn = null;
      }
    };

    const positionPop = (btn) => {
      if (window.innerWidth <= 768) return; // CSS handles sleek mobile bottom sheet
      const r = btn.getBoundingClientRect();
      const w = pop.offsetWidth || 360;
      const h = pop.offsetHeight || 220;
      let left = Math.min(Math.max(12, r.left), window.innerWidth - w - 12);
      let top = r.bottom + 8;
      if (top + h > window.innerHeight - 12) top = Math.max(12, r.top - h - 8);
      pop.style.left = `${left}px`;
      pop.style.top = `${top}px`;
    };

    document.addEventListener("click", async (e) => {
      const btn = e.target && e.target.closest && e.target.closest("button.pl-term[data-term]");
      if (!btn) {
        if (!pop.hidden && !pop.contains(e.target)) closePop(false);
        return;
      }
      if (activeBtn === btn && !pop.hidden) {
        closePop(false);
        return;
      }
      if (activeBtn) activeBtn.setAttribute("aria-expanded", "false");
      activeBtn = btn;
      btn.setAttribute("aria-expanded", "true");
      try {
        const data = await loadGlossary();
        const entry = data[btn.dataset.term];
        if (!entry) return;
        popTitle.textContent = entry.name;
        popType.textContent = TYPES[entry.type] || entry.type || "";
        popDef.textContent = entry.definition || "";
        popNote.textContent = entry.poem_note || "";
        popNote.hidden = !entry.poem_note;
        const firstLine = Number(btn.dataset.firstLine || (entry.first_lines && entry.first_lines[String(curBookNum)]) || 0);
        if (popJump) {
          if (firstLine > 0 && document.getElementById(`l${firstLine}`)) {
            popJump.textContent = `Jump to line ${firstLine} \u2193`;
            popJump.dataset.line = String(firstLine);
            popJump.hidden = false;
          } else {
            popJump.hidden = true;
          }
        }
        popBooks.replaceChildren();
        (entry.books || []).forEach((b) => {
          const a = document.createElement("a");
          a.className = "pl-gbook";
          a.href = `/paradise-lost/book-${b}/`;
          a.textContent = `Book ${ROMAN[b] || b}`;
          popBooks.appendChild(a);
        });
        const allLink = document.createElement("a");
        allLink.className = "pl-gbook";
        allLink.href = `/paradise-lost/glossary/#term-${encodeURIComponent(btn.dataset.term)}`;
        allLink.textContent = "Glossary \u2192";
        popBooks.appendChild(allLink);
        pop.hidden = false;
        positionPop(btn);
      } catch {
        closePop(false);
      }
    });

    if (popJump) {
      popJump.addEventListener("click", () => {
        const ln = Number(popJump.dataset.line || 0);
        closePop(false);
        if (ln > 0) jumpToLine(ln);
      });
    }
    if (closeBtn) closeBtn.addEventListener("click", () => closePop(true));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !pop.hidden) {
        e.preventDefault();
        closePop(true);
      }
    });

    // Reader toolbar: jump to line + clean-verse toggle
    const jumpForm = document.getElementById("pl-jump-form");
    const jumpInput = document.getElementById("pl-line-jump");
    if (jumpForm && jumpInput) {
      jumpForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const ln = parseInt(jumpInput.value, 10);
        if (ln > 0) jumpToLine(ln);
      });
    }
    const marksBtn = document.getElementById("pl-toggle-marks");
    const poemEl = document.querySelector("[data-pl-poem]");
    if (marksBtn && poemEl) {
      marksBtn.addEventListener("click", () => {
        const showing = marksBtn.getAttribute("aria-pressed") === "true";
        const next = !showing;
        marksBtn.setAttribute("aria-pressed", next ? "true" : "false");
        marksBtn.textContent = next ? "Name underlines: On" : "Name underlines: Off";
        poemEl.classList.toggle("is-clean-verse", !next);
      });
    }
  }

  // 4. Book rail live filter
  const railInput = document.getElementById("pl-rail-q");
  const railList = document.querySelector("[data-pl-rail-list]");
  if (railInput && railList) {
    const items = Array.from(railList.querySelectorAll("li"));
    railInput.addEventListener("input", () => {
      const q = railInput.value.trim().toLowerCase();
      items.forEach((li) => {
        li.hidden = Boolean(q) && !(li.dataset.name || "").includes(q);
      });
    });
  }

  // 5. Full Glossary search + type + book + A-Z filters
  const glossRoot = document.querySelector("[data-pl-glossary]");
  if (glossRoot) {
    const qInput = document.getElementById("pl-gloss-q");
    const bookSel = document.getElementById("pl-gloss-book");
    const statusEl = document.getElementById("pl-gstatus");
    const emptyEl = document.getElementById("pl-gempty");
    const cards = Array.from(document.querySelectorAll("#pl-ggrid .pl-gentry"));
    const typeBtns = Array.from(document.querySelectorAll("[data-gtype]"));
    const alphaBtns = Array.from(document.querySelectorAll("[data-gletter]"));
    let curType = "all";
    let curLetter = "all";

    const params = new URLSearchParams(window.location.search);
    if (params.get("book") && bookSel) bookSel.value = params.get("book");

    const applyFilter = () => {
      const q = (qInput ? qInput.value : "").trim().toLowerCase();
      const bk = bookSel ? bookSel.value : "all";
      let shown = 0;
      cards.forEach((el) => {
        const okType = curType === "all" || el.dataset.type === curType;
        const okLetter = curLetter === "all" || el.dataset.letter === curLetter;
        const okBook = bk === "all" || (el.dataset.books || "").split(",").includes(bk);
        const okQ = !q || (el.dataset.q || "").includes(q);
        const vis = okType && okLetter && okBook && okQ;
        el.hidden = !vis;
        if (vis) shown++;
      });
      if (statusEl) statusEl.textContent = `Showing ${shown} of ${cards.length} entries`;
      if (emptyEl) emptyEl.hidden = shown > 0;
    };

    typeBtns.forEach((b) =>
      b.addEventListener("click", () => {
        curType = b.dataset.gtype || "all";
        typeBtns.forEach((x) => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
        applyFilter();
      })
    );
    alphaBtns.forEach((b) =>
      b.addEventListener("click", () => {
        curLetter = b.dataset.gletter || "all";
        alphaBtns.forEach((x) => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
        applyFilter();
      })
    );
    if (qInput) qInput.addEventListener("input", applyFilter);
    if (bookSel) bookSel.addEventListener("change", applyFilter);
    applyFilter();
  }

  // The printed plates are spaced for layout. Follow Milton's scenes in text order.
  const scenes = [[1, 1], [50, 2], [201, 4], [221, 3], [331, 5], [710, 6]];
  const audioBar = document.querySelector("[data-pl-audio]");
  const audio = audioBar?.querySelector("audio");
  // Word starts are centiseconds in this specific recording, including its spoken preface.
  function wordReader({intro, introEnd, outro, starts}, guide, passages, refresh) {
    function spoken(label, paragraphs) {
      const section = document.createElement("section");
      section.className = "pl-spoken";
      section.setAttribute("aria-label", label);
      for (const text of paragraphs) {
        const p = document.createElement("p");
        p.textContent = text;
        section.append(p);
      }
      return section;
    }
    const preface = spoken("Spoken introduction", intro);
    const closing = spoken("Closing credits", outro);
    const rows = [...preface.children, ...bookRoot.querySelectorAll(".pl-ltxt"), ...closing.children];
    const words = [];
    for (const row of rows) {
      const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
      let node;
      let boundary = true;
      const nodes = [];
      while ((node = walker.nextNode())) nodes.push(node);
      for (const text of nodes) {
        const fragment = document.createDocumentFragment();
        for (const part of text.data.split(/(\s+)/)) {
          if (!part) continue;
          if (/^\s/.test(part)) {
            fragment.append(part);
            boundary = true;
          } else {
            const span = document.createElement("span");
            span.textContent = part;
            fragment.append(span);
            if (boundary) words.push(span);
            boundary = false;
          }
        }
        text.replaceWith(fragment);
      }
    }
    if (words.length !== starts.length) throw Error("Book I transcript mismatch");
    const heading = bookRoot.querySelector(".pl-book-head");
    heading.after(preface);
    bookRoot.querySelector(".pl-reading-sec").after(closing);
    const poemStart = starts[intro.join(" ").split(/\s+/).length];
    const poster = guide.querySelector(".pl-video-poster");
    if (poster) passages.unshift({anchor: heading, image: poster, title: "Introduction"});
    refresh();
    if (/^#(?:l\d+|plate-\d+)$/.test(location.hash)) document.getElementById(location.hash.slice(1))?.scrollIntoView({behavior: "instant"});

    let index = -1;
    let line;
    let frame;
    function sync(force = false) {
      if (audio.seeking) return;
      const time = (audio.currentTime + .04) * 100;
      let i = index;
      while (i >= 0 && starts[i] > time) i--;
      while (starts[i + 1] <= time) i++;
      if (audio.ended || (time >= introEnd && time < poemStart) || time > starts.at(-1) + 90) i = -1;
      if (i === index && !force) return;
      words[index]?.classList.remove("pl-now");
      index = i;
      const word = words[i];
      word?.classList.add("pl-now");
      const next = word?.closest("p, .pl-line");
      if (line !== next) {
        line?.classList.remove("is-speaking");
        line = next;
        line?.classList.add("is-speaking");
      }
      if (!word || !follow || guide.open || (audio.paused && !force)) return;
      const top = word.getBoundingClientRect().top;
      if (top < innerHeight * .16 || top > innerHeight * .68) {
        const behavior = force || top < 0 || top > innerHeight || matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
        window.scrollBy({top: top - innerHeight * .34, behavior});
      }
    }
    function tick() {
      sync();
      if (!audio.paused) frame = requestAnimationFrame(tick);
    }
    resume.onclick = () => {
      follow = true;
      resume.hidden = true;
      sync(true);
    };
    audio.addEventListener("play", () => { cancelAnimationFrame(frame); sync(true); tick(); });
    audio.addEventListener("pause", () => cancelAnimationFrame(frame));
    audio.addEventListener("seeked", resume.onclick);
    audio.addEventListener("timeupdate", () => sync());
    guide.addEventListener("close", () => { if (!audio.paused && follow) sync(true); });
    if (!audio.paused) tick();
  }

  let follow = true;
  let wordSync;
  let resume;
  function pauseFollow() {
    if (resume?.onclick && !audio.paused && !document.querySelector(".pl-guide[open]")) {
      follow = false;
      resume.hidden = false;
    }
  }
  if (bookRoot?.dataset.plBook === "1" && audio && pop && window.HTMLDialogElement?.prototype.showModal &&
      window.matchMedia && Array.prototype.findLast &&
      scenes.every(([line, plate]) => bookRoot.querySelector(`#l${line} .pl-lnum`) && bookRoot.querySelector(`#plate-${plate} img`))) {
    const dock = document.createElement("div");
    dock.className = "pl-dock";
    dock.innerHTML = '<span></span><button type="button" hidden>Follow</button><button type="button" aria-haspopup="dialog">More</button>';
    const [label, followButton, more] = dock.children;
    resume = followButton;
    audio.setAttribute("aria-label", "Listen to Book I");
    dock.insertBefore(audio, label);
    const guide = document.createElement("dialog");
    guide.className = "pl-guide";
    guide.setAttribute("aria-label", "Book I guide");
    guide.innerHTML = '<form method="dialog"><strong>Book I</strong><button autofocus>Close</button></form>';
    const take = (selector) => bookRoot.querySelector(selector);
    guide.append(take(".pl-readbar"), take(".pl-jumpbar"));
    function section(title, ...items) {
      const group = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = title;
      group.append(summary, ...items.filter(Boolean));
      guide.append(group);
    }
    section("Names and places", take(".pl-rail"));
    section("Argument and introduction", take(".pl-argument"), take(".pl-intro-box"));
    section("Paintings", ...bookRoot.querySelectorAll(".pl-scene-fig"));
    section("Video reading", take(".pl-theater"));
    // The blurred panel would otherwise position the fixed definition box.
    document.body.append(dock, guide, pop);
    document.body.classList.add("pl-immersive");
    more.onclick = () => {
      guide.append(pop);
      guide.showModal();
    };

    guide.onclose = () => {
      if (!pop.hidden) pop.querySelector(".pl-pop-close").click();
      document.body.append(pop);
    };
    guide.addEventListener("click", (event) => {
      if (event.target.closest(".pl-plate-pill")) {
        guide.close();
        pauseFollow();
      }
    }, true);

    const art = document.createElement("div");
    art.className = "pl-art";
    art.setAttribute("aria-hidden", "true");
    document.body.prepend(art);

    const passages = scenes.map(([line, plate]) => {
      const figure = guide.querySelector(`#plate-${plate}`);
      const anchor = take(`#l${line}`);
      anchor.querySelector(".pl-lnum").id = figure.id;
      figure.removeAttribute("id");
      const image = figure.querySelector("img");
      return { anchor, image, title: image.alt.split(": ")[1] };
    });
    const heading = take(".pl-book-head");
    heading.innerHTML = `<a href="/paradise-lost/">John Milton</a><h1>Paradise <em>Lost</em></h1>
      <div class="pl-sun" aria-hidden="true">✦</div><p>Book I</p><h2>The Burning Lake and Pandemonium</h2>`;
    for (const scene of passages) {
      const title = document.createElement("h2");
      title.className = "pl-passage";
      title.innerHTML = "<small>Book I · Line " + scene.anchor.dataset.line + "</small>";
      title.append(scene.title);
      if (!navigator.connection?.saveData) {
        const plate = new Image();
        plate.loading = "lazy";
        plate.alt = "";
        plate.src = scene.image.src;
        title.prepend(plate);
      }
      scene.anchor.prepend(title);
    }
    const skip = document.createElement("button");
    skip.type = "button";
    skip.className = "pl-next";
    dock.insertBefore(skip, more);
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches && window.IntersectionObserver) {
      const reveal = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          reveal.unobserve(entry.target);
          entry.target.animate([{opacity: 0, transform: "translateY(44px)"}, {opacity: 1, transform: "none"}],
            {duration: 900, easing: "cubic-bezier(.2,.7,.2,1)"});
        }
      });
      bookRoot.querySelectorAll(".pl-passage").forEach(title => reveal.observe(title));
    }
    let requested;

    function updateScene() {
      const scene = passages.findLast(p => p.anchor.getBoundingClientRect().top <= innerHeight * 0.4) || passages[0];
      if (label.textContent !== scene.title) label.textContent = scene.title;
      const nextScene = passages[passages.indexOf(scene) + 1] || passages[0];
      const destination = nextScene.anchor.dataset.line;
      const cue = destination ? "Next · " + nextScene.title : "Start";
      if (skip.textContent !== cue) {
        skip.textContent = cue;
        skip.setAttribute("aria-label", cue + (destination ? ", line " + destination : ""));
        skip.onclick = () => {
          pauseFollow();
          nextScene.anchor.scrollIntoView({block: "start", behavior: "instant"});
        };
      }
      const image = !navigator.connection?.saveData ? scene.image : null;
      if (requested === image) return;
      requested = image;
      if (!image) return art.replaceChildren();
      const next = new Image();
      next.src = image.src;
      next.decode().then(() => {
        if (requested !== image) return;
        const old = art.lastElementChild;
        art.append(next);
        if (old && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
          next.animate([{opacity: 0}, {opacity: 1}], {duration: 1800, easing: "cubic-bezier(.2,.7,.2,1)"}).finished.then(() => old.remove());
        } else old?.remove();
      }).catch(() => {
        if (requested === image) art.replaceChildren();
      });
    }
    addEventListener("scroll", updateScene, { passive: true });
    addEventListener("resize", updateScene);
    updateScene();
    if (/^#plate-[1-6]$/.test(location.hash)) {
      document.getElementById(location.hash.slice(1)).scrollIntoView({behavior: "instant"});
    }

    if (audio.src.endsWith("/book-01.50a2eeeed7.mp3")) {
      wordSync = fetch("/assets/book-1.50a2eeeed7.json")
        .then(r => r.json()).then(data => {
          wordReader(data, guide, passages, updateScene);
          return true;
        }).catch(error => {
          console.warn("Book I word sync unavailable, using sentence timings", error);
          return false;
        });
    }
    addEventListener("wheel", pauseFollow, { passive: true });
    addEventListener("touchmove", pauseFollow, { passive: true });
    addEventListener("keydown", e => {
      if (e.defaultPrevented || e.target.closest?.("audio, input, textarea, select")) return;
      if (e.key === " " && e.target.closest?.("button")) return;
      if ([" ", "PageDown", "PageUp", "ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) pauseFollow();
    });
  }

  // Optional sentence sync when timings are staged.
  if (audioBar && audioBar.dataset.timings) {
    const lines = Array.from(document.querySelectorAll("[data-pl-poem] .pl-line"));
    if (audio && lines.length) {
      fetch(audioBar.dataset.timings)
        .then((r) => (r.ok ? r.json() : null))
        .then(async (timings) => {
          if (await wordSync) return;
          if (!Array.isArray(timings) || !timings.length) return;
          const immersive = document.body.classList.contains("pl-immersive");
          let activeSent = -1;
          let lastLine;
          function sync(force = false) {
            const t = audio.currentTime;
            const hit = timings.find((seg) => t >= seg.start && t < seg.end);
            const sid = hit ? Number(hit.sentence) : -1;
            if (sid !== activeSent) {
              activeSent = sid;
              lines.forEach((li) => {
                const on = Number(li.dataset.sent) === sid;
                li.classList.toggle("is-speaking", on);
                if (on && !audio.paused && !immersive) li.scrollIntoView({ block: "nearest", behavior: "smooth" });
              });
            }
            if (!immersive || !hit?.line_start || !follow || (audio.paused && !force) ||
                document.querySelector(".pl-guide[open]")) return;
            // Long sentences span several phone screens. Estimate progress within the timed sentence.
            const fraction = (t - hit.start) / (hit.end - hit.start);
            const line = lines[hit.line_start - 1 + Math.floor(fraction * (hit.line_end - hit.line_start + 1))];
            if (line && (force || line !== lastLine)) {
              line.scrollIntoView({ block: force ? "center" : "nearest", behavior: "instant" });
              lastLine = line;
            }
          }
          audio.addEventListener("timeupdate", () => sync());
          if (immersive) {
            resume.onclick = () => {
              follow = true;
              resume.hidden = true;
              sync(true);
            };
            audio.addEventListener("seeked", resume.onclick);
            if (!audio.paused) sync();
          }
        })
        .catch(() => {});
    }
  }
})();
