/**
 * /api/library/admin?action=... : upload tool for scripts/library_sync.py.
 * Big files go up in parts (R2 multipart), so a 2 GB audiobook bundle needs
 * no S3 keys.
 *   GET  list&prefix=   GET head&key=   PUT put&key=
 *   POST compose&key=&upload=&n= {pieces,bytes,sha256}
 *   POST create&key=    PUT part&key=&upload=&n=   POST complete&key=&upload= {parts}
 *   POST abort&key=&upload=   DELETE delete&key=
 *
 * Auth (2026-10-23): header x-admin-token must equal the Pages secret
 * LIBRARY_ADMIN_TOKEN (compared in constant time). Until that secret is set,
 * the older check stays: header x-cf-token is a Cloudflare API token that can
 * read this Pages project, checked with Cloudflare and cached briefly. That
 * older check also passes read-only tokens, so set the secret and it stops.
 */
const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });

const PROJECT = "https://api.cloudflare.com/client/v4/accounts/2c267ab06352ba2522114c3081a8c5fa/pages/projects/fathers-site";
const trusted = new Map(); // sha256(token) -> expiry ms
const enc = new TextEncoder();

/** Constant-time compare of two strings (equal length first). */
export function sameToken(a, b) {
  const x = enc.encode(String(a || ""));
  const y = enc.encode(String(b || ""));
  if (!x.length || x.length !== y.length) return false;
  if (crypto.subtle && typeof crypto.subtle.timingSafeEqual === "function") return crypto.subtle.timingSafeEqual(x, y);
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x[i] ^ y[i];
  return diff === 0;
}

async function cfTokenAllowed(token) {
  if (!/^[A-Za-z0-9_-]{30,200}$/.test(token)) return false;
  const h = [...new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(token)))]
    .map((b) => b.toString(16).padStart(2, "0")).join("");
  if ((trusted.get(h) || 0) > Date.now()) return true;
  const r = await fetch(PROJECT, { headers: { authorization: `Bearer ${token}` } }).catch(() => null);
  if (!r || !r.ok) return false;
  trusted.set(h, Date.now() + 5 * 60 * 1000);
  return true;
}

export async function allowed(env, request) {
  const secret = String((env && env.LIBRARY_ADMIN_TOKEN) || "");
  if (secret) return secret.length >= 32 && sameToken(request.headers.get("x-admin-token") || "", secret);
  return cfTokenAllowed(request.headers.get("x-cf-token") || "");
}

// backup/: private archive copies (audiobook masters too big for the REST
// API, 2026-10-14). functions/dl never serves this prefix.
const OK_KEY = /^(epub|pdf|word|audio|bundles|backup)\/[a-z0-9][a-z0-9._-]{0,180}\.(epub|pdf|zip|m4b)$/;
// list only walks the shelf and backup prefixes (never ask-log/).
const LIST_PREFIX = /^(epub|pdf|word|audio|bundles|backup)\/[a-z0-9._/-]{0,180}$/;
const TYPES = { epub: "application/epub+zip", pdf: "application/pdf", zip: "application/zip", m4b: "audio/mp4" };

// Build one verified ZIP part from books already stored in this bucket. The
// client sends ZIP headers and source ranges, never a URL or a destination
// for the bytes. An altered source must fail before the part reaches R2.
const partLimit = 8 * 1024 * 1024;
const bookKey = /^audio\/[a-z0-9][a-z0-9._-]{0,180}\.m4b$/;
const archiveKey = /^bundles\/via-patrum-audiobooks-[1-9][0-9]*-[a-z0-9-]+\.zip$/;

function multipartError(error) {
  if (/NoSuchUpload|specified multipart upload does not exist|specified upload does not exist/i.test(String(error)))
    return json({ error: "expired upload" }, 410);
  throw error;
}

// Each collection gets one small private lock record. Contenders must win
// an R2 conditional write before checking the target, even on separate hosts.
// Keep the free marker bounded to one object per collection. A lost Worker
// expires without letting an old handler release its successor's lock.
async function finishCollection(bucket, key, upload, parts, previousEtag) {
  if (typeof previousEtag !== "string" || !upload || !Array.isArray(parts) || !parts.length)
    return json({error: "missing collection precondition"}, 400);
  const guard = "_library_locks/" + key;
  const earlier = await bucket.head(guard);
  const busy = () => json({error: "collection is being finalized"}, 409);
  if (earlier && earlier.customMetadata?.state !== "free" &&
      !(Date.now() - new Date(earlier.uploaded).getTime() > 30 * 60 * 1000)) return busy();
  const claim = await bucket.put(guard, crypto.randomUUID(), {
    onlyIf: earlier ? {etagMatches: earlier.etag} : new Headers({"If-None-Match": "*"}),
    customMetadata: {state:"publishing"}
  });
  if (!claim) return busy();
  try {
    const current = await bucket.head(key);
    if ((current ? current.etag : "") !== previousEtag) return json({error:"archive changed"}, 409);
    const session = bucket.resumeMultipartUpload(key, upload);
    let o;
    try { o = await session.complete(parts.map(p => ({partNumber:p.n, etag:p.etag}))); }
    catch (error) { return multipartError(error); }
    return json({key, size:o.size});
  } finally {
    await bucket.put(guard, crypto.randomUUID(), {
      onlyIf: {etagMatches:claim.etag}, customMetadata:{state:"free"}
    });
  }
}

async function assemblePart(request, bucket, key, upload, n) {
  if (!archiveKey.test(key) || !upload || !Number.isInteger(n) || n < 1 || n > 10000)
    return json({ error: "bad target" }, 400);
  const size = Number(request.headers.get("content-length"));
  if (!Number.isSafeInteger(size) || size <= 0 || size > 128 * 1024)
    return json({ error: "bad recipe length" }, 400);
  let plan;
  try { plan = await request.json(); }
  catch { return json({ error: "bad recipe" }, 400); }
  if (!Array.isArray(plan?.pieces) || !plan.pieces.length || plan.pieces.length > 81 ||
      !/^[a-f0-9]{64}$/.test(plan.sha256) || !Number.isSafeInteger(plan.bytes) ||
      plan.bytes <= 0 || plan.bytes > partLimit)
    return json({ error: "bad part" }, 400);
  let length = 0, objects = 0;
  const entries = [];
  for (const p of plan.pieces) {
    if (typeof p?.literal === "string") {
      let bytes;
      try { bytes = Uint8Array.from(atob(p.literal), ch => ch.charCodeAt(0)); }
      catch { return json({ error: "bad header" }, 400); }
      entries.push(bytes);
      length += bytes.length;
    } else if (typeof p?.key === "string" && bookKey.test(p.key) &&
               Number.isSafeInteger(p.start) && p.start >= 0 && Number.isSafeInteger(p.length) &&
               p.length > 0 && p.length <= partLimit && Number.isSafeInteger(p.start + p.length)) {
      entries.push(p);
      length += p.length;
      objects++;
    } else return json({ error: "bad book range" }, 400);
  }
  if (length !== plan.bytes || objects > 40) return json({ error: "length mismatch" }, 400);
  const bytes = new Uint8Array(length);
  let at = 0;
  for (const entry of entries) {
    let source = entry;
    if (!(entry instanceof Uint8Array)) {
      const o = await bucket.get(entry.key, { range: { offset: entry.start, length: entry.length } });
      if (!o?.body) return json({ error: "missing source" }, 409);
      source = new Uint8Array(await o.arrayBuffer());
      if (source.length !== entry.length) return json({ error: "short source" }, 409);
    }
    bytes.set(source, at);
    at += source.length;
  }
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const digest = Array.from(hash, octet => octet.toString(16).padStart(2, "0")).join("");
  if (digest !== plan.sha256) return json({ error: "source changed" }, 409);
  const multi = bucket.resumeMultipartUpload(key, upload);
  let part;
  try { part = await multi.uploadPart(n, bytes); }
  catch (error) { return multipartError(error); }
  return json({ n: part.partNumber, etag: part.etag, sha256: digest });
}

export async function onRequest({ request, env }) {
  if (!(await allowed(env, request))) return json({ error: "forbidden" }, 403);
  if (!env.LIBRARY) return json({ error: "no R2 binding" }, 503);
  const u = new URL(request.url);
  const action = u.searchParams.get("action");
  const key = u.searchParams.get("key") || "";
  if (action === "list") {
    const prefix = u.searchParams.get("prefix") || "";
    if (!LIST_PREFIX.test(prefix)) return json({ error: "bad prefix" }, 400);
    const out = [];
    let cursor;
    for (let i = 0; i < 50; i++) {
      const page = await env.LIBRARY.list({ prefix, cursor, include: ["customMetadata"] });
      for (const o of page.objects) out.push({ key: o.key, size: o.size, etag: o.etag, sha256: (o.customMetadata || {}).sha256 || "" });
      if (!page.truncated) break;
      cursor = page.cursor;
    }
    return json({ objects: out });
  }
  if (!OK_KEY.test(key)) return json({ error: "bad key" }, 400);
  const meta = {
    httpMetadata: { contentType: TYPES[key.split(".").pop()] },
    customMetadata: { filename: request.headers.get("x-filename") || key.split("/").pop(), sha256: request.headers.get("x-sha256") || "" },
  };
  if (action === "head") {
    const o = await env.LIBRARY.head(key);
    return json(o ? { key, size: o.size, etag: o.etag, sha256: (o.customMetadata || {}).sha256 || "" } : { key, missing: true });
  }
  if (action === "put" && request.method === "PUT") {
    const o = await env.LIBRARY.put(key, request.body, meta);
    return json({ key, size: o.size });
  }
  if (action === "create" && request.method === "POST") {
    const m = await env.LIBRARY.createMultipartUpload(key, meta);
    return json({ key, upload: m.uploadId });
  }
  const upload = u.searchParams.get("upload") || "";
  if (action === "compose" && request.method === "POST") {
    return assemblePart(request, env.LIBRARY, key, upload, Number(u.searchParams.get("n")));
  }
  if (action === "part" && request.method === "PUT") {
    const m = env.LIBRARY.resumeMultipartUpload(key, upload);
    const part = await m.uploadPart(Number(u.searchParams.get("n")), request.body);
    return json({ n: part.partNumber, etag: part.etag });
  }
  if (action === "complete" && request.method === "POST") {
    const { parts, previousEtag } = await request.json();
    if (archiveKey.test(key)) return finishCollection(env.LIBRARY, key, upload, parts, previousEtag);
    if (previousEtag !== undefined) return json({ error: "bad expected version" }, 400);
    const m = env.LIBRARY.resumeMultipartUpload(key, upload);
    let o;
    try { o = await m.complete(parts.map((p) => ({ partNumber: p.n, etag: p.etag }))); }
    catch (error) { return multipartError(error); }
    return json({ key, size: o.size });
  }
  if (action === "abort" && request.method === "POST") {
    await env.LIBRARY.resumeMultipartUpload(key, upload).abort();
    return json({ key, aborted: true });
  }
  if (action === "delete" && request.method === "DELETE") {
    await env.LIBRARY.delete(key);
    return json({ key, deleted: true });
  }
  return json({ error: "unknown action" }, 400);
}
