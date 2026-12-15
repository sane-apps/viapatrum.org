// Monthly Workers AI neuron cap for Cloudflare Workers and Pages Functions (owner order 15 Dec 2026).
// CANONICAL COPY: ~/SaneApps/infra/SaneProcess/workers/workers_ai_cap.js. Each Worker vendors an identical copy;
// scripts/workers_ai_cap_sync.sh copies it out and `--check` fails on any drift. Python twin: scripts/workers_ai_cap.py.
//
// Rule (same as the Python guard): refuse a Workers AI call once the account's neurons in the current billing
// period (23rd to 22nd, UTC) plus this call's estimate reach the cap. The default cap is 200,000 neurons, about
// $2.20; env.WORKERS_AI_MONTHLY_CAP_NEURONS can only lower it. Usage comes from the free Cloudflare GraphQL
// analytics read (aiInferenceAdaptiveGroups) with the secret env.CF_ANALYTICS_TOKEN (Account Analytics: Read), and
// is cached for CACHE_TTL_S in its own Cache API namespace (caches.open("workers-ai-cap"), never caches.default).
// Fail closed: no token or no reading means no call.
//
//   import { capRun, isCapRefusal } from "./workers_ai_cap.js";
//   const out = await capRun(env, "caller-name", "@cf/model", input, { estNeurons: 50 });

export const DEFAULT_CAP_NEURONS = 200000;
export const USD_PER_1K_NEURONS = 0.011;
export const PERIOD_START_DAY = 23;
export const CACHE_TTL_S = 300;
export const ACCOUNT = "2c267ab06352ba2522114c3081a8c5fa";
export const REFUSED_TAG = "workers ai monthly cap refused";

export class WorkersAICapRefused extends Error {
  constructor(msg) {
    super(msg);
    this.name = "WorkersAICapRefused";
  }
}

export const isCapRefusal = (e) => e instanceof WorkersAICapRefused || String(e?.message || e).startsWith(REFUSED_TAG);

export function capNeurons(env) {
  const v = Number(env?.WORKERS_AI_MONTHLY_CAP_NEURONS);
  return Number.isFinite(v) && v >= 0 ? Math.min(v, DEFAULT_CAP_NEURONS) : DEFAULT_CAP_NEURONS;
}

export function periodStart(now = new Date()) {
  const y = now.getUTCFullYear();
  const m = now.getUTCMonth();
  return now.getUTCDate() >= PERIOD_START_DAY ? new Date(Date.UTC(y, m, PERIOD_START_DAY)) : new Date(Date.UTC(y, m - 1, PERIOD_START_DAY));
}

const iso = (d) => d.toISOString().replace(/\.\d{3}Z$/, "Z");

// Neurons used this billing period, or throws. Cached across requests in the Cache API.
const capCache = async () => (typeof globalThis.caches?.open === "function" ? globalThis.caches.open("workers-ai-cap") : null);

export async function periodNeurons(env, now = new Date(), fetchImpl = fetch, cache) {
  if (cache === undefined) cache = await capCache();
  const start = periodStart(now);
  const key = `https://workers-ai-cap.internal/period/${iso(start)}`;
  if (cache) {
    const hit = await cache.match(key);
    if (hit) return Number(await hit.text());
  }
  const token = env?.CF_ANALYTICS_TOKEN;
  if (!token) throw new Error("no CF_ANALYTICS_TOKEN secret, so usage is unknown");
  const query =
    "query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){" +
    "aiInferenceAdaptiveGroups(limit:1,filter:{datetime_geq:$s,datetime_lt:$e}){sum{totalNeurons}}}}}";
  const res = await fetchImpl("https://api.cloudflare.com/client/v4/graphql", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ query, variables: { a: env.CF_ACCOUNT_ID || ACCOUNT, s: iso(start), e: iso(now) } }),
  });
  if (!res.ok) throw new Error(`GraphQL HTTP ${res.status}`);
  const data = await res.json();
  if (data.errors?.length) throw new Error("GraphQL error: " + JSON.stringify(data.errors).slice(0, 200));
  const g = data?.data?.viewer?.accounts?.[0]?.aiInferenceAdaptiveGroups || [];
  const n = Number(g[0]?.sum?.totalNeurons || 0);
  if (cache) await cache.put(key, new Response(String(n), { headers: { "Cache-Control": `max-age=${CACHE_TTL_S}` } }));
  return n;
}

// { ok, why, used, cap }. Never throws.
export async function capCheck(env, caller = "", estNeurons = 0, deps = {}) {
  const cap = capNeurons(env);
  let used;
  try {
    used = await periodNeurons(env, deps.now || new Date(), deps.fetch || globalThis.fetch, "cache" in deps ? deps.cache : undefined);
  } catch (e) {
    return { ok: false, why: `${REFUSED_TAG} (${caller || "unnamed"}): usage unknown (${String(e?.message || e).slice(0, 200)})`, cap };
  }
  if (used + Math.max(estNeurons, 0) >= cap) {
    return {
      ok: false,
      used,
      cap,
      why: `${REFUSED_TAG} (${caller || "unnamed"}): ${Math.round(used)} neurons this period + ${estNeurons} this call reaches the cap of ${cap} (about $${((cap * USD_PER_1K_NEURONS) / 1000).toFixed(2)})`,
    };
  }
  return { ok: true, used, cap, why: `allowed (${caller || "unnamed"}): ${Math.round(used)} of ${cap} neurons` };
}

// env.AI.run behind the cap. Throws WorkersAICapRefused when refused; callers must not fall back to another paid route.
export async function capRun(env, caller, model, input, opts = {}, deps = {}) {
  const { estNeurons = 0, ...runOpts } = opts || {};
  const c = await capCheck(env, caller, estNeurons, deps);
  if (!c.ok) {
    console.log(c.why);
    throw new WorkersAICapRefused(c.why);
  }
  return Object.keys(runOpts).length ? env.AI.run(model, input, runOpts) : env.AI.run(model, input);
}
