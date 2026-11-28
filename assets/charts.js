/* Charts (/charts/fathers/): zoom, re-packing rows, century tour playback,
   century jumps, and contemporaries highlighting on hover/focus. Without this
   script the chart still shows at its first zoom, packed by the build. */
(function () {
  var chart = document.querySelector(".fc-chart");
  if (!chart) return;
  var scroller = chart.querySelector(".fc-scroll");
  var zooms = (chart.getAttribute("data-zooms") || "2.4").split(",").map(Number);
  var level = Number(chart.getAttribute("data-zoom")) || 0;
  var y0 = Number(getComputedStyle(chart).getPropertyValue("--y0")) || 50;
  var y1 = Number(getComputedStyle(chart).getPropertyValue("--y1")) || 950;
  var GAP = 12; // px between neighbours in a row
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var status = document.createElement("p");
  status.className = "vh";
  status.setAttribute("aria-live", "polite");
  chart.appendChild(status);

  // Label widths do not change with zoom: measure once.
  var allItems = [];
  var lanes = Array.prototype.map.call(chart.querySelectorAll(".fc-lane"), function (lane) {
    var laneTitleEl = lane.querySelector(".fc-lane-h span");
    var laneName = laneTitleEl ? laneTitleEl.textContent.trim() : "";
    var items = Array.prototype.map.call(lane.querySelectorAll(".fc-bar, .fc-council"), function (el) {
      var st = el.style;
      var label = 0;
      el.querySelectorAll(".fc-name, .fc-dates").forEach(function (s) { label = Math.max(label, s.getBoundingClientRect().width); });
      var nameEl = el.querySelector(".fc-name");
      var datesEl = el.querySelector(".fc-dates");
      var it = {
        el: el,
        lane: laneName,
        name: nameEl ? nameEl.textContent.trim() : "",
        dates: datesEl ? datesEl.textContent.trim() : "",
        isCouncil: el.classList.contains("fc-council"),
        s: Number(st.getPropertyValue("--s")),
        e: Number(st.getPropertyValue("--e")),
        x0: Number(el.getAttribute("data-x0")),
        label: label
      };
      allItems.push(it);
      return it;
    });
    items.sort(function (a, b) { return a.x0 - b.x0 || a.e - b.e; });
    return { el: lane, items: items };
  });

  // Stagger indices chronologically across the chart for kinetic entrance.
  allItems.slice().sort(function (a, b) { return a.s - b.s; }).forEach(function (it, idx) {
    it.el.style.setProperty("--fi", Math.min(idx, 36));
  });

  function pack(px) {
    lanes.forEach(function (lane) {
      var ends = [];
      lane.items.forEach(function (it) {
        var left = (it.x0 - y0) * px;
        var right = Math.max((it.e - y0) * px, (it.s - y0) * px + it.label) + GAP;
        var row = 0;
        while (row < ends.length && left < ends[row]) row++;
        ends[row] = right;
        it.el.style.setProperty("--r", row);
      });
      lane.el.style.setProperty("--rows", Math.max(1, ends.length));
    });
  }

  var out = chart.querySelector('[data-zoom-step="-1"]');
  var inn = chart.querySelector('[data-zoom-step="1"]');

  function apply(next, announce) {
    var oldPx = zooms[level];
    // Keep the year in the middle of the box in the middle after the zoom.
    var mid = (scroller.scrollLeft + scroller.clientWidth / 2) / oldPx;
    level = Math.max(0, Math.min(zooms.length - 1, next));
    var px = zooms[level];
    chart.style.setProperty("--px", px + "px");
    chart.setAttribute("data-zoom", level);
    pack(px);
    scroller.scrollLeft = Math.max(0, mid * px - scroller.clientWidth / 2);
    out.disabled = level === 0;
    inn.disabled = level === zooms.length - 1;
    syncCenturyUI();
    if (announce) status.textContent = "Zoom " + (level + 1) + " of " + zooms.length;
  }

  // Interactive century jump bar + smooth tour through the centuries + live readout.
  var centuries = [];
  for (var cy = 100; cy <= Math.min(800, y1); cy += 100) centuries.push(cy);
  var nav = document.createElement("div");
  nav.className = "fc-nav";
  nav.setAttribute("role", "region");
  nav.setAttribute("aria-label", "Jump to a century or tour through time");
  nav.innerHTML =
    '<button type="button" class="fc-play" aria-pressed="false">▶ Tour centuries</button>' +
    '<div class="fc-cents" role="group" aria-label="Centuries">' +
    centuries.map(function (c) {
      return '<button type="button" class="fc-cent" data-cent="' + c + '" aria-pressed="false">' + c + ' AD</button>';
    }).join("") +
    "</div>";
  scroller.insertAdjacentElement("beforebegin", nav);

  var readout = document.createElement("p");
  readout.className = "fc-readout";
  readout.setAttribute("aria-live", "polite");
  readout.textContent = "Point at any Father or council to highlight contemporaries, or tour across the centuries.";
  scroller.insertAdjacentElement("afterend", readout);

  var playBtn = nav.querySelector(".fc-play");
  var centBtns = Array.prototype.slice.call(nav.querySelectorAll(".fc-cent"));
  var tourRaf = 0;

  function stopTour() {
    if (!tourRaf) return;
    cancelAnimationFrame(tourRaf);
    tourRaf = 0;
    playBtn.setAttribute("aria-pressed", "false");
    playBtn.textContent = "▶ Tour centuries";
  }

  function jumpToYear(year) {
    stopTour();
    var px = zooms[level];
    var target = Math.max(0, (year - y0) * px - scroller.clientWidth * 0.25);
    scroller.scrollTo({ left: target, behavior: reduceMotion ? "auto" : "smooth" });
    syncCenturyUI(year);
  }

  function syncCenturyUI(forcedYear) {
    var px = zooms[level];
    var midYear = forcedYear != null ? forcedYear : (y0 + (scroller.scrollLeft + scroller.clientWidth * 0.35) / px);
    var best = centuries[0], bestDist = Infinity;
    centuries.forEach(function (c) {
      var d = Math.abs(midYear - c);
      if (d < bestDist) { bestDist = d; best = c; }
    });
    centBtns.forEach(function (b) {
      b.setAttribute("aria-pressed", Number(b.getAttribute("data-cent")) === best ? "true" : "false");
    });
  }

  centBtns.forEach(function (b) {
    b.addEventListener("click", function () { jumpToYear(Number(b.getAttribute("data-cent"))); });
  });

  playBtn.addEventListener("click", function () {
    if (tourRaf) { stopTour(); return; }
    var maxScroll = scroller.scrollWidth - scroller.clientWidth;
    if (maxScroll <= 10) return;
    if (scroller.scrollLeft >= maxScroll - 8) scroller.scrollLeft = 0;
    playBtn.setAttribute("aria-pressed", "true");
    playBtn.textContent = "❚❚ Pause tour";
    var lastT = performance.now();
    var speed = Math.max(70, maxScroll / 22); // ~22s graceful pan across 900 years
    var step = function (now) {
      var dt = Math.min(0.06, (now - lastT) / 1000);
      lastT = now;
      scroller.scrollLeft = Math.min(maxScroll, scroller.scrollLeft + speed * dt);
      syncCenturyUI();
      if (scroller.scrollLeft >= maxScroll - 1) { stopTour(); return; }
      tourRaf = requestAnimationFrame(step);
    };
    tourRaf = requestAnimationFrame(step);
  });

  scroller.addEventListener("wheel", stopTour, { passive: true });
  scroller.addEventListener("pointerdown", stopTour, { passive: true });
  scroller.addEventListener("touchstart", stopTour, { passive: true });
  var scrollRaf = 0;
  scroller.addEventListener("scroll", function () {
    if (!scrollRaf) scrollRaf = requestAnimationFrame(function () { scrollRaf = 0; syncCenturyUI(); });
  }, { passive: true });

  // Contemporaries highlight on hover or focus.
  function clearPeers() {
    chart.classList.remove("has-focus");
    allItems.forEach(function (it) { it.el.classList.remove("is-active", "is-peer"); });
    readout.textContent = "Point at any Father or council to highlight contemporaries, or tour across the centuries.";
  }

  function highlightPeers(target) {
    chart.classList.add("has-focus");
    var lo = target.s, hi = Math.max(target.e, target.s + 15);
    var peers = 0;
    allItems.forEach(function (it) {
      var isSelf = it === target;
      var overlap = !isSelf && it.s <= hi && Math.max(it.e, it.s + 15) >= lo;
      it.el.classList.toggle("is-active", isSelf);
      it.el.classList.toggle("is-peer", overlap);
      if (overlap && !it.isCouncil) peers++;
    });
    readout.innerHTML =
      "<strong>" + target.name.replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; }) + "</strong> (" +
      target.dates.replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; }) + ") · " +
      target.lane.replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; }) +
      " · " + peers + " overlapping " + (peers === 1 ? "contemporary" : "contemporaries") + " highlighted";
  }

  allItems.forEach(function (it) {
    it.el.addEventListener("mouseenter", function () { highlightPeers(it); });
    it.el.addEventListener("focus", function () { highlightPeers(it); });
  });
  scroller.addEventListener("mouseleave", clearPeers);
  scroller.addEventListener("focusout", function (e) { if (!scroller.contains(e.relatedTarget)) clearPeers(); });

  chart.querySelector(".fc-zoom").hidden = false;
  out.addEventListener("click", function () { stopTour(); apply(level - 1, true); });
  inn.addEventListener("click", function () { stopTour(); apply(level + 1, true); });
  // + and - zoom while the chart box has the focus.
  scroller.addEventListener("keydown", function (ev) {
    if (ev.target !== scroller || ev.altKey || ev.ctrlKey || ev.metaKey) return;
    if (ev.key === "+" || ev.key === "=") { stopTour(); apply(level + 1, true); ev.preventDefault(); }
    else if (ev.key === "-" || ev.key === "_") { stopTour(); apply(level - 1, true); ev.preventDefault(); }
  });
  // A phone starts one step further out, so a few centuries fit at once.
  if (scroller.clientWidth < 600 && level > 1) level = 1;
  apply(level, false);

  // Trigger kinetic bar sweep once on entry.
  if (!reduceMotion) {
    if ("IntersectionObserver" in window) {
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (e) {
          if (e.isIntersecting) { chart.classList.add("fc-in"); io.disconnect(); }
        });
      }, { threshold: 0.1 });
      io.observe(chart);
    } else {
      chart.classList.add("fc-in");
    }
  }

  // "Read the chart as a list" opens the list it points to.
  function openList() {
    if (location.hash === "#fc-list") {
      var d = document.querySelector("#fc-list details");
      if (d) d.open = true;
    }
  }
  window.addEventListener("hashchange", openList);
  openList();
})();
