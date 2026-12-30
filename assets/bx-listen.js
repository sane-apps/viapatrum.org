/* Listen bar on Scripture chapter pages (scripts/kjv_listen.py, owner sketch 2026-11-08).
 * Plays the version on the page and lights the word being read. The KJV has a
 * recording for every chapter; some chapters have one of the World English
 * Bible too (data-web-*). Each recording goes only with its own text: from a
 * version without one, Listen switches the text to the KJV first (site.js does
 * the switch and says so with a "bx:tr" event), and a verse is lit only while
 * its text on the page is the recorded text word for word. Picking another
 * version pauses the reading and drops the light.
 * Nothing is fetched at page load. The first Listen tap starts the audio inside
 * the tap (so iOS allows it) and fetches the word timings alongside:
 *   {dur, verses: [{v, s, e, w?: [start time per whitespace token]}]}
 * A verse without "w" lights as a whole; with no timings the audio still plays. */
(function () {
  "use strict";
  var bx = document.querySelector("[data-bx]");
  var box = bx && bx.querySelector(".bx-listen");
  if (!box) return;
  var text = bx.querySelector(".bx-text");
  var btn = box.querySelector(".bx-listen-play");
  var bar = box.querySelector(".rdl-bar");
  var fill = box.querySelector(".rdl-fill");
  var time = box.querySelector(".rdl-time");
  var rateBtn = box.querySelector(".bx-listen-rate");
  var note = bx.querySelector(".bx-listen-note");
  var RATES = [1, 1.25, 1.5, 0.75];
  var rateAt = 0;
  function source(name, at) {
    return {
      name: name, audio: box.getAttribute(at + "audio"), listen: box.getAttribute(at + "listen"),
      dur: parseFloat(box.getAttribute(at + "dur")) || 0,
      timings: null,     // promise of the listen JSON (null data on failure)
      data: null,        // that JSON once it is here
      rows: null         // promise of the chapter's text as shipped, [[v, text]]
    };
  }
  var SRC = { kjv: source("King James Version", "data-") };
  if (box.hasAttribute("data-web-audio")) SRC.web = source("World English Bible", "data-web-");
  var cur = "kjv";       // the version whose recording is loaded
  var place = null;      // verse being read when another version was picked
  var goal = null;       // verse to start from once this recording's times are in
  var held = false;      // started inside the tap but silent: its text is not on the page yet
  var raf = 0;           // the one frame loop that moves the light while the voice plays
  var media = null;
  var resumeAt = 0;      // where to start when the audio is not made yet
  var startAt = 0;       // where the last Listen tap found the reading
  var items = [];        // lit targets in time order: {t, end, el, verse}
  var lit = null;
  var litVerse = null;
  var starting = 0;      // bumps on every Listen tap; a stale start gives up
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function fmt(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    var m = Math.floor(sec / 60), s = sec % 60;
    return m + ":" + (s < 10 ? "0" : "") + s;
  }
  function total() {
    return media && isFinite(media.duration) && media.duration > 0 ? media.duration : SRC[cur].dur;
  }
  function showTime(pos) {
    var tot = total();
    pos = Math.min(Math.max(0, pos || 0), tot || 0);
    var pct = tot > 0 ? pos / tot * 100 : 0;
    fill.style.width = pct.toFixed(1) + "%";
    time.textContent = fmt(pos) + " / " + fmt(tot);
    bar.setAttribute("aria-valuenow", String(Math.round(pct)));
    bar.setAttribute("aria-valuetext", fmt(pos) + " of " + fmt(tot));
  }
  function say(msg) {
    if (!note) return;
    note.textContent = msg || "";
    note.hidden = !msg;
  }
  function label(playing) {
    btn.innerHTML = playing
      ? '<span aria-hidden="true">❚❚</span> Pause'
      : '<span aria-hidden="true">▶</span> Listen<span class="vh"> to the ' + SRC[cur].name + '</span>';
  }

  function audio() {
    if (media) return media;
    media = new Audio();
    media.preload = "none";
    media.src = SRC[cur].audio;
    media.playbackRate = RATES[rateAt];
    media.addEventListener("loadedmetadata", function () {
      if (resumeAt > 0) {
        try { media.currentTime = resumeAt; } catch (e) { /* the next tap tries again */ }
      }
      showTime(media.currentTime);
    });
    media.addEventListener("play", function () { label(true); box.classList.add("is-on"); });
    media.addEventListener("playing", function () { if (!raf) loop(); });
    media.addEventListener("pause", function () { label(false); });
    media.addEventListener("timeupdate", function () { onTime(position()); });
    media.addEventListener("seeked", function () { onTime(position(), true); });
    media.addEventListener("ended", function () {
      clearLight();
      box.classList.remove("is-on");
      resumeAt = 0;
      try { media.currentTime = 0; } catch (e) { /* ignore */ }
      showTime(0);
    });
    media.addEventListener("error", function () {
      label(false);
      say("The recording could not be loaded. Try again later.");
    });
    return media;
  }
  function play() {
    var p = audio().play();
    if (p && typeof p.catch === "function") p.catch(function () { /* blocked or replaced */ });
  }

  function getJSON(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error(String(r.status));
      return r.json();
    });
  }
  function loadTimings() {
    var it = SRC[cur];
    if (!it.timings) {
      it.timings = getJSON(it.listen).then(function (d) { it.data = d; return d; })
        .catch(function () { it.timings = null; return null; });
    }
    return it.timings;
  }
  function loadRows() {
    var it = SRC[cur];
    if (!it.rows) {
      it.rows = getJSON("/data/bible/" + cur + "/" + text.dataset.book + "/" + text.dataset.chap + ".json")
        .catch(function () { it.rows = null; return null; });
    }
    return it.rows;
  }

  // The time to match words and verses to. While the voice plays, the frame shows a moment later.
  // Otherwise only a hair is added: a browser can report a seek to 4.18 as 4.179998.
  function heard(t) {
    return t + (media && !media.paused && !media.ended ? 0.04 : 0.001);
  }
  // The verse the loaded recording has reached, or null before it has started.
  function verseNow() {
    var t = position(), v = null;
    if (t > 0 && SRC[cur].data) SRC[cur].data.verses.forEach(function (r) { if (r.s <= heard(t)) v = r.v; });
    return v;
  }
  // Go to the verse the last recording had reached, by verse number: the versions number some verses differently.
  function toGoal() {
    var v = goal, row = null;
    if (v === null || !SRC[cur].data) return;
    SRC[cur].data.verses.forEach(function (r) { if (r.v <= v) row = r; });
    if (row) seekTo(row.s);
  }
  // Silence ends: with the text on the page, or because the reading stopped.
  function release() {
    held = false;
    if (media) media.muted = false;
  }

  // Load another version's recording, at the verse the last one had reached.
  function use(key) {
    if (key === cur) return;
    cur = key;
    starting++;
    unwrap();
    resumeAt = 0;
    goal = place;
    if (media) {
      media.pause();
      release();
      media.src = SRC[key].audio;
      media.playbackRate = RATES[rateAt];
    }
    label(false);
    showTime(0);
    if (goal !== null) loadTimings().then(function () { if (cur === key && !held) toGoal(); });
  }

  // Resolve once the page shows the recorded version; Listen asks site.js to switch to it.
  function toText() {
    var key = cur;
    if (bx.dataset.tr === key && !bx.dataset.loading) return Promise.resolve();
    var pick = bx.querySelector('button[data-tr="' + key + '"]');
    if (!pick) return Promise.reject(new Error("no " + key));
    return new Promise(function (resolve, reject) {
      function on(e) {
        var d = e.detail || {};
        if (d.phase !== "done") return;
        bx.removeEventListener("bx:tr", on);
        if (d.key === key) resolve();
        else reject(new Error(key + " not shown"));
      }
      bx.addEventListener("bx:tr", on);
      pick.click();
    });
  }

  // Wrap each word of the recorded verses in a span, in the same whitespace split
  // the build used (kjv_listen.tokens). A verse whose text is not that
  // text as shipped is left alone and never lit.
  function wrap(data, rows) {
    clearLight();
    items = [];
    var shipped = {};
    (rows || []).forEach(function (r) { shipped[String(r[0])] = String(r[1]); });
    ((data && data.verses) || []).forEach(function (row) {
      var el = text.querySelector('.v[data-v="' + row.v + '"]');
      var vt = el && el.querySelector(".vt");
      if (!vt || shipped[String(row.v)] === undefined || vt.textContent !== shipped[String(row.v)]) return;
      var parts = vt.textContent.split(/(\s+)/);
      var words = parts.filter(function (p) { return p && !/^\s+$/.test(p); });
      if (row.w && row.w.length === words.length) {
        var frag = document.createDocumentFragment();
        var k = 0;
        parts.forEach(function (p) {
          if (!p) return;
          if (/^\s+$/.test(p)) { frag.appendChild(document.createTextNode(p)); return; }
          var sp = document.createElement("span");
          sp.className = "lw";
          sp.textContent = p;
          frag.appendChild(sp);
          items.push({ t: row.w[k], end: k + 1 < row.w.length ? row.w[k + 1] : row.e, el: sp, verse: el });
          k++;
        });
        vt.replaceChildren(frag);
      } else {
        items.push({ t: row.s, end: row.e, el: null, verse: el });
      }
    });
    items.sort(function (a, b) { return a.t - b.t; });
  }
  function unwrap() {
    clearLight();
    text.querySelectorAll(".vt").forEach(function (vt) {
      if (vt.querySelector(".lw")) vt.textContent = vt.textContent;
    });
    items = [];
  }

  function clearLight() {
    if (lit) lit.classList.remove("lw-on");
    if (litVerse) litVerse.classList.remove("lv-on");
    lit = litVerse = null;
  }
  function light(t, jumped) {
    t = heard(t);
    // The last target that has started; lit while it is being read (plus a breath).
    var lo = 0, hi = items.length - 1, at = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (items[mid].t <= t) { at = mid; lo = mid + 1; } else hi = mid - 1;
    }
    var it = at >= 0 && t <= items[at].end + 0.6 ? items[at] : null;
    var el = it ? it.el : null, verse = it ? it.verse : null;
    var wordChanged = el !== lit;
    if (wordChanged) {
      if (lit) lit.classList.remove("lw-on");
      if (el) el.classList.add("lw-on");
      lit = el;
    }
    var changed = verse !== litVerse;
    if (changed) {
      if (litVerse) litVerse.classList.remove("lv-on");
      if (verse) verse.classList.add("lv-on");
      litVerse = verse;
    }
    if (verse && (changed || jumped || wordChanged)) {
      // A seek may stay inside the same verse, well past the visible words.
      var target = jumped && el ? el : verse;
      var r = target.getBoundingClientRect();
      var notes = bx.querySelector(".bx-desk.is-open");
      var panel = notes && notes.getBoundingClientRect();
      var top = Math.max(80, box.getBoundingClientRect().bottom + 8);
      var bottom = (panel && panel.left < r.right ? panel.top : window.innerHeight) - 20;
      // A long verse may not fit between the player and the notes.
      if (!jumped && el && r.height > bottom - top) {
        target = el;
        r = el.getBoundingClientRect();
      } else if (!changed && !jumped) return;
      if (r.top < top || r.bottom > bottom) {
        target.scrollIntoView({ block: "center", behavior: jumped || reduce ? "instant" : "smooth" });
      }
    }
  }
  function onTime(t, jumped) {
    if (held) return;
    showTime(t);
    if (items.length && bx.dataset.tr === cur) light(t, jumped);
  }
  // timeupdate comes about four times a second, too seldom for short words; this runs every frame while playing.
  function loop() {
    raf = 0;
    if (media.paused) return;
    if (!held && !media.seeking && items.length && bx.dataset.tr === cur) light(media.currentTime);
    raf = requestAnimationFrame(loop);
  }

  function seekTo(pos) {
    pos = Math.min(Math.max(0, pos), total() || 0);
    goal = null;
    if (media && media.readyState >= 1) {
      media.currentTime = pos;
    } else {
      resumeAt = pos;
    }
    showTime(pos);
    if (items.length) light(pos, true);
  }
  function position() {
    return media && media.readyState >= 1 ? media.currentTime : resumeAt;
  }

  btn.addEventListener("click", function () {
    var m = audio();
    if (!m.paused) { starting++; m.pause(); if (held) { seekTo(startAt); release(); } return; }
    var shown = bx.dataset.loading || bx.dataset.tr;
    use(SRC[shown] ? shown : "kjv");
    var my = ++starting;
    var switching = shown !== cur;
    say("");
    // Start inside the tap, but silently until the recorded text is on the page and the place in it is known.
    startAt = position();
    held = switching || !!bx.dataset.loading || goal !== null;
    m.muted = held;
    play();
    Promise.all([toText(), loadTimings(), loadRows()]).then(function (got) {
      if (my !== starting) return;
      if (switching) say("Switched to the " + SRC[cur].name + ", the text being read.");
      if (held) {
        if (goal !== null && got[1]) toGoal();
        else seekTo(startAt);
        release();
      }
      if (!items.length) wrap(got[1], got[2]);
      if (!m.paused) light(position());
    }).catch(function () {
      if (my !== starting) return;
      m.pause();
      release();
      say("The " + SRC[cur].name + " text could not be loaded, so the reading is paused.");
    });
  });

  // Another version on the page: stop reading and drop the light.
  bx.addEventListener("bx:tr", function (e) {
    var d = e.detail || {};
    if (d.key === cur) {
      // The same version picked again repaints its text, so the words need their spans back.
      if (d.phase === "done" && items.length) {
        Promise.all([loadTimings(), loadRows()]).then(function (got) {
          if (cur !== d.key || bx.dataset.tr !== cur) return;
          wrap(got[0], got[1]);
          light(position());
        });
      }
      return;
    }
    if (d.phase === "start") place = goal !== null ? goal : verseNow();
    if (media && !media.paused) media.pause();
    if (!SRC[d.key]) box.classList.remove("is-on");
    release();
    starting++;
    unwrap();
    if (d.phase === "start") say("");
    else use(SRC[d.key] ? d.key : "kjv");
  });

  rateBtn.addEventListener("click", function () {
    rateAt = (rateAt + 1) % RATES.length;
    var r = RATES[rateAt];
    rateBtn.textContent = r + "×";
    rateBtn.setAttribute("aria-label", "Playback speed " + r + " times");
    if (media) media.playbackRate = r;
  });
  bar.addEventListener("click", function (ev) {
    var rect = bar.getBoundingClientRect();
    if (!rect.width) return;
    seekTo(Math.min(1, Math.max(0, (ev.clientX - rect.left) / rect.width)) * total());
  });
  bar.addEventListener("keydown", function (ev) {
    var off = position();
    switch (ev.key) {
      case "ArrowLeft": case "ArrowDown": off -= 5; break;
      case "ArrowRight": case "ArrowUp": off += 5; break;
      case "PageDown": off -= 30; break;
      case "PageUp": off += 30; break;
      case "Home": off = 0; break;
      case "End": off = total(); break;
      default: return;
    }
    ev.preventDefault();
    seekTo(off);
  });
  if (SRC[bx.dataset.tr]) use(bx.dataset.tr);
  label(false);
  showTime(0);
})();
