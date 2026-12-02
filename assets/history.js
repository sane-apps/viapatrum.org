/* Interactive controls for Via Patrum /history/ at-a-glance timelines. */
(function () {
  var roots = document.querySelectorAll("[data-hp-vtl]");
  roots.forEach(function (root) {
    var nodes = Array.prototype.slice.call(root.querySelectorAll(".hp-node"));
    var filters = Array.prototype.slice.call(root.querySelectorAll(".hp-vtl-pill"));
    var laneItems = Array.prototype.slice.call(root.querySelectorAll("[data-lane]"));
    var card = root.querySelector(".hp-vtl-card");
    var whenEl = root.querySelector("[data-card-when]");
    var badgeEl = root.querySelector("[data-card-badge]");
    var shapeEl = root.querySelector("[data-card-shape]");
    var titleEl = root.querySelector("[data-card-title]");
    var bodyEl = root.querySelector("[data-card-body]");
    var jumpEl = root.querySelector("[data-card-jump]");
    var posEl = root.querySelector("[data-card-pos]");
    var prevBtn = root.querySelector("[data-step='prev']");
    var nextBtn = root.querySelector("[data-step='next']");
    if (!nodes.length || !card) return;

    // Chronological order by data-order
    var ordered = nodes.slice().sort(function (a, b) {
      return Number(a.dataset.order || 0) - Number(b.dataset.order || 0);
    });
    var activeFilter = "all";
    var currentIdx = 0;

    function visibleOrdered() {
      if (activeFilter === "all") return ordered;
      return ordered.filter(function (n) { return n.dataset.view === activeFilter; });
    }

    function selectNode(node, shouldScrollNode) {
      if (!node) return;
      var list = visibleOrdered();
      var idx = list.indexOf(node);
      if (idx === -1) {
        setFilter("all");
        list = ordered;
        idx = list.indexOf(node);
      }
      currentIdx = Math.max(0, idx);
      nodes.forEach(function (n) {
        var on = n === node;
        n.classList.toggle("is-active", on);
        n.setAttribute("aria-pressed", on ? "true" : "false");
      });
      var color = node.style.getPropertyValue("--c") || "var(--gold)";
      card.style.setProperty("--c", color);
      if (whenEl) whenEl.textContent = node.dataset.when || "";
      if (badgeEl) badgeEl.textContent = node.dataset.viewLabel || "";
      if (shapeEl) {
        shapeEl.className = "hp-shape " + (node.dataset.kind === "creed" ? "hp-shape-creed" : "hp-shape-writer");
        shapeEl.style.setProperty("--c", color);
      }
      if (titleEl) titleEl.textContent = node.dataset.title || "";
      if (bodyEl) bodyEl.textContent = node.dataset.summary || "";
      if (jumpEl) jumpEl.setAttribute("href", node.dataset.href || "#timeline");
      if (posEl) posEl.textContent = (currentIdx + 1) + " of " + list.length;
      if (shouldScrollNode && typeof node.scrollIntoView === "function") {
        node.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
      }
    }

    function setFilter(view) {
      activeFilter = view;
      filters.forEach(function (btn) {
        btn.setAttribute("aria-pressed", btn.dataset.filter === view ? "true" : "false");
      });
      laneItems.forEach(function (el) {
        var dim = view !== "all" && el.dataset.lane !== view;
        el.classList.toggle("hp-vtl-lane-dim", dim);
      });
      var list = visibleOrdered();
      if (list.length) {
        var active = list.find(function (n) { return n.classList.contains("is-active"); });
        selectNode(active || list[0], false);
      }
    }

    filters.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setFilter(btn.dataset.filter || "all");
      });
    });

    nodes.forEach(function (node) {
      node.addEventListener("click", function () {
        var wasActive = node.classList.contains("is-active");
        selectNode(node, false);
        if (wasActive && node.dataset.href) {
          var target = document.querySelector(node.dataset.href);
          if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
      node.addEventListener("mouseenter", function () {
        if (activeFilter === "all" || node.dataset.view === activeFilter) {
          selectNode(node, false);
        }
      });
      node.addEventListener("focus", function () {
        if (activeFilter === "all" || node.dataset.view === activeFilter) {
          selectNode(node, false);
        }
      });
    });

    function step(delta) {
      var list = visibleOrdered();
      if (!list.length) return;
      var next = (currentIdx + delta + list.length) % list.length;
      selectNode(list[next], true);
    }

    if (prevBtn) prevBtn.addEventListener("click", function () { step(-1); });
    if (nextBtn) nextBtn.addEventListener("click", function () { step(1); });

    root.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowRight") { ev.preventDefault(); step(1); }
      else if (ev.key === "ArrowLeft") { ev.preventDefault(); step(-1); }
    });

    // Default spotlight on Synod of Dort (center of the debate) if present, else first node
    var initial = ordered.find(function (n) { return n.dataset.id === "dort-1619"; }) || ordered[0];
    selectNode(initial, false);
  });
})();
