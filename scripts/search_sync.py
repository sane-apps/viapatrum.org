#!/usr/bin/env python3
"""Semantic search sync for viapatrum.org (owner 2026-10-03: "semantic search is a must").

  python3 scripts/search_sync.py export   # dist/data/search shards -> outputs/search-docs/*.md + meta.json
  python3 scripts/search_sync.py upload   # embed new/changed chunks into Vectorize, delete removed

Backend: Cloudflare Vectorize index "viapatrum-search" (1024-d, cosine) with
local Qwen3-Embedding-0.6B documents checked against the existing Workers AI index. functions/api/search.js
embeds the query with the same model, takes the nearest chunks, reranks them with
@cf/baai/bge-reranker-base and returns one result per passage. (AI Search would
replace this backend later without changing /api/search.)

One markdown document per live passage (work section or topic excerpt), split
into ~1,600-character chunks with 200 characters of overlap. Vector metadata
holds the document key and the chunk text (for reranking and snippets).
outputs/search-docs/.uploaded.json records the sha and vector ids per key, so
each run sends only what changed.
"""
from __future__ import annotations

import fcntl
import hashlib
import math
import tempfile
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "outputs" / "search-docs"
ACCOUNT = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "2c267ab06352ba2522114c3081a8c5fa")
INDEX = os.environ.get("VP_SEARCH_INDEX", "viapatrum-search")
DIMS = 1024
CF = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
CHUNK, OVERLAP = 1600, 200


def key_for(item: dict) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", f"{item['kind']}__{item['id']}")[:180] + ".md"


def writer_dates():
    """name -> (sort year or None, display dates), from the site's own author
    dates (data/author-dates.json via build_site), so /api/ask can order quotes
    by date. Meta only: nothing is re-embedded. Without PyYAML (build_site
    needs it) the fields are simply left out."""
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_site as B  # noqa: E402
    except Exception as e:  # pragma: no cover - only without the build venv
        print(f"writer dates skipped: {e}", file=sys.stderr)
        return lambda _name: (None, "")
    cache: dict[str, tuple] = {}

    def look(name: str):
        if name not in cache:
            y = B.author_sort_year(name) if name else 9999
            cache[name] = (None if y == 9999 else y, B.author_dates_display(name) if name else "")
        return cache[name]
    return look


def export() -> int:
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_site as B  # noqa: E402
    idx = B.load_search_docs(ROOT / "dist" / "data")
    DOCS.mkdir(parents=True, exist_ok=True)
    meta, keep = {}, set()
    dates_for = writer_dates()
    for it in idx:
        text = (it.get("text") or "").strip()
        if not text:
            continue
        key = key_for(it)
        if key in keep:
            raise ValueError(f"Duplicate search key: {key}")
        keep.add(key)
        body = f"# {it.get('title', '')}\n\nWriter: {it.get('author', '')}\n\n{text}\n"
        path = DOCS / key
        if not path.exists() or path.read_text(encoding="utf-8") != body:
            path.write_text(body, encoding="utf-8")
        meta[key] = {"title": it.get("title", ""), "author": it.get("author", ""), "href": it.get("href", ""),
                     "kind": it.get("kind", "")}
        year, dates = dates_for(it.get("author", ""))
        if year is not None:
            meta[key]["year"] = year
        if dates:
            meta[key]["dates"] = dates
    if not keep:
        raise ValueError("Refusing empty export")
    for old in DOCS.glob("*.md"):
        if old.name not in keep:
            old.unlink()
    (DOCS / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"exported {len(meta)} documents")
    return 0


def chunks(body: str) -> list[str]:
    head, _, text = body.partition("\n\n")
    writer, _, text = text.partition("\n\n")
    prefix = f"{head.lstrip('# ')} ({writer.replace('Writer: ', '')}): "
    text = re.sub(r"\s+", " ", text).strip()
    out, i = [], 0
    while i < len(text):
        end = min(len(text), i + CHUNK)
        if end < len(text):
            cut = text.rfind(". ", i + CHUNK // 2, end)
            end = cut + 1 if cut > 0 else end
        out.append(prefix + text[i:end].strip())
        if end >= len(text):
            break
        i = max(end - OVERLAP, i + 1)
    return out or [prefix]


def _spend_gate(caller: str, usd: float) -> None:
    """spend_guard pre-call reservation (translations repo); raises when refused, fails closed."""
    import sys as _sys
    from pathlib import Path as _Path
    _p = str(_Path.home() / "SaneApps/clients/translations/scripts")
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
    try:
        import spend_guard
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"spend guard refused ({caller}): guard unavailable: {type(e).__name__}: {e}")
    spend_guard.gate(caller, usd)


def _req(method: str, url: str, token: str, data: bytes | None = None, ctype: str = "application/json") -> dict:
    if "/ai/run/" in url:  # Workers AI (embeddings): gated; Vectorize and R2 calls are not inference
        _spend_gate("search_sync.ai", 0.001)
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": ctype})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"{e.code}: {e.read()[:300]!r}") from e
    return {}


def _api(token, suffix="", data=None):
    path = f"{CF}/vectorize/v2/indexes/{INDEX}" + suffix
    if data is None:
        envelope = _req("GET", path, token)
    elif isinstance(data, bytes):
        envelope = _req("POST", path, token, data, "application/x-ndjson")
    else:
        envelope = _req("POST", path, token, json.dumps(data).encode())
    if envelope.get("success") is not True or envelope.get("result") is None:
        raise RuntimeError(f"Vectorize rejected {suffix or 'index check'}")
    return envelope["result"]


def _id(key, n):
    return hashlib.sha1(key.encode()).hexdigest()[:24] + f"-{n}"


def _groups(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _get(token, ids):
    found = {}
    for group in _groups(list(ids), 20):
        rows = _api(token, "/get_by_ids", {"ids": group})
        for row in rows:
            if row["id"] not in group or row["id"] in found:
                raise RuntimeError("Unexpected id in Vectorize response")
            found[row["id"]] = row
    return found


def _valid(v):
    return (isinstance(v, list) and len(v) == DIMS
            and all(type(x) in (float, int) and math.isfinite(x) for x in v)
            and 0 < sum(x*x for x in v) < math.inf)


def _cos(v, w):
    return sum(a*b for a, b in zip(v, w)) / math.sqrt(sum(a*a for a in v) * sum(b*b for b in w))


def _local(texts):
    # Same document model, without a query prefix. Shared router tries the
    # dedicated CPU service first, then its local fallback. Never add spend.
    scripts = str(Path.home() / "SaneApps/clients/translations/scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import plan_calls
    if plan_calls.LOCAL_EMBED_MODEL != "qwen3-embedding:0.6b":
        raise RuntimeError("Unexpected local document model")
    return plan_calls.embed_local(texts, timeout=12)


def _vectors(texts):
    vectors = []
    for group in _groups(texts, 3):
        vs = _local(group)
        if len(vs) != len(group) or not all(map(_valid, vs)):
            raise RuntimeError("Incomplete or invalid document embeddings")
        vectors.extend(vs)
    return vectors


def _controls(token, references):
    # Sample across the unchanged library. A dimension check alone cannot
    # detect the wrong model, a query prefix or permuted batch results.
    if len(references) < 6:
        raise RuntimeError("Too few unchanged search controls")
    sample = [references[i * len(references) // 6] for i in range(6)]
    actual = _get(token, [r[0] for r in sample])
    controls = []
    for vid, meta in sample:
        row = actual.get(vid, {})
        if row.get("metadata") != meta or not _valid(row.get("values")):
            raise RuntimeError(f"Search control missing or changed: {vid}")
        controls.append(row["values"])
    local = _vectors([meta["t"] for _, meta in sample])
    scores = []
    for i, v in enumerate(local):
        sims = [_cos(v, w) for w in controls]
        if sims[i] < .99 or sims[i] < max(sims):
            raise RuntimeError("Local model incompatible with live document embeddings")
        scores.append(sims[i])
    print(f"Search controls {len(scores)}/{len(sample)}, minimum cosine {min(scores):.5f}", flush=True)


def _wait(token, expected, *, removed=False):
    # The mutation id acknowledges an asynchronous write, not its visibility.
    missing = dict(expected)
    for delay in (0, 2, 4, 8, 16, 24, 32):
        if delay:
            time.sleep(delay)
        found = _get(token, missing)
        for vid in list(missing):
            row = found.get(vid)
            if removed:
                if row is None:
                    missing.pop(vid)
            elif (row and row.get("metadata") == missing[vid]["metadata"]
                  and _valid(row.get("values"))
                  and _cos(row["values"], missing[vid]["values"]) >= .99998):
                missing.pop(vid)
        if not missing:
            return
    raise RuntimeError(f"Search changes pending for {len(missing)} vectors, will reconcile next run")


def _plan(state):
    docs = sorted(DOCS.glob("*.md"))
    meta = (DOCS / "meta.json").read_bytes()
    if (not docs or set(json.loads(meta)) != {p.name for p in docs}
            or meta != (ROOT / "dist/data/search-meta.json").read_bytes()
            or (DOCS / ".exporting").exists()):
        raise RuntimeError("Incomplete or mismatched search export")
    current, pending, references = {}, {}, []
    for path in docs:
        if path.is_symlink():
            raise RuntimeError("Unsafe document path")
        body = path.read_text(encoding="utf-8")
        key, parts = path.name, chunks(body)
        ids = [_id(key, i) for i in range(len(parts))]
        record = {"sha": hashlib.sha256(body.encode()).hexdigest(), "ids": ids}
        current[key] = record
        # A previous partial batch can have the right SHA but only the last ids.
        if record == state.get(key):
            if len(parts[0]) <= 2000:
                references.append((ids[0], {"k": key, "t": parts[0]}))
            continue
        for vid, text in zip(ids, parts):
            if len(text) > 3000:
                raise RuntimeError("Cannot verify truncated chunk")
            pending[vid] = {"k": key, "t": text}

    prior = {}
    for key, record in state.items():
        for vid in record["ids"]:
            if not re.fullmatch(_id(key, 0)[:-1] + r"[0-9]+", vid) or vid in prior:
                raise RuntimeError("Invalid search ledger id")
            prior[vid] = key
    for record in current.values():
        for vid in record["ids"]:
            prior.pop(vid, None)
    return current, pending, prior, references


def _publish(token, pending, stale, references):
    if INDEX != "viapatrum-search":
        raise RuntimeError("Refusing to mix another index with the production search ledger")
    config = _api(token)["config"]
    if config["dimensions"] != DIMS or config["metric"] != "cosine":
        raise RuntimeError("Wrong production index configuration")
    # If a previous write lost its reply, compare the actual vectors before
    # accepting metadata alone. The journal contains ids, never document text.
    journal = DOCS / ".unverified.json"
    old = journal.read_bytes() if journal.exists() else None
    uncertain = set(json.loads(old)) if old else set()
    sent = reused = 0
    calibrated = False
    for group in _groups(list(pending), 60):
        remote = _get(token, group)
        missing = []
        for vid in group:
            row = remote.get(vid, {})
            if row and row.get("metadata", {}).get("k") != pending[vid]["k"]:
                raise RuntimeError("Search id belongs to another work")
            if vid not in uncertain and row.get("metadata") == pending[vid] and _valid(row.get("values")):
                reused += 1
            else:
                missing.append(vid)
        if not missing:
            continue
        if not calibrated:
            _controls(token, references)
            calibrated = True
        vectors = _vectors([pending[vid]["t"] for vid in missing])
        writes = {vid: {"id": vid, "values": v, "metadata": pending[vid]}
                  for vid, v in zip(missing, vectors)}
        for vid in uncertain.intersection(missing):
            row = remote.get(vid, {})
            if (row.get("metadata") == pending[vid] and _valid(row.get("values"))
                    and _cos(row["values"], writes[vid]["values"]) >= .99998):
                writes.pop(vid)
                reused += 1
        uncertain.difference_update(missing)
        if not writes:
            continue
        _commit_ledger(journal, old, sorted(uncertain.union(writes)))
        old = journal.read_bytes()
        result = _api(token, "/upsert", b"".join((json.dumps(v) + "\n").encode() for v in writes.values()))
        if not result.get("mutationId"):
            raise RuntimeError("No upsert mutation receipt")
        _wait(token, writes)
        _commit_ledger(journal, old, sorted(uncertain))
        old = journal.read_bytes()
        sent += len(writes)
        print(f"Search vectors verified {sent + reused}/{len(pending)}", flush=True)

    # Never delete ids used by the new edition. Only obsolete tail chunks
    # and withdrawn passages can reach here, after replacement verification.
    for group in _groups(list(stale), 100):
        rows = _get(token, group)
        if not rows:
            continue
        if any(row["metadata"]["k"] != stale[vid] for vid, row in rows.items()):
            raise RuntimeError("Unexpected owner of obsolete vector")
        result = _api(token, "/delete_by_ids", {"ids": list(rows)})
        if not result.get("mutationId"):
            raise RuntimeError("No delete mutation receipt")
        _wait(token, rows, removed=True)
    print(f"Search verified {sent} writes, {reused} reused, {len(stale)} retired")


def _commit_ledger(path, before, current):
    fd, tmp = tempfile.mkstemp(prefix=".search-", dir=DOCS)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(current, f)
            f.flush()
            os.fsync(f.fileno())
        if path.is_symlink() or (path.read_bytes() if path.exists() else None) != before:
            raise RuntimeError("Search ledger changed during upload")
        os.replace(tmp, path)
        d = os.open(DOCS, os.O_RDONLY)
        try:
            os.fsync(d)
        finally:
            os.close(d)
    finally:
        Path(tmp).unlink(missing_ok=True)


def upload() -> int:
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    if not token:
        print("no CLOUDFLARE_API_TOKEN", file=sys.stderr)
        return 2
    path = DOCS / ".uploaded.json"
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("Existing production search ledger required")
    before = path.read_bytes()
    current, pending, stale, references = _plan(json.loads(before))
    print(f"Search {len(pending)} changed or incomplete, {len(stale)} retired vectors", flush=True)
    if pending or stale:
        _publish(token, pending, stale, references)
        _commit_ledger(path, before, current)
        (DOCS / ".unverified.json").unlink(missing_ok=True)
    print(f"Search up to date for {len(current)} documents")
    return 0


def main(cmd):
    if cmd not in ("export", "upload"):
        print(__doc__)
        return 2
    DOCS.mkdir(parents=True, exist_ok=True)
    with (DOCS / ".sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if cmd == "upload":
            return upload()
        flag = DOCS / ".exporting"
        flag.touch()
        rc = export()
        if rc == 0:
            flag.unlink()
        return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
