"""Receipts, failure recovery and real ZIP bytes for cloud-backed downloads."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import library_sync as ls
import library_composition as comp


def h(blob):
    return hashlib.sha256(blob).hexdigest()


def build_part(part, objects):
    import base64
    return b"".join(base64.b64decode(p["literal"]) if "literal" in p
                    else objects[p["key"]][p["start"]:p["start"] + p["length"]] for p in part["pieces"])


class AssembleTest(unittest.TestCase):
    def setUp(self):
        self.audio = {"audio/one.m4b": b"old book " * 740, "audio/two.m4b": b"next " * 325}
        self.rows = [dict(key=k, name="Origen — Text.m4b", sha256=h(v), bytes=len(v)) for k, v in self.audio.items()]
        self.ledger = {r["key"]: r["sha256"] for r in self.rows}
        self.books = [dict(slug=str(k), year=200, files={"audio": r}) for k,r in enumerate(self.rows)]
        self.item = ls.audio_edition_plan(self.books, {}, self.ledger)[1][0]
        self.key = self.item["key"]
        self.parts, self.sent, self.saved = {}, [], {}
        self.interrupted = False
        self.finished = False
        self.created = 0

    def read(self, row):
        return io.BytesIO(self.audio[row["key"]])

    def remember(self, state):
        self.saved = json.loads(json.dumps(state))

    def service(self, action, upload=None, n=None, payload=None, sha256=None):
        if action == "head":
            if not self.finished:
                return {"key":self.key,"missing": True}
            body = b"".join(self.parts[i] for i in sorted(self.parts))
            return {"key": self.key, "size": len(body), "sha256": h(body),"etag":h(body)[:16]}
        if action == "create":
            self.created += 1
            return {"upload": "user-object"}
        if action == "complete":
            self.finished = True
            return {}
        self.assertEqual(action, "compose")
        self.assertEqual(upload, "user-object")
        if self.interrupted and n == 2:
            raise TimeoutError
        self.parts[n] = body = build_part(payload, self.audio)
        self.assertEqual(h(body), payload["sha256"])
        self.sent.append(n)
        return {"n": n, "sha256": h(body), "etag": "etag-" + str(n)}

    def run_plan(self):
        return comp.publish(self.item, self.rows, self.saved, self.remember, self.service, self.read, ls.ZIP_MAX)

    def test_many_real_book_names_fit_in_one_central_directory(self):
        rows = [dict(key=f"audio/w{i}.m4b", name=f"Work {i} — Cyril.m4b",
                     bytes=5000,sha256=h(b"a"*5000)) for i in range(96)]
        r = comp.plan(rows, lambda row: io.BytesIO(b"a"*5000), ls.ZIP_MAX, 128*1024)
        comp.validate_recipe(r, rows, ls.ZIP_MAX, 128*1024)
        self.assertTrue(all(len(p["pieces"])<=81 for p in r["parts"]))
        f = b"".join(build_part(p, {row["key"]:b"a"*5000 for row in rows}) for p in r["parts"])
        with zipfile.ZipFile(io.BytesIO(f)) as z:
            self.assertEqual(len(z.namelist()),96)
            self.assertIsNone(z.testzip())

    def test_expiration_rechecks_head_and_reuses_recipe_only_once(self):
        def expired(action, **kw):
            if action=="compose" and self.created==1:
                raise comp.ExpiredUpload("missing")
            return self.service(action, **kw)
        comp.publish(self.item,self.rows,{},self.remember,expired,self.read,ls.ZIP_MAX)
        self.assertEqual((self.created,self.sent),(2,[1]))
        self.assertTrue(self.saved["restarted"])
        self.finished=False
        def offline(action, **kw):
            if action=="complete":
                raise comp.ExpiredUpload("expired again")
            return self.service(action, **kw)
        with self.assertRaisesRegex(ValueError,"expired"):
            comp.publish(self.item,self.rows,self.saved,self.remember,offline,self.read,ls.ZIP_MAX)
        self.assertEqual(self.created,2)

    def test_damaged_saved_digest_cannot_become_object_metadata(self):
        self.run_plan()
        self.saved["recipe"]["sha256"] = "f"*64
        with self.assertRaisesRegex(ValueError,"changed ZIP"):
            self.run_plan()
        self.assertEqual(self.created,1)

    def test_lost_evidence_fails_closed_before_using_older_local_audio(self):
        self.rows[0]["verified_cloud"]="f"*64
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(ls,"CATALOG",Path(temp)/"library.json"):
            ls.save(ls.CATALOG,{"works": self.books})
            with self.assertRaises(SystemExit): ls.cloud_editions()
            ls.save(Path(temp)/"verified-audio-editions.json",{"schema":1,"verified":{}})
            with self.assertRaises(SystemExit): ls.cloud_editions()

    def comparison(self, row):
        return dict(original="f"*64,sha256=row["sha256"],match=True,etag="source",bytes=row["bytes"],
                    meta_equal=True,peak_db=-3,min_corr=.99,median_corr=.998,low=0,windows=13,
                    one_quiet=0,bitrate=96000,old_bitrate=64000,duration_s=100.0,duration_delta=0,
                    max_shift=0,chapters=5,local_chapters=5)

    def test_retained_recordings_repeat_full_gate(self):
        row = dict(self.rows[0], verified_cloud="f"*64, duration_s=100.0)
        p = self.comparison(row)
        for bad in (dict(meta_equal=False),dict(windows=0),dict(chapters=4),dict(duration_delta=6),
                    dict(min_corr=.59),dict(peak_db=0),dict(low=1),dict(match=False)):
            with self.subTest(issue=bad), self.assertRaises(SystemExit):
                ls.verified_audio(dict(p,**bad),row,self.ledger)
        self.assertEqual(ls.verified_audio(p,row,self.ledger)["sha256"],row["sha256"])

    def test_retained_copy_must_be_current_and_relabelled(self):
        r = dict(self.rows[0],narrated=5,sections=5,older_text=False)
        rec = dict(author="Origen",sections_total=5,sections_narrated=5,bytes=r["bytes"],sha256=r["sha256"])
        current = dict(author="Origen",sections=5)
        self.assertTrue(ls.retained_audio(r,rec,current,False,True)["older_text"])
        self.assertIsNone(ls.retained_audio(r,rec,current,True,False))
        self.assertIsNone(ls.retained_audio(r,{},current,False,False))
        for bad in (dict(author="Another"),dict(sections_total=4),dict(sections_narrated=4),dict(sha256="x")):
            self.assertIsNone(ls.retained_audio(r,dict(rec,**bad),current,False,False))

    def test_refuse_impossible_recipe_even_when_audio_alone_fits(self):
        tiny = [dict(key=f"audio/x{i}.m4b",name=f"x{i}.m4b",bytes=2000) for i in range(41)]
        with self.assertRaisesRegex(ValueError, "40 books"): comp.preflight(tiny,ls.ZIP_MAX)
        with self.assertRaisesRegex(ValueError, "split"): comp.preflight(tiny[:1],2000)
        self.assertEqual(comp.preflight(self.rows,ls.ZIP_MAX),comp.plan(self.rows,self.read,ls.ZIP_MAX)["bytes"])

    def bucket(self, prefix):
        if prefix=="audio/":
            return {k:{"key":k,"etag":h(v)[:16],"size":len(v),"sha256":""} for k,v in self.audio.items()}
        self.assertEqual(prefix,"bundles/")
        return {self.key:self.service("head")} if self.finished else {}

    def measure(self, token, obj):
        k = obj["key"]
        b = self.audio[k] if k in self.audio else b"".join(self.parts[i] for i in sorted(self.parts))
        return {"sha256":h(b),"etag":obj["etag"],"bytes":len(b)}

    def test_recover_missing_receipt_only_after_rehash(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ls,"CATALOG",Path(tmp)/"library.json"), \
             mock.patch.object(ls,"measured_version",side_effect=self.measure) as read:
            inv=ls.AudioInventory("offline","mock")
            k=self.rows[0]["key"]
            for old in ({},{k:"0"*64}):
                row=self.rows[0]
                data={"works":[self.books[0]]}
                ls.check_remote_audio(data,old,{},self.bucket("audio/"),inv)
                self.assertEqual(old[k],row["sha256"])
                self.assertTrue(row["uploaded"])
            self.assertEqual(read.call_count,1)
            original=self.audio[k]
            self.audio[k]=b"z"*len(original)
            with self.assertRaises(ValueError):
                ls.check_remote_audio(data,old,{},self.bucket("audio/"),inv)
            self.assertEqual(read.call_count,2)
            self.assertEqual(old[k],h(original))
            self.assertEqual(inv.proofs[k]["sha256"],h(original))
            with self.assertRaises(SystemExit):
                ls.check_remote_audio(data,old,{}, {k:dict(self.bucket("audio/")[k],etag="")},inv)

    def test_outage_then_exact_restoration_unhides_verified_edition(self):
        row = dict(self.rows[0],verified_cloud="f"*64,duration_s=100.0,uploaded=True)
        data = {"works":[{"files":{"audio":row}}],"bundles":[]}
        k = row['key']
        valid = {k:dict(key=k,sha256="",size=row["bytes"],etag="source")}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(ls,CATALOG=Path(tmp)/"library.json",LEDGER=Path(tmp)/"uploaded.json"):
            for remote in ({},valid):
                inv = ls.AudioInventory("offline","mock")
                with mock.patch.object(inv,"fetch",return_value=remote):
                    ls.reconcile_shelf(data,self.ledger,{k:self.comparison(row)},inv)
                self.assertEqual(inv.held,set() if remote else {k})
                self.assertEqual(ls.load(ls.CATALOG)["works"][0]["files"]["audio"]["uploaded"],bool(remote))

    def test_direct_only_is_not_a_publication_success(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(ls,CATALOG=Path(tmp)/"library.json",LEDGER=Path(tmp)/"uploaded.json"), \
             mock.patch.dict(ls.os.environ, {"CLOUDFLARE_API_TOKEN":"mock"}):
            ls.save(ls.CATALOG,{"works":self.books,"pending_audio_bundles":[self.item],"bundles":[]})
            with self.assertRaisesRegex(SystemExit,"use --base"): ls.upload("unused","audio-bundles",True,1)

    def test_no_good_metadata_can_approve_damaged_bytes(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(ls,CATALOG=Path(tmp)/"library.json",LEDGER=Path(tmp)/"uploaded.json"), \
             mock.patch.object(ls,"measured_version",side_effect=self.measure):
            done=self.run_plan()
            self.ledger[self.key]=done["sha256"]
            data={"works": self.books,"bundles":[done],"pending_audio_bundles":[]}
            inv=ls.AudioInventory("unused","mock")
            with mock.patch.object(inv,"fetch",side_effect=self.bucket):
                ls.reconcile_shelf(data,self.ledger,{},inv)
                self.assertEqual(len(data["bundles"]),1)
                self.finished=False
                ls.reconcile_shelf(data,self.ledger,{},inv)
                self.assertEqual(len(data["bundles"]),0)
                self.assertEqual(len(data["pending_audio_bundles"]),1)
                self.assertFalse(inv.held)
                self.finished=True
                remote=self.bucket("bundles/")
                self.parts[1]=b"x"*len(self.parts[1])
                remote[self.key]["etag"]="different"
                with self.assertRaises(ValueError):inv.check_archive(done,remote[self.key])

    def test_compare_cloud_to_actual_inventory_on_every_reuse(self):
        editions={r["key"]:self.comparison(r) for r in self.rows}
        for row in self.rows: row.update(verified_cloud="f"*64,duration_s=100.0)
        rem={r["key"]:dict(sha256="",size=r["bytes"],etag="source") for r in self.rows}
        data={"works":self.books}
        ls.check_remote_audio(data,self.ledger,editions,rem)
        for bad in ({"size":20},{"etag":""},{"etag":"unexpected"},{"sha256":"1"*64}):
            with self.subTest(issue=bad),self.assertRaises(SystemExit):
                k=self.rows[0]["key"]
                ls.check_remote_audio(data,self.ledger,editions,{**rem,k:dict(rem[k],**bad)})
        with self.assertRaises(SystemExit):
            ls.check_remote_audio(data,self.ledger,editions,{})

    def test_process_lock_releases_on_crash_but_honours_prior_writer(self):
        import subprocess
        with tempfile.TemporaryDirectory() as root:
            child = ("import sys,os,pathlib;sys.path.insert(0,sys.argv[1]);import library_sync as l;"
                     "l.OUT=pathlib.Path(sys.argv[2]);l.lock();os._exit(0)")
            def run():
                return subprocess.run([sys.executable,"-B","-c",child,str(Path(ls.__file__).parent),root],
                                      capture_output=True, timeout=12)
            with mock.patch.multiple(ls, OUT=Path(root), _sync_lock=None):
                ls.lock()
                try: self.assertIn(b"BLOCKED",run().stderr)
                finally: ls._sync_lock.close()
            self.assertEqual(run().returncode,0)
            self.assertEqual(run().returncode,0)
            (Path(root)/".sync.lock").mkdir()
            self.assertIn(b"BLOCKED",run().stderr)

    def test_real_zip_each_range_and_header_and_duplicate_title(self):
        recipe = comp.plan(self.rows, self.read, ls.ZIP_MAX, 600)
        comp.validate_recipe(recipe, self.rows, ls.ZIP_MAX, 600)
        result = b"".join(build_part(p, self.audio) for p in recipe["parts"])
        self.assertEqual(len(result), recipe["bytes"])
        self.assertEqual(h(result), recipe["sha256"])
        with zipfile.ZipFile(io.BytesIO(result)) as z:
            self.assertEqual(len(set(z.namelist())), 2)
            self.assertIsNone(z.testzip())
            self.assertEqual([z.read(n) for n in z.namelist()],list(self.audio.values()))
        self.assertEqual(recipe, comp.plan(self.rows[::-1], self.read, ls.ZIP_MAX, 600))

    def test_interrupted_part_is_resumed_and_lost_completion_is_adopted(self):
        k = self.rows[0]["key"]
        self.audio[k] = b"t" * (comp.PART_SIZE + 500)
        self.rows[0].update(bytes=len(self.audio[k]), sha256=h(self.audio[k]))
        self.item["member_sha256"] = ls.member_digest(self.rows)
        self.interrupted = True
        with self.assertRaises(TimeoutError):
            self.run_plan()
        self.assertEqual(self.sent, [1])
        self.interrupted = False
        item = self.run_plan()
        self.assertEqual(self.sent, [1, 2])
        self.assertEqual(self.created, 1)
        self.assertTrue(item["uploaded"])
        self.assertEqual(item, self.run_plan())
        self.assertEqual(self.sent, [1, 2])
        self.assertEqual(self.created, 1)

    def test_bad_input_or_private_path_never_opens_upload(self):
        self.audio["audio/one.m4b"] = b"old Xook " * 740
        with self.assertRaises(ValueError): self.run_plan()
        self.rows[0]["key"] = "backup/file.m4b"
        with self.assertRaises(ValueError): self.run_plan()
        self.assertEqual(self.created, 0)

    def test_corrupt_receipt_cannot_repeat_or_skip_ranges(self):
        p = comp.plan(self.rows, self.read, ls.ZIP_MAX)
        next(x for x in p["parts"][0]["pieces"] if x.get("key"))["start"] += 1
        with self.assertRaises(ValueError):
            comp.validate_recipe(p, self.rows, ls.ZIP_MAX)

    def test_refuse_wrong_result_even_when_same_size(self):
        def wrong_digest(action, **kwargs):
            r = self.service(action, **kwargs)
            if action == "head" and self.finished:
                r["sha256"] = "0"*64
            return r
        with self.assertRaises(ValueError):
            comp.publish(self.item, self.rows, {}, self.remember, wrong_digest, self.read, ls.ZIP_MAX)

    def test_verified_edition_requires_end_to_end_binding(self):
        x = dict(self.rows[0], duration_s=100, narrated=5)
        r = dict(original=x["sha256"], sha256="5"*64, bytes=1234, match=True, meta_equal=True,
                 peak_db=-3, min_corr=.99, median_corr=.998, low=0, windows=13, one_quiet=0, bitrate=96000,
                 old_bitrate=64000, duration_s=100.003, max_shift=0, chapters=5, local_chapters=5)
        ok = {x["key"]:r["sha256"]}
        self.assertEqual(ls.verified_audio(r,x,ok)["verified_cloud"],x["sha256"])
        for issue in ({"low":1},{"duration_s":105},{"meta_equal":False},{"one_quiet":1},
                      {"min_corr":.7},{"peak_db":0},{"chapters":3},{"old_bitrate":128000}):
            with self.subTest(issue=issue), self.assertRaises(SystemExit):
                ls.verified_audio(dict(r,**issue),x,ok)
        with self.assertRaises(SystemExit): ls.verified_audio(r,x,{})
        self.assertEqual(ls.verified_audio(dict(r,original="changed"),x,ok),x)

    def test_registered_upload_writes_only_verified_collections_then_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            data = {"works":self.books,"pending_audio_bundles":[self.item],"bundles":[]}
            def request(base, token, method, params, **kw):
                if params["action"]=="list":return {"objects":list(self.bucket(params["prefix"]).values())}
                args = {k:params[k] for k in ("n","upload") if k in params}
                if kw.get("data"): args["payload"] = json.loads(kw["data"])
                return self.service(params["action"],**args)
            with mock.patch.multiple(ls, OUT=tmp, CATALOG=tmp/"library.json", LEDGER=tmp/"uploaded.json", call=request), \
                 mock.patch.object(comp,"cloud_audio",side_effect=lambda api,t,r:self.read(r)), \
                 mock.patch.object(ls,"measured_version",side_effect=self.measure), \
                 mock.patch.object(ls.time,"sleep"), mock.patch.dict(ls.os.environ, {"CLOUDFLARE_API_TOKEN":"mock"}):
                ls.save(ls.CATALOG, data)
                ls.save(ls.LEDGER,self.ledger)
                self.assertEqual(ls.upload("http://127.0.0.1:9", "word", False, 1),0)
                self.assertEqual(self.created,0)
                self.assertEqual(ls.upload("http://127.0.0.1:9","audio-bundles",False,1),0)
                saved = ls.load(ls.CATALOG)
                self.assertFalse(saved["pending_audio_bundles"])
                self.assertTrue(saved["bundles"][0]["uploaded"])
                self.assertEqual(ls.load(ls.LEDGER)[self.key], saved["bundles"][0]["sha256"])
                self.assertEqual(ls.audio_edition_plan(self.books,saved,ls.load(ls.LEDGER))[1],[])
                self.assertEqual(ls.upload("http://127.0.0.1:9","audio-bundles",False,1),0)
                self.assertEqual(self.created,1)


if __name__ == "__main__":
    unittest.main()
