// The /dl gate (functions/dl/[[path]].js): the shelf map decides what is
// served. No TURNSTILE_SECRET here, so the human check is off (its own tests
// are in human_check.test.mjs). fetch is mocked; no network.
// Run: node --test scripts/downloads_dl.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { onRequest as dl } from '../functions/dl/[[path]].js';

const ENV = {};

function reply(status, body) {
  return new Response(typeof body === 'string' ? body : JSON.stringify(body), { status });
}

// --- /dl ---------------------------------------------------------------------

function dlContext(path, { shelf, cookie = '', object = null } = {}) {
  const url = `https://viapatrum.org/dl/${path}`;
  return {
    request: new Request(url, { headers: cookie ? { cookie } : {} }),
    params: { path: path.split('/') },
    env: {
      ...ENV,
      ASSETS: { fetch: async () => (shelf === undefined ? reply(500, 'x') : reply(200, shelf)) },
      LIBRARY: {
        get: async () => object,
        head: async () => object,
      },
    },
  };
}

// Runs first: the shelf map is cached per isolate once read, and a failed
// read must not be cached.
test('dl: an unreadable shelf map is a 503, not an open door', async () => {
  const r = await dl(dlContext('epub/a.epub', { object: { size: 1 } }));
  assert.equal(r.status, 503);
});

test('dl: a key that is not on this build\'s shelf is 404', async () => {
  const r = await dl(dlContext('epub/recalled-work.epub', { shelf: { 'epub/a.epub': 'A.epub' }, object: { size: 1 } }));
  assert.equal(r.status, 404);
  assert.match(await r.text(), /not on the shelf/);
});

test('dl: a listed file downloads without any key (free since 2026-10-22)', async () => {
  const body = new Uint8Array([1, 2, 3]);
  const object = { size: 3, body, httpEtag: '"e"', writeHttpMetadata: () => {} };
  const r = await dl(dlContext('epub/a.epub', { shelf: { 'epub/a.epub': 'A.epub' }, object }));
  assert.equal(r.status, 200);
  assert.match(r.headers.get('content-disposition'), /A\.epub/);
  assert.equal(r.headers.get('set-cookie'), null);
});

test('dl: a listed key missing from the bucket says it is not ready', async () => {
  const r = await dl(dlContext('epub/a.epub', { shelf: { 'epub/a.epub': 'A.epub' }, object: null }));
  assert.equal(r.status, 404);
  assert.match(await r.text(), /not ready yet/);
});

import { onRequest as libraryAdmin } from '../functions/api/library/admin.js';
import { createHash } from "node:crypto";

const target = "bundles/via-patrum-audiobooks-1-before-nicaea.zip";
const auth = "a".repeat(36);
const manifest = {
  bytes: 8, sha256: createHash("sha256").update("Xabc123Z").digest("hex"),
  pieces: [{literal:btoa("X")}, {key:"audio/a.m4b", start:1, length:3},
    {key:"audio/b.m4b", start:0, length:3}, {literal:btoa("Z")}],
};
async function partExample(plan, key=target, secret=auth, n=1) {
  const reads = [], writes = [];
  const bucket = {
    async get(name,{range}) {
      reads.push(name);
      if (name==="audio/absent.m4b") return null;
      const data = name==="audio/a.m4b" ? "-abcx" : "123y";
      return new Response(data.slice(range.offset, range.offset + range.length));
    },
    resumeMultipartUpload(dest,id) {
      return {async uploadPart(ordinal,buf) {
        writes.push([dest,id,ordinal,new TextDecoder().decode(buf)]);
        return {partNumber:ordinal,etag:"confirmed"};
      }};
    }
  };
  const body = JSON.stringify(plan);
  const request = new Request("https://example.test/api/library/admin?action=compose&upload=test&n="+n+"&key="+encodeURIComponent(key),
    { method:"POST", body, headers: { "x-admin-token":secret, "content-length":String(Buffer.byteLength(body)) } });
  const result = await libraryAdmin({request,env:{LIBRARY_ADMIN_TOKEN:auth,LIBRARY:bucket}});
  return {status:result.status, receipt:await result.json(), reads, writes};
}

test("verified bundle assembly only writes exact bytes in order", async () => {
  const r = await partExample(manifest);
  assert.equal(r.status, 200);
  assert.deepEqual(r.writes, [[target,"test",1,"Xabc123Z"]]);
  assert.deepEqual(r.receipt,{n:1,etag:"confirmed",sha256:manifest.sha256});
});
test("assembly rejects private paths, bad lengths, excessive reads, bad caller and wrong targets", async () => {
  const plan = p => ({ ...manifest, pieces:[p] });
  for (const example of [
    [manifest, target, "denied"], [manifest, "word/x.zip"], [manifest, "backup/x.zip"],
    [manifest, target,auth,0], [{...manifest,bytes:9*1024*1024}], [{...manifest,bytes:100}],
    [plan({literal:"%$$"})], [plan({key:"backup/private.m4b",start:0,length:8})],
    [plan({key:"audio/../x.m4b",start:0,length:8})], [plan({key:"audio/x.m4b",start:-1,length:8})],
    [{...manifest,bytes:41,pieces:Array(41).fill({key:"audio/x.m4b",start:0,length:1})}],
  ]) {
    const r = await partExample(...example);
    assert.ok([400,403].includes(r.status));
    assert.deepEqual(r.reads, []);
    assert.deepEqual(r.writes, []);
  }
});
test("missing, shortened or changed audio cannot be composed", async () => {
  for (const change of [{key:"audio/absent.m4b"}, {start:4}, {start:0}]) {
    const bad = structuredClone(manifest);
    Object.assign(bad.pieces[1], change);
    const r = await partExample(bad);
    assert.equal(r.status, 409);
    assert.deepEqual(r.writes, []);
  }
});

function concurrentBucket(current, lock = null) {
  let sequence = 0;
  return {
    writes:0,
    head:async key => key.startsWith("_library_locks/") ? lock : current ? {etag:current} : null,
    put:async (key, value, {onlyIf,customMetadata}) => {
      assert.ok(key.startsWith("_library_locks/"));
      if (onlyIf instanceof Headers) {
        assert.equal(onlyIf.get("If-None-Match"),"*");
        if (lock) return null;
      } else if (lock?.etag !== onlyIf.etagMatches) return null;
      lock = {etag:"ticket-" + (++sequence), uploaded:new Date(), customMetadata};
      return lock;
    },
    resumeMultipartUpload(key,id) {
      return {complete:async () => {this.writes++; current=id; return {size:9};}};
    }
  };
}

async function finishCollection(bucket,id,previousEtag) {
  const request = new Request("https://example.test/api/library/admin?action=complete&upload="+id+"&key="+encodeURIComponent(target),
    {method:"POST",headers:{"x-admin-token":auth},body:JSON.stringify({parts:[{n:1,etag:"p"}],previousEtag})});
  return libraryAdmin({request,env:{LIBRARY_ADMIN_TOKEN:auth,LIBRARY:bucket}});
}

test("check the old version immediately before replacing a collection", async () => {
  for (const [old, current, status] of [["v1","v2",409], ["","new",409], ["v1","v1",200], ["",null,200], [undefined,"v1",400]]) {
    const store = concurrentBucket(current);
    const result = await finishCollection(store,"up",old);
    assert.equal(result.status,status);
    assert.equal(store.writes,status===200?1:0);
  }
});

test("two publishers seeing the same version have exactly one winner", async () => {
  for (const previous of ["", "v1"]) {
    for (let i=0;i<20;i++) {
      const store=concurrentBucket(previous);
      const results=await Promise.all(["first","second"].map(id=>finishCollection(store,id,previous)));
      assert.deepEqual(results.map(r=>r.status).sort(),[200,409]);
      assert.equal(store.writes,1);
      assert.equal((await finishCollection(store,"late",previous)).status,409);
      assert.equal(store.writes,1);
    }
  }
});

test("only an abandoned publication can be reclaimed", async () => {
  for (const [minutes,status] of [[3,409],[31,200]]) {
    const store=concurrentBucket("old",{etag:"prior",uploaded:new Date(Date.now()-minutes*60*1000),customMetadata:{state:"publishing"}});
    assert.equal((await finishCollection(store,"resumed","old")).status,status);
  }
});
