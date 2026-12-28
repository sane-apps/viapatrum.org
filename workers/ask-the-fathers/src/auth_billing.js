// Accounts (email magic-link), question quotas, and Stripe TEST MODE billing.
// Never uses live Stripe keys — hard runtime guard enforces sk_test_ only.

export const PLANS = {
  free:    { id: "free",    name: "Free",    priceUsd: 0,  questions: 10,   desc: "10 starter questions with full primary-source citations" },
  reader:  { id: "reader",  name: "Reader",  priceUsd: 5,  questions: 200,  desc: "200 questions/month across translated & original-language Fathers" },
  scholar: { id: "scholar", name: "Scholar", priceUsd: 20, questions: 500,  desc: "500 questions/month + priority fresh Greek/Latin/Syriac translations" },
  patron:  { id: "patron",  name: "Patron",  priceUsd: 35, questions: 1000, desc: "1,000 questions/month; helps grow the free public patristic library" },
  fellow:  { id: "fellow",  name: "Fellow",  priceUsd: 50, questions: 1500, desc: "1,500 questions/month for researchers, pastors, and teachers" },
};

const SESSION_COOKIE = "vp_ask_sess";
const SESSION_TTL_S = 30 * 86400;
const MAGIC_TTL_S = 15 * 60;

export async function sha256Hex(str) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function randomToken(bytes = 24) {
  const arr = new Uint8Array(bytes);
  crypto.getRandomValues(arr);
  return [...arr].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function getCookie(request, name) {
  const raw = request.headers.get("cookie") || "";
  for (const part of raw.split(";")) {
    const [k, ...rest] = part.trim().split("=");
    if (k === name) return decodeURIComponent(rest.join("="));
  }
  return "";
}

export function sessionCookieHeader(token, maxAge = SESSION_TTL_S) {
  return `${SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAge}`;
}

export async function getSessionUser(request, env) {
  const token = getCookie(request, SESSION_COOKIE);
  if (!token) return null;
  const hash = await sha256Hex(token);
  const now = Math.floor(Date.now() / 1000);
  const row = await env.DB.prepare(
    `SELECT u.id, u.email, u.plan, u.quota_limit, u.quota_used, u.period_start, u.stripe_customer_id, u.is_admin
     FROM sessions s JOIN users u ON s.user_id = u.id
     WHERE s.token_hash = ? AND s.expires_at > ?`
  )
    .bind(hash, now)
    .first();
  if (!row) return null;
  // Reset monthly quota for paid plans every 30 days
  if (row.plan !== "free" && now - Number(row.period_start) >= 30 * 86400) {
    await env.DB.prepare("UPDATE users SET quota_used = 0, period_start = ?, updated_at = ? WHERE id = ?")
      .bind(now, now, row.id)
      .run();
    row.quota_used = 0;
    row.period_start = now;
  }
  return row;
}

export async function upsertUserByEmail(db, email) {
  const clean = String(email || "").trim().toLowerCase();
  const now = Math.floor(Date.now() / 1000);
  let user = await db.prepare("SELECT * FROM users WHERE email = ?").bind(clean).first();
  if (!user) {
    const id = "usr_" + randomToken(10);
    await db
      .prepare(
        `INSERT INTO users (id, email, plan, quota_limit, quota_used, period_start, is_admin, created_at, updated_at)
         VALUES (?, ?, 'free', 10, 0, ?, 0, ?, ?)`
      )
      .bind(id, clean, now, now, now)
      .run();
    user = await db.prepare("SELECT * FROM users WHERE id = ?").bind(id).first();
  }
  return user;
}

export async function handleMagicLinkRequest(request, env) {
  const body = await request.json().catch(() => ({}));
  const email = String(body.email || "").trim().toLowerCase();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    return Response.json({ error: "Please enter a valid email address." }, { status: 400 });
  }
  const rawToken = randomToken(24);
  const hash = await sha256Hex(rawToken);
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare("INSERT INTO magic_links (token_hash, email, expires_at) VALUES (?, ?, ?)")
    .bind(hash, email, now + MAGIC_TTL_S)
    .run();

  const origin = new URL(request.url).origin;
  const verifyUrl = `${origin}/api/auth/verify?token=${rawToken}`;

  let emailSent = false;
  if (env.RESEND_API_KEY) {
    try {
      const r = await fetch("https://api.resend.com/emails", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.RESEND_API_KEY}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          from: "Via Patrum <hi@saneapps.com>",
          to: [email],
          subject: "Your sign-in link for Ask the Church Fathers",
          html: `<p>Sign in to Via Patrum — Ask the Church Fathers:</p><p><a href="${verifyUrl}">Sign in to Via Patrum</a></p><p>This link expires in 15 minutes.</p>`,
        }),
      });
      emailSent = r.ok;
    } catch {
      emailSent = false;
    }
  }

  const out = {
    ok: true,
    emailSent,
    message: emailSent
      ? "Check your email for your sign-in link (valid 15 minutes)."
      : "Magic sign-in link generated.",
  };
  if (env.STAGING_MODE === "1") {
    out.demo_login_url = verifyUrl;
  }
  return Response.json(out);
}

export async function handleMagicVerify(request, env) {
  const url = new URL(request.url);
  const rawToken = url.searchParams.get("token") || "";
  if (!rawToken) return new Response("Missing token", { status: 400 });
  const hash = await sha256Hex(rawToken);
  const now = Math.floor(Date.now() / 1000);
  const row = await env.DB.prepare(
    "SELECT email, expires_at, used_at FROM magic_links WHERE token_hash = ?"
  )
    .bind(hash)
    .first();
  if (!row || row.used_at || Number(row.expires_at) < now) {
    return new Response("This sign-in link has expired or was already used.", { status: 400 });
  }
  await env.DB.prepare("UPDATE magic_links SET used_at = ? WHERE token_hash = ?").bind(now, hash).run();
  const user = await upsertUserByEmail(env.DB, row.email);
  const sessToken = randomToken(28);
  const sessHash = await sha256Hex(sessToken);
  await env.DB.prepare("INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)")
    .bind(sessHash, user.id, now + SESSION_TTL_S, now)
    .run();

  return new Response(null, {
    status: 302,
    headers: {
      Location: "/",
      "Set-Cookie": sessionCookieHeader(sessToken),
    },
  });
}

export async function handleLogout(request, env) {
  const token = getCookie(request, SESSION_COOKIE);
  if (token) {
    const hash = await sha256Hex(token);
    await env.DB.prepare("DELETE FROM sessions WHERE token_hash = ?").bind(hash).run();
  }
  return Response.json({ ok: true }, { headers: { "Set-Cookie": sessionCookieHeader("", 0) } });
}

export function stripeStatus(env) {
  const enabledFlag = String(env.STRIPE_ENABLED || "false").toLowerCase() === "true";
  const key = String(env.STRIPE_TEST_SECRET_KEY || "");
  if (key && !key.startsWith("sk_test_")) {
    return { active: false, mode: "blocked_non_test_key", reason: "Refusing non-test Stripe key; test mode only." };
  }
  if (enabledFlag && key.startsWith("sk_test_")) {
    return { active: true, mode: "stripe_test" };
  }
  return {
    active: false,
    mode: "stubbed_test_mode",
    needed: [
      "STRIPE_TEST_SECRET_KEY (sk_test_...)",
      "STRIPE_TEST_WEBHOOK_SECRET (whsec_...)",
      "STRIPE_ENABLED=true",
      "Test Price IDs: STRIPE_PRICE_READER, STRIPE_PRICE_SCHOLAR, STRIPE_PRICE_PATRON, STRIPE_PRICE_FELLOW",
    ],
  };
}

export async function handleCheckout(request, env, user) {
  if (!user) return Response.json({ error: "Sign in first to choose a plan." }, { status: 401 });
  const body = await request.json().catch(() => ({}));
  const planId = String(body.plan || "");
  const plan = PLANS[planId];
  if (!plan || plan.id === "free") {
    return Response.json({ error: "Invalid paid plan." }, { status: 400 });
  }

  const st = stripeStatus(env);
  const origin = new URL(request.url).origin;
  if (!st.active) {
    return Response.json({
      ok: true,
      stubbed: true,
      mode: st.mode,
      plan,
      demo_upgrade_endpoint: "/api/billing/demo-upgrade",
      message: "Stripe test mode is stubbed (no sk_test_ key configured yet). Use Demo Upgrade on staging to test the quota flow.",
      needed: st.needed,
    });
  }

  const priceEnvMap = {
    reader: env.STRIPE_PRICE_READER,
    scholar: env.STRIPE_PRICE_SCHOLAR,
    patron: env.STRIPE_PRICE_PATRON,
    fellow: env.STRIPE_PRICE_FELLOW,
  };
  const priceId = priceEnvMap[plan.id];
  if (!priceId) {
    return Response.json({ error: `Missing test Price ID for ${plan.id}` }, { status: 500 });
  }

  const params = new URLSearchParams({
    mode: "subscription",
    "line_items[0][price]": priceId,
    "line_items[0][quantity]": "1",
    customer_email: user.email,
    client_reference_id: user.id,
    "metadata[user_id]": user.id,
    "metadata[plan]": plan.id,
    success_url: `${origin}/?billing=success&plan=${plan.id}`,
    cancel_url: `${origin}/?billing=cancel`,
  });

  const res = await fetch("https://api.stripe.com/v1/checkout/sessions", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.STRIPE_TEST_SECRET_KEY}`,
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: params.toString(),
  });
  const data = await res.json();
  if (!res.ok) {
    return Response.json({ error: data.error?.message || "Stripe test checkout error" }, { status: 502 });
  }
  return Response.json({ ok: true, stubbed: false, mode: "stripe_test", checkout_url: data.url });
}

export async function handleDemoUpgrade(request, env, user) {
  if (env.STAGING_MODE !== "1") return Response.json({ error: "Not available in production" }, { status: 403 });
  if (!user) return Response.json({ error: "Sign in first" }, { status: 401 });
  const body = await request.json().catch(() => ({}));
  const plan = PLANS[String(body.plan || "")];
  if (!plan) return Response.json({ error: "Invalid plan" }, { status: 400 });
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare("UPDATE users SET plan = ?, quota_limit = ?, period_start = ?, updated_at = ? WHERE id = ?")
    .bind(plan.id, plan.questions, now, now, user.id)
    .run();
  return Response.json({ ok: true, stubbed: true, plan: plan.id, quota_limit: plan.questions });
}

export async function handlePortal(request, env, user) {
  if (!user) return Response.json({ error: "Sign in first" }, { status: 401 });
  const st = stripeStatus(env);
  if (!st.active || !user.stripe_customer_id) {
    return Response.json({
      ok: true,
      stubbed: true,
      mode: st.mode,
      message: "Stripe Customer Portal activates once Stripe test keys and a test customer are connected.",
    });
  }
  const origin = new URL(request.url).origin;
  const params = new URLSearchParams({
    customer: user.stripe_customer_id,
    return_url: origin + "/",
  });
  const res = await fetch("https://api.stripe.com/v1/billing_portal/sessions", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.STRIPE_TEST_SECRET_KEY}`,
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: params.toString(),
  });
  const data = await res.json();
  if (!res.ok) return Response.json({ error: data.error?.message || "Portal error" }, { status: 502 });
  return Response.json({ ok: true, stubbed: false, portal_url: data.url });
}

export async function handleStripeWebhook(request, env) {
  const st = stripeStatus(env);
  if (!st.active || !env.STRIPE_TEST_WEBHOOK_SECRET) {
    return Response.json({ ok: true, stubbed: true, ignored: true });
  }
  const sigHeader = request.headers.get("stripe-signature") || "";
  const rawBody = await request.text();
  const parts = Object.fromEntries(sigHeader.split(",").map((p) => p.split("=")));
  if (!parts.t || !parts.v1) return new Response("Invalid signature", { status: 400 });

  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(env.STRIPE_TEST_WEBHOOK_SECRET),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(`${parts.t}.${rawBody}`));
  const expected = [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
  if (expected !== parts.v1) return new Response("Bad signature", { status: 400 });

  const evt = JSON.parse(rawBody);
  const now = Math.floor(Date.now() / 1000);
  if (evt.type === "checkout.session.completed") {
    const sess = evt.data?.object || {};
    const userId = sess.metadata?.user_id || sess.client_reference_id;
    const planId = sess.metadata?.plan || "reader";
    const plan = PLANS[planId] || PLANS.reader;
    if (userId) {
      await env.DB.prepare(
        "UPDATE users SET plan = ?, quota_limit = ?, quota_used = 0, period_start = ?, stripe_customer_id = ?, stripe_subscription_id = ?, updated_at = ? WHERE id = ?"
      )
        .bind(plan.id, plan.questions, now, sess.customer || null, sess.subscription || null, now, userId)
        .run();
    }
  } else if (evt.type === "customer.subscription.deleted") {
    const sub = evt.data?.object || {};
    if (sub.customer) {
      await env.DB.prepare(
        "UPDATE users SET plan = 'free', quota_limit = 10, stripe_subscription_id = NULL, updated_at = ? WHERE stripe_customer_id = ?"
      )
        .bind(now, sub.customer)
        .run();
    }
  }
  return Response.json({ received: true });
}
