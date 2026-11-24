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
      target.scrollIntoView({ behavior: "smooth", block: "center" });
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
      if (e.key === "Escape" && !pop.hidden) closePop(true);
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

  // 6. Optional audiobook sentence-highlighting sync when timings JSON is staged
  const audioBar = document.querySelector("[data-pl-audio]");
  if (audioBar && audioBar.dataset.timings) {
    const audio = audioBar.querySelector("audio");
    const lines = Array.from(document.querySelectorAll("[data-pl-poem] .pl-line"));
    if (audio && lines.length) {
      fetch(audioBar.dataset.timings)
        .then((r) => (r.ok ? r.json() : null))
        .then((timings) => {
          if (!Array.isArray(timings)) return;
          let activeSent = -1;
          audio.addEventListener("timeupdate", () => {
            const t = audio.currentTime;
            const hit = timings.find((seg) => t >= seg.start && t < seg.end);
            const sid = hit ? Number(hit.sentence) : -1;
            if (sid === activeSent) return;
            activeSent = sid;
            lines.forEach((li) => {
              const on = Number(li.dataset.sent) === sid;
              li.classList.toggle("is-speaking", on);
              if (on && !audio.paused) li.scrollIntoView({ block: "nearest", behavior: "smooth" });
            });
          });
        })
        .catch(() => {});
    }
  }
})();
