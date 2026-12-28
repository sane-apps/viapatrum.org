// Moderation queue & public approved Q&As per passage.
// Answers are NEVER published automatically; admin approval is required.

export function isAdminRequest(request, env, user) {
  if (user && Number(user.is_admin) === 1) return true;
  const auth = request.headers.get("authorization") || "";
  const token = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
  return Boolean(env.ADMIN_TOKEN && token && token === env.ADMIN_TOKEN);
}

export async function handlePassageQAs(request, env) {
  const url = new URL(request.url);
  const href = (url.searchParams.get("href") || "").trim();
  const limit = Math.min(30, Math.max(1, Number(url.searchParams.get("limit") || "12")));
  let rows;
  if (href) {
    const r = await env.DB.prepare(
      `SELECT id, question, answer_md, citations_json, passage_href, created_at, reviewed_at
       FROM qa_submissions
       WHERE status = 'approved' AND passage_href = ?
       ORDER BY reviewed_at DESC LIMIT ?`
    )
      .bind(href, limit)
      .all();
    rows = r.results || [];
  } else {
    const r = await env.DB.prepare(
      `SELECT id, question, answer_md, citations_json, passage_href, created_at, reviewed_at
       FROM qa_submissions
       WHERE status = 'approved'
       ORDER BY reviewed_at DESC LIMIT ?`
    )
      .bind(limit)
      .all();
    rows = r.results || [];
  }
  return Response.json({
    items: rows.map((r) => ({
      id: r.id,
      question: r.question,
      answer_md: r.answer_md,
      citations: JSON.parse(r.citations_json || "[]"),
      passage_href: r.passage_href || "",
      reviewed_at: r.reviewed_at,
    })),
  });
}

export async function handleAdminQueue(request, env, user) {
  if (!isAdminRequest(request, env, user)) {
    return Response.json({ error: "Admin authentication required." }, { status: 401 });
  }
  const url = new URL(request.url);
  const status = url.searchParams.get("status") || "pending";
  const r = await env.DB.prepare(
    `SELECT id, question, answer_md, citations_json, refused, passage_href, status, reviewer_note, model, cost_usd, created_at, reviewed_at
     FROM qa_submissions
     WHERE status = ?
     ORDER BY created_at DESC LIMIT 50`
  )
    .bind(status)
    .all();

  return Response.json({
    status,
    items: (r.results || []).map((row) => ({
      ...row,
      citations: JSON.parse(row.citations_json || "[]"),
    })),
  });
}

export async function handleAdminReview(request, env, user) {
  if (!isAdminRequest(request, env, user)) {
    return Response.json({ error: "Admin authentication required." }, { status: 401 });
  }
  const body = await request.json().catch(() => ({}));
  const id = String(body.id || "").trim();
  const action = String(body.action || "").trim();
  const note = String(body.reviewer_note || "").slice(0, 300);
  if (!id || !["approve", "reject"].includes(action)) {
    return Response.json({ error: "Provide id and action ('approve' or 'reject')." }, { status: 400 });
  }
  const newStatus = action === "approve" ? "approved" : "rejected";
  const now = Math.floor(Date.now() / 1000);
  const res = await env.DB.prepare(
    "UPDATE qa_submissions SET status = ?, reviewer_note = ?, reviewed_at = ? WHERE id = ?"
  )
    .bind(newStatus, note, now, id)
    .run();
  if (!res.meta?.changes) {
    return Response.json({ error: "Submission not found." }, { status: 404 });
  }
  return Response.json({ ok: true, id, status: newStatus, reviewed_at: now });
}
