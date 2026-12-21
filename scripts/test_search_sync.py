"""Offline reproductions of a refused embed, an interrupted document and a delayed write."""
import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import search_sync as sync


def docid(name, i):
    return hashlib.sha1(name.encode()).hexdigest()[:24] + f"-{i}"


def mockvec(text):
    return [x / 255 for x in hashlib.shake_256(text.encode()).digest(sync.DIMS)]


class SearchRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.docs = root / "outputs/search-docs"
        self.docs.mkdir(parents=True)
        self.path = self.docs / ".uploaded.json"
        self.index = root / "dist/data/search-meta.json"
        self.index.parent.mkdir(parents=True)
        self.state = {}
        self.remote = {}
        self.log = []
        for mock in (patch.object(sync, "ROOT", root), patch.object(sync, "DOCS", self.docs),
                     patch.object(sync, "_req", self.request), patch.object(sync.time, "sleep"),
                     patch.dict(os.environ, CLOUDFLARE_API_TOKEN="offline"),
                     patch.object(sync, "_local", lambda texts: [mockvec(t) for t in texts], create=True)):
            mock.start()
            self.addCleanup(mock.stop)
        for i in range(7):
            self.add(f"passage{i}.md", f"Unchanged {i}")
        self.key = "chapter.md"
        self.add(self.key, "Before " * 320)
        self.removed = "removed.md"
        self.add(self.removed, "Withdrawn")
        self.path.write_text(json.dumps(self.state))
        (self.docs / self.removed).unlink()
        self.change("After")
        self.before = copy.deepcopy(self.remote)

    def change(self, body):
        (self.docs / self.key).write_text("# Title\n\nWriter: Author\n\n" + body)
        meta = json.dumps({p.name: {} for p in self.docs.glob("*.md")})
        (self.docs / "meta.json").write_text(meta)
        self.index.write_text(meta)

    def add(self, k, text):
        body = "# Title\n\nWriter: Author\n\n" + text
        (self.docs / k).write_text(body)
        ids = []
        for i, chunk in enumerate(sync.chunks(body)):
            vid = docid(k, i)
            ids.append(vid)
            self.remote[vid] = dict(id=vid, values=mockvec(chunk), metadata={"k": k, "t": chunk})
        self.state[k] = dict(sha=hashlib.sha256(body.encode()).hexdigest(), ids=ids)

    def request(self, method, url, token, data=None, ctype=None):
        if method == "GET":
            return dict(success=True, result=dict(config=dict(dimensions=sync.DIMS, metric="cosine")))
        op = url.rsplit("/", 1)[1]
        if "/ai/run/" in url:
            raise RuntimeError("spend guard refused")
        if op == "get_by_ids":
            ids = json.loads(data)["ids"]
            self.assertLessEqual(len(ids), 20)
            self.log.append((op, ids))
            return dict(success=True, result=[self.remote[v] for v in ids if v in self.remote])
        if op == "upsert":
            rows = [json.loads(line) for line in data.splitlines()]
            self.log.append((op, [r["id"] for r in rows]))
            for row in rows:
                self.remote[row["id"]] = row
        elif op == "delete_by_ids":
            ids = json.loads(data)["ids"]
            self.log.append((op, ids))
            for vid in ids:
                self.remote.pop(vid, None)
        else:
            self.fail(op)
        return dict(success=True, result=dict(mutationId="queued"))

    def test_budget_refusal_does_not_remove_prior_vectors(self):
        with patch.object(sync, "_local", side_effect=RuntimeError("offline"), create=True):
            with self.assertRaises(RuntimeError):
                sync.upload()
        self.assertEqual(self.before, self.remote)
        self.assertEqual(self.state, json.loads(self.path.read_text()))

    def test_update_readback_then_prune(self):
        self.assertEqual(sync.main("upload"), 0)
        events = [op for op, _ in self.log]
        start = events.index("upsert")
        self.assertEqual("get_by_ids", events[start + 1])
        self.assertGreater(events.index("delete_by_ids"), start + 1)
        state = json.loads(self.path.read_text())
        self.assertEqual(state[self.key]["ids"], [docid(self.key, 0)])
        self.assertNotIn(self.removed, state)
        self.assertNotIn(docid(self.key, 1), self.remote)
        self.assertNotIn(docid(self.removed, 0), self.remote)
        self.assertEqual(self.remote[docid(self.key, 0)]["metadata"]["t"], "Title (Author): After")
        self.log.clear()
        self.assertEqual(sync.upload(), 0)
        self.assertEqual([], self.log)

    def test_incomplete_ledger_with_correct_sha(self):
        self.change("paragraph " * 5600)
        body = (self.docs / self.key).read_text()
        parts = sync.chunks(body)
        self.assertEqual(len(parts), 40)
        ids = [docid(self.key, i) for i in range(len(parts))]
        self.state[self.key] = dict(sha=hashlib.sha256(body.encode()).hexdigest(), ids=ids[20:])
        self.path.write_text(json.dumps(self.state))
        for vid in ids[:20]:
            self.remote.pop(vid, None)
        for i in range(20, 40):
            self.remote[ids[i]] = dict(id=ids[i], values=mockvec(parts[i]),
                                       metadata=dict(k=self.key, t=parts[i]))
        self.assertEqual(sync.upload(), 0)
        self.assertEqual([r for op, r in self.log if op == "upsert"], [ids[:20]])
        self.assertEqual(ids, json.loads(self.path.read_text())[self.key]["ids"])

    def test_stop_mid_document_retry_only_remaining(self):
        self.change("Long test paragraph. " * 5450)
        def interrupt(method, url, *args):
            if url.endswith("/upsert") and any(op == "upsert" for op, _ in self.log):
                raise InterruptedError()
            return self.request(method, url, *args)
        with patch.object(sync, "_req", interrupt), self.assertRaises(InterruptedError):
            sync.upload()
        self.assertEqual(self.state, json.loads(self.path.read_text()))
        self.assertFalse(any(op == "delete_by_ids" for op, _ in self.log))
        self.assertEqual(sync.upload(), 0)
        writes = [v for op, ids in self.log if op == "upsert" for v in ids]
        self.assertEqual(writes, json.loads(self.path.read_text())[self.key]["ids"])

    def test_success_false(self):
        def refused(method, url, *args):
            if url.endswith("/upsert"):
                return dict(success=False, result={"mutationId": "ignored"})
            return self.request(method, url, *args)
        with patch.object(sync, "_req", refused), self.assertRaises(RuntimeError):
            sync.upload()
        self.assertEqual(self.before, self.remote)
        self.assertEqual(self.state, json.loads(self.path.read_text()))

    def test_missing_readback(self):
        def delayed(method, url, *args):
            if url.endswith("/upsert"):
                return dict(success=True, result={"mutationId": "pending"})
            return self.request(method, url, *args)
        with patch.object(sync, "_req", delayed), self.assertRaises(RuntimeError):
            sync.upload()
        self.assertEqual(self.before, self.remote)
        self.assertEqual(self.state, json.loads(self.path.read_text()))
        self.assertLess(len(self.log), 14)

    def test_wrong_vector_or_text_on_readback(self):
        def bad(method, url, *args):
            resp = self.request(method, url, *args)
            if url.endswith("/upsert"):
                self.remote[docid(self.key, 0)]["values"] = mockvec("wrong answer")
            return resp
        with patch.object(sync, "_req", bad), self.assertRaises(RuntimeError):
            sync.upload()
        self.assertIn(docid(self.key, 1), self.remote)
        self.assertEqual(self.state, json.loads(self.path.read_text()))

        self.assertEqual(0, sync.upload())
        row = self.remote[docid(self.key, 0)]
        self.assertEqual(row["values"], mockvec("Title (Author): After"))

    def test_lost_reply_checks_vectors_without_duplicate_writes(self):
        def lost(method, url, *args):
            resp = self.request(method, url, *args)
            if url.endswith("/upsert"):
                raise TimeoutError()
            return resp
        with patch.object(sync, "_req", lost), self.assertRaises(TimeoutError):
            sync.upload()
        self.assertTrue((self.docs / ".unverified.json").exists())
        self.assertEqual(sync.upload(), 0)
        self.assertEqual(1, sum(op == "upsert" for op, _ in self.log))
        self.assertFalse((self.docs / ".unverified.json").exists())

    def test_bad_model_sends_nothing(self):
        for vector in ([], [0] * sync.DIMS, [float("nan")] * sync.DIMS, mockvec("wrong")):
            with patch.object(sync, "_local", lambda t: [vector] * len(t)), self.assertRaises(RuntimeError):
                sync.upload()
            self.assertEqual(self.remote, self.before)

    def test_fail_after_precheck(self):
        count = 0
        def stop(texts):
            nonlocal count
            count += len(texts)
            return [mockvec(t) for t in texts] if count <= 6 else []
        with patch.object(sync, "_local", stop), self.assertRaises(RuntimeError):
            sync.upload()
        self.assertEqual(self.before, self.remote)

    def test_stale_readback_fails_then_resumes(self):
        def late(method, url, *args):
            if url.endswith("/delete_by_ids"):
                return dict(success=True, result={"mutationId": "more"})
            return self.request(method, url, *args)
        with patch.object(sync, "_req", late), self.assertRaises(RuntimeError):
            sync.upload()
        self.assertEqual(self.state, json.loads(self.path.read_text()))
        with patch.object(sync, "_local", side_effect=AssertionError):
            self.assertEqual(sync.upload(), 0)
        self.assertEqual(1, sum(op == "upsert" for op, _ in self.log))

    def test_incomplete_export(self):
        for file, data in ((self.docs / ".exporting", ""), (self.index, "{}")):
            file.write_text(data)
            with self.assertRaises(RuntimeError):
                sync.upload()
            file.unlink()
        self.assertEqual(self.before, self.remote)

    def test_concurrent_upload_refused(self):
        import fcntl
        with (self.docs / ".sync.lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                sync.main("upload")
        self.assertEqual(self.before, self.remote)

    def test_changed_ledger_does_not_get_overwritten(self):
        self.path.write_text("{}")
        with self.assertRaises(RuntimeError):
            sync._commit_ledger(self.path, b"old", self.state)
        self.assertEqual(self.path.read_text(), "{}")
        self.assertFalse(list(self.docs.glob(".search-*")))

    def test_bad_ledger_id_cannot_retire_another_work(self):
        self.state[self.removed]["ids"] = [docid(self.key, 0)]
        self.path.write_text(json.dumps(self.state))
        with self.assertRaises(RuntimeError):
            sync.upload()
        self.assertEqual(self.before, self.remote)


if __name__ == "__main__":
    unittest.main()
