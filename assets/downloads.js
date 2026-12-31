/* Downloads page (scripts/downloads_page.py): search and filters over the
   shelf, kept in the address so the back button returns to the same view.
   Without JS the toolbar is hidden and each writer opens with a tap. */
(function () {
  var form = document.querySelector(".dl-tools");
  if (!form) return;
  var $ = function (s) { return document.querySelector(s); };
  var $$ = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  /* "Josue" finds Josué. */
  var fold = function (s) { return s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); };
  var q = $("#dl-q"), era = $("#dl-era"), audio = $("#dl-audio") || { checked: false };
  var count = $("[data-count]"), empty = $(".dl-empty"), eras = $$(".dl-era"), searching = false;
  var rows = $$(".dl-w").map(function (li) {
    return { li: li, hay: fold(li.getAttribute("data-q")), era: li.closest(".dl-era").getAttribute("data-era"), audio: li.hasAttribute("data-audio") };
  });
  var groups = $$(".dl-g").map(function (li) {
    var label = li.querySelector(".dl-gc");
    return { li: li, box: li.querySelector("details"), label: label, all: label.textContent };
  });

  function apply() {
    var text = fold(q.value.trim()), words = text.split(/\s+/), shown = 0;
    var filtered = Boolean(text || era.value || audio.checked);
    rows.forEach(function (r) {
      var ok = words.every(function (w) { return r.hay.indexOf(w) >= 0; }) && (!era.value || r.era === era.value) && (!audio.checked || r.audio);
      r.li.hidden = !ok;
      if (ok) shown++;
    });
    groups.forEach(function (g) {
      var n = g.box.querySelectorAll(".dl-w:not([hidden])").length;
      g.li.hidden = !n;
      g.label.textContent = n === g.box.querySelectorAll(".dl-w").length ? g.all : n + " of " + g.all;
      /* One letter matches nearly everything, so open writers from the second. */
      if (text.length > 1) g.box.open = n > 0;
      else if (searching) g.box.open = false;
    });
    searching = text.length > 1;
    eras.forEach(function (e) { e.hidden = !e.querySelector(".dl-w:not([hidden])"); });
    count.textContent = filtered ? shown + (shown === 1 ? " work" : " works") : "";
    empty.hidden = shown > 0;
  }
  function changed() {
    apply();
    var p = new URLSearchParams();
    if (q.value.trim()) p.set("q", q.value.trim());
    if (era.value) p.set("era", era.value);
    if (audio.checked) p.set("audio", "1");
    var qs = p.toString();
    history.replaceState(history.state, "", location.pathname + (qs ? "?" + qs : "") + location.hash);
  }

  var start = new URLSearchParams(location.search);
  q.value = start.get("q") || "";
  era.value = start.get("era") || "";
  if (era.selectedIndex < 0) era.value = "";
  audio.checked = start.get("audio") === "1";
  form.addEventListener("input", changed);
  form.addEventListener("submit", function (e) { e.preventDefault(); });
  $("[data-clear]").addEventListener("click", function () { form.reset(); changed(); q.focus(); });
  apply();
})();
