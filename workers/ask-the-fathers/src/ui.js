// Anselm-inspired immersive staging UI for Via Patrum "Ask the Church Fathers"
// Warm parchment typography, single floating bottom dock, clean answer drawer with tappable citation cards.

export function renderHomeHtml(env) {
  const siteOrigin = env.SITE_ORIGIN || "https://viapatrum.org";
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Via Patrum — Ask the Church Fathers (Staging Demo)</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500;0,600;1,400&family=Inter:wght@400;500;600&display=swap" rel="stylesheet" />
<style>
  :root {
    --bg: #faf6ee;
    --paper: rgba(255, 252, 246, 0.92);
    --ink: #1e1a16;
    --muted: #6c6257;
    --amber: #c8861e;
    --amber-soft: rgba(214, 142, 26, 0.14);
    --border: rgba(30, 26, 22, 0.11);
    --shadow: 0 18px 50px rgba(30, 22, 12, 0.14);
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; background: var(--bg); color: var(--ink);
    font-family: "EB Garamond", Georgia, serif; line-height: 1.72;
    min-height: 100vh;
  }
  body::before {
    content: ""; position: fixed; inset: 0; z-index: -1;
    background:
      radial-gradient(ellipse at 12% 18%, rgba(200,134,30,0.09), transparent 52%),
      radial-gradient(ellipse at 88% 82%, rgba(120,86,42,0.08), transparent 55%),
      linear-gradient(180deg, #faf6ee 0%, #f3ecdf 100%);
  }
  header.top {
    max-width: 760px; margin: 0 auto; padding: 28px 24px 8px;
    display: flex; align-items: center; justify-content: space-between;
    font-family: "Inter", system-ui, sans-serif; font-size: 13px; color: var(--muted);
  }
  .brand { font-family: "EB Garamond", Georgia, serif; font-size: 22px; color: var(--ink); text-decoration: none; letter-spacing: 0.02em; }
  .badge { background: var(--amber-soft); color: #8c5a09; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
  .top-actions { display: flex; gap: 10px; align-items: center; }
  .btn-ghost {
    background: transparent; border: 1px solid var(--border); color: var(--ink);
    padding: 6px 12px; border-radius: 999px; cursor: pointer; font-family: "Inter", sans-serif; font-size: 12px; font-weight: 500;
  }
  .btn-ghost:hover { border-color: var(--amber); color: #8c5a09; }
  .btn-amber {
    background: var(--amber); border: none; color: #fff;
    padding: 8px 16px; border-radius: 999px; cursor: pointer; font-family: "Inter", sans-serif; font-size: 13px; font-weight: 600;
  }
  .btn-amber:hover { background: #b17415; }
  main.column {
    max-width: 680px; margin: 18px auto 140px; padding: 36px 40px;
    background: var(--paper); border: 1px solid var(--border); border-radius: 18px;
    box-shadow: 0 10px 40px rgba(30,22,12,0.05);
  }
  .eyebrow {
    font-family: "Inter", sans-serif; font-size: 11px; letter-spacing: 0.14em;
    text-transform: uppercase; color: var(--amber); font-weight: 600; margin-bottom: 6px;
  }
  h1 { font-size: 36px; font-weight: 500; line-height: 1.18; margin: 0 0 12px; }
  .subtitle { font-size: 19px; color: var(--muted); margin: 0 0 26px; font-style: italic; }
  .passage p { font-size: 20px; margin: 0 0 18px; }
  .vnum { font-family: "Inter", sans-serif; font-size: 11px; color: var(--amber); vertical-align: super; margin-right: 4px; font-weight: 600; }
  .starters { margin: 28px 0 10px; }
  .starters-label { font-family: "Inter", sans-serif; font-size: 11px; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); margin-bottom: 10px; }
  .chip-row { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip {
    background: #fff; border: 1px solid var(--border); color: var(--ink);
    padding: 7px 13px; border-radius: 999px; font-family: "Inter", sans-serif; font-size: 12.5px;
    cursor: pointer; transition: all .15s;
  }
  .chip:hover { border-color: var(--amber); background: var(--amber-soft); }
  .approved-section { margin-top: 34px; padding-top: 24px; border-top: 1px solid var(--border); }
  .approved-card { padding: 14px 16px; border: 1px solid var(--border); border-radius: 12px; background: #fff; margin-top: 10px; }
  .approved-card h4 { margin: 0 0 6px; font-size: 18px; font-weight: 600; }
  .approved-card p { margin: 0; font-size: 16px; color: #3a332b; }

  /* Floating bottom dock (Anselm pattern) */
  .dock {
    position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%);
    width: min(720px, calc(100vw - 24px)); z-index: 40;
    background: rgba(28, 24, 20, 0.94); color: #faf6ee;
    backdrop-filter: blur(14px); border-radius: 999px;
    padding: 8px 10px 8px 18px; display: flex; align-items: center; gap: 10px;
    box-shadow: var(--shadow); border: 1px solid rgba(255,255,255,0.12);
    font-family: "Inter", sans-serif;
  }
  .dock input {
    flex: 1; background: transparent; border: none; color: #faf6ee;
    font-size: 14.5px; outline: none; font-family: "Inter", sans-serif; min-width: 0;
  }
  .dock input::placeholder { color: rgba(250,246,238,0.58); }
  .dock select {
    background: rgba(255,255,255,0.1); color: #faf6ee; border: 1px solid rgba(255,255,255,0.16);
    border-radius: 999px; padding: 6px 10px; font-size: 12px; cursor: pointer;
  }
  .dock select option { color: #1e1a16; background: #faf6ee; }
  .dock-quota { font-size: 11.5px; color: #f0c270; white-space: nowrap; padding: 0 4px; }

  /* Slide-up answer drawer */
  .drawer-backdrop {
    position: fixed; inset: 0; background: rgba(20, 16, 12, 0.42); z-index: 50;
    display: none; align-items: flex-end; justify-content: center;
  }
  .drawer-backdrop.open { display: flex; }
  .drawer {
    width: min(820px, 100vw); max-height: 86vh; overflow-y: auto;
    background: #fcf9f3; border-radius: 22px 22px 0 0; padding: 26px 30px 36px;
    box-shadow: 0 -18px 60px rgba(0,0,0,0.22); border-top: 1px solid var(--border);
  }
  .drawer-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
  .drawer-q { font-size: 24px; font-weight: 500; margin: 0; line-height: 1.25; }
  .disclaimer {
    font-family: "Inter", sans-serif; font-size: 12px; color: var(--muted);
    background: var(--amber-soft); padding: 8px 12px; border-radius: 10px; margin-bottom: 18px;
  }
  .answer-body { font-size: 19px; line-height: 1.72; white-space: pre-wrap; margin-bottom: 22px; }
  .cite-pill {
    display: inline-block; font-family: "Inter", sans-serif; font-size: 11px; font-weight: 600;
    background: var(--amber-soft); color: #8c5a09; padding: 1px 6px; border-radius: 6px;
    cursor: pointer; text-decoration: none; margin: 0 2px; vertical-align: baseline;
  }
  .cite-pill:hover { background: var(--amber); color: #fff; }
  .citations-title {
    font-family: "Inter", sans-serif; font-size: 11px; text-transform: uppercase;
    letter-spacing: 0.12em; color: var(--muted); margin: 18px 0 10px;
  }
  .cite-card {
    border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px;
    background: #fff; margin-bottom: 12px; transition: border-color .15s, box-shadow .15s;
  }
  .cite-card.highlight { border-color: var(--amber); box-shadow: 0 0 0 3px var(--amber-soft); }
  .cite-meta {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    font-family: "Inter", sans-serif; font-size: 12.5px; margin-bottom: 10px;
  }
  .cite-num { background: var(--ink); color: #fff; border-radius: 999px; width: 22px; height: 22px; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 600; }
  .cite-author { font-weight: 600; color: var(--ink); }
  .cite-work { color: var(--muted); }
  .fresh-badge { background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .split-quote { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 8px; }
  @media (max-width: 680px) { .split-quote { grid-template-columns: 1fr; } main.column { padding: 24px 20px; } }
  .quote-box { background: #faf7f0; border-radius: 10px; padding: 12px 14px; font-size: 16.5px; line-height: 1.6; }
  .quote-box small { display: block; font-family: "Inter", sans-serif; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin-bottom: 4px; }
  .cite-foot { margin-top: 10px; display: flex; justify-content: space-between; align-items: center; font-family: "Inter", sans-serif; font-size: 12px; color: var(--muted); }
  .cite-foot a { color: #8c5a09; font-weight: 600; text-decoration: none; }
  .cite-foot a:hover { text-decoration: underline; }
  .meta-foot { font-family: "Inter", sans-serif; font-size: 11.5px; color: var(--muted); margin-top: 16px; display: flex; gap: 14px; flex-wrap: wrap; }

  /* Modal (Sign-in & Pricing) */
  .modal-backdrop {
    position: fixed; inset: 0; background: rgba(20,16,12,0.48); z-index: 60;
    display: none; align-items: center; justify-content: center; padding: 16px;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    width: min(560px, 100%); background: #fcf9f3; border-radius: 18px;
    padding: 26px 28px; box-shadow: var(--shadow); font-family: "Inter", sans-serif;
  }
  .modal h2 { font-family: "EB Garamond", serif; font-size: 28px; margin: 0 0 6px; font-weight: 500; }
  .plan-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 16px 0; }
  .plan-card {
    border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; background: #fff;
    display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
  }
  .plan-price { font-size: 20px; font-weight: 700; color: var(--ink); }
  .plan-q { font-size: 12px; color: #8c5a09; font-weight: 600; }
</style>
</head>
<body>
<header class="top">
  <div style="display:flex;align-items:center;gap:10px;">
    <a class="brand" href="${siteOrigin}">Via Patrum</a>
    <span class="badge">Ask the Fathers · Staging</span>
  </div>
  <div class="top-actions">
    <span id="userPill"></span>
    <button class="btn-ghost" onclick="openAuthModal()">Sign in</button>
    <button class="btn-ghost" onclick="openPlansModal()">Plans</button>
    <a class="btn-ghost" href="/admin" style="text-decoration:none;">Moderation</a>
  </div>
</header>

<main class="column">
  <div class="eyebrow">Primary-Source Patristic Library · English, Greek, Latin &amp; Syriac</div>
  <h1>Ask the Church Fathers</h1>
  <p class="subtitle">Every answer is grounded solely in retrieved primary texts — our 1,311 translated works plus untranslated Migne PG, First1KGreek, CSEL, Perseus, and Digital Syriac Corpus passages translated and verified on demand.</p>

  <section class="passage">
    <p><span class="vnum">1</span>Welcome to the staging reader for <strong>Ask the Church Fathers</strong>. Use the single floating dock below to ask any theological, historical, or patristic question. Answers open in a quiet drawer with tappable citation cards linking straight to <a href="${siteOrigin}" style="color:#8c5a09;">viapatrum.org</a> — or showing verified side-by-side original Greek, Latin, or Syriac with a <em>Fresh Translation</em> badge.</p>
    <p><span class="vnum">2</span>Free accounts include <strong>10 starter questions</strong>. Reviewed answers approved by an editor appear below the passages they cite, growing the free library for every reader.</p>
  </section>

  <div class="starters">
    <div class="starters-label">Questions to begin from</div>
    <div class="chip-row">
      <button class="chip" onclick="askPreset(this.textContent)">What did Augustine say about grace?</button>
      <button class="chip" onclick="askPreset(this.textContent)">How did the early church view divorce?</button>
      <button class="chip" onclick="askPreset(this.textContent)">What is theosis according to the Church Fathers?</button>
      <button class="chip" onclick="askPreset(this.textContent)">What did John of Damascus teach about the two wills of Christ in Greek?</button>
      <button class="chip" onclick="askPreset(this.textContent)">What did Syriac Fathers write about the solitary ascetic life?</button>
    </div>
  </div>

  <section class="approved-section" id="approvedWrap" style="display:none;">
    <div class="starters-label">Reviewed Community Questions</div>
    <div id="approvedList"></div>
  </section>
</main>

<!-- Single floating bottom dock -->
<form class="dock" onsubmit="submitAsk(event)">
  <input id="askInput" type="text" placeholder="Ask a question or explore the Fathers..." autocomplete="off" />
  <select id="corpusMode" title="Corpus scope">
    <option value="all">All (EN + Grk/Lat/Syr)</option>
    <option value="translations">Translations only</option>
    <option value="original">Original languages</option>
  </select>
  <span class="dock-quota" id="dockQuota"></span>
  <button class="btn-amber" type="submit" id="askBtn">Ask</button>
</form>

<!-- Answer Drawer -->
<div class="drawer-backdrop" id="drawerBackdrop" onclick="if(event.target===this)closeDrawer()">
  <div class="drawer">
    <div class="drawer-head">
      <h2 class="drawer-q" id="drawerQ"></h2>
      <button class="btn-ghost" onclick="closeDrawer()">Close</button>
    </div>
    <div class="disclaimer" id="drawerDisclaimer"></div>
    <div class="answer-body" id="drawerAnswer"></div>
    <div class="citations-title" id="citationsTitle" style="display:none;">Primary-Source Citations</div>
    <div id="drawerCitations"></div>
    <div class="meta-foot" id="drawerMeta"></div>
  </div>
</div>

<!-- Sign-in Modal -->
<div class="modal-backdrop" id="authModal" onclick="if(event.target===this)closeModals()">
  <div class="modal">
    <h2>Sign in to Via Patrum</h2>
    <p style="font-size:13.5px;color:var(--muted);margin-top:0;">Free accounts start with 10 questions. Enter your email for a one-click magic link.</p>
    <form onsubmit="requestMagicLink(event)" style="display:flex;gap:8px;margin:14px 0;">
      <input id="authEmail" type="email" required placeholder="you@example.com" style="flex:1;padding:10px 12px;border:1px solid var(--border);border-radius:10px;font-size:14px;" />
      <button class="btn-amber" type="submit">Send link</button>
    </form>
    <div id="authMsg" style="font-size:13px;color:#8c5a09;margin-top:8px;"></div>
    <div style="margin-top:14px;text-align:right;"><button class="btn-ghost" onclick="closeModals()">Close</button></div>
  </div>
</div>

<!-- Plans Modal (Stripe TEST MODE) -->
<div class="modal-backdrop" id="plansModal" onclick="if(event.target===this)closeModals()">
  <div class="modal">
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <h2>Membership Plans</h2>
      <span class="badge">Stripe Test Mode</span>
    </div>
    <p style="font-size:13px;color:var(--muted);margin-top:4px;">Reading the library is always free. Plans fund primary-source AI research and grow the reviewed public library. No live charges on staging.</p>
    <div class="plan-grid" id="planGrid"></div>
    <div id="planMsg" style="font-size:12.5px;color:#8c5a09;margin-top:8px;"></div>
    <div style="margin-top:14px;display:flex;justify-content:space-between;">
      <button class="btn-ghost" onclick="openPortal()">Billing Portal</button>
      <button class="btn-ghost" onclick="closeModals()">Close</button>
    </div>
  </div>
</div>

<script>
let currentUser = null;
let plansData = null;

function esc(s) {
  return String(s || "").replace(/[&<>"]/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;" }[c]));
}

async function refreshMe() {
  const r = await fetch("/api/auth/me");
  const d = await r.json();
  currentUser = d.user;
  const pill = document.getElementById("userPill");
  const dq = document.getElementById("dockQuota");
  if (currentUser) {
    const rem = Math.max(0, currentUser.quota_limit - currentUser.quota_used);
    pill.textContent = currentUser.email + " (" + currentUser.plan + ")";
    dq.textContent = rem + "/" + currentUser.quota_limit + " left";
  } else {
    pill.textContent = "";
    dq.textContent = "10 free";
  }
}

async function loadApproved() {
  const r = await fetch("/api/passage-qas?limit=5");
  const d = await r.json();
  if (d.items && d.items.length) {
    document.getElementById("approvedWrap").style.display = "block";
    document.getElementById("approvedList").innerHTML = d.items.map(it =>
      '<div class="approved-card"><h4>' + esc(it.question) + '</h4><p>' + esc(it.answer_md).slice(0, 320) + '</p></div>'
    ).join("");
  }
}

function askPreset(q) {
  document.getElementById("askInput").value = q;
  submitAsk({ preventDefault(){} });
}

function openDrawer() { document.getElementById("drawerBackdrop").classList.add("open"); }
function closeDrawer() { document.getElementById("drawerBackdrop").classList.remove("open"); }
function openAuthModal() { document.getElementById("authModal").classList.add("open"); }
async function openPlansModal() {
  document.getElementById("plansModal").classList.add("open");
  if (!plansData) {
    const r = await fetch("/api/plans");
    plansData = await r.json();
  }
  const grid = document.getElementById("planGrid");
  grid.innerHTML = Object.values(plansData.plans).filter(p => p.id !== "free").map(p =>
    '<div class="plan-card">' +
      '<div><div style="font-weight:600;font-size:15px;">' + esc(p.name) + '</div>' +
      '<div class="plan-price">$' + p.priceUsd + '<span style="font-size:12px;font-weight:400;color:var(--muted);">/mo</span></div>' +
      '<div class="plan-q">' + p.questions.toLocaleString() + ' questions / month</div>' +
      '<div style="font-size:12px;color:var(--muted);margin-top:4px;">' + esc(p.desc) + '</div></div>' +
      '<button class="btn-amber" onclick="choosePlan(\'' + p.id + '\')">Choose ' + esc(p.name) + '</button>' +
    '</div>'
  ).join("");
}
function closeModals() {
  document.getElementById("authModal").classList.remove("open");
  document.getElementById("plansModal").classList.remove("open");
}

async function requestMagicLink(e) {
  e.preventDefault();
  const email = document.getElementById("authEmail").value.trim();
  const msg = document.getElementById("authMsg");
  msg.textContent = "Sending magic link...";
  const r = await fetch("/api/auth/magic-link", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email })
  });
  const d = await r.json();
  if (!r.ok) { msg.textContent = d.error || "Error"; return; }
  msg.innerHTML = esc(d.message) + (d.demo_login_url ? ' <br><a href="' + esc(d.demo_login_url) + '" style="font-weight:600;color:#8c5a09;">Click here for instant staging sign-in &rarr;</a>' : "");
}

async function choosePlan(planId) {
  const msg = document.getElementById("planMsg");
  msg.textContent = "Starting test checkout...";
  const r = await fetch("/api/billing/checkout", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ plan: planId })
  });
  const d = await r.json();
  if (r.status === 401) { closeModals(); openAuthModal(); return; }
  if (d.checkout_url) { location.href = d.checkout_url; return; }
  if (d.stubbed) {
    const up = await fetch("/api/billing/demo-upgrade", {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ plan: planId })
    });
    const ud = await up.json();
    msg.textContent = ud.ok
      ? "Staging Demo Upgrade active: switched to " + ud.plan + " (" + ud.quota_limit + " questions). Stripe live/test charging is disabled until sk_test_ keys are added."
      : (ud.error || "Stubbed");
    refreshMe();
  }
}

async function openPortal() {
  const r = await fetch("/api/billing/portal", { method: "POST" });
  const d = await r.json();
  if (d.portal_url) { location.href = d.portal_url; return; }
  document.getElementById("planMsg").textContent = d.message || d.error || "Portal unavailable";
}

function jumpToCite(idx) {
  const el = document.getElementById("cite-" + idx);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("highlight");
  setTimeout(() => el.classList.remove("highlight"), 1600);
}

async function submitAsk(e) {
  e.preventDefault();
  const q = document.getElementById("askInput").value.trim();
  if (!q) return;
  const mode = document.getElementById("corpusMode").value;
  const btn = document.getElementById("askBtn");
  btn.disabled = true; btn.textContent = "...";
  document.getElementById("drawerQ").textContent = q;
  document.getElementById("drawerDisclaimer").textContent = "Searching translated and original-language patristic sources...";
  document.getElementById("drawerAnswer").textContent = "";
  document.getElementById("drawerCitations").innerHTML = "";
  document.getElementById("citationsTitle").style.display = "none";
  document.getElementById("drawerMeta").textContent = "";
  openDrawer();

  try {
    const r = await fetch("/api/ask", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question: q, corpus_mode: mode })
    });
    const d = await r.json();
    if (r.status === 401) {
      closeDrawer(); openAuthModal(); return;
    }
    if (r.status === 402) {
      closeDrawer(); openPlansModal(); return;
    }
    if (!r.ok) {
      document.getElementById("drawerDisclaimer").textContent = d.error || "Request failed";
      return;
    }
    document.getElementById("drawerDisclaimer").textContent = d.disclaimer || "";
    const linked = esc(d.answer_md || "").replace(/\[(\d+)\]/g, (_, n) =>
      '<a class="cite-pill" href="#cite-' + n + '" onclick="event.preventDefault();jumpToCite(' + n + ')">[' + n + ']</a>'
    );
    document.getElementById("drawerAnswer").innerHTML = linked;

    const cites = d.citations || [];
    if (cites.length) {
      document.getElementById("citationsTitle").style.display = "block";
      document.getElementById("drawerCitations").innerHTML = cites.map(c => {
        const refParts = [c.work, c.section, c.migne].filter(Boolean).join(" · ");
        const bodyHtml = c.fresh_translation
          ? '<div class="split-quote">' +
              '<div class="quote-box"><small>Original (' + esc(c.lang) + ')</small>' + esc(c.original_text) + '</div>' +
              '<div class="quote-box"><small>Fresh Translation (Verified ' + Math.round((c.fidelity_score||0)*100) + '%)</small>' + esc(c.quote_en) + '</div>' +
            '</div>'
          : '<div class="quote-box">' + esc(c.quote_en) + '</div>';
        const linkHtml = c.href
          ? '<a href="' + esc(c.href) + '" target="_blank" rel="noopener">Open passage on viapatrum.org &rarr;</a>'
          : '<span>' + esc(c.corpus) + ' (' + esc(c.license) + ')</span>';
        return '<div class="cite-card" id="cite-' + c.index + '">' +
          '<div class="cite-meta">' +
            '<span class="cite-num">' + c.index + '</span>' +
            '<span class="cite-author">' + esc(c.author) + '</span>' +
            '<span class="cite-work">' + esc(refParts) + '</span>' +
            (c.fresh_translation ? '<span class="fresh-badge">Fresh Translation</span>' : '') +
          '</div>' +
          bodyHtml +
          '<div class="cite-foot"><span>' + esc(c.dates || c.corpus) + '</span>' + linkHtml + '</div>' +
        '</div>';
      }).join("");
    }
    document.getElementById("drawerMeta").textContent =
      "Model: " + d.model + " · Cost: $" + Number(d.cost_usd || 0).toFixed(4) +
      " · " + (d.latency_ms || 0) + " ms" +
      (d.moderation_status ? " · Saved to moderation queue (pending review)" : "");
    refreshMe();
  } finally {
    btn.disabled = false; btn.textContent = "Ask";
  }
}

refreshMe();
loadApproved();
</script>
</body>
</html>`;
}

export function renderAdminHtml() {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Via Patrum — Moderation Queue</title>
<style>
  body { font-family: Inter, system-ui, sans-serif; background: #faf6ee; color: #1e1a16; max-width: 900px; margin: 32px auto; padding: 0 20px; }
  h1 { font-family: Georgia, serif; font-weight: 500; }
  .bar { display: flex; gap: 8px; margin-bottom: 20px; }
  input { flex: 1; padding: 9px 12px; border: 1px solid #d4cabd; border-radius: 8px; }
  button { padding: 9px 14px; border-radius: 8px; border: none; cursor: pointer; font-weight: 600; }
  .btn-primary { background: #c8861e; color: #fff; }
  .btn-approve { background: #166534; color: #fff; }
  .btn-reject { background: #991b1b; color: #fff; }
  .card { background: #fff; border: 1px solid #e5ddd0; border-radius: 12px; padding: 16px 18px; margin-bottom: 14px; }
  .meta { font-size: 12px; color: #6c6257; margin-bottom: 8px; }
  .ans { font-family: Georgia, serif; font-size: 17px; line-height: 1.6; white-space: pre-wrap; margin: 10px 0; }
</style>
</head>
<body>
  <h1>Moderation Queue — Ask the Church Fathers</h1>
  <p style="color:#6c6257;font-size:14px;">Answers are never published automatically. Approving an answer publishes it on the passage page it cites.</p>
  <div class="bar">
    <input id="tok" type="password" placeholder="Admin Bearer Token" />
    <button class="btn-primary" onclick="loadQueue('pending')">Pending</button>
    <button onclick="loadQueue('approved')">Approved</button>
    <button onclick="loadQueue('rejected')">Rejected</button>
  </div>
  <div id="list"></div>
<script>
function esc(s){return String(s||"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
async function loadQueue(status) {
  const tok = document.getElementById("tok").value.trim();
  const r = await fetch("/api/admin/queue?status=" + status, { headers: { Authorization: "Bearer " + tok } });
  const d = await r.json();
  if (!r.ok) { document.getElementById("list").innerHTML = "<p>" + esc(d.error) + "</p>"; return; }
  if (!d.items.length) { document.getElementById("list").innerHTML = "<p>No " + status + " submissions.</p>"; return; }
  document.getElementById("list").innerHTML = d.items.map(it =>
    '<div class="card" id="card-' + it.id + '">' +
      '<div class="meta">' + esc(it.id) + ' · ' + esc(it.model) + ' · $' + Number(it.cost_usd||0).toFixed(4) + ' · ' + esc(it.passage_href || 'original-language') + '</div>' +
      '<strong>' + esc(it.question) + '</strong>' +
      '<div class="ans">' + esc(it.answer_md) + '</div>' +
      '<div style="display:flex;gap:8px;">' +
        '<button class="btn-approve" onclick="review(\'' + it.id + '\',\'approve\')">Approve &amp; Publish</button>' +
        '<button class="btn-reject" onclick="review(\'' + it.id + '\',\'reject\')">Reject</button>' +
      '</div>' +
    '</div>'
  ).join("");
}
async function review(id, action) {
  const tok = document.getElementById("tok").value.trim();
  const r = await fetch("/api/admin/review", {
    method: "POST",
    headers: { Authorization: "Bearer " + tok, "content-type": "application/json" },
    body: JSON.stringify({ id, action })
  });
  if (r.ok) {
    const el = document.getElementById("card-" + id);
    if (el) el.remove();
  }
}
</script>
</body>
</html>`;
}
