// Read-along word highlighting for /shakespeare/ pages.
(function () {
  var cur = document.querySelector(".sh-chip.is-cur");
  if (cur) cur.parentNode.scrollLeft = cur.offsetLeft - cur.parentNode.offsetLeft - (cur.parentNode.clientWidth - cur.offsetWidth) / 2;
  var box = document.querySelector(".sh-player[data-timings]");
  if (!box) return;
  var audio = box.querySelector("audio");
  var words = Array.prototype.slice.call(document.querySelectorAll(".sh-sheet .sh-w"));
  if (!audio || !words.length) return;
  var times = null;
  fetch(box.getAttribute("data-timings")).then(function (r) { return r.json(); }).then(function (d) {
    times = d.words || [];
  }).catch(function () { times = null; });
  var last = -1;
  function paint(idx) {
    if (idx === last) return;
    last = idx;
    for (var i = 0; i < words.length; i++) {
      words[i].classList.toggle("is-now", i === idx);
      words[i].classList.toggle("is-read", i < idx);
    }
    if (idx >= 0 && words[idx]) {
      var r = words[idx].getBoundingClientRect();
      if (r.top < 80 || r.bottom > window.innerHeight - 40) words[idx].scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }
  function tick() {
    if (times && times.length) {
      var t = audio.currentTime;
      var idx = -1;
      var n = Math.min(times.length, words.length);
      for (var i = 0; i < n; i++) {
        if (t + 0.05 >= times[i]) idx = i; else break;
      }
      paint(idx);
    }
    if (!audio.paused && !audio.ended) requestAnimationFrame(tick);
  }
  audio.addEventListener("play", function () { requestAnimationFrame(tick); });
  audio.addEventListener("seeked", function () { last = -2; tick(); });
  audio.addEventListener("ended", function () { paint(-1); });
})();
