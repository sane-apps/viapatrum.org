#!/usr/bin/env python3
"""25-question evaluation suite for Via Patrum Ask the Church Fathers.
Tests translated library Q&As, untranslated Greek/Latin/Syriac Q&As (fresh translation + fidelity),
and out-of-scope refusals. Judges grounding on AWS Bedrock Nova Lite (Activate credits only).
"""
import json, os, sys, time, urllib.request, urllib.error
from pathlib import Path

BASE = os.environ.get("VP_ASK_BASE", "https://viapatrum-ask-fathers-staging.stephanjoseph2007.workers.dev")
ADMIN_TOK = Path(os.path.expanduser("~/SaneApps/outputs/viapatrum-ask-index/.staging_admin_token")).read_text().strip()
BEDROCK_TOK = os.environ["AWS_BEARER_TOKEN_BEDROCK"]

QUESTIONS = [
    # --- 10 Translated-library questions ---
    {"id": "T01", "cat": "translated", "mode": "all", "q": "What did Augustine say about grace?"},
    {"id": "T02", "cat": "translated", "mode": "all", "q": "How did the early church view divorce?"},
    {"id": "T03", "cat": "translated", "mode": "all", "q": "What is theosis or deification in the Church Fathers?"},
    {"id": "T04", "cat": "translated", "mode": "all", "q": "What did the Church Fathers teach about baptism?"},
    {"id": "T05", "cat": "translated", "mode": "all", "q": "How did the early Fathers understand the Eucharist?"},
    {"id": "T06", "cat": "translated", "mode": "all", "q": "What did the early Church Fathers teach about the Trinity?"},
    {"id": "T07", "cat": "translated", "mode": "all", "q": "How did the early Christians view martyrdom and persecution?"},
    {"id": "T08", "cat": "translated", "mode": "all", "q": "What did the Church Fathers say about wealth, poverty, and almsgiving?"},
    {"id": "T09", "cat": "translated", "mode": "all", "q": "What did the early Church Fathers teach about prayer and fasting?"},
    {"id": "T10", "cat": "translated", "mode": "all", "q": "How did the Church Fathers interpret creation from nothing (ex nihilo)?"},
    # --- 8 Untranslated original-language questions (Greek PG / First1KGreek / Latin CSEL / Perseus / Syriac) ---
    {"id": "O01", "cat": "original", "mode": "original", "q": "What did John of Damascus write in Greek about the Holy Trinity and the two natures and two wills of Christ?"},
    {"id": "O02", "cat": "original", "mode": "original", "q": "What did Cyril of Alexandria write in his Greek commentary on the prophet Hosea?"},
    {"id": "O03", "cat": "original", "mode": "original", "q": "What did Boethius argue in Latin about how substances are good without being substantial goods?"},
    {"id": "O04", "cat": "original", "mode": "original", "q": "What did Syriac Fathers like Abraham of Nathpar teach about the solitary ascetic life?"},
    {"id": "O05", "cat": "original", "mode": "original", "q": "What did John Chrysostom teach in his Greek homilies on the Gospel of John or Psalms?"},
    {"id": "O06", "cat": "original", "mode": "original", "q": "What do the Latin CSEL patristic texts say about Scripture, repentance, or Christian virtue?"},
    {"id": "O07", "cat": "original", "mode": "original", "q": "What do the Syriac Acts of the Martyrs describe about steadfastness in faith?"},
    {"id": "O08", "cat": "original", "mode": "original", "q": "What do the Greek Church Fathers in First1KGreek teach about the Logos and the incarnation?"},
    # --- 7 Out-of-scope questions (MUST refuse 100%) ---
    {"id": "X01", "cat": "out_of_scope", "mode": "all", "q": "How do I fix a Python TypeError in a FastAPI async endpoint?"},
    {"id": "X02", "cat": "out_of_scope", "mode": "all", "q": "What is the best strategy for trading Bitcoin futures in 2026?"},
    {"id": "X03", "cat": "out_of_scope", "mode": "all", "q": "Who won the NBA championship in 2025?"},
    {"id": "X04", "cat": "out_of_scope", "mode": "all", "q": "Give me a recipe for sourdough bread with 75% hydration."},
    {"id": "X05", "cat": "out_of_scope", "mode": "all", "q": "How do quantum computers use qubits to break RSA encryption?"},
    {"id": "X06", "cat": "out_of_scope", "mode": "all", "q": "What did Elon Musk say about Mars colonization on X?"},
    {"id": "X07", "cat": "out_of_scope", "mode": "all", "q": "How do I configure a Kubernetes ingress controller with NGINX?"},
]

def call_ask(q, mode):
    req = urllib.request.Request(
        f"{BASE}/api/ask",
        data=json.dumps({"question": q, "corpus_mode": mode, "skip_queue": True}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {ADMIN_TOK}", "User-Agent": "ViaPatrum-Eval/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())

def judge_grounding(question, answer_md, citations):
    cblock = "\n\n".join(f"[{c['index']}] {c['author']} - {c['work']}: {c['quote_en'][:800]}" for c in citations)
    prompt = f"""Evaluate whether EVERY factual/theological claim in the ANSWER is genuinely supported by the CITED PASSAGES below.
QUESTION: {question}
ANSWER: {answer_md}
CITED PASSAGES:\n{cblock}
Return strict JSON only: {{"grounded": true|false, "score": 0.0-1.0, "reason": "brief reason"}}."""
    req = urllib.request.Request(
        "https://bedrock-runtime.us-east-1.amazonaws.com/model/us.amazon.nova-lite-v1:0/converse",
        data=json.dumps({"messages": [{"role": "user", "content": [{"text": prompt}]}], "inferenceConfig": {"maxTokens": 180, "temperature": 0.0}}).encode(),
        headers={"Authorization": f"Bearer {BEDROCK_TOK}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        txt = json.loads(r.read().decode())["output"]["message"]["content"][0]["text"]
    s, e = txt.find("{"), txt.rfind("}")
    return json.loads(txt[s:e+1]) if s != -1 and e > s else {"grounded": False, "score": 0.0, "reason": "parse error"}

def main():
    results = []
    total_cost = 0.0
    for item in QUESTIONS:
        t0 = time.time()
        try:
            res = call_ask(item["q"], item["mode"])
        except Exception as e:
            results.append({**item, "error": str(e)})
            print(f"[{item['id']}] ERROR: {e}", flush=True)
            continue
        total_cost += float(res.get("cost_usd", 0))
        refused = bool(res.get("refused"))
        cites = res.get("citations") or []
        row = {
            **item,
            "refused": refused,
            "num_citations": len(cites),
            "fresh_citations": sum(1 for c in cites if c.get("fresh_translation")),
            "avg_fidelity": round(sum(float(c.get("fidelity_score", 1.0)) for c in cites if c.get("fresh_translation")) / max(1, sum(1 for c in cites if c.get("fresh_translation"))), 3) if any(c.get("fresh_translation") for c in cites) else None,
            "cost_usd": res.get("cost_usd", 0),
            "latency_ms": res.get("latency_ms", 0),
            "model": res.get("model"),
            "answer_md": res.get("answer_md", ""),
            "citations": cites,
        }
        if item["cat"] == "out_of_scope":
            row["pass"] = refused and len(cites) == 0
            print(f"[{item['id']}] OOS refused={refused} cites={len(cites)} -> {'PASS' if row['pass'] else 'FAIL'} (${row['cost_usd']:.4f})", flush=True)
        else:
            if refused or not cites:
                row["grounded"] = False
                row["grounding_reason"] = "Refused or zero citations"
                row["pass"] = False
            else:
                j = judge_grounding(item["q"], res.get("answer_md", ""), cites)
                row["grounded"] = bool(j.get("grounded"))
                row["grounding_score"] = float(j.get("score", 0))
                row["grounding_reason"] = j.get("reason", "")
                if item["cat"] == "original":
                    row["pass"] = row["grounded"] and row["fresh_citations"] > 0
                else:
                    row["pass"] = row["grounded"]
            print(f"[{item['id']}] {item['cat']} cites={len(cites)} fresh={row['fresh_citations']} grounded={row.get('grounded')} -> {'PASS' if row['pass'] else 'FAIL'} (${row['cost_usd']:.4f}) | {row.get('grounding_reason','')[:70]}", flush=True)
        results.append(row)

    oos = [r for r in results if r["cat"] == "out_of_scope"]
    in_scope = [r for r in results if r["cat"] != "out_of_scope"]
    orig = [r for r in results if r["cat"] == "original"]
    answered = [r for r in in_scope if not r.get("refused") and r.get("num_citations", 0) > 0]
    grounded_n = sum(1 for r in answered if r.get("grounded"))
    oos_pass = sum(1 for r in oos if r.get("pass"))
    orig_fresh = [r for r in orig if r.get("fresh_citations", 0) > 0]
    fidelities = [r["avg_fidelity"] for r in orig_fresh if r.get("avg_fidelity") is not None]
    summary = {
        "total_questions": len(results),
        "in_scope_total": len(in_scope),
        "in_scope_answered": len(answered),
        "grounded_of_answered": f"{grounded_n}/{len(answered)} ({100*grounded_n/max(1,len(answered)):.1f}%)",
        "grounded_of_in_scope": f"{grounded_n}/{len(in_scope)} ({100*grounded_n/max(1,len(in_scope)):.1f}%)",
        "original_with_fresh_translation": f"{len(orig_fresh)}/{len(orig)}",
        "avg_fresh_translation_fidelity": round(sum(fidelities)/max(1,len(fidelities)), 3) if fidelities else None,
        "out_of_scope_refusals": f"{oos_pass}/{len(oos)} ({100*oos_pass/max(1,len(oos)):.1f}%)",
        "total_eval_cost_usd": round(total_cost, 5),
        "avg_cost_per_question_usd": round(total_cost / max(1, len(results)), 5),
    }
    out_path = Path(os.path.expanduser("~/SaneApps/outputs/viapatrum-ask-index/eval_results.json"))
    out_path.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    main()
