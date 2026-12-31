// AWS Bedrock client for Via Patrum "Ask the Church Fathers"
// Runs exclusively on AWS Bedrock models covered by Activate credits.

export const EMBED_MODEL = "cohere.embed-multilingual-v3";
export const ANSWER_MODEL = "us.amazon.nova-pro-v1:0";
export const FAST_MODEL = "us.amazon.nova-lite-v1:0";

const BEDROCK_BASE = "https://bedrock-runtime.us-east-1.amazonaws.com/model";

// USD per 1M tokens (US list prices)
const PRICES = {
  [EMBED_MODEL]: { input: 0.10, output: 0.0 },
  [ANSWER_MODEL]: { input: 0.80, output: 3.20 },
  [FAST_MODEL]: { input: 0.06, output: 0.24 },
};

export function etDateString(nowMs = Date.now()) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(nowMs));
}

export function calcCost(model, inputTokens, outputTokens) {
  const p = PRICES[model] || PRICES[ANSWER_MODEL];
  return (inputTokens / 1_000_000) * p.input + (outputTokens / 1_000_000) * p.output;
}

export async function getDailySpend(db) {
  const day = etDateString();
  const row = await db.prepare("SELECT cost_usd, calls FROM bedrock_spend WHERE day = ?").bind(day).first();
  return row ? Number(row.cost_usd || 0) : 0;
}

export async function assertDailyCap(db, env) {
  const cap = Number(env.DAILY_COST_CAP_USD || "25.00");
  const spent = await getDailySpend(db);
  if (spent >= cap) {
    const err = new Error("Daily AI budget reached. Please try again tomorrow.");
    err.status = 503;
    throw err;
  }
  return { spent, cap };
}

export async function recordSpend(db, { inputTokens = 0, outputTokens = 0, embedTokens = 0, costUsd = 0 }) {
  const day = etDateString();
  const now = Math.floor(Date.now() / 1000);
  await db
    .prepare(
      `INSERT INTO bedrock_spend (day, calls, input_tokens, output_tokens, embed_tokens, cost_usd, updated_at)
       VALUES (?, 1, ?, ?, ?, ?, ?)
       ON CONFLICT(day) DO UPDATE SET
         calls = calls + 1,
         input_tokens = input_tokens + excluded.input_tokens,
         output_tokens = output_tokens + excluded.output_tokens,
         embed_tokens = embed_tokens + excluded.embed_tokens,
         cost_usd = cost_usd + excluded.cost_usd,
         updated_at = excluded.updated_at`
    )
    .bind(day, inputTokens, outputTokens, embedTokens, costUsd, now)
    .run();
}

export async function embedQuery(env, query) {
  const token = env.AWS_BEARER_TOKEN_BEDROCK;
  if (!token) throw new Error("AWS_BEARER_TOKEN_BEDROCK is not configured");
  const approxTokens = Math.min(512, Math.max(4, Math.ceil(query.length / 3.5)));
  let lastErr = null;
  for (let attempt = 0; attempt < 5; attempt++) {
    const res = await fetch(`${BEDROCK_BASE}/${EMBED_MODEL}/invoke`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        texts: [query.slice(0, 1200)],
        input_type: "search_query",
        truncate: "END",
      }),
    });
    if (res.ok) {
      const data = await res.json();
      const vec = data.embeddings && data.embeddings[0];
      if (!Array.isArray(vec) || vec.length !== 1024) {
        throw new Error("Invalid embedding returned by Bedrock");
      }
      return {
        vector: vec,
        embedTokens: approxTokens,
        costUsd: calcCost(EMBED_MODEL, approxTokens, 0),
      };
    }
    const msg = (await res.text()).slice(0, 240);
    lastErr = new Error(`Bedrock embed HTTP ${res.status}: ${msg}`);
    if (res.status === 429 || res.status >= 500) {
      await new Promise((r) => setTimeout(r, 600 * (attempt + 1)));
      continue;
    }
    break;
  }
  throw lastErr || new Error("Bedrock embed failed");
}

export async function converse(env, { model = ANSWER_MODEL, fallbackModel = FAST_MODEL, system, prompt, maxTokens = 1200, temperature = 0.1 }) {
  const token = env.AWS_BEARER_TOKEN_BEDROCK;
  if (!token) throw new Error("AWS_BEARER_TOKEN_BEDROCK is not configured");

  const modelsToTry = fallbackModel && fallbackModel !== model ? [model, fallbackModel] : [model];
  let lastErr = null;

  for (const m of modelsToTry) {
    for (let attempt = 0; attempt < 3; attempt++) {
      const res = await fetch(`${BEDROCK_BASE}/${m}/converse`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          system: system ? [{ text: system }] : undefined,
          messages: [{ role: "user", content: [{ text: prompt }] }],
          inferenceConfig: { maxTokens, temperature },
        }),
      });
      if (res.ok) {
        const data = await res.json();
        const text = (data.output?.message?.content || []).map((c) => c.text || "").join("").trim();
        const usage = data.usage || {};
        const inputTokens = Number(usage.inputTokens || 0);
        const outputTokens = Number(usage.outputTokens || 0);
        return {
          model: m,
          text,
          inputTokens,
          outputTokens,
          costUsd: calcCost(m, inputTokens, outputTokens),
        };
      }
      const errBody = (await res.text()).slice(0, 240);
      lastErr = new Error(`Bedrock ${m} HTTP ${res.status}: ${errBody}`);
      if (res.status === 429 || res.status >= 500) {
        await new Promise((r) => setTimeout(r, 350 * (attempt + 1)));
        continue;
      }
      break;
    }
  }
  throw lastErr || new Error("Bedrock converse failed");
}

export function extractJson(raw) {
  const s = String(raw || "").trim();
  const fenced = s.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenced ? fenced[1].trim() : s;
  const start = candidate.indexOf("{");
  const end = candidate.lastIndexOf("}");
  if (start === -1 || end === -1 || end <= start) return null;
  try {
    return JSON.parse(candidate.slice(start, end + 1));
  } catch {
    return null;
  }
}

/**
 * Translate an untranslated original-language passage (Greek, Latin, Syriac)
 * and verify fidelity with a second model check against the original text.
 * Results are cached in D1 fresh_translations so each passage is translated once.
 */
export async function translateAndVerifyPassage(env, db, match) {
  const meta = match.metadata || {};
  const chunkId = match.id;

  const cached = await db
    .prepare("SELECT translated_text, fidelity_score, verified, verification_note FROM fresh_translations WHERE chunk_id = ?")
    .bind(chunkId)
    .first();

  if (cached) {
    if (Number(cached.verified) === 1) {
      return {
        ok: true,
        cached: true,
        translated_text: cached.translated_text,
        fidelity_score: Number(cached.fidelity_score || 0.9),
        verification_note: cached.verification_note || "Verified (cached)",
        costUsd: 0,
        inputTokens: 0,
        outputTokens: 0,
      };
    }
    return { ok: false, cached: true, costUsd: 0, inputTokens: 0, outputTokens: 0 };
  }

  const langNames = { grc: "Ancient Greek", la: "Latin", syr: "Classical Syriac" };
  const langLabel = langNames[meta.lang] || meta.lang || "original language";
  const original = String(meta.text || "").trim();
  if (!original) return { ok: false, cached: false, costUsd: 0, inputTokens: 0, outputTokens: 0 };

  // Step 1: Faithful translation on Nova Pro (fallback Nova Lite)
  const tr = await converse(env, {
    model: ANSWER_MODEL,
    fallbackModel: FAST_MODEL,
    system:
      "You are a patristic philologist translating early Christian texts faithfully into clear, accurate modern English. Translate ONLY what is in the source text. Do not add commentary, do not expand, do not invent missing words. Output ONLY the English translation.",
    prompt: `Source (${langLabel}, ${meta.author || "Early Christian Writer"}, ${meta.work || ""}, ${meta.section || ""}):\n\n${original}`,
    maxTokens: 550,
    temperature: 0.05,
  });

  // Step 2: Independent verification & back-translation fidelity check on Nova Lite
  const ver = await converse(env, {
    model: FAST_MODEL,
    fallbackModel: ANSWER_MODEL,
    system:
      "You are a strict patristic translation verifier. Compare an original-language passage against a candidate English translation. Check for invented claims, omitted theological qualifiers, or mistranslations. Return strict JSON only: {\"verified\": true|false, \"fidelity_score\": 0.0-1.0, \"note\": \"brief note\"}.",
    prompt: `ORIGINAL (${langLabel}):\n${original}\n\nCANDIDATE ENGLISH TRANSLATION:\n${tr.text}\n\nVerify fidelity and return JSON.`,
    maxTokens: 220,
    temperature: 0.0,
  });

  const parsed = extractJson(ver.text) || { verified: false, fidelity_score: 0, note: "Unparseable verifier output" };
  const score = Math.max(0, Math.min(1, Number(parsed.fidelity_score || 0)));
  const verified = Boolean(parsed.verified) && score >= 0.72 && tr.text.length >= 20;
  const totalCost = tr.costUsd + ver.costUsd;
  const now = Math.floor(Date.now() / 1000);

  await db
    .prepare(
      `INSERT OR REPLACE INTO fresh_translations
       (chunk_id, lang, author, work, section, migne, corpus, license, original_text, translated_text, verification_note, fidelity_score, verified, model, cost_usd, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    )
    .bind(
      chunkId,
      String(meta.lang || "unk"),
      String(meta.author || "Unknown"),
      String(meta.work || "Unknown"),
      String(meta.section || ""),
      String(meta.migne || ""),
      String(meta.corpus || ""),
      String(meta.license || ""),
      original,
      tr.text,
      String(parsed.note || "").slice(0, 300),
      score,
      verified ? 1 : 0,
      tr.model,
      totalCost,
      now
    )
    .run();

  return {
    ok: verified,
    cached: false,
    translated_text: tr.text,
    fidelity_score: score,
    verification_note: String(parsed.note || ""),
    costUsd: totalCost,
    inputTokens: tr.inputTokens + ver.inputTokens,
    outputTokens: tr.outputTokens + ver.outputTokens,
  };
}
