// Cloudflare Worker entry point: Via Patrum "Ask the Church Fathers" (Staging)
import { handleAsk } from "./ask.js";
import {
  PLANS,
  getSessionUser,
  handleCheckout,
  handleDemoUpgrade,
  handleLogout,
  handleMagicLinkRequest,
  handleMagicVerify,
  handlePortal,
  handleStripeWebhook,
  stripeStatus,
} from "./auth_billing.js";
import { getDailySpend } from "./bedrock.js";
import { handleAdminQueue, handleAdminReview, handlePassageQAs } from "./moderation.js";
import { renderAdminHtml, renderHomeHtml } from "./ui.js";

const ALLOWED_ORIGINS = new Set([
  "https://viapatrum.org",
  "https://www.viapatrum.org",
  "https://fathers-site.pages.dev",
]);

function withCors(res, request) {
  const origin = request.headers.get("origin") || "";
  const out = new Response(res.body, res);
  if (ALLOWED_ORIGINS.has(origin) || origin.endsWith(".workers.dev") || origin.endsWith(".pages.dev")) {
    out.headers.set("access-control-allow-origin", origin);
    out.headers.set("access-control-allow-credentials", "true");
    out.headers.set("access-control-allow-methods", "GET, POST, OPTIONS");
    out.headers.set("access-control-allow-headers", "Content-Type, Authorization");
    out.headers.set("vary", "Origin");
  }
  return out;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (request.method === "OPTIONS") {
      return withCors(new Response(null, { status: 204 }), request);
    }

    try {
      // Static HTML routes
      if (request.method === "GET" && (path === "/" || path === "/index.html")) {
        return new Response(renderHomeHtml(env), {
          headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
        });
      }
      if (request.method === "GET" && path === "/admin") {
        return new Response(renderAdminHtml(), {
          headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
        });
      }

      // Health & status
      if (request.method === "GET" && path === "/api/health") {
        const dailySpend = await getDailySpend(env.DB);
        const ftRow = await env.DB.prepare("SELECT COUNT(*) as n FROM fresh_translations WHERE verified = 1").first();
        const qaRow = await env.DB.prepare("SELECT COUNT(*) as n FROM qa_submissions").first();
        return withCors(
          Response.json({
            ok: true,
            service: "viapatrum-ask-fathers-staging",
            bedrock_daily_spend_usd: Number(dailySpend.toFixed(6)),
            bedrock_daily_cap_usd: Number(env.DAILY_COST_CAP_USD || "25.00"),
            per_question_cap_usd: Number(env.PER_QUESTION_COST_CAP_USD || "0.05"),
            stripe: stripeStatus(env),
            cached_fresh_translations: Number(ftRow?.n || 0),
            qa_submissions_total: Number(qaRow?.n || 0),
          }),
          request
        );
      }

      if (request.method === "GET" && path === "/api/plans") {
        return withCors(Response.json({ plans: PLANS, stripe: stripeStatus(env) }), request);
      }

      // Auth routes
      if (request.method === "POST" && path === "/api/auth/magic-link") {
        return withCors(await handleMagicLinkRequest(request, env), request);
      }
      if (request.method === "GET" && path === "/api/auth/verify") {
        return await handleMagicVerify(request, env);
      }
      if (request.method === "POST" && path === "/api/auth/logout") {
        return withCors(await handleLogout(request, env), request);
      }

      const user = await getSessionUser(request, env);

      if (request.method === "GET" && path === "/api/auth/me") {
        return withCors(Response.json({ user }), request);
      }

      // Core Ask endpoint
      if (request.method === "POST" && path === "/api/ask") {
        return withCors(await handleAsk(request, env, user), request);
      }

      // Billing (Stripe TEST MODE only)
      if (request.method === "POST" && path === "/api/billing/checkout") {
        return withCors(await handleCheckout(request, env, user), request);
      }
      if (request.method === "POST" && path === "/api/billing/demo-upgrade") {
        return withCors(await handleDemoUpgrade(request, env, user), request);
      }
      if (request.method === "POST" && path === "/api/billing/portal") {
        return withCors(await handlePortal(request, env, user), request);
      }
      if (request.method === "POST" && path === "/api/billing/webhook") {
        return await handleStripeWebhook(request, env);
      }

      // Moderation & Published Passage Q&As
      if (request.method === "GET" && path === "/api/passage-qas") {
        return withCors(await handlePassageQAs(request, env), request);
      }
      if (request.method === "GET" && path === "/api/admin/queue") {
        return withCors(await handleAdminQueue(request, env, user), request);
      }
      if (request.method === "POST" && path === "/api/admin/review") {
        return withCors(await handleAdminReview(request, env, user), request);
      }

      return withCors(Response.json({ error: "Not found" }, { status: 404 }), request);
    } catch (e) {
      console.error("Worker error:", e && e.stack ? e.stack : String(e));
      return withCors(
        Response.json({ error: "Internal error", detail: String(e?.message || e).slice(0, 200) }, { status: 500 }),
        request
      );
    }
  },
};
