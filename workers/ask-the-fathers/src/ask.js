// Grounded RAG /api/ask handler for Via Patrum "Ask the Church Fathers"
import {
  ANSWER_MODEL,
  FAST_MODEL,
  assertDailyCap,
  converse,
  embedQuery,
  extractJson,
  recordSpend,
  translateAndVerifyPassage,
} from "./bedrock.js";
import { randomToken } from "./auth_billing.js";
import { isAdminRequest } from "./moderation.js";

const DISCLAIMER =
  "AI summary of primary sources. Every claim is grounded in the cited passages below; please verify against the primary texts.";

const REFUSAL_MSG =
  "Our library of the Church Fathers does not contain passages that directly address this question. We do not speculate or invent patristic views beyond the retrieved primary texts.";

const RATE_WINDOW_S = 60;
const RATE_MAX_PER_MIN = 15;

export function normalizeQuestion(q) {
  return String(q || "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 400);
}

async function checkRateLimit(db, key, limit = RATE_MAX_PER_MIN) {
  const now = Math.floor(Date.now() / 1000);
  const windowStart = now - (now % RATE_WINDOW_S);
  const row = await db
    .prepare("SELECT window_start, count FROM rate_limits WHERE rl_key = ?")
    .bind(key)
    .first();
  if (!row || Number(row.window_start) !== windowStart) {
    await db
      .prepare("INSERT OR REPLACE INTO rate_limits (rl_key, window_start, count) VALUES (?, ?, 1)")
      .bind(key, windowStart)
      .run();
    return { allowed: true, remaining: limit - 1 };
  }
  const next = Number(row.count) + 1;
  if (next > limit) {
    return { allowed: false, remaining: 0 };
  }
  await db
    .prepare("UPDATE rate_limits SET count = ? WHERE rl_key = ?")
    .bind(next, key)
    .run();
  return { allowed: true, remaining: limit - next };
}

async function verifyTurnstile(env, token, ip) {
  if (!env.VIAPATRUM_TURNSTILE_SECRET) return true;
  if (!token) return false;
  try {
    const form = new URLSearchParams({
      secret: env.VIAPATRUM_TURNSTILE_SECRET,
      response: token,
      remoteip: ip || "",
    });
    const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      body: form,
    });
    const d = await r.json();
    return Boolean(d.success);
  } catch {
    return false;
  }
}

export async function handleAsk(request, env, user) {
  const t0 = Date.now();
  const body = await request.json().catch(() => ({}));
  const question = normalizeQuestion(body.question || "");
  const corpusMode = ["all", "translations", "original"].includes(body.corpus_mode)
    ? body.corpus_mode
    : "all";
  const passageContextHref = String(body.passage_href || "").slice(0, 200);

  if (question.length < 3) {
    return Response.json({ error: "Please enter a question (at least 3 characters)." }, { status: 400 });
  }

  const isAdminOrEval = isAdminRequest(request, env, user);

  if (!isAdminOrEval) {
    if (!user) {
      return Response.json(
        { error: "Questions need a free account (10 starter questions). Sign in and ask again.", code: "AUTH_REQUIRED" },
        { status: 401 }
      );
    }
    if (Number(user.quota_used) >= Number(user.quota_limit)) {
      return Response.json(
        {
          error: `You have used all ${user.quota_limit} questions on your ${user.plan} plan. Choose a plan to continue.`,
          code: "QUOTA_EXCEEDED",
          quota_used: user.quota_used,
          quota_limit: user.quota_limit,
          plan: user.plan,
        },
        { status: 402 }
      );
    }
  }

  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  if (!isAdminOrEval) {
    const rlKey = user ? `u:${user.id}` : `ip:${ip}`;
    const rl = await checkRateLimit(env.DB, rlKey);
    if (!rl.allowed) {
      return Response.json({ error: "Too many questions in one minute. Please pause briefly." }, { status: 429 });
    }
    if (env.REQUIRE_TURNSTILE === "1") {
      const ok = await verifyTurnstile(env, body.turnstile_token, ip);
      if (!ok) {
        return Response.json({ error: "Human verification failed. Please retry." }, { status: 403 });
      }
    }
  }

  try {
    await assertDailyCap(env.DB, env);
  } catch (e) {
    return Response.json({ error: e.message }, { status: e.status || 503 });
  }

  const perQuestionCap = Number(env.PER_QUESTION_COST_CAP_USD || "0.05");
  let totalCost = 0;
  let totalIn = 0;
  let totalOut = 0;
  let totalEmbed = 0;

  const emb = await embedQuery(env, question);
  totalCost += emb.costUsd;
  totalEmbed += emb.embedTokens;

  let matches = [];
  if (corpusMode === "translations") {
    const vRes = await env.VECTORIZE.query(emb.vector, { topK: 16, returnMetadata: "all", filter: { translated: true } });
    matches = (vRes.matches || []).filter((m) => m.metadata && m.metadata.text);
    if (matches.length === 0) {
      const fb = await env.VECTORIZE.query(emb.vector, { topK: 18, returnMetadata: "all" });
      matches = (fb.matches || []).filter((m) => m.metadata && m.metadata.text && m.metadata.translated === true);
    }
  } else if (corpusMode === "original") {
    const vRes = await env.VECTORIZE.query(emb.vector, { topK: 16, returnMetadata: "all", filter: { translated: false } });
    matches = (vRes.matches || []).filter((m) => m.metadata && m.metadata.text);
    if (matches.length === 0) {
      const fb = await env.VECTORIZE.query(emb.vector, { topK: 20, returnMetadata: "all" });
      matches = (fb.matches || []).filter((m) => m.metadata && m.metadata.text && m.metadata.translated === false);
    }
  } else {
    const [trRes, origRes] = await Promise.all([
      env.VECTORIZE.query(emb.vector, { topK: 12, returnMetadata: "all" }),
      env.VECTORIZE.query(emb.vector, { topK: 6, returnMetadata: "all", filter: { translated: false } }),
    ]);
    const seen = new Set();
    for (const m of [...(trRes.matches || []), ...(origRes.matches || [])]) {
      if (m.metadata && m.metadata.text && !seen.has(m.id)) {
        seen.add(m.id);
        matches.push(m);
      }
    }
    matches.sort((a, b) => Number(b.score || 0) - Number(a.score || 0));
  }

  const selected = [];
  const perWork = new Map();
  for (const m of matches) {
    if (Number(m.score || 0) < 0.36) continue;
    const wk = String(m.metadata.work || m.id);
    const cnt = perWork.get(wk) || 0;
    if (cnt >= 2) continue;
    perWork.set(wk, cnt + 1);
    selected.push(m);
    if (selected.length >= 8) break;
  }

  if (selected.length === 0) {
    await recordSpend(env.DB, { embedTokens: totalEmbed, costUsd: totalCost });
    return Response.json({
      question,
      refused: true,
      refusal_reason: "No retrieved passages met the similarity threshold.",
      answer_md: REFUSAL_MSG,
      citations: [],
      disclaimer: DISCLAIMER,
      model: ANSWER_MODEL,
      cost_usd: Number(totalCost.toFixed(6)),
      latency_ms: Date.now() - t0,
    });
  }

  const prepared = [];
  let freshTranslatesThisTurn = 0;
  for (const m of selected) {
    const meta = m.metadata;
    if (meta.translated) {
      prepared.push({
        id: m.id,
        score: Number(m.score || 0),
        translated: true,
        fresh_translation: false,
        author: String(meta.author || "Early Christian Writer"),
        work: String(meta.work || ""),
        section: String(meta.section || ""),
        migne: String(meta.migne || ""),
        corpus: String(meta.corpus || "Via Patrum Translations"),
        lang: "en",
        license: String(meta.license || "Via Patrum Translation"),
        dates: String(meta.dates || ""),
        href: meta.href ? `${env.SITE_ORIGIN || "https://viapatrum.org"}${meta.href}` : "",
        href_path: String(meta.href || ""),
        quote_en: String(meta.text || ""),
        original_text: "",
        fidelity_score: 1.0,
      });
    } else {
      if (freshTranslatesThisTurn >= 4 || totalCost >= perQuestionCap * 0.72) continue;
      const tr = await translateAndVerifyPassage(env, env.DB, m);
      totalCost += tr.costUsd;
      totalIn += tr.inputTokens;
      totalOut += tr.outputTokens;
      if (!tr.cached) freshTranslatesThisTurn++;
      if (!tr.ok) continue;
      prepared.push({
        id: m.id,
        score: Number(m.score || 0),
        translated: false,
        fresh_translation: true,
        author: String(meta.author || "Early Christian Writer"),
        work: String(meta.work || ""),
        section: String(meta.section || ""),
        migne: String(meta.migne || ""),
        corpus: String(meta.corpus || "Original Patristic Corpus"),
        lang: String(meta.lang || "grc"),
        license: String(meta.license || "Public Domain / Open"),
        dates: String(meta.dates || ""),
        href: "",
        href_path: "",
        quote_en: tr.translated_text,
        original_text: String(meta.text || ""),
        fidelity_score: Number(tr.fidelity_score.toFixed(2)),
        verification_note: tr.verification_note,
        translation_cached: tr.cached,
      });
    }
  }

  if (prepared.length === 0) {
    await recordSpend(env.DB, { inputTokens: totalIn, outputTokens: totalOut, embedTokens: totalEmbed, costUsd: totalCost });
    return Response.json({
      question,
      refused: true,
      refusal_reason: "No verified passages remained after translation verification.",
      answer_md: REFUSAL_MSG,
      citations: [],
      disclaimer: DISCLAIMER,
      model: ANSWER_MODEL,
      cost_usd: Number(totalCost.toFixed(6)),
      latency_ms: Date.now() - t0,
    });
  }

  const passageBlock = prepared
    .map((p, idx) => {
      const ref = [p.author, p.work, p.section, p.migne].filter(Boolean).join(" — ");
      const tag = p.fresh_translation ? `[FRESH TRANSLATION from ${p.lang}]` : "[VIA PATRUM TRANSLATION]";
      return `[${idx + 1}] ${tag} ${ref}\n"${p.quote_en.slice(0, 950)}"`;
    })
    .join("\n\n");

  const systemPrompt = [
    "You are 'Ask the Church Fathers' for Via Patrum. You answer questions STRICTLY and EXCLUSIVELY from the numbered PRIMARY SOURCE PASSAGES provided.",
    "ABSOLUTE RULES:",
    "1. ZERO INVENTION OR EXTRAPOLATION: Use ONLY words, doctrines, and facts explicitly stated in the numbered passages below. NEVER infer or stretch a passage onto a topic it does not actually discuss (for example, do not claim a passage about miracles is about grace unless it explicitly discusses grace).",
    "2. STRICT OUT-OF-SCOPE REFUSAL: If the question is about ANY modern or non-patristic subject (computers, software, stocks, crypto, modern politics, modern science, cooking recipes, sports, spaceflight, post-patristic people) OR if none of the provided passages genuinely and directly address the question asked, you MUST set \"refused\": true, \"used_indices\": [], and explain plainly in \"answer_md\" that the retrieved patristic passages do not cover this question.",
    "3. THEOLOGICAL CARE: Present each Father's view as his own ('Augustine writes...', 'John of Damascus argues...'). Explicitly note disagreements or differing emphases between Fathers when present.",
    "4. QUOTES FIRST, THEN EXPLANATION: Lead with brief direct quotations from the cited passages (in quotation marks) followed by plain-English explanation. Every single claim MUST end with an inline citation [1], [2], etc. that directly supports that claim.",
    "5. OUTPUT STRICT JSON ONLY: {\"refused\": boolean, \"refusal_reason\": string, \"answer_md\": string, \"used_indices\": number[], \"disagreements_noted\": boolean}. No text outside JSON.",
  ].join("\n");

  const userPrompt = `QUESTION: ${question}\n\nPRIMARY SOURCE PASSAGES:\n${passageBlock}\n\nReturn strict JSON only.`;

  const ans = await converse(env, {
    model: ANSWER_MODEL,
    fallbackModel: FAST_MODEL,
    system: systemPrompt,
    prompt: userPrompt,
    maxTokens: 1100,
    temperature: 0.05,
  });
  totalCost += ans.costUsd;
  totalIn += ans.inputTokens;
  totalOut += ans.outputTokens;

  const parsed = extractJson(ans.text) || {
    refused: true,
    refusal_reason: "Could not produce a grounded structured answer.",
    answer_md: REFUSAL_MSG,
    used_indices: [],
    disagreements_noted: false,
  };

  const rawIndices = Array.isArray(parsed.used_indices)
    ? [...new Set(parsed.used_indices.map((n) => Number(n)).filter((n) => Number.isInteger(n) && n >= 1 && n <= prepared.length))]
    : [];

  let refused = Boolean(parsed.refused) || rawIndices.length === 0;
  let answerMd = refused ? (parsed.answer_md && parsed.answer_md.length > 20 ? parsed.answer_md : REFUSAL_MSG) : String(parsed.answer_md || "");

  const finalCitations = [];
  if (!refused) {
    const remap = new Map();
    rawIndices.forEach((oldIdx, i) => {
      const newIdx = i + 1;
      remap.set(oldIdx, newIdx);
      finalCitations.push({
        index: newIdx,
        ...prepared[oldIdx - 1],
      });
    });
    answerMd = answerMd.replace(/\[(\d+)\]/g, (m, numStr) => {
      const oldN = Number(numStr);
      return remap.has(oldN) ? `[${remap.get(oldN)}]` : "";
    });
    if (finalCitations.length === 0) {
      refused = true;
      answerMd = REFUSAL_MSG;
    }
  }

  await recordSpend(env.DB, {
    inputTokens: totalIn,
    outputTokens: totalOut,
    embedTokens: totalEmbed,
    costUsd: totalCost,
  });

  let quotaRemaining = null;
  if (user && !isAdminOrEval && !refused) {
    await env.DB.prepare("UPDATE users SET quota_used = quota_used + 1, updated_at = ? WHERE id = ?")
      .bind(Math.floor(Date.now() / 1000), user.id)
      .run();
    quotaRemaining = Math.max(0, Number(user.quota_limit) - (Number(user.quota_used) + 1));
  } else if (user) {
    quotaRemaining = Math.max(0, Number(user.quota_limit) - Number(user.quota_used));
  }

  let submissionId = null;
  if (!refused && body.skip_queue !== true) {
    submissionId = "qa_" + randomToken(10);
    const primaryHref = passageContextHref || finalCitations.find((c) => c.href_path)?.href_path || "";
    await env.DB.prepare(
      `INSERT INTO qa_submissions
       (id, user_id, question, question_norm, answer_md, citations_json, refused, passage_href, passage_key, status, model, cost_usd, created_at)
       VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, 'pending', ?, ?, ?)`
    )
      .bind(
        submissionId,
        user ? user.id : null,
        question,
        question.toLowerCase(),
        answerMd,
        JSON.stringify(finalCitations),
        primaryHref,
        finalCitations[0]?.id || "",
        ans.model,
        totalCost,
        Math.floor(Date.now() / 1000)
      )
      .run();
  }

  return Response.json({
    id: submissionId,
    question,
    refused,
    refusal_reason: refused ? String(parsed.refusal_reason || "Not covered in retrieved primary sources.") : "",
    answer_md: answerMd,
    citations: finalCitations,
    disagreements_noted: Boolean(parsed.disagreements_noted),
    disclaimer: DISCLAIMER,
    model: ans.model,
    cost_usd: Number(totalCost.toFixed(6)),
    per_question_cap_usd: perQuestionCap,
    quota_remaining: quotaRemaining,
    latency_ms: Date.now() - t0,
    moderation_status: submissionId ? "pending" : null,
  });
}
