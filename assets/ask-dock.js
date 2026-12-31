/**
 * Via Patrum — Anselm-inspired floating bottom dock & answer drawer.
 * Drop-in widget for viapatrum.org reading pages. Points to window.VP_ASK_API
 * (defaults to staging Worker until production cutover is approved).
 */
(function () {
  if (typeof document === "undefined") return;
  const API = window.VP_ASK_API || "https://viapatrum-ask-fathers-staging.stephanjoseph2007.workers.dev";
  const esc = (s) => String(s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function mount() {
    if (document.getElementById("vp-ask-dock")) return;
    const dock = document.createElement("form");
    dock.id = "vp-ask-dock";
    dock.className = "vp-ask-dock";
    dock.innerHTML =
      '<input id="vp-ask-input" type="text" placeholder="Ask the Church Fathers or explore this passage..." autocomplete="off" />' +
      '<button type="submit" id="vp-ask-submit">Ask</button>';
    document.body.appendChild(dock);

    const backdrop = document.createElement("div");
    backdrop.id = "vp-ask-drawer-bg";
    backdrop.className = "vp-ask-drawer-bg";
    backdrop.innerHTML =
      '<div class="vp-ask-drawer">' +
      '  <div class="vp-ask-drawer-head"><h3 id="vp-ask-dq"></h3><button type="button" id="vp-ask-close">Close</button></div>' +
      '  <div id="vp-ask-disc" class="vp-ask-disc"></div>' +
      '  <div id="vp-ask-ans" class="vp-ask-ans"></div>' +
      '  <div id="vp-ask-cites"></div>' +
      "</div>";
    document.body.appendChild(backdrop);

    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) backdrop.classList.remove("open"); });
    document.getElementById("vp-ask-close").addEventListener("click", () => backdrop.classList.remove("open"));

    dock.addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = document.getElementById("vp-ask-input").value.trim();
      if (!q) return;
      document.getElementById("vp-ask-dq").textContent = q;
      document.getElementById("vp-ask-disc").textContent = "Searching primary patristic sources...";
      document.getElementById("vp-ask-ans").textContent = "";
      document.getElementById("vp-ask-cites").innerHTML = "";
      backdrop.classList.add("open");

      const r = await fetch(API + "/api/ask", {
        method: "POST",
        credentials: "include",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question: q, passage_href: location.pathname }),
      });
      const d = await r.json();
      if (r.status === 401 || r.status === 402) {
        document.getElementById("vp-ask-disc").innerHTML =
          esc(d.error) + ' <a href="' + esc(API) + '" target="_blank" rel="noopener">Sign in or choose a plan &rarr;</a>';
        return;
      }
      document.getElementById("vp-ask-disc").textContent = d.disclaimer || d.error || "";
      document.getElementById("vp-ask-ans").textContent = d.answer_md || "";
      document.getElementById("vp-ask-cites").innerHTML = (d.citations || [])
        .map((c) =>
          '<div class="vp-ask-cite"><strong>[' + c.index + "] " + esc(c.author) + "</strong> — " +
          esc([c.work, c.section, c.migne].filter(Boolean).join(" · ")) +
          (c.fresh_translation ? ' <span class="vp-fresh">Fresh Translation</span>' : "") +
          "<p>" + esc(c.quote_en) + "</p>" +
          (c.href ? '<a href="' + esc(c.href) + '">Read passage &rarr;</a>' : "") +
          "</div>"
        )
        .join("");
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
