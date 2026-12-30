import { pathToFileURL } from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
// Built site under test: FATHERS_DIST=<dir> (a package build) or the repo dist/.
const DIST = process.env.FATHERS_DIST ? pathToFileURL(process.env.FATHERS_DIST.replace(/\/?$/, '/')) : new URL('../dist/', import.meta.url);
const script = readFileSync(new URL('../assets/site.js', import.meta.url), 'utf8');
const catalog = readFileSync(new URL('works/index.html',DIST), 'utf8');
const reader = readFileSync(new URL('works/julian-letter-to-rome/index.html',DIST), 'utf8');
const manifestText = readFileSync(new URL('data/search/manifest.json', DIST), 'utf8');
const manifest = JSON.parse(manifestText);
const shardText = new Map();
const index = [];
for (const shard of manifest.shards) {
  const name = String(shard.file || shard).split('/').pop();
  const text = readFileSync(new URL(`data/search/${name}`, DIST), 'utf8');
  shardText.set(`/data/search/${name}`, text);
  index.push(...JSON.parse(text));
}
// A fresh parse per fetch: the page deletes each row's text after it loads.
const site = async (u) => {
  const p = String(u).replace(/^https?:\/\/[^/]+/, '').split('?')[0];
  if (p === '/data/search/manifest.json') return { ok: true, json: async () => JSON.parse(manifestText) };
  if (shardText.has(p)) return { ok: true, json: async () => JSON.parse(shardText.get(p)) };
  if (p.startsWith('/data/words/')) {
    try { const t = readFileSync(new URL(p.slice(1), DIST), 'utf8'); return { ok: true, json: async () => JSON.parse(t) }; }
    catch { return { ok: false }; }
  }
  if (String(u).startsWith('/api/search')) return { ok: true, json: async () => ({ results: [] }) };
  return { ok: false };
};
const longPassage = index.find(r=>r.kind==='work'&&(r.text||'').length>600);
const searchPhrase = longPassage.text.slice(450,510);
const settle = () => new Promise(resolve => setTimeout(resolve, 260));
function mount(html, path='/works/', fetcher=site) {
  const dom=new JSDOM(html,{url:`https://viapatrum.org${path}`,runScripts:'outside-only',pretendToBeVisual:true});
  dom.window.fetch=fetcher;
  dom.window.eval(script);
  return dom;
}
function query(dom, value) {
  const input=dom.window.document.querySelector('#works-q');
  input.value=value;input.dispatchEvent(new dom.window.Event('input'));
}
test('line links settle again after the type loads unless the reader has moved',async t=>{
  const {window:w}=new JSDOM('<ol><li id="l201" class="pl-line">Here</li></ol>',{url:'https://viapatrum.org/paradise-lost/book-1/#l201',runScripts:'outside-only'});
  t.after(()=>w.close());
  const calls=[];
  w.HTMLElement.prototype.scrollIntoView=function(options){calls.push([this.id,options.behavior]);};
  w.document.fonts={ready:Promise.resolve()};
  w.eval(script);
  await w.document.fonts.ready;
  assert.ok(calls.length>=2);
  assert.deepEqual(calls.at(-1),['l201','instant']);
  w.dispatchEvent(new w.Event('wheel'));
  const count=calls.length;
  w.dispatchEvent(new w.Event('load'));
  assert.equal(calls.length,count);
});
test('paintings wait for decode, keep the last good frame, and respect saved pause, reduced motion and data saver',async t=>{
  const html=catalog.match(/<div class="vp-art"[\s\S]*?<\/button><\/div>/)?.[0];
  assert.ok(html,'shared artwork on the catalogue');
  for(const pref of ['normal','pause','reduce','save']){
    const {window:w}=new JSDOM(html,{url:'https://viapatrum.org/',runScripts:'outside-only',pretendToBeVisual:true});
    t.after(()=>w.close());
    const frames=[...w.document.querySelectorAll('.vp-view,.vp-panorama')];
    const button=w.document.querySelector('button');
    const timers=new Map();
    w.setTimeout=(fn,ms)=>{timers.set(fn,ms);return fn;};
    w.clearTimeout=fn=>timers.delete(fn);
    const cycle=()=>[...timers].find(([,ms])=>ms===36000)?.[0];
    w.matchMedia=()=>({matches:pref==='reduce'});
    w.navigator.connection={saveData:pref==='save'};
    if(pref==='pause') w.localStorage.setItem('vp-art-paused','yes');
    w.Image.prototype.decode=async()=>{throw Error('offline');};
    w.eval(script);
    assert.equal(Boolean(cycle()),pref==='normal');
    assert.equal(button.hidden,pref==='reduce'||pref==='save');
    if(pref!=='normal') continue;
    await cycle()();
    assert.ok(frames.every(frame=>frame.children.length===1));
    w.Image.prototype.decode=async()=>{};
    const loaded=cycle()();
    assert.ok(frames.every(frame=>frame.children.length===1));
    await loaded;
    assert.ok(frames.every(frame=>frame.children.length===2&&frame.firstChild.src!==frame.lastChild.src));
    for(const [fn,ms] of timers) if(ms===1900) fn();
    assert.ok(frames.every(frame=>frame.children.length===1));
    button.click();
    assert.equal(w.localStorage.getItem('vp-art-paused'),'yes');
    assert.equal(button.getAttribute('aria-label'),'Resume artwork');
    assert.ok(!w.document.querySelector('.is-moving'));
  }
});
test('scene changes follow the reading, including a jump back while the next image is decoding', async t=>{
  const {window:w}=new JSDOM(`<div class="vp-art" data-views="" data-stops='{"v1":"/dawn","v3":"/run","v5":"/tomb"}'>
    <div class="vp-view"><img src="/dawn"></div><button hidden></button></div>
    <main><span id="v1" class="v"></span><span id="v3" class="v"></span><span id="v4" class="v"></span><span id="v5" class="v"></span></main>`,
    {url:'https://viapatrum.org/scripture/john/20/#v4',runScripts:'outside-only',pretendToBeVisual:true});
  t.after(()=>w.close());
  const doc=w.document, src=()=>doc.querySelector('.vp-view img').getAttribute('src');
  const later=()=>new Promise(resolve=>setImmediate(resolve));
  let done;
  w.matchMedia=()=>({matches:true});
  w.Image.prototype.decode=async function(){ if(this.getAttribute("src")==='/tomb') await new Promise(resolve=>{done=resolve;}); };
  w.eval(script);
  await later();
  assert.equal(src(),'/run','direct link starts at the preceding scene, even with motion off');
  doc.getElementById('v5').classList.add('lv-on');
  await later();
  assert.ok(done);
  doc.getElementById('v1').classList.add('lv-on');
  await later();
  done();
  await later();
  assert.equal(src(),'/dawn','a slow decode must not replace the latest narration cue');
  assert.equal(doc.querySelectorAll('.vp-view img').length,1);
  doc.getElementById('v1').getBoundingClientRect=()=>({top:10,bottom:50});
  doc.getElementById('v5').getBoundingClientRect=()=>({top:800,bottom:840});
  w.dispatchEvent(new w.Event('scroll'));
  await new Promise(resolve=>w.requestAnimationFrame(resolve));
  await later();
  assert.equal(src(),'/dawn','the programmatic scroll preserves the narration cue');
  w.dispatchEvent(new w.Event('wheel'));
  w.dispatchEvent(new w.Event('scroll'));
  await new Promise(resolve=>w.requestAnimationFrame(resolve));
  await later();
  assert.equal(src(),'/run','manual scroll follows the visible text');
});
test('seeking within one verse shows the current word immediately, normal playback keeps smooth scrolling', async t => {
  const {window:w} = new JSDOM(`<div data-bx data-tr="web"><div class="bx-text" data-book="john" data-chap="6">
    <div class="bx-listen" data-web-audio="voice.mp3" data-web-listen="/times" data-web-dur="20">
      <button class="bx-listen-play"></button><button class="bx-listen-rate"></button>
      <div class="rdl-bar"><span class="rdl-fill"></span></div><span class="rdl-time"></span>
    </div>
    <div class="v" data-v="1"><span class="vt">First second</span></div>
    <div class="v" data-v="2"><span class="vt">Third</span></div>
  </div></div>`, { runScripts:'outside-only' });
  t.after(() => w.close());
  const media = new w.EventTarget(), scrolls = [];
  Object.assign(media, { currentTime:0, paused:true, duration:20, readyState:4, play(){ this.paused=false; } });
  w.Audio = function(){ return media; };
  w.fetch = async url => ({ok:true, json:async () => url === '/times'
    ? {verses:[{v:1,w:[0,4],e:10},{v:2,w:[10],e:20}]}
    : [[1,'First second'],[2,'Third']]});
  w.HTMLElement.prototype.scrollIntoView = function(opts){ scrolls.push([this.textContent,opts.behavior]); };
  w.eval(readFileSync(new URL('../assets/bx-listen.js',import.meta.url),'utf8'));
  w.document.querySelector('.bx-listen-play').click();
  await new Promise(resolve => setImmediate(resolve));
  const bar=w.document.querySelector('.rdl-bar');
  bar.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight'}));
  assert.equal(w.document.querySelector('.lw-on').textContent,'second');
  assert.deepEqual(scrolls.at(-1),['second','instant']);
  media.currentTime=1;
  media.dispatchEvent(new w.Event('seeked'));
  assert.deepEqual(scrolls.at(-1),['First','instant']);
  media.currentTime=11;
  media.dispatchEvent(new w.Event('timeupdate'));
  assert.deepEqual(scrolls.at(-1),['Third','smooth']);
  const desk=w.document.createElement('aside');
  desk.className='bx-desk is-open';
  w.document.querySelector('[data-bx]').append(desk);
  desk.getBoundingClientRect=()=>({left:0,top:300});
  w.document.querySelector('.lw-on').getBoundingClientRect=()=>({right:220,top:400,bottom:425});
  const before=scrolls.length;
  media.dispatchEvent(new w.Event('seeked'));
  assert.equal(scrolls.length,before+1,'the current word is below the commentary edge');
  desk.getBoundingClientRect=()=>({left:650,top:80});
  media.dispatchEvent(new w.Event('seeked'));
  assert.equal(scrolls.length,before+1,'a side panel leaves the current word in view');
  desk.getBoundingClientRect=()=>({left:0,top:300});
  const first=w.document.querySelector('[data-v="1"]');
  first.getBoundingClientRect=()=>({right:255,top:110,bottom:440,height:330});
  const words=first.querySelectorAll('.lw');
  words[0].getBoundingClientRect=()=>({right:220,top:118,bottom:143});
  words[1].getBoundingClientRect=()=>({right:220,top:400,bottom:425});
  media.currentTime=1;
  media.dispatchEvent(new w.Event('timeupdate'));
  assert.equal(scrolls.length,before+1,'the start of a long verse is already visible');
  media.currentTime=5;
  media.dispatchEvent(new w.Event('timeupdate'));
  assert.deepEqual(scrolls.at(-1),['second','smooth'],'stay with the words of a long verse above the notes');
  media.dispatchEvent(new w.Event('timeupdate'));
  assert.equal(scrolls.length,before+2,'only scroll when the word changes');

  media.currentTime=3.98;
  media.dispatchEvent(new w.Event('timeupdate'));
  assert.equal(w.document.querySelector('.lw-on').textContent,'second','allow for the next frame during playback');
  media.paused=true;
  media.dispatchEvent(new w.Event('seeked'));
  assert.equal(w.document.querySelector('.lw-on').textContent,'First','a paused seek must not advance a short word');
  media.currentTime=3.999998;
  media.dispatchEvent(new w.Event('seeked'));
  assert.equal(w.document.querySelector('.lw-on').textContent,'second','Chrome can report a seek a few microseconds early');
  media.currentTime=4;
  media.dispatchEvent(new w.Event('seeked'));
  assert.equal(w.document.querySelector('.lw-on').textContent,'second','switch at the exact word boundary');
});

test('work passages are searchable, including words beyond 400 characters',async()=>{
  const dom=mount(catalog);await settle();
  const row=index.find(r=>r.kind==='work'&&(r.text||'').length>600);
  query(dom,row.text.slice(450,510));await settle();
  assert.ok([...dom.window.document.querySelectorAll('#passage-results a')].some(a=>a.getAttribute('href')===row.href));
  dom.window.close();
});
test('failed passage index yields no hits; healthy fetch recovers',async()=>{
  const bad=mount(catalog,'/works/',async()=>({ok:false}));
  await settle();
  query(bad,searchPhrase);await settle();
  assert.equal(bad.window.document.querySelectorAll('#passage-results a').length,0);
  bad.window.close();
  const good=mount(catalog,'/works/',site);
  await settle();
  query(good,searchPhrase);await settle();
  assert.ok(good.window.document.querySelector('#passage-results a'));
  good.window.close();
});
test('invalid filters fall back to All and empty author search hides rows',async()=>{
  const dom=mount(catalog,'/works/?filter=invalid');await settle();
  assert.equal(dom.window.document.querySelector('[data-filter="all"]').getAttribute('aria-pressed'),'true');
  assert.ok(dom.window.document.querySelector('#works-list.author-catalog'));
  const total=dom.window.document.querySelectorAll('#works-list > li.author-entry').length;
  assert.ok(total>0);
  query(dom,'zzzznonexistent');await settle();
  assert.equal(dom.window.document.querySelectorAll('#works-list > li.author-entry:not([hidden])').length,0);
  query(dom,'');await settle();
  assert.equal(dom.window.document.querySelectorAll('#works-list > li.author-entry:not([hidden])').length,total);
  dom.window.close();
});
test('phone Menu opens the primary nav; Escape and a tap outside close it (AGENTS rule 4)',()=>{
  const dom=mount(reader);const doc=dom.window.document;const toggle=doc.querySelector('.nav-toggle');
  const nav=doc.querySelector('#site-nav');
  assert.ok(nav);
  assert.ok(toggle);
  assert.equal(toggle.textContent.trim(),'Menu','labelled Menu, not a bare icon');
  assert.equal(toggle.getAttribute('aria-expanded')||'false','false');
  assert.ok(doc.querySelectorAll('#site-nav a').length>=5);
  const key=(k)=>doc.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:k,bubbles:true}));
  toggle.click();
  assert.ok(nav.classList.contains('is-open'));
  assert.equal(toggle.getAttribute('aria-expanded'),'true');
  nav.querySelector('a').focus();
  key('Escape');
  assert.ok(!nav.classList.contains('is-open'),'Escape closes the Menu');
  assert.equal(toggle.getAttribute('aria-expanded'),'false');
  assert.equal(doc.activeElement,toggle,'focus returns to Menu');
  toggle.click();
  assert.ok(nav.classList.contains('is-open'));
  nav.querySelector('a').addEventListener('click',(e)=>e.preventDefault());
  nav.querySelector('a').click();
  assert.ok(nav.classList.contains('is-open'),'a tap inside the Menu keeps it open');
  doc.querySelector('main, h1').click();
  assert.ok(!nav.classList.contains('is-open'),'a tap outside closes the Menu');
  assert.equal(toggle.getAttribute('aria-expanded'),'false');
  dom.window.close();
});
test('Contents jump target exists on reader pages',()=>{
  const dom=mount(reader);const doc=dom.window.document;
  const contents=doc.querySelector('#contents');
  assert.ok(contents);
  assert.ok(doc.querySelector('a[href="#contents"], .reader-quick a, a.reader-top'));
  contents.open=true;
  assert.equal(contents.open,true);
  contents.querySelector('summary')?.click();
  dom.window.close();
});

test('author catalog loads the passage shards once',async()=>{
  const seen=[];
  let calls=0;
  const dom=mount(catalog,'/works/',async(u)=>{
    const p=String(u);
    seen.push(p);
    if(p.includes('/data/search/manifest.json'))calls++;
    return site(u);
  });
  await settle();query(dom,'numbering');await settle();assert.equal(calls,1);
  query(dom,'numbers');await settle();assert.equal(calls,1);
  assert.ok(!seen.some((u)=>u.includes('search-index.json')));
  dom.window.close();
});

test('library progress line on About matches pipeline counts', ()=>{
  const html=readFileSync(new URL('about/index.html',DIST),'utf8');
  const q=JSON.parse(readFileSync(new URL('data/progress.json',DIST),'utf8'));
  const dom=new JSDOM(html,{url:'https://viapatrum.org/about/'});
  const s=dom.window.document.querySelector('#explore-progress');assert.ok(s);
  assert.match(s.textContent,new RegExp(`${q.published_works} works live`));
  const fmt=n=>Number(n).toLocaleString("en-US");
  assert.match(s.textContent,new RegExp(`${fmt(q.corpus_translated_sections)} of ${fmt(q.corpus_total_sections)} sections translated`));
  assert.match(s.textContent,new RegExp(`${q.held_works} held for review`));
  dom.window.close();
});

test('home: favicon, today passage, deduped daily pool, one focus row, each link once', ()=>{
  const html=readFileSync(new URL('index.html',DIST),'utf8');
  const dom=new JSDOM(html,{url:'https://viapatrum.org/'});
  const doc=dom.window.document;
  assert.ok(doc.querySelector('link[rel="icon"]'),'favicon link present');
  assert.match(doc.querySelector('link[rel="icon"]').getAttribute('href'),/\/assets\/favicon\.svg/);
  assert.match(doc.title,/^Via Patrum/);
  const card=doc.querySelector('[data-daily]');
  assert.ok(card,'today passage card');
  assert.ok(card.querySelector('.vp-daily-q').textContent.split(/\s+/).length>=14);
  // The day's pair opens the page (owner 2026-12-29): the verse is the h1, then the cross, then its Father; the rest follows.
  assert.deepEqual([...doc.querySelectorAll('h1')],[card.querySelector('.vp-sc-ref')],'the Scripture reference is the one h1');
  assert.equal(doc.querySelector('.vp-home').firstElementChild,card.parentElement,'daily pair comes first');
  assert.deepEqual([...card.children].map(e=>e.className),['vp-sc','vp-seal','vp-byline','vp-quote','vp-source','vp-daily-more']);
  assert.ok(card.querySelector('h2.vp-byline > .vp-daily-a + .vp-daily-d'),'dates sit with the author');
  const citation=card.querySelector('.vp-sc-q + .vp-sc-ref .vp-sc-h');
  assert.match(citation.textContent,/\S+ · BSB$/,'the verse is followed by its reference and translation');
  assert.equal(citation.querySelector('abbr').title,'Berean Standard Bible');
  assert.match(card.querySelector('.vp-sc-h').getAttribute('href'),/^\/scripture\/[^/]+\/\d+\//,'reference opens its chapter without scripts');
  assert.match(card.querySelector('.vp-daily-h').getAttribute('href'),/^\/(works|e)\//,'source opens the text without scripts');
  const pool=JSON.parse(readFileSync(new URL('data/daily.json',DIST),'utf8'));
  assert.ok(pool.length>=30,'daily pool too small: '+pool.length);
  const roman={i:'1',ii:'2',iii:'3',iv:'4',v:'5',vi:'6',vii:'7',viii:'8',ix:'9',x:'10'};
  const seen=new Set();
  for(const r of pool){
    assert.ok(!r.c.startsWith(r.a+' — '),'citation repeats author: '+r.c);
    const key=(r.a+' '+r.c).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).map(t=>roman[t]||t).join(' ');
    assert.ok(!seen.has(key),'duplicate daily entry: '+r.c); seen.add(key);
  }
  // One focus (owner 2026-10-18), as one row of four badges (owner 2026-11-04): one link each, in this order.
  const focus=doc.querySelector('.vp-focus');
  assert.ok(focus,'focus row');
  const items=[...focus.querySelectorAll(':scope > li')];
  assert.equal(items.length,4,'four badges');
  assert.ok(items.every(li=>li.querySelectorAll('a').length===1),'each badge is exactly one link');
  const hrefs=items.map(li=>li.querySelector('a').getAttribute('href'));
  assert.equal(hrefs[0],'/listen/');
  assert.ok(hrefs[1].startsWith('https://www.youtube.com/'),'YouTube badge');
  assert.ok(hrefs[2].startsWith('https://apps.apple.com/'),'App Store badge');
  assert.equal(hrefs[3],'/games/','Games badge goes to the page that lists every game');
  const yt=items[1].querySelector('a.yt-badge');
  assert.ok(yt && yt.querySelector('svg rect[fill="#FF0000"]') && yt.querySelector('b').textContent==='YouTube','YouTube badge keeps the red play mark and the name');
  assert.ok(items[2].querySelector('a.app-badge img[src="/assets/app-store-badge.svg"]'),'Apple badge unaltered');
  assert.deepEqual(items.filter((_,k)=>k!==2).map(li=>li.querySelector('.vp-badge-txt b').textContent),['Listen','YouTube','Games'],'badge names');
  assert.ok(!focus.querySelector('.k, .t, .l'),'old card labels and descriptions gone');
  assert.ok(!doc.querySelector('.vp-road, .vp-doors, .vp-chips, .vp-keep, .play-promo'),'old directory blocks gone');
  // Unified navigation (owner 2026-11-24): Home and inner pages share the exact same 6 links and header search.
  const norm=(h)=>h.replace(/^https:\/\/viapatrum\.org/,'').replace(/[?#].*$/,'');
  // Today's first button opens the book AT the passage (owner 2 Dec 2026): /works/<book>/#s2 is a different place
  // from the same book's first page on the shelf, so a link into a section keeps its anchor here. Any other
  // repeat, and two links to the same section, still fail.
  const place=(h)=>/^\/works\/[^?#]+#s[\w.:-]+$/.test(h.replace(/^https:\/\/viapatrum\.org/,''))?h.replace(/^https:\/\/viapatrum\.org/,''):norm(h);
  const body=[...doc.querySelectorAll('main a[href]')].map(a=>place(a.getAttribute('href'))).filter(h=>!h.startsWith('#'));
  const dup=body.filter((h,i)=>body.indexOf(h)!==i);
  assert.deepEqual(dup,[],'repeated links in the home body');
  const homeNav=[...doc.querySelectorAll('#site-nav a[href]')].map(a=>norm(a.getAttribute('href')));
  assert.ok(doc.querySelector('.header-tools .header-search'),'header search present on home for consistent layout');
  // Ask hints: fixed accessible name, rotating hint list from real topics.
  const q=doc.querySelector('#home-q');
  assert.equal(q.getAttribute('aria-label'),'Ask what the Fathers said');
  const hints=JSON.parse(q.dataset.hints);
  assert.ok(hints.length>=5&&hints.every(h=>/^Ask about .+…$/.test(h)),'hints');
  assert.equal(q.getAttribute('placeholder'),hints[0]);
  dom.window.close();
  // Every page keeps the exact same menu (no disappearing tabs).
  const works=page('works/index.html');
  const worksNav=[...works.querySelectorAll('#site-nav a[href]')].map(a=>norm(a.getAttribute('href')));
  assert.deepEqual(homeNav,worksNav,'home and works keep identical nav links');
  assert.deepEqual(worksNav.slice(0,6),['/scripture/','/works/','/authors/','/explore/','/listen/','/games/'],'menu order (owner 2026-12-29)');
  assert.ok(works.querySelector('.site-footer a[href="/topics/"]'),'Topics stays one tap away, in the footer');
  assert.ok(works.querySelector('.brand svg.vp-cross[aria-hidden="true"]'),'gold cross in the wordmark');
  assert.equal(works.querySelector('.brand').textContent,'Via Patrum');
});

const page=(p)=>new JSDOM(readFileSync(new URL(''+p,DIST),'utf8'),{url:'https://viapatrum.org/'+p.replace(/index\.html$/,'')}).window.document;

test('question page timeline: one row per claim, stance marks link to passages', ()=>{
  const doc=page('topics/against-docetism/index.html');
  const rows=[...doc.querySelectorAll('#over-time .tl-row')];
  assert.equal(rows.length,2);
  const appeared=rows.find(r=>/only in appearance/i.test(r.querySelector('.tl-claim-text').textContent));
  assert.ok(appeared,'rival claim row present');
  const denies=appeared.querySelectorAll('.tl-pt.denies');
  assert.ok(denies.length>=1,'a writer rejects appearance-only');
  assert.match(denies[0].textContent,/Ignatius/);
  for(const m of denies){
    assert.match(m.getAttribute('aria-label'),/rejects this/);
    const href=m.getAttribute('href');
    assert.ok(href&&(href.startsWith('#')?doc.getElementById(href.slice(1)):href.startsWith('/e/')),'mark links to its passage: '+href);
  }
  assert.match(appeared.querySelector('.tl-tally').textContent,/reject/);
});

test('free will: later turn sits in time order and the summary voice is labeled', ()=>{
  const doc=page('topics/free-will/index.html');
  assert.ok(doc.querySelector('#over-time .tl-turn'),'turn line on the timeline');
  assert.ok(doc.querySelector('.tl-pt.contrast'),'Augustine summary mark');
  const voices=[...doc.querySelector('.voices').children].filter(e=>e.tagName!=='H2');
  const turn=voices.findIndex(e=>e.querySelector&&e.querySelector('#turn')||e.id==='turn');
  assert.ok(turn>0,'turn placed among voices, not first');
  assert.match(doc.querySelector('.contrast-card .meta').textContent,/not yet in this library/);
});

test('where the churches stand: one answer list per dividing question, no topic cards (redesign 2026-10-14)', ()=>{
  // Owner-approved redesign: the dividing questions only, as answer lists; the topic
  // over-time timelines live on each topic page (#over-time).
  const doc=page('explore/churches/index.html');
  assert.equal(doc.querySelector('h1').textContent,'Where the churches stand');
  assert.equal(doc.querySelectorAll('.ot-card').length,0,'no topic or lane cards');
  assert.equal(doc.querySelectorAll('.tl-lane, .tl-pos').length,0,'no lanes on the overview');
  const qs=JSON.parse(readFileSync(new URL('../data/explore/doctrine_questions.json',import.meta.url),'utf8'));
  const cards=doc.querySelectorAll('article.cq');
  assert.equal(cards.length,qs.length);
  for(const c of cards){
    const href=c.querySelector('h3 a').getAttribute('href');
    assert.ok(href==='/explore/'+c.id+'/'||href==='/explore/churches/'+c.id+'/',href);
    assert.match(readFileSync(new URL(href.slice(1)+'index.html',DIST),'utf8'),/class="bpositions"/,'positions on '+c.id);
    assert.ok(c.querySelectorAll('.cq-pos[data-trads]').length>=2,'answers on '+c.id);
    const early=c.querySelector('.cq-early a');
    if(early){
      const e=early.getAttribute('href');
      assert.match(readFileSync(new URL(e.slice(1)+'index.html',DIST),'utf8'),/class="answer-box"/,'early link to a Timeline question: '+e);
    }
  }
  assert.ok(doc.querySelectorAll('.cq-early a').length>=20,'most questions link to what the early Church said');
  assert.ok(!doc.querySelector('a[href^="/beliefs"]'),'no Beliefs link');
  assert.equal(doc.querySelector('a[href="/creeds/"]').textContent,'Creeds and churches');
  assert.match(readFileSync(new URL('_redirects',DIST),'utf8'),/^\/beliefs\/:id\/ \/explore\/:id\/ 301$/m);
});

test('beliefs: eleven church chips, four new questions, new churches filter (owner 2026-10-06)', ()=>{
  const want=['All','Catholic','Orthodox','Oriental Orthodox','Church of the East','Lutheran','Reformed','Anglican','Methodist','Baptist','Anabaptist','Pentecostal'];
  for(const f of ['explore/churches/index.html','explore/christ-natures/index.html']){
    const chips=[...page(f).querySelectorAll('.bfilter .bchip')];
    assert.deepEqual(chips.map(c=>c.textContent.trim()),want,'chip row on '+f);
    assert.equal(chips.filter(c=>c.getAttribute('aria-pressed')==='true').length,1);
  }
  const doc=page('explore/churches/index.html');
  for(const id of ['spiritual-gifts','sanctification','christ-natures','millennium']){
    const card=doc.getElementById(id);
    assert.ok(card?.matches('article.cq'),'question '+id);
    assert.equal(card.querySelector('h3 a').getAttribute('href'),'/explore/'+id+'/');
    const q=page('explore/'+id+'/index.html');
    assert.equal(q.querySelectorAll('.bpos[data-trads]').length,3,'three positions on '+id);
  }
  // A new church is placed and a divided one is named in a note line.
  const cn=page('explore/christ-natures/index.html');
  assert.ok(cn.querySelector('.bpos[data-trads~="oriental-orthodox"]'));
  assert.ok(cn.querySelector('.bpos[data-trads~="church-of-the-east"]'));
  assert.match(cn.querySelector('.bnotes').textContent,/Coptic and Ethiopian/);
  const ep=page('explore/churches/eucharist-presence/index.html');
  assert.ok(ep.querySelector('.tl-row[data-trads~="methodist"]'),'a question with enough passages keeps its chart');
  assert.match(ep.querySelector('.bnotes').textContent,/Anabaptist:\s*Divided\./);
  assert.equal(ep.querySelector('a[data-tl]').getAttribute('href'),'/explore/eucharist-presence/','early link not moved');
});

test('timeline: 100 reader questions, static pages with quotes and the chart (owner 2026-10-13)', ()=>{
  const doc=page('explore/index.html');
  assert.equal(doc.querySelector('.tl h1').textContent,'Topics & Questions Through Time');
  const links=[...doc.querySelectorAll('.tl .group li:not(.topic-item) > a')];
  assert.equal(links.length,100,'every question links to its page');
  assert.ok(doc.querySelectorAll('.tl .group li.topic-item > a').length>=50,'doctrinal topics merged into Timeline');
  assert.ok(doc.querySelector('#q[type="search"]'));
  assert.equal(doc.querySelector('a[href="/explore/churches/"]').textContent,'Where the churches stand');
  const s=JSON.parse(readFileSync(new URL('data/timeline-search.json',DIST),'utf8'));
  assert.equal(s.questions.length,100); assert.ok(s.quotes.length>500);
  const q=page('explore/infant-baptism/index.html');
  assert.equal(q.querySelector('.tl h1').textContent,'Did the early Church baptize infants?');
  assert.ok(q.querySelectorAll('.tl .card blockquote.q').length>=10,'quotes are in the HTML, not drawn by script');
  assert.ok(q.querySelector('.tl .card .orig[hidden]'),'original text is in the page');
  assert.ok(q.querySelector('#tl-data'));
  assert.ok(q.querySelector('a[href="/explore/baptism-subjects/"]'),'links to where each church stands');
  const ep=page('explore/eucharist-presence/index.html');
  assert.ok(ep.querySelector('.tl .answer-box'),'question page took the shared id');
  assert.ok(ep.querySelector('a[href="/explore/churches/eucharist-presence/"]'));
  assert.match(readFileSync(new URL('explore/churches/index.html',DIST),'utf8'),/<h1>Where the churches stand<\/h1>/);
});

test('creeds and churches page: timeline, eleven cards, reviewed dates (owner 2026-10-06)', ()=>{
  const doc=page('creeds/index.html');
  assert.equal(doc.querySelector('h1').textContent,'Creeds and churches');
  assert.equal(doc.querySelectorAll('.ch-card').length,11);
  assert.ok(doc.querySelector('link[href^="/assets/creeds.css"]'));
  assert.match(doc.querySelector('#c-filioque').textContent,/Lateran IV \(1215\).*Lyon II \(1274\).*Florence \(1439\)/s);
  assert.match(doc.querySelector('#k-methodist').textContent,/1784/);
  assert.equal(doc.querySelectorAll('#site-nav a[href="/creeds/"]').length,0,'creeds stays under Timeline, not a nav item');
  assert.equal(doc.querySelector('.crumbs a[href="/explore/"]').textContent,'Timeline');
});

test('history page: Did Christ die for all? (owner approved 2026-10-27, preview first)', ()=>{
  const doc=page('history/christ-died-for-all/index.html');
  assert.equal(doc.querySelectorAll('h1').length,1);
  assert.equal(doc.querySelector('h1').textContent,'Did Christ die for all?');
  assert.ok(doc.querySelector('link[href^="/assets/history.css"]'));
  assert.equal(doc.querySelectorAll('#site-nav a[href="/history/christ-died-for-all/"]').length,0,'stays under Timeline, not a nav item');
  assert.equal(doc.querySelector('.crumbs a[href="/explore/"]').textContent,'Timeline');
  assert.equal(doc.querySelectorAll('.hp-quote').length>=40,true,'verified quotations are shown');
  assert.ok(doc.querySelectorAll('.hp-review').length>=6,'unchecked topics say Under review');
  for(const q of doc.querySelectorAll('.hp-quote')){
    assert.ok(q.querySelector('figcaption a[href^="https://"]'),'each quotation links its source');
    assert.ok(q.querySelector('figcaption cite').textContent.length>3,'each quotation names its work');
  }
  const html=doc.documentElement.outerHTML;
  assert.doesNotMatch(html,/[\u2014\u2013]/,'no em or en dashes on the page');
  assert.doesNotMatch(doc.querySelector('main').textContent,/Quod ergo|Christus ergo est sacerdos|Graebner|Speculum Christianum/,'unverified wording stays out');
  assert.match(doc.querySelector('.hp-fair').textContent,/and those only/);
  assert.ok(doc.querySelectorAll('.hp-timeline li').length>=12);
  assert.match(doc.querySelector('meta[property="og:image"]').content,/\/assets\/og\/christ-died-for-all\.png(\?v=[a-f0-9]+)?$/);
  const tl=page('explore/index.html');
  assert.ok(tl.querySelector('a[href="/history/christ-died-for-all/"]'),'linked once, from the Timeline page');
  assert.ok(readFileSync(new URL('assets/og/christ-died-for-all.png',DIST)).length>10000);
  assert.match(readFileSync(new URL('sitemap-pages.xml',DIST),'utf8'),/<loc>https:\/\/viapatrum\.org\/history\/christ-died-for-all\/<\/loc>/);
});

test('favicon files ship in dist', ()=>{
  assert.ok(readFileSync(new URL('favicon.ico',DIST)).length>100);
  assert.match(readFileSync(new URL('assets/favicon.svg',DIST),'utf8'),/<svg/);
});

test('link hover system ships in built CSS', ()=>{
  const css=readFileSync(new URL('assets/site.css',DIST),'utf8');
  const hovers=(css.match(/:hover/g)||[]).length;
  assert.ok(hovers>=40,'expected site-wide :hover coverage, got '+hovers);
  const focus=(css.match(/:focus-visible/g)||[]).length;
  assert.ok(focus>=20,'expected focus-visible parity, got '+focus);
  assert.match(css,/\.card-list li a:hover/,'works-list row hover missing');
  assert.match(css,/\.topic-list li a:hover/,'topic-list row hover missing');
  assert.match(css,/\.related li a:hover/,'related row hover missing');
  assert.match(css,/inset [23]px 0 0 var\(--gold-deep\)/,'gold leading rule missing');
  assert.match(css,/\.site-nav a:hover/,'nav hover missing');
  assert.match(css,/prefers-reduced-motion/,'reduced-motion handling missing');
  assert.ok(!/purple|indigo|violet/i.test(css),'forbidden hue in CSS');
  // Only the painting can zoom. Links and the reading must stay still.
  const drift = /@keyframes vp-drift\s*\{\s*from\s*\{[^{}]*\}\s*to\s*\{[^{}]*\}\s*\}/;
  assert.match(css,drift);
  for (const [,selector,body] of css.replace(drift,'').matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (/^\.vp-art img(?: \+ img)?$/.test(selector.trim())) continue;
    assert.doesNotMatch(body,/\bscale\s*[:(]|\bvp-drift\b/i,selector.trim());
  }
});

test('free library: /downloads/ and Keep this book link only uploaded files (owner 2026-10-22)', ()=>{
  let names;
  try { names=JSON.parse(readFileSync(new URL('data/library-files.json',DIST),'utf8')); } catch { return; } // no uploads yet: page not built
  const keys=Object.keys(names);
  assert.ok(keys.length>0,'library-files.json lists uploaded files');
  const doc=page('downloads/index.html');
  const links=[...doc.querySelectorAll('a.dl-f, a.dl-b, a.keep-f')].map(a=>a.getAttribute('href'));
  assert.ok(links.length>0);
  for(const h of links){ assert.match(h,/^\/dl\//); assert.ok(names[h.slice(4)],'linked file is uploaded: '+h); }
  assert.equal(doc.querySelector('[data-buy], .lemonsqueezy-button, [data-open-key]'),null,'no checkout or key entry');
  assert.ok(!/\$\d/.test(doc.querySelector('.dl-hero').textContent),'no price on the free shelf');
  assert.ok(doc.querySelector('script[src^="/assets/downloads.js"]'));
  assert.match(readFileSync(new URL('./generate_works_gate.py',import.meta.url),'utf8'),/"\/dl\/\*"/,'/dl/* is routed to functions');
});

test('scripture: no gift link beside licensed Bible text; YouVersion versions are wired (2026-10-22)', ()=>{
  const doc=page('scripture/john/3/index.html');
  assert.equal(doc.querySelector('a[href*="sponsors"]'),null,'no Sponsors link on a Scripture page');
  assert.ok(page('about/index.html').querySelector('a[href*="sponsors"]'),'other pages keep the Sponsors link');
  const tools=doc.querySelector('.bx-tools[data-yv-key]');
  if(!tools) return; // built without the YouVersion key
  assert.ok(doc.querySelector('button[data-tr="niv"][data-yv="111"]'),'NIV from YouVersion');
  assert.equal(doc.querySelector('button[data-tr="niv"][data-remote]'),null,'NIV no longer from bolls.life');
  assert.equal(doc.querySelector('.bx-text').dataset.usfm,'JHN');
  const opts=[...doc.querySelectorAll('[data-tr-more] option[data-yv]')].map(o=>o.textContent);
  assert.ok(opts.includes('NASB 1995')&&!opts.some(o=>/TPT|Passion/.test(o)),'More menu: established versions only');
});

test('scripture: the painted John 1 reader opens from Scripture, John and John 1', async ()=>{
  const { existsSync } = await import('node:fs');
  const url='/scripture/john/1/read/', built=existsSync(new URL(url.slice(1)+'index.html',DIST));
  for(const p of ['scripture/','scripture/john/','scripture/john/1/'])
    assert.equal(page(p+'index.html').querySelectorAll(`main a.btn[href="${url}#john-1-1-18"]`).length,built?1:0,p); // the bare route opens at verse 29
  const hrefs=(p,sel)=>[...page(p).querySelectorAll(sel)].map(a=>a.getAttribute('href'));
  const books=hrefs('scripture/index.html','.sc-books a');
  assert.equal(books.length,66);
  assert.ok(books.includes('/scripture/john/'));
  assert.deepEqual(hrefs('scripture/john/index.html','.sc-chaps a'),Array.from({length:21},(_,i)=>`/scripture/john/${i+1}/`));
});

test('scripture: only real chapters get pages; Greek Psalm numbers are refiled (audit 2026-10-06)', async ()=>{
  const { readdirSync, existsSync } = await import('node:fs');
  const { gunzipSync } = await import('node:zlib');
  const bsb=JSON.parse(gunzipSync(readFileSync(new URL('../data/bibles/bsb.json.gz',import.meta.url))).toString('utf8'));
  const slug=(b)=>(b==='Psalm'?'Psalms':b).toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
  const count={}; for(const [b,cs] of Object.entries(bsb.books)) count[slug(b)]=Object.keys(cs).length;
  const extra=new Set(['daniel/13','daniel/14','psalms/151']);
  const root=new URL('scripture/',DIST);
  const over=[];
  for(const b of readdirSync(root)){ if(!count[b]) continue;
    for(const n of readdirSync(new URL(b+'/',root))) if(/^\d+$/.test(n)&&+n>count[b]&&!extra.has(b+'/'+n)) over.push(b+'/'+n); }
  assert.deepEqual(over,[],'no chapter page past the BSB count');
  const sm=readFileSync(new URL('sitemap-scripture.xml',DIST),'utf8');
  const bad=[...sm.matchAll(/\/scripture\/([^/]+)\/(\d+)\//g)].filter(m=>count[m[1]]&&+m[2]>count[m[1]]&&!extra.has(m[1]+'/'+m[2]));
  assert.equal(bad.length,0,'sitemap has no missing chapters');
  const desk=(p)=>[...page(p).querySelectorAll('.sc-list li')].map(li=>li.textContent);
  const ashamed=(t)=>/Fragments on the Psalms §216/.test(t)&&/not be ashamed/.test(t);
  assert.ok(!desk('scripture/psalms/118/index.html').some(ashamed),'Didymus on Greek Psalm 118:6 left our Psalm 118');
  assert.ok(desk('scripture/psalms/119/index.html').some(ashamed),'and sits on Psalm 119');
  assert.ok(desk('scripture/psalms/22/index.html').some(t=>/Against Marcion 3\.19/.test(t)),'Tertullian on Psalm 22');
  assert.ok(desk('scripture/psalms/110/index.html').some(t=>/Divine Institutes 4\.14/.test(t)),'Lactantius on Psalm 110');
  // A cite with no verse moves chapter only: it stays "on the chapter as a whole".
  const sec=(p,sel)=>[...page(p).querySelectorAll(sel+' .sc-list li')].map(li=>li.textContent);
  assert.ok(sec('scripture/psalms/22/index.html','.desk-home').some(t=>/Against Marcion 3\.19/.test(t)),'Tertullian 3.19 on Psalm 22 as a whole');
  assert.ok(sec('scripture/psalms/110/index.html','.desk-home').some(t=>/Divine Institutes 4\.14/.test(t)),'Lactantius 4.14 on Psalm 110 as a whole');
  // Greek verse numbers count the title: Greek 17:40 is our 18:39.
  assert.ok(sec('scripture/psalms/18/index.html','.desk-verse[data-for="39"]').some(t=>/shackled all who rise up/.test(t)),'Greek 17:40 on our 18:39');
  // Greek 115:1 is our 116:10, so Greek 115:2 is our 116:11.
  assert.ok(sec('scripture/psalms/116/index.html','.desk-verse[data-for="11"]').some(t=>/empty and a falsehood/.test(t)),'Greek 115:2 on our 116:11');
  // "LXX/Vulgate Psalms 13:1" beside "Psalm 14:1" is the same verse: not listed on our Psalm 13.
  assert.ok(!desk('scripture/psalms/13/index.html').some(t=>/To Florus §3\.9/.test(t)),'LXX-labelled cite left our Psalm 13');
  assert.match(page('scripture/psalms/114/index.html').querySelector('.bx-psalm-note').textContent,/their Psalm\s114 is our Psalm\s116\b/);
  assert.match(page('scripture/psalms/113/index.html').querySelector('.bx-psalm-note').textContent,/their Psalm\s113 is our Psalms\s114 and 115\b/);
  assert.ok(!/numbered differently/.test(page('scripture/daniel/13/index.html').body.textContent),'Susanna is not "numbered differently"');
  assert.ok(existsSync(new URL('scripture/daniel/13/index.html',DIST)),'Susanna keeps its page');
});

test('authors: dates on every row but known gaps, no "0 passages", Augustine on the standard hub (audit 2026-10-06)', ()=>{
  const doc=page('authors/index.html');
  const rows=[...doc.querySelectorAll('.card-list > li > a')];
  // Georgius Peccator waits for dating research (his hymn is also counted as Synesius' Hymn 10).
  // Theodorus (pg86a) is undated on purpose (d565021c; check_catalogue allows it too).
  const undated=rows.filter(a=>!a.querySelector('.author-dates')).map(a=>a.getAttribute('href'));
  assert.deepEqual(undated.filter(h=>h!=='/authors/georgius-peccator/'&&h!=='/authors/theodorus-pg86a/'),[]);
  assert.ok(!rows.some(a=>/\b0 (passages|works)\b/.test(a.textContent)));
  const aug=page('authors/augustine-of-hippo/index.html');
  assert.ok(aug.querySelector('.fa-head .author-dates'),'Augustine hub shows dates');
  assert.ok(aug.querySelector('.fa-head .fa-bio'),'and the bio');
  assert.ok(!/Explore/.test(aug.body.textContent),'no leftover Explore wording');
  // A letter is not a person: no "fl.", and the hub copy reads as a text.
  const dio=page('authors/mathetes-epistle-to-diognetus/index.html');
  assert.doesNotMatch(dio.querySelector('.fa-head .author-dates')?.textContent||'',/\bfl\./);
  assert.ok(!/What Letter to Diognetus said/.test(dio.body.textContent));
});

// ---- S-search (sketch 1): results first, Matching works by title ----
const doc=(dom)=>dom.window.document;
const tpl=()=>{const d=new JSDOM(catalog);return [...d.window.document.querySelector('#works-by-title').content.querySelectorAll('li.title-entry')];};
test('search blocks run Matching works, By meaning, Passages, Writers',()=>{
  const d=new JSDOM(catalog).window.document;
  const ids=['#works-status','#title-hits','#meaning-hits','#passage-hits','#writers-h','#works-list'].map(s=>d.querySelector(s));
  assert.ok(ids.every(Boolean));
  for(let i=1;i<ids.length;i++) assert.ok(ids[i-1].compareDocumentPosition(ids[i])&4,'order at '+i);
  assert.equal(d.querySelector('#passage-hits h2').textContent,'Passages');
  assert.equal(d.querySelector('#title-hits h2').textContent,'Matching works');
});
test('a work title search lists that work once, first, linking to the reader',async()=>{
  const li=tpl().find(l=>/Witch of Endor/i.test(l.textContent))||tpl()[0];
  const title=li.querySelector('.work-title').textContent;
  const dom=mount(catalog);await settle();
  query(dom,title);await settle();await settle();
  const rows=[...doc(dom).querySelectorAll('#title-results a')];
  assert.ok(rows.length>=1);
  assert.equal(rows[0].getAttribute('href'),li.querySelector('a').getAttribute('href'));
  assert.equal(rows.filter(a=>a.getAttribute('href')===rows[0].getAttribute('href')).length,1);
  assert.equal(doc(dom).querySelector('#title-hits').hidden,false);
  assert.match(doc(dom).querySelector('#works-status').textContent,/^\d+ works? (and \d+ passages? )?match(es)? “/);
  dom.window.close();
});
test('status drops the zero part and the Writers heading follows writer matches',async()=>{
  const dom=mount(catalog);await settle();
  assert.equal(doc(dom).querySelector('#writers-h').hidden,true);
  const author=doc(dom).querySelector('#works-list > li.author-entry').getAttribute('data-author');
  query(dom,author);await settle();await settle();
  assert.equal(doc(dom).querySelector('#writers-h').hidden,false);
  // By meaning answers after a 600 ms pause (site.js): wait it out.
  query(dom,'zzzznonexistent');await settle();await settle();await settle();
  assert.equal(doc(dom).querySelector('#writers-h').hidden,true);
  assert.equal(doc(dom).querySelector('#title-hits').hidden,true);
  assert.match(doc(dom).querySelector('#works-status').textContent,/^No works or passages match/);
  assert.equal(doc(dom).querySelector('#works-empty').hidden,false);
  dom.window.close();
});
test('Matching works caps at 20 with Show all N works',async()=>{
  const dom=mount(catalog);await settle();
  query(dom,'the');await settle();await settle();
  const more=doc(dom).querySelector('#title-more');
  assert.equal(doc(dom).querySelectorAll('#title-results > li').length,20);
  assert.equal(more.hidden,false);
  const n=Number(more.textContent.match(/\d+/)[0]);assert.ok(n>20);
  assert.match(doc(dom).querySelector('#works-status').textContent,new RegExp('^'+n+' works and [\\d,]+ passages match “the”'));
  more.click();
  assert.equal(doc(dom).querySelectorAll('#title-results > li').length,n);
  assert.equal(more.hidden,true);
  dom.window.close();
});
test('starting a search resets the era filter to All',async()=>{
  const dom=mount(catalog);await settle();
  const chip=[...doc(dom).querySelectorAll('[data-filter]')].find(b=>b.getAttribute('data-filter')!=='all'&&!b.hidden);
  chip.click();
  assert.equal(chip.getAttribute('aria-pressed'),'true');
  const author=[...doc(dom).querySelectorAll('#works-list > li.author-entry')].find(li=>!(li.getAttribute('data-era')||'').split(/\s+/).includes(chip.getAttribute('data-filter'))).getAttribute('data-author');
  query(dom,author);await settle();
  assert.equal(doc(dom).querySelector('[data-filter="all"]').getAttribute('aria-pressed'),'true');
  assert.equal(chip.getAttribute('aria-pressed'),'false');
  assert.ok(doc(dom).querySelectorAll('#works-list > li.author-entry:not([hidden])').length>0);
  dom.window.close();
});

test('ask: /ask/ page, the top field asks there, answer/thin/error states (owner 2026-10-06)', async ()=>{
  const home=page('index.html');
  const form=home.querySelector('main > form.vp-ask');
  assert.equal(form.nextElementSibling,home.querySelector('.vp-home'),'Ask is immediately above the reading');
  assert.equal(home.querySelectorAll('#home-q').length,1);
  assert.equal(form.getAttribute('action'),'/ask/','home search goes to Ask');
  assert.equal(form.querySelector('input').getAttribute('name'),'q');
  const html=readFileSync(new URL('ask/index.html',DIST),'utf8');
  const doc=new JSDOM(html).window.document;
  assert.equal(doc.querySelector('h1').textContent,'Ask the Fathers');
  assert.ok(doc.querySelector('label[for="ask-q"]'),'labelled input');
  assert.equal(doc.querySelector('#ask-status').getAttribute('aria-live'),'polite');
  assert.ok(doc.querySelector('script[src^="/assets/ask.js"]')&&doc.querySelector('link[href^="/assets/ask.css"]'));
  assert.ok(doc.querySelectorAll('.ask-try a[href^="/ask/?q="]').length>=3,'example questions');
  const askJs=readFileSync(new URL('assets/ask.js',DIST),'utf8');
  const answer={query:'baptism',mode:'answer',passages:[
    {title:'First Apology 61',author:'Justin Martyr',href:'/e/j61/',kind:'excerpt',score:0.9,snippet:'Then we lead them'},
    {title:'Didache 7',author:'The Didache',href:'/e/d7/',kind:'excerpt',score:0.8,snippet:'Concerning baptism'}],
    answer:[{text:'Then we lead them to where there is water.',author:'Justin Martyr',author_dates:'c. 100–c. 165 AD',title:'First Apology 61',cite:'First Apology 61',href:'/e/j61/',year:165,ref:1,score:0.9},
      {text:'Concerning baptism, baptize in this way.',author:'Augustine of Hippo',author_dates:'354–430 AD',title:'x',cite:'Letters §5',href:'/works/aug/5/',year:430,ref:2,score:0.95}]};
  const thin={query:'internet',mode:'thin',answer:[],note:'Our library does not cover this well yet. These are the closest passages; more works are being translated.',passages:answer.passages};
  const open=async(q,reply)=>{
    const dom=new JSDOM(html,{url:'https://viapatrum.org/ask/?q='+encodeURIComponent(q),runScripts:'outside-only',pretendToBeVisual:true});
    dom.window.fetch=async(u)=>{ assert.match(String(u),/^\/api\/ask\?q=/); return reply(); };
    dom.window.eval(askJs); await settle(); return dom;
  };
  let dom=await open('baptism',()=>({ok:true,json:async()=>answer}));
  let d=dom.window.document;
  assert.equal(d.querySelectorAll('.ask-quotes > li').length,2);
  assert.match(d.querySelector('.ask-from').textContent,/From 2 passages, c\. 165–430 AD/);
  const cite=d.querySelector('.ask-cite a');
  assert.equal(cite.getAttribute('href'),'/e/j61/');
  assert.equal(cite.textContent,'Justin Martyr (c. 100–c. 165 AD), First Apology 61');
  assert.equal(d.querySelector('.ask-ref').getAttribute('href'),'#ask-p-1');
  assert.ok(d.querySelector('#ask-p-2 a[href="/e/d7/"]'),'numbered passage rows');
  assert.ok(d.querySelector('a[href="/works/?q=baptism"]'),'see every match');
  assert.match(d.querySelector('#ask-status').textContent,/Answer ready/);
  dom.window.close();
  dom=await open('internet',()=>({ok:true,json:async()=>thin}));
  d=dom.window.document;
  assert.ok(!d.querySelector('.ask-answer'),'no answer block when thin');
  assert.match(d.querySelector('.ask-thin').textContent,/does not cover this well yet/);
  assert.equal(d.querySelectorAll('.ask-plist > li').length,2);
  dom.window.close();
  dom=await open('grace',()=>({ok:false,status:502,json:async()=>({error:'x'})}));
  d=dom.window.document;
  assert.ok(d.querySelector('.ask-error a[href="/works/?q=grace"]'),'API down: fall back to the library search');
  assert.doesNotMatch(d.querySelector('.ask-note').textContent,/paused/);
  dom.window.close();
  dom=await open('grace',()=>({ok:false,status:503,json:async()=>({error:'Search by meaning is paused',paused:true})}));
  d=dom.window.document;
  assert.match(d.querySelector('.ask-note').textContent,/Ask is paused for now/,'AI_OFF: says paused, not broken');
  assert.ok(d.querySelector('.ask-error a[href="/works/?q=grace"]'),'paused: still links the library search');
  dom.window.close();
});

// One-word searches read data/words (build_site.write_search_words), not the
// text shards. Count and first 40 hits must equal a scan of the shards.
test('word index finds what a text scan finds, without the text shards', async () => {
  if (!manifest.words) return;
  const lc = (r) => `${r.title || ''} ${r.author || ''} ${r.text || ''}`.toLowerCase();
  for (const term of ['grace', 'baptism', 'logos', 'theotokos', '100', 'zzzzq']) {
    const seen = [];
    const dom = mount(catalog, '/works/', async (u) => { seen.push(String(u)); return site(u); });
    query(dom, term);
    for (let i = 0; i < 20 && /Searching/.test(dom.window.document.querySelector('#works-status').textContent); i++) await settle();
    const want = index.filter((r) => lc(r).includes(term));
    const status = dom.window.document.querySelector('#works-status').textContent;
    const m = status.match(/([\d,]+) passages? match/);
    assert.equal(m ? Number(m[1].replace(/,/g, '')) : 0, want.length, `${term}: ${status}`);
    const hrefs = [...dom.window.document.querySelectorAll('#passage-results a')].map((a) => a.getAttribute('href'));
    assert.deepEqual(hrefs, want.slice(0, 40).map((r) => r.href), term);
    assert.ok(!seen.some((u) => /\/data\/search\/\d/.test(u)), `${term} fetched a text shard`);
    dom.window.close();
  }
});

// Fixture mirrors scripture_verse_html + the desk in build_site.py (scripture_a11y_test.py checks that side).
const bxFixture = `<!doctype html><html><body><input type="search"><main tabindex="-1"><div class="bx" data-bx>
<button type="button" class="bx-study" aria-controls="desk" aria-expanded="false" hidden>Commentary</button>
<div class="bx-grid">
<div class="bx-text" data-book="isaiah" data-chap="1"><p>
<span class="v cited" id="v1" data-v="1" style="--heat:1"><sup>1</sup><span class="vt">This is the vision.</span><button type="button" class="v-open vh" data-v="1" aria-controls="desk">Verse 1: 2 passages in the Fathers</button></span>
<span class="v" id="v2" data-v="2"><sup>2</sup><span class="vt">Listen, O heavens.</span></span>
</p></div>
<aside class="bx-desk" id="desk" aria-label="What the Fathers said">
<p class="vh" role="status" id="desk-status"></p>
<button type="button" class="desk-close" aria-label="Close">×</button>
<section class="desk-home" data-for="chapter"><h2>Isaiah 1</h2>
<ul class="desk-bars"><li><button type="button" class="desk-jump" data-v="1"><span class="ref">Isaiah 1:1</span><span class="bar"></span><span class="n">2<span class="vh"> passages</span></span></button></li></ul></section>
<section class="desk-verse" data-for="1" hidden><h2>Isaiah 1:1</h2><p class="desk-count">2 passages in the Fathers, earliest first</p>
<button type="button" class="desk-back">Back to the chapter</button></section>
</aside></div></div></main></body></html>`;

test('scripture: the chapter opens without notes and Commentary returns focus on Escape', ()=>{
  const {window:w}=mount(bxFixture,'/scripture/isaiah/1/');
  const doc=w.document, study=doc.querySelector('.bx-study'), desk=doc.querySelector('#desk');
  assert.equal(desk.hidden,true);
  assert.equal(study.hidden,false);
  study.focus();study.click();
  assert.equal(study.getAttribute('aria-expanded'),'true');
  assert.equal(desk.hidden,false);
  assert.equal(doc.activeElement,desk.querySelector('.desk-home h2'));
  doc.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  assert.equal(doc.activeElement,study);
  assert.equal(study.getAttribute('aria-expanded'),'false');
  assert.equal(desk.hidden,true);
  doc.querySelector('.vt').click();
  assert.equal(desk.hidden,false);
  doc.body.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  assert.equal(desk.hidden,true);
  doc.querySelector('.vt').click();
  const escape=()=>doc.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  doc.querySelector('input').focus(); escape();
  assert.equal(desk.hidden,false,'Escape in search leaves commentary open');
  doc.querySelector('main').focus(); escape();
  assert.equal(desk.hidden,true,'clicking plain text can put focus on main');
  assert.equal(w.location.hash,'');
  assert.equal(doc.activeElement,doc.querySelector('.v-open'));
  w.close();
});

test('scripture: verse text stays readable; the opener is a real button; closing the desk returns focus (a11y 2026-10-23)', ()=>{
  const dom=mount(bxFixture,'/scripture/isaiah/1/');const w=dom.window;const doc=w.document;
  const verse=doc.querySelector('.v.cited');
  assert.equal(verse.getAttribute('role'),null,'no role=button hiding the verse text');
  assert.equal(verse.getAttribute('aria-label'),null,'no aria-label replacing the verse text');
  assert.equal(doc.querySelector('.bx-desk').getAttribute('aria-live'),null,'the desk is not one big live region');
  const open=verse.querySelector('button.v-open');
  open.focus();open.click();
  const sec=doc.querySelector('.desk-verse[data-for="1"]');
  assert.equal(sec.hidden,false);
  assert.equal(doc.activeElement,sec.querySelector('h2'),'keyboard open moves focus to the verse heading');
  sec.querySelector('.desk-back').click();
  assert.equal(sec.hidden,true);
  assert.equal(doc.activeElement,open,'Back to the chapter returns focus to the verse');
  open.click();
  doc.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  assert.equal(sec.hidden,true);
  assert.equal(doc.activeElement,open,'Escape returns focus to the verse');
  verse.querySelector('.vt').click();
  assert.equal(sec.hidden,false,'a mouse click on the verse still opens the desk');
  assert.equal(doc.querySelector('#desk-status').textContent,'Isaiah 1:1, 2 passages in the Fathers, earliest first','one short status line when focus stays put');
  doc.querySelector('.desk-close').click();
  const scrolls=[];
  verse.scrollIntoView = opts => scrolls.push([opts.block, doc.querySelector('#desk').classList.contains('is-open')]);
  const jump=doc.querySelector('.desk-jump');
  jump.focus();jump.click();
  assert.deepEqual(scrolls,[['nearest',true]],'bring the verse into view after the commentary has taken its space');
  assert.equal(sec.hidden,false);
  assert.equal(doc.activeElement,sec.querySelector('h2'),'a Most cited jump hides its own list, so focus moves to the verse heading');
  doc.querySelector('.desk-close').click();
  assert.equal(doc.activeElement,open,'closing after a jump returns focus to the verse');
  assert.equal(doc.querySelector('#desk-status').textContent,'');
  w.history.replaceState(null,'','#v1');w.dispatchEvent(new w.HashChangeEvent('hashchange'));
  assert.equal(sec.hidden,false,'a #v link opens the desk');
  assert.equal(doc.querySelector('#desk-status').textContent,'','opening from the address bar says nothing extra');
  doc.querySelector('.desk-close').click();
  assert.match(doc.querySelector('.desk-jump').textContent,/2 passages$/,'the count says what it counts');
  dom.window.close();
});

// The recordings read every verse of their own version, so the page must show exactly those (29 Dec 2026: John 5:4 was read with no words on screen).
test('scripture: KJV and WEB show their own verses, no more and no fewer; the BSB comes back whole', async ()=>{
  const json=(p)=>JSON.parse(readFileSync(new URL(p.slice(1),DIST),'utf8'));
  for(const [chapter,added] of [['john/5',['4']],['mark/9',['44','46']],['romans/14',['24','25','26']],['romans/16',['24']],['john/3',[]]]){
    const dom=mount(readFileSync(new URL(`scripture/${chapter}/index.html`,DIST),'utf8'),`/scripture/${chapter}/`,async(u)=>({ok:true,json:async()=>json(String(u))}));
    const doc=dom.window.document,page=()=>[...doc.querySelectorAll('.bx-text .v')].filter((el)=>!el.hidden);
    const rows=()=>page().map((el)=>[el.dataset.v,el.querySelector('sup').textContent,el.querySelector('.vt').textContent]);
    const pick=async(key)=>{doc.querySelector(`button[data-tr="${key}"]`).click();for(let i=0;i<20&&doc.querySelector('[data-bx]').dataset.tr!==key;i++)await settle();};
    const summary=()=>[...doc.querySelectorAll('.desk-stats p')].find((p)=>/verses cited/.test(p.textContent)).textContent;
    const hint=()=>{const p=[...doc.querySelectorAll('.desk-home .desk-hint')].find((p)=>/^Also cited/.test(p.textContent));return !!p&&!p.hidden;};
    const cited=doc.querySelector('[data-cited]').dataset.cited.split(' '),was=[summary(),hint()];
    const bsb=rows(),openers=doc.querySelectorAll('.bx-text .v-open').length;
    for(const key of ['web','kjv','web','web','bsb']){
      await pick(key);
      const want=key==='bsb'?bsb:json(`/data/bible/${key}/${chapter}.json`).map(([v,t])=>[String(v),String(v),t]);
      assert.deepEqual(rows(),want,`${chapter} ${key}`);
      assert.equal(doc.querySelectorAll('.bx-text .v:not(.v-added) .v-open').length,openers,`${chapter} ${key} keeps its commentary buttons`);
      if(key==='bsb')assert.deepEqual([summary(),hint()],was,`${chapter} BSB summary comes back`);
      assert.equal(summary(),`${cited.filter((v)=>want.some((r)=>r[0]===v)).length} of ${want.length} verses cited`,`${chapter} ${key}`);
      if(chapter==='john/5')assert.equal(hint(),key==='bsb','verse 4 is "also cited" only where the page lacks it');
      if(chapter==='john/5'&&key!=='bsb'){
        const open=doc.querySelector('#v4 button.v-open'),panel=doc.querySelector('.desk-verse[data-for="4"]');
        assert.ok(open,'John 5:4 opens the commentary in both narrated versions');
        open.click();
        assert.equal(panel.hidden,false);
        panel.querySelector('.desk-back').click();
        assert.equal(panel.hidden,true);
      }
      if(key==='web')assert.deepEqual([...doc.querySelectorAll('.v-added')].map((el)=>el.dataset.v),added,chapter);
    }
    dom.window.close();
  }
});

// Fixture mirrors commentary_view.desk_verse_html (commentary_view_test.py checks that side).
const cmFixture = bxFixture.replace(/<section class="desk-verse"[\s\S]*?<\/section>/, `<section class="desk-verse has-cm" data-for="1" hidden><p class="eyebrow">Verse</p><h2>Isaiah 1:1</h2><p class="desk-count">2 comments from the Fathers, 2 passages citing this verse</p>
<div class="cm-tabs" role="tablist" aria-label="Isaiah 1:1: commentary and passages"><button type="button" role="tab" class="cm-tab" id="cm1-sel-tab" aria-controls="cm1-sel" aria-selected="true">Selected (1)</button><button type="button" role="tab" class="cm-tab" id="cm1-all-c-tab" aria-controls="cm1-all-c" aria-selected="false" tabindex="-1">Complete (2)</button><button type="button" role="tab" class="cm-tab" id="cm1-p-tab" aria-controls="cm1-p" aria-selected="false" tabindex="-1">All 2 passages</button></div>
<div class="cm-panel" role="tabpanel" id="cm1-sel" aria-labelledby="cm1-sel-tab" tabindex="0"><article class="cm">a</article></div>
<div class="cm-panel" role="tabpanel" id="cm1-all-c" aria-labelledby="cm1-all-c-tab" tabindex="0" hidden><article class="cm">a</article><article class="cm">b</article></div>
<div class="cm-panel" role="tabpanel" id="cm1-p" aria-labelledby="cm1-p-tab" tabindex="0" hidden><p class="desk-count">2 passages in the Fathers, earliest first</p><ul class="sc-list"></ul></div>
<button type="button" class="desk-back">Back to the chapter</button></section>`);

test('scripture: commentary tabs switch panels by click and arrow keys; the desk still opens and closes (2026-11-08)', ()=>{
  const dom=mount(cmFixture,'/scripture/isaiah/1/');const w=dom.window;const doc=w.document;
  doc.querySelector('button.v-open').click();
  const sec=doc.querySelector('.desk-verse[data-for="1"]');
  assert.equal(sec.hidden,false);
  const [sel,all,pas]=[...sec.querySelectorAll('.cm-tab')];
  const panel=(t)=>doc.getElementById(t.getAttribute('aria-controls'));
  assert.equal(panel(sel).hidden,false,'Selected opens first');
  assert.ok(panel(all).hidden&&panel(pas).hidden);
  all.click();
  assert.equal(all.getAttribute('aria-selected'),'true');
  assert.equal(sel.getAttribute('aria-selected'),'false');
  assert.equal(sel.getAttribute('tabindex'),'-1');
  assert.equal(all.getAttribute('tabindex'),null);
  assert.ok(panel(sel).hidden&&!panel(all).hidden&&panel(pas).hidden,'one panel at a time');
  assert.equal(sec.hidden,false,'picking a tab keeps the desk open');
  all.focus();all.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  assert.equal(doc.activeElement,pas,'ArrowRight moves to the next tab');
  assert.ok(!panel(pas).hidden&&panel(all).hidden);
  pas.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  assert.equal(doc.activeElement,sel,'and wraps');
  sel.dispatchEvent(new w.KeyboardEvent('keydown',{key:'End',bubbles:true}));
  assert.equal(doc.activeElement,pas);
  assert.equal(doc.querySelector('#desk-status').textContent,'','keyboard open focused the heading, so no status line');
  pas.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  assert.equal(sec.hidden,true,'Escape still closes the desk');
  doc.querySelector('.v .vt').click();
  assert.equal(doc.querySelector('#desk-status').textContent,'Isaiah 1:1, 2 comments from the Fathers, 2 passages citing this verse');
  dom.window.close();
});

test('home: a quote that opens or ends with its own quote mark gets no second one (a11y 2026-10-23)', async ()=>{
  const html=`<!doctype html><html><body><div class="vp-today-card" data-daily>
<blockquote class="vp-quote"><p><span class="vp-qm">&ldquo;</span><span class="vp-daily-q">x</span><span class="vp-qm">&rdquo;</span></p></blockquote>
<div class="vp-sc" data-daily-sc><blockquote class="vp-quote vp-sc-q"><p><span class="vp-qm">&ldquo;</span><span class="vp-sc-v">y</span><span class="vp-qm">&rdquo;</span></p></blockquote>
<span class="vp-sc-r"></span><span class="vp-sc-ch"></span><a class="vp-sc-h" href="/scripture/"></a></div></div></body></html>`;
  const row={q:'Plain words of a Father.',a:'A',d:'d',c:'c',h:'/e/x/',t:'t',th:'/topics/t/',sv:'\u201cWhat good to Me is your multitude of sacrifices?',sr:'Isaiah 1:11',sch:'Isaiah 1',sh:'/scripture/isaiah/1/#v11'};
  const rows=Array.from({length:7},()=>row);
  const dom=mount(html,'/',async()=>({ok:true,json:async()=>rows}));
  await settle();
  const doc=dom.window.document;
  const marks=(sel)=>[...doc.querySelector(sel).parentElement.querySelectorAll('.vp-qm')].map(m=>m.hidden);
  assert.equal(doc.querySelector('.vp-sc-v').textContent,row.sv);
  assert.deepEqual(marks('.vp-sc-v'),[true,true],'verse with its own opening quote: outer marks hidden');
  assert.deepEqual(marks('.vp-daily-q'),[false,false],'plain passage keeps its marks');
  dom.window.close();
  const closing={...row,q:'And He said, \u201cDo this in remembrance of Me.\u201d',sv:'It is written: \u201cAs surely as I live.\u201d'};
  const dom2=mount(html,'/',async()=>({ok:true,json:async()=>Array.from({length:7},()=>closing)}));
  await settle();
  const doc2=dom2.window.document;
  const marks2=(sel)=>[...doc2.querySelector(sel).parentElement.querySelectorAll('.vp-qm')].map(m=>m.hidden);
  assert.deepEqual(marks2('.vp-daily-q'),[true,true],'passage that ends with its own closing quote: outer marks hidden');
  assert.deepEqual(marks2('.vp-sc-v'),[true,true],'verse that ends with its own closing quote: outer marks hidden');
  dom2.window.close();
});

// One home page left open through a leap year: each return to the tab shows that local day's own pair.
function dailyDom(fetcher,start){
  const dom=new JSDOM(readFileSync(new URL('index.html',DIST),'utf8'),{url:'https://viapatrum.org/',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window; w.fetch=fetcher; w.clock=start;
  w.eval('{const Real=Date;Date=class extends Real{constructor(...a){a.length?super(...a):super(window.clock)}};}');
  w.eval(script);
  return dom;
}
test('home: the printed fallback stays out of view while the calendar is in flight', async t=>{
  let resolve;
  const dom=dailyDom(()=>new Promise(done=>{resolve=done;}),new Date(2026,11,30,12).getTime());
  t.after(()=>dom.window.close());
  const doc=dom.window.document, section=doc.querySelector('.vp-daily');
  assert.equal(section.getAttribute('aria-busy'),'true');
  assert.ok(doc.querySelector('link[rel="preload"][href="/data/reading-calendar.json"]'));
  const cal=JSON.parse(readFileSync(new URL('data/reading-calendar.json',DIST),'utf8'));
  resolve({ok:true,json:async()=>cal});
  await new Promise(done=>setImmediate(done));
  assert.equal(section.hasAttribute('aria-busy'),false);
  assert.equal(section.querySelector('.vp-sc-r').textContent,cal.days.find(day=>day.date==='12-30').sr);
});
test('home: the printed picture stays hidden until the day\'s painting is ready, then gives way at once', async t=>{
  const day=JSON.parse(readFileSync(new URL('data/reading-calendar.json',DIST),'utf8')).days.find(d=>d.date==='12-30');
  for(const blocked of [false,true]){
    const {window:w}=new JSDOM(readFileSync(new URL('index.html',DIST),'utf8'),{url:'https://viapatrum.org/',runScripts:'outside-only',pretendToBeVisual:true});
    t.after(()=>w.close());
    const art=w.document.querySelector('.vp-art'), srcs=()=>[...art.querySelectorAll('.vp-view img')].map(i=>i.getAttribute('src'));
    const printed=srcs()[0], own=JSON.parse(art.dataset.dailyArt)[day.sh][0];
    let ready;
    w.matchMedia=()=>({matches:false});
    w.Image.prototype.decode=function(){
      return this.getAttribute('src')===own?new Promise((yes,no)=>{ready=blocked?()=>no(Error('offline')):yes;}):Promise.resolve();
    };
    w.fetch=async()=>({ok:true,json:async()=>({days:Array.from({length:366},()=>({...day}))})});
    w.eval('{const Real=Date;Date=class extends Real{constructor(...a){a.length?super(...a):super(2026,11,30,12)}};}');
    w.eval(script);
    await new Promise(r=>setImmediate(r));
    assert.ok(art.classList.contains('is-waiting'),'nothing unrelated shows while the painting loads');
    ready();
    await new Promise(r=>setImmediate(r));
    assert.ok(!art.classList.contains('is-waiting'));
    assert.deepEqual(srcs(),[blocked?printed:own],'no dissolve from the printed picture; offline keeps it');
    assert.notEqual(printed,own);
  }
});
test('home: all 366 days show their own verse, Father, source and chapters (owner 2026-12-29)', async ()=>{
  const cal=JSON.parse(readFileSync(new URL('data/reading-calendar.json',DIST),'utf8'));
  assert.equal(cal.days.length,366);
  const at=(i)=>new Date(2028,0,1+i,23,30).getTime(); // late evening: a UTC date would already be tomorrow in America
  const dom=dailyDom(async()=>({ok:true,json:async()=>cal}),at(0));
  const doc=dom.window.document,card=doc.querySelector('[data-daily]');
  const text=(s)=>card.querySelector(s).textContent, href=(s)=>card.querySelector(s).getAttribute('href');
  for(let i=0;i<366;i++){
    dom.window.clock=at(i);
    doc.dispatchEvent(new dom.window.Event('visibilitychange'));
    await new Promise(r=>setImmediate(r));
    const r=cal.days[i];
    assert.equal(text('.vp-sc-label'),new Date(at(i)).toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric'}));
    assert.deepEqual([text('.vp-sc-r'),href('.vp-sc-h'),text('.vp-sc-v')],[r.sr,r.sh,r.sv],r.date);
    assert.deepEqual([text('.vp-daily-a'),text('.vp-daily-q'),text('.vp-daily-c'),href('.vp-daily-h'),text('.vp-daily-d')],[r.a,r.q,r.c,r.rh,r.d],r.date);
    assert.deepEqual([...card.querySelectorAll('[data-daily-rd] li')].map(li=>li.textContent),r.readings.map(x=>x.ref.replace(/-/g,'\u2013')),r.date);
    assert.deepEqual([...card.querySelectorAll('[data-daily-rd] a')].map(a=>a.getAttribute('href')),r.readings.filter(x=>x.h).map(x=>x.h),r.date);
    const links=[...card.querySelectorAll('a')].filter(a=>!a.hidden).map(a=>a.getAttribute('href'));
    assert.equal(new Set(links).size,links.length,'repeated link on '+r.date);
  }
  assert.equal(card.querySelector('[data-daily-rd]').hidden,false);
  dom.window.close();
});
test('home: no calendar falls back to the daily list, no network keeps the shipped pair, no Scripture still leads somewhere', async ()=>{
  const now=new Date(2027,5,3,12).getTime();
  const pool=JSON.parse(readFileSync(new URL('data/daily.json',DIST),'utf8'));
  const r=pool[Math.floor(Date.UTC(2027,5,3)/86400000)%pool.length];
  const only=(rows)=>async(u)=>String(u)==='/data/daily.json'?{ok:true,json:async()=>rows}:{ok:false};
  let dom=dailyDom(only(pool),now);await settle();
  let card=dom.window.document.querySelector('[data-daily]');
  assert.equal(card.querySelector('.vp-daily-q').textContent,r.q);
  assert.equal(card.querySelector('.vp-daily-h').getAttribute('href'),r.rh||r.h);
  assert.equal(card.querySelector('.vp-daily-th').getAttribute('href'),r.th);
  assert.ok(!card.querySelector('.vp-daily-th').hidden&&card.querySelector('[data-daily-rd]').hidden);
  dom.window.close();
  const {sr,sv,sh,...bare}=r;
  dom=dailyDom(only([bare]),now);await settle();
  card=dom.window.document.querySelector('[data-daily]');
  assert.deepEqual([card.querySelector('h1 .vp-sc-r').textContent,card.querySelector('.vp-sc-h').getAttribute('href'),card.querySelector('.vp-sc-q').hidden,card.querySelector('.vp-bsb').hidden],['Scripture','/scripture/',true,true]);
  dom.window.close();
  dom=dailyDom(async()=>{throw new Error('offline');},now);
  const shipped=dom.window.document.querySelector('[data-daily]').outerHTML;await settle();
  assert.equal(dom.window.document.querySelector('[data-daily]').outerHTML,shipped);
  dom.window.close();
});

// Keep reading (owner 14 Nov 2026: a reader who opens a text needs a way on, not only Back).
const builtPage=(p)=>new JSDOM(readFileSync(new URL(p.replace(/^\//,'')+'index.html',DIST),'utf8')).window.document;
const navBar=(doc,label)=>{const n=[...doc.querySelectorAll('main nav.section-nav')].filter(x=>x.getAttribute('aria-label')===label);
  return n.length?{n:n.length,prev:n[0].querySelector('a.pn.prev')?.getAttribute('href')||null,toc:n[0].querySelector('a.pn.toc')?.getAttribute('href')||null,next:n[0].querySelector('a.pn.next')?.getAttribute('href')||null,text:n[0].textContent}:null;};
test('scripture: previous and next chapter run across books (nav review 2026-11-14)',()=>{
  const g50=navBar(builtPage('/scripture/genesis/50/'),'Chapters');
  assert.equal(g50.next,'/scripture/exodus/1/','Genesis 50 goes on to Exodus 1');
  assert.match(g50.text,/Exodus 1 →/);
  assert.equal(g50.prev,'/scripture/genesis/49/');
  const e1=navBar(builtPage('/scripture/exodus/1/'),'Chapters');
  assert.equal(e1.prev,'/scripture/genesis/50/','Exodus 1 goes back to Genesis 50');
  assert.match(e1.text,/← Genesis 50/);
  assert.equal(e1.toc,'/scripture/exodus/');
  assert.equal(navBar(builtPage('/scripture/genesis/1/'),'Chapters').prev,null,'Genesis 1 has nothing before it');
  assert.equal(navBar(builtPage('/scripture/revelation/22/'),'Chapters').next,null,'Revelation 22 has nothing after it');
  assert.equal(navBar(builtPage('/scripture/matthew/1/'),'Chapters').prev,'/scripture/malachi/4/','the Testaments join');
});
test('excerpt pages step through their topic in the topic page order (nav review 2026-11-14)',()=>{
  const tid='apologetic-method';
  const topic=builtPage(`/topics/${tid}/`);
  const ids=[...topic.querySelectorAll('article.topic-card[id]')].map(a=>a.id);
  const filed=[...topic.querySelectorAll('details.filed-more a[href^="/e/"]')].map(a=>a.getAttribute('href').split('/')[2]);
  const order=[...ids,...filed];
  assert.ok(order.length>2,'topic has passages');
  if(filed.length) assert.equal(topic.querySelector('details.filed-more').id,'filed-more','folded list has a target');
  for(const [i,id] of order.entries()){
    if(i>2&&i<order.length-2) continue;  // the ends and the joins are what break
    const b=navBar(builtPage(`/e/${id}/`),'Passages in this topic');
    assert.ok(b,`/e/${id}/ has the topic bar`);
    assert.equal(b.prev,i?`/e/${order[i-1]}/`:null,`/e/${id}/ previous`);
    assert.equal(b.next,i+1<order.length?`/e/${order[i+1]}/`:null,`/e/${id}/ next`);
    assert.equal(b.toc,`/topics/${tid}/#${i<ids.length?id:'filed-more'}`,`/e/${id}/ position opens the list`);
    assert.match(b.text,new RegExp(`${i+1} of ${order.length} in this topic`));
  }
});
test('a work published one book per page steps to the next book (nav review 2026-11-14)',()=>{
  const b4=builtPage('/works/origen-contra-celsum-book-4/');
  const b=navBar(b4,'Books');
  assert.ok(b&&b.n===2,'Against Celsus IV: bar above and below the text');
  assert.equal(b.prev,'/works/origen-contra-celsum-book-3/');
  assert.equal(b.next,'/works/origen-contra-celsum-book-5/');
  assert.match(b.text,/← Book III.*All books.*Book V →/);
  assert.equal(navBar(builtPage('/works/origen-contra-celsum-preface/'),'Books').next,'/works/origen-contra-celsum-book-1/','the preface leads into Book I');
  assert.equal(navBar(builtPage('/works/origen-contra-celsum-book-8/'),'Books').next,null);
  const c=navBar(builtPage('/works/cyril-adoration-4/'),'Books');
  assert.equal(c.next,'/works/cyril-adoration-5/');
  assert.equal(c.toc,'/authors/cyril-of-alexandria/#series-on-adoration-and-worship-in-spirit-and-truth');
  const hub=builtPage('/authors/cyril-of-alexandria/');
  assert.ok(hub.querySelector('#series-on-adoration-and-worship-in-spirit-and-truth > details'),'hub row is the link target');
  assert.equal(navBar(builtPage('/works/origen-on-prayer/'),'Books'),null,'a single work gets no book bar');
});
test('a link to a folded row opens it (nav review 2026-11-14)',()=>{
  const html=readFileSync(new URL('authors/cyril-of-alexandria/index.html',DIST),'utf8');
  const dom=mount(html,'/authors/cyril-of-alexandria/#series-on-adoration-and-worship-in-spirit-and-truth');
  const d=dom.window.document.querySelector('#series-on-adoration-and-worship-in-spirit-and-truth > details');
  assert.equal(d.open,true,'series row opens from the hash');
  dom.window.close();
  const t=mount(readFileSync(new URL('topics/apologetic-method/index.html',DIST),'utf8'),'/topics/apologetic-method/#filed-more');
  const f=t.window.document.querySelector('#filed-more');
  if(f) assert.equal(f.open,true,'Other passages filed here opens from the hash');
  t.window.close();
});
test('author pages: a long "Part only" note wraps instead of pushing the page sideways (nav review 2026-11-14)',()=>{
  const css=readFileSync(new URL('assets/site.css',DIST),'utf8');
  const rule=css.match(/(^|\n)\.work-count \{[^}]*\}/);
  assert.ok(rule,'.work-count rule ships');
  assert.doesNotMatch(rule[0],/white-space:\s*nowrap/);
  assert.match(css,/:where\([^)]*\.work-series, #filed-more\) \{\s*scroll-margin-top: var\(--header-offset\)/,'a folded row opened by a link clears the sticky header');
});
test('author pages fold Against Celsus and the Wesley discourses into one row each (owner 15 Nov 2026)',()=>{
  const row=(doc,title)=>[...doc.querySelectorAll('li.work-series')].find(li=>li.querySelector('.work-series-title')?.textContent===title);
  const origen=builtPage('/authors/origen/');
  const cel=row(origen,'Against Celsus');
  assert.ok(cel,'Against Celsus is one folded row');
  assert.match(cel.querySelector('summary').textContent,/Preface, Books I–VIII/);
  const parts=[...cel.querySelectorAll('.series-parts a')].map(a=>a.getAttribute('href'));
  assert.deepEqual(parts,['/works/origen-contra-celsum-preface/',...[1,2,3,4,5,6,7,8].map(n=>`/works/origen-contra-celsum-book-${n}/`)],'Preface first, then Books I-VIII in order');
  assert.equal([...origen.querySelectorAll('main a[href="/works/origen-contra-celsum-book-4/"]')].length,1,'no loose Book IV row beside the fold');
  assert.equal(navBar(builtPage('/works/origen-contra-celsum-book-4/'),'Books').toc,'/authors/origen/#'+cel.id,'"All books" opens the folded row');
  const wesley=builtPage('/authors/john-wesley/');
  const som=row(wesley,'Upon Our Lord’s Sermon on the Mount');
  assert.ok(som,'Sermon on the Mount discourses fold');
  assert.match(som.querySelector('summary').textContent,/Discourses I–XIII/);
  assert.equal(som.querySelectorAll('.series-parts a').length,13);
  for(const t of ['The Law Established Through Faith','The Witness of the Spirit']){
    const r=row(wesley,t); assert.ok(r,t+' folds'); assert.match(r.querySelector('summary').textContent,/Discourses I–II/);
  }
  assert.match(row(builtPage('/authors/cyril-of-alexandria/'),'On Adoration and Worship in Spirit and Truth').querySelector('summary').textContent,/Books 1–17/,'Arabic series keep their numbering');
  const tpl=new JSDOM(readFileSync(new URL('works/index.html',DIST),'utf8')).window.document.querySelector('#works-by-title').innerHTML;
  assert.match(tpl,/Against Celsus<\/span><span class="meta">[^<]*Preface, Books I–VIII/,'Works title view: one Against Celsus row');
  assert.doesNotMatch(tpl,/Against Celsus, Book IV</,'no separate Book IV title row');
});

test('youtube: Read, Listen, and Watch options appear on work pages, Father pages, and /listen/ (owner 2026-11-24)',()=>{
  const ign=builtPage('/works/ignatius-letters/');
  assert.ok(ign.getElementById('read'),'reader main has #read anchor');
  const bar=ign.querySelector('.work-formats');
  assert.ok(bar,'single-video work shows format bar');
  assert.ok(bar.querySelector('.fmt-read[href="#read"]'),'Read below pill');
  assert.ok(bar.querySelector('.fmt-listen[data-jump-audio]'),'Listen pill');
  assert.ok(bar.querySelector('a.fmt-watch[href*="Sl-SpZDU5-g"]'),'Watch on YouTube link');

  const cel=builtPage('/works/origen-contra-celsum-book-1/');
  const menu=cel.querySelector('.work-formats details.fmt-watch-menu');
  assert.ok(menu,'multi-part work uses collapsible Watch menu');
  for(const id of ['shvamBd5HyI','wr8qvS8BBOE','KvzHU8GBQa0']){
    assert.ok(menu.querySelector(`a[href*="${id}"]`),'part video '+id);
  }
  assert.ok(menu.querySelector('a[href*="PLE2FLcTPvoe0"]'),'Origen playlist link');

  const origen=builtPage('/authors/origen/');
  assert.ok(origen.querySelector('.fa-facts a[href*="PLE2FLcTPvoe0"]'),'Origen author page links playlist');
  assert.ok(origen.querySelector('.fa-yt-extras a[href*="ui0xti5QFnY"]'),'Origen Short Works video shown');
  const basil=builtPage('/authors/basil-of-caesarea/');
  assert.ok(basil.querySelector('.fa-facts a[href*="PLcm-lYX25ids"]'),'Basil author page links playlist');
  assert.ok(basil.querySelector('.fa-yt-extras a[href*="C8G1Y2RnZx0"]'),'Basil Hexaemeron video shown');

  const listen=builtPage('/listen/');
  assert.ok(listen.querySelector('.ls-filters button[data-ls-filter="video"]'),'Listen page has video filter');
  assert.ok(listen.querySelector('a.ls-watch[href*="Sl-SpZDU5-g"]'),'Ignatius Watch link on /listen/');
  assert.ok(listen.querySelector('a.ls-watch[href*="PLYzkGznBx9CU"]'),'Paradise Lost playlist on /listen/');
  assert.ok(listen.querySelector('a[href*="OPHI2WlK79w"]'),'Bible Latin words video on /listen/');
  assert.ok(listen.querySelector('a[href*="TWh8LZ_ZBgY"]'),'Predestined video on /listen/');
});
