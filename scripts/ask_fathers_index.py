#!/usr/bin/env python3
"""
Embed and index Via Patrum translations + untranslated original-language
Church Fathers corpora (Greek, Latin, Syriac) into Cloudflare Vectorize
(viapatrum-ask-fathers) using AWS Bedrock cohere.embed-multilingual-v3.
Bedrock Activate credits only. Logs exact token count and USD cost.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEARCH_DOCS = ROOT / "outputs" / "search-docs"
BOOKS_DIR = Path.home() / "SaneApps" / "clients" / "translations" / "books"
OUT_DIR = Path.home() / "SaneApps" / "outputs" / "viapatrum-ask-index"
OUT_DIR.mkdir(parents=True, exist_ok=True)
CHECKPOINT_FILE = OUT_DIR / "checkpoint.jsonl"
MANIFEST_FILE = OUT_DIR / "manifest.json"

ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "2c267ab06352ba2522114c3081a8c5fa")
CF_TOKEN = os.environ["CLOUDFLARE_API_TOKEN"]
BEDROCK_TOKEN = os.environ["AWS_BEARER_TOKEN_BEDROCK"]
INDEX_NAME = os.environ.get("VP_ASK_INDEX", "viapatrum-ask-fathers")
BEDROCK_URL = "https://bedrock-runtime.us-east-1.amazonaws.com/model/cohere.embed-multilingual-v3/invoke"
CF_UPSERT_URL = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/vectorize/v2/indexes/{INDEX_NAME}/upsert"

PRICE_PER_1M_TOKENS = 0.10
BATCH_SIZE = 64
UPSERT_BATCH = 500
MAX_WORKERS = 2
SKIP_DIR_PATTERNS = ("septuagint", "old-testament", "new-testament", "josephus")
MAX_CHUNKS_PER_UNTRANS_WORK = 250

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
COL_RE = re.compile(r"\[col\.\s*(\d+[a-z]?)\]", re.I)
PG_PL_RE = re.compile(r"\b(PG|PL)\s*(\d+)\b")

def approx_tokens(text: str) -> int:
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    non_ascii = len(text) - ascii_chars
    return min(512, max(1, int(ascii_chars / 3.8 + non_ascii / 2.2)))

def parse_frontmatter(raw: str) -> tuple[dict, str]:
    m = FRONTMATTER_RE.match(raw)
    if not m:
        return {}, raw
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip().lower()] = v.strip().strip('"').strip("'")
    return fm, raw[m.end():]

def chunk_text(text: str, max_chars: int = 1200, overlap: int = 120) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < 60:
        return []
    if len(text) <= max_chars:
        return [text]
    out = []
    i = 0
    while i < len(text):
        end = min(len(text), i + max_chars)
        if end < len(text):
            cut = text.rfind(" ", i + int(max_chars * 0.6), end)
            if cut > i:
                end = cut
        piece = text[i:end].strip()
        if len(piece) >= 60:
            out.append(piece)
        if end >= len(text):
            break
        i = max(i + 1, end - overlap)
    return out

def chunk_id(key: str, idx: int) -> str:
    h = hashlib.sha1(f"{key}#{idx}".encode("utf-8")).hexdigest()[:24]
    return f"vp_{h}"

def detect_corpus_and_lang(dirname: str, filename: str, head: str, fm: dict) -> tuple[str, str, str]:
    hl = head.lower()
    fl = filename.lower()
    src = (fm.get("source") or "").lower()
    lic = fm.get("license") or ""
    if "syriac-corpus" in src or "syriac-corpus" in hl or "syriac" in fl:
        return "Digital Syriac Corpus", "syr", lic or "CC BY 4.0 (Digital Syriac Corpus)"
    if "first1kgreek" in src or "first1kgreek" in hl:
        return "First1KGreek (OpenGreekAndLatin)", "grc", lic or "CC BY-SA 4.0 (OpenGreekAndLatin)"
    if "csel-dev" in src or "csel-dev" in hl or "csel" in fl:
        return "CSEL (OpenGreekAndLatin)", "la", lic or "CC BY-SA 4.0 (OpenGreekAndLatin)"
    if "perseus" in src or "perseus" in hl:
        lang = "la" if "latin" in fl or "latin" in src else "grc"
        return "Perseus Digital Library", lang, lic or "CC BY-SA 4.0 (Perseus)"
    if "patrologia graeca" in hl or "pg " in hl or "pg-" in dirname.lower():
        return "Migne Patrologia Graeca", "grc", lic or "Public Domain (Migne PG)"
    if "patrologia latina" in hl or "pl " in hl or "pl-" in dirname.lower():
        return "Migne Patrologia Latina", "la", lic or "Public Domain (Migne PL)"
    if "greek" in fl:
        return "Other Greek Patristic Sources", "grc", lic or "Public Domain / Open"
    if "latin" in fl:
        return "Other Latin Patristic Sources", "la", lic or "Public Domain / Open"
    greek_c = sum(1 for c in head if 0x0370 <= ord(c) <= 0x03FF or 0x1F00 <= ord(c) <= 0x1FFF)
    syriac_c = sum(1 for c in head if 0x0700 <= ord(c) <= 0x074F)
    if syriac_c > 30:
        return "Digital Syriac Corpus", "syr", lic or "Public Domain / Open"
    if greek_c > 30:
        return "Other Greek Patristic Sources", "grc", lic or "Public Domain / Open"
    return "Other Latin Patristic Sources", "la", lic or "Public Domain / Open"

def iter_translation_chunks():
    meta = json.loads((SEARCH_DOCS / "meta.json").read_text(encoding="utf-8"))
    for key, info in meta.items():
        p = SEARCH_DOCS / key
        if not p.exists():
            continue
        raw = p.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()
        body_lines = [l for i, l in enumerate(lines) if not (i < 4 and (l.startswith("# ") or l.startswith("Writer:")))]
        body = "\n".join(body_lines).strip()
        title = str(info.get("title") or key)[:180]
        author = str(info.get("author") or "Early Christian Writer")[:120]
        href = str(info.get("href") or "")[:200]
        dates = str(info.get("dates") or "")[:40]
        section, work = title, title
        if " \u2014 " in title:
            work, section = title.split(" \u2014 ", 1)
        elif ": " in title:
            work, section = title.split(": ", 1)
        for ci, ch in enumerate(chunk_text(body, max_chars=1200, overlap=120)):
            yield {
                "id": chunk_id(f"tr/{key}", ci),
                "embed_text": f"{author} - {work} ({section}): {ch}"[:1400],
                "metadata": {
                    "corpus": "Via Patrum Translations",
                    "lang": "en",
                    "translated": True,
                    "author": author,
                    "work": work[:140],
                    "section": section[:140],
                    "migne": "",
                    "href": href,
                    "dates": dates,
                    "license": "Via Patrum Translation",
                    "text": ch[:1200],
                },
            }

def iter_original_chunks():
    for d in sorted(os.listdir(BOOKS_DIR)):
        p = BOOKS_DIR / d
        if not p.is_dir() or any(sp in d.lower() for sp in SKIP_DIR_PATTERNS):
            continue
        tdir, sdir = p / "translations", p / "sources"
        has_t = tdir.is_dir() and any(f.endswith((".md", ".txt", ".json", ".html")) for f in os.listdir(tdir))
        if has_t or not sdir.is_dir():
            continue
        md_files = sorted(f for f in os.listdir(sdir) if f.endswith(".md") and not f.startswith("."))
        if not md_files:
            continue
        work_chunks = 0
        for fname in md_files:
            if work_chunks >= MAX_CHUNKS_PER_UNTRANS_WORK:
                break
            raw = (sdir / fname).read_text(encoding="utf-8", errors="replace")
            fm, body = parse_frontmatter(raw)
            corpus, lang, lic = detect_corpus_and_lang(d, fname, raw[:2000], fm)
            title = fm.get("title") or fname.replace(".md", "")
            author = fm.get("author") or ""
            if not author:
                m_auth = re.search(r"^\*by ([^*\n]+)\*", body, re.M)
                if m_auth:
                    author = m_auth.group(1).strip()
                elif " - " in fname:
                    author = fname.split(" - ", 1)[0].strip()
                else:
                    author = d.replace("-", " ").title()
            dates = str(fm.get("date") or "")[:40]
            m_pg = PG_PL_RE.search(title + " " + body[:500])
            pg_vol = f"{m_pg.group(1)} {m_pg.group(2)}" if m_pg else ""
            cur_sec, cur_buf, sections = "Opening", [], []
            for line in body.splitlines():
                if line.startswith("# ") or line.startswith("*Text:") or line.startswith("*Printed edition:") or line.startswith("*by "):
                    continue
                if line.startswith("## ") or line.startswith("### "):
                    if cur_buf:
                        sections.append((cur_sec, "\n".join(cur_buf)))
                        cur_buf = []
                    cur_sec = line.lstrip("#").strip()[:120]
                else:
                    cur_buf.append(line)
            if cur_buf:
                sections.append((cur_sec, "\n".join(cur_buf)))
            for si, (sec_name, sec_text) in enumerate(sections):
                if work_chunks >= MAX_CHUNKS_PER_UNTRANS_WORK:
                    break
                for ci, ch in enumerate(chunk_text(sec_text, max_chars=1000, overlap=100)):
                    if work_chunks >= MAX_CHUNKS_PER_UNTRANS_WORK:
                        break
                    m_col = COL_RE.search(ch)
                    migne_ref = f"{pg_vol}, col. {m_col.group(1)}" if (pg_vol and m_col) else (pg_vol or (f"col. {m_col.group(1)}" if m_col else ""))
                    work_chunks += 1
                    yield {
                        "id": chunk_id(f"orig/{d}/{fname}/{si}", ci),
                        "embed_text": f"{author} - {title} ({sec_name}): {ch}"[:1200],
                        "metadata": {
                            "corpus": corpus,
                            "lang": lang,
                            "translated": False,
                            "author": author[:120],
                            "work": title[:140],
                            "section": sec_name[:140],
                            "migne": migne_ref[:60],
                            "href": "",
                            "dates": dates,
                            "license": lic[:80],
                            "text": ch[:1100],
                        },
                    }

def embed_batch(texts: list[str]) -> list[list[float]]:
    payload = json.dumps({"texts": texts, "input_type": "search_document", "truncate": "END"}).encode("utf-8")
    for attempt in range(7):
        req = urllib.request.Request(BEDROCK_URL, data=payload, headers={"Authorization": f"Bearer {BEDROCK_TOKEN}", "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.loads(resp.read().decode("utf-8"))["embeddings"]
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:200]
            if e.code in (429, 500, 502, 503, 504) and attempt < 6:
                time.sleep(min(20.0, 1.5 * (2 ** attempt)))
                continue
            raise RuntimeError(f"Bedrock embed HTTP {e.code}: {body}")
        except Exception:
            if attempt < 6:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise

def upsert_vectors(records: list[dict]) -> None:
    ndjson = "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records).encode("utf-8")
    for attempt in range(5):
        req = urllib.request.Request(CF_UPSERT_URL, data=ndjson, headers={"Authorization": f"Bearer {CF_TOKEN}", "Content-Type": "application/x-ndjson"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                out = json.loads(resp.read().decode("utf-8"))
                if not out.get("success"):
                    raise RuntimeError(f"CF upsert failed: {out}")
                return
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise RuntimeError(f"CF upsert HTTP {e.code}: {body}")

def main():
    t0 = time.time()
    done_ids = set()
    if CHECKPOINT_FILE.exists():
        done_ids = {l.strip() for l in CHECKPOINT_FILE.read_text().splitlines() if l.strip()}
    print(f"Loaded {len(done_ids)} already-indexed chunk IDs", flush=True)
    all_items, corpus_stats = [], {}
    for gen in (iter_translation_chunks, iter_original_chunks):
        for item in gen():
            c = item["metadata"]["corpus"]
            st = corpus_stats.setdefault(c, {"chunks": 0, "tokens": 0, "lang": item["metadata"]["lang"], "license": item["metadata"]["license"], "works": set()})
            st["chunks"] += 1
            st["works"].add(item["metadata"]["work"])
            if item["id"] not in done_ids:
                all_items.append(item)
    print(f"Total chunks to index this run: {len(all_items)} across {len(corpus_stats)} corpora", flush=True)
    for c, st in corpus_stats.items():
        print(f"  {c}: {st['chunks']} chunks, {len(st['works'])} works ({st['lang']}, {st['license']})", flush=True)
    # Round-robin interleave across corpora so all 8 corpora (translations + Greek/Latin/Syriac) are live quickly
    by_corpus = {}
    for it in all_items:
        by_corpus.setdefault(it["metadata"]["corpus"], []).append(it)
    interleaved = []
    queues = list(by_corpus.values())
    while queues:
        nxt = []
        for q in queues:
            interleaved.extend(q[:BATCH_SIZE])
            if len(q) > BATCH_SIZE:
                nxt.append(q[BATCH_SIZE:])
        queues = nxt
    batches = [interleaved[i:i + BATCH_SIZE] for i in range(0, len(interleaved), BATCH_SIZE)]
    total_tokens, indexed_now, pending_upsert = 0, 0, []
    ck_fp = open(CHECKPOINT_FILE, "a", encoding="utf-8")
    def run_batch(batch):
        texts = [x["embed_text"] for x in batch]
        toks = sum(approx_tokens(t) for t in texts)
        return batch, embed_batch(texts), toks
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = [ex.submit(run_batch, b) for b in batches]
        for fut in concurrent.futures.as_completed(futs):
            batch, vecs, toks = fut.result()
            total_tokens += toks
            for item, vec in zip(batch, vecs):
                corpus_stats[item["metadata"]["corpus"]]["tokens"] += approx_tokens(item["embed_text"])
                pending_upsert.append({"id": item["id"], "values": vec, "metadata": item["metadata"]})
            if len(pending_upsert) >= UPSERT_BATCH:
                upsert_vectors(pending_upsert)
                for r in pending_upsert:
                    ck_fp.write(r["id"] + "\n")
                ck_fp.flush()
                indexed_now += len(pending_upsert)
                pending_upsert = []
                cost = (total_tokens / 1_000_000) * PRICE_PER_1M_TOKENS
                print(f"[{time.time()-t0:.0f}s] Upserted {indexed_now}/{len(all_items)} | tokens={total_tokens:,} | cost=${cost:.4f}", flush=True)
    if pending_upsert:
        upsert_vectors(pending_upsert)
        for r in pending_upsert:
            ck_fp.write(r["id"] + "\n")
        ck_fp.flush()
        indexed_now += len(pending_upsert)
    ck_fp.close()
    total_cost = (total_tokens / 1_000_000) * PRICE_PER_1M_TOKENS
    manifest = {
        "index_name": INDEX_NAME,
        "embed_model": "cohere.embed-multilingual-v3",
        "dimensions": 1024,
        "indexed_this_run": indexed_now,
        "total_indexed": len(done_ids) + indexed_now,
        "estimated_tokens_this_run": total_tokens,
        "estimated_cost_usd_this_run": round(total_cost, 4),
        "elapsed_seconds": round(time.time() - t0, 1),
        "corpora": {
            c: {"chunks": st["chunks"], "works": len(st["works"]), "tokens": st["tokens"], "cost_usd": round((st["tokens"] / 1_000_000) * PRICE_PER_1M_TOKENS, 4), "lang": st["lang"], "license": st["license"]}
            for c, st in corpus_stats.items()
        },
    }
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("DONE!", json.dumps(manifest, indent=2), flush=True)

if __name__ == "__main__":
    main()
