"""Private preview only. Preserve the approved archive layout and keep drafts out of dist."""
import argparse, hashlib, json, os, re, sys, tempfile
from pathlib import Path

ROOT = Path.home() / 'SaneApps/outputs/tsp-remaster/brownsville'
OUT = ROOT / 'yt/site'
sys.path.insert(0, str(Path.home() / 'SaneApps/infra/SaneProcess/scripts/automation'))
import storage_budget


def read(path):
    return json.loads((ROOT / path).read_text())


def chapters(rows):
    return [dict(start=int(float(row['start_time'])), text=row['tags']['title'], kind='chapter')
            for row in rows]


def content(ids):
    if ids is not None and (not isinstance(ids, dict) or set(ids) != {'sermon', 'worship'}
            or not all(isinstance(x, str) and re.fullmatch('[A-Za-z0-9_-]{11}', x)
                       for x in ids.values()) or ids['sermon'] == ids['worship']):
        raise ValueError('Two distinct YouTube video IDs required')
    if ids is None:
        ids = {'sermon':'../../Sermon.mp4','worship':'../../quality-audio/medley-quiet.mp4'}
    meta, book = read('Sermon.json'), read('book/checks.json')
    if (not meta['source'].endswith('1998-01-21 No Time To Wash Up.mp4')
            or hashlib.sha256((ROOT/'scripture/07.json').read_bytes()).hexdigest() != book['source_sha256']):
        raise ValueError('Wrong recording or changed text')
    transcript = []
    last = 0
    for i,block in enumerate((ROOT/'yt/sermon.srt').read_text().strip().split('\n\n'),1):
        seq,times,*lines = block.splitlines()
        def millis(t):
            h,m,s,ms = map(int,re.split('[:,]',t))
            return (h*3600+m*60+s)*1000+ms
        start,end = map(millis,times.split(' --> '))
        if int(seq)!=i or not last<=start<end<=3381000 or not lines:
            raise ValueError('Check edited transcript')
        transcript.append(dict(start=start//1000,begin=start/1000,end=end/1000,text=' '.join(lines),kind='line'))
        last=end
    if last<3360000 or transcript[0]['start']!=0:
        raise ValueError('Check edited sermon duration')
    refs = []
    for stamp, label in re.findall(r'(?m)^(\d\d:\d\d:\d\d)\.\d+ --> .*?\n([^\n]+)', (ROOT/'captions/Sermon.vtt').read_text()):
        h,m,s = map(int, stamp.split(':'))
        refs.append(dict(start=h*3600+m*60+s, text=label, kind='ref'))
    if not refs or any(x['start'] >= 3381 for x in refs):
        raise ValueError('Check timed Scripture references')
    return dict(sermon=dict(id=ids['sermon'], title='No Time to Wash Up',
                            date='Steve Hill · January 21, 1998', chapter=chapters(meta['info']['chapters']),
                            line=transcript, ref=refs),
                worship=dict(id=ids['worship'], title='Revival Fire Fall & Sweet Wind',
                             date='Worship medley · August 10, 1996', chapter=chapters(read('medley/chapters.json'))))


PAGE = """<!doctype html><html lang="en"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<meta name=robots content="noindex,nofollow"><title>Brownsville Revival · Via Patrum</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#faf7f1;color:#202940;font:16px/1.55 system-ui}
header,article{background:linear-gradient(120deg,#283753,#161d32);color:#fff}
header{padding:24px 5%;border-bottom:3px solid #caa06e}
small{font:bold .76rem system-ui;color:#fbd49d;text-transform:uppercase;letter-spacing:.13em}
h1,h2{font:normal clamp(29px,4vw,52px)/1.15 Georgia;margin:7px 0}
h2{font-size:clamp(23px,2.3vw,32px);margin-bottom:18px}
main{display:grid;grid-template-columns:1fr 2.7fr 1.5fr;gap:2vw;max-width:1650px;margin:30px auto;padding:0 3%}
main>*{min-width:0;align-self:start}article{padding:20px;border-radius:16px}
iframe,video{display:block;border:0;width:100%;aspect-ratio:16/9;min-height:200px;background:#121725}
button,input{font:inherit;color:inherit;background:transparent;padding:10px;cursor:pointer;border:none;border-radius:7px;text-align:left}
input{border:1px solid #ab9c89;width:100%;cursor:text;background:white}
button:hover,button:focus-visible{background:#b781482a}
button[aria-pressed=true]{background:#31436a;color:white}
nav button{display:block;width:100%;font:22px Georgia;margin:5px 0}
nav span{display:block;font:14px/1.5 system-ui;margin-top:6px}
a{color:#ffdbab;text-underline-offset:4px;margin-right:12px}
#rows{max-height:58vh;overflow:auto}
#rows button{width:100%;border-bottom:1px solid #ded6c9;border-radius:0}
time{color:#984619;font-variant-numeric:tabular-nums;margin-right:9px}
#tabs{display:flex;flex-wrap:wrap;margin-bottom:10px}
p{font-size:14px}#books{margin-top:15px}
@media(max-width:980px){main{grid-template-columns:1fr 1fr}nav{grid-column:1/-1;display:flex}nav button{font-size:18px}}
@media(max-width:700px){main{display:block;margin-top:10px}article{margin:12px 0;padding:12px}nav button{font-size:16px}small{font-size:11px}}
</style>
<header><small>Via Patrum · Listening Center · Private preview</small><h1>Brownsville Revival</h1></header>
<main><nav aria-label="Recording"></nav>
<article><small id=date></small><h2 id=title></h2>
<iframe title="Brownsville recording" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen referrerpolicy=strict-origin-when-cross-origin></iframe>
<p>Private video. Sign in with an invited account if playback is unavailable.</p>
<a id=watch target=_blank rel=noopener>Watch on YouTube ↗</a>
<div id=books>Draft sermon book &nbsp; <a href=Brownsville.pdf download>PDF</a><a href=Brownsville.epub download>EPUB</a></div></article>
<aside><div id=tabs></div><input type=search aria-label="Search this recording" placeholder="Search this recording">
<p id=notice aria-live=polite></p><div id=rows></div></aside></main>
<script>
ENGINE
const recordings=DATA;
const el=s=>document.querySelector(s), field=el('input');
let current,tab,find;
const labels={chapter:'Chapters',line:'Transcript',ref:'Scripture'};
function button(text,fn){
 const b=document.createElement('button');b.textContent=text;b.onclick=fn;return b;
}
function play(seconds,go){
 const item=recordings[current], frame=el('iframe')||el('video');
 if(frame.tagName==='VIDEO'){
  if(frame.getAttribute('src')!==item.id){
   frame.src=item.id;
   if(!frame.textTracks.length){
    const cc=frame.addTextTrack('captions','English (draft)','en');
    const refs=frame.addTextTrack('subtitles','Scripture','en');
    for(const x of recordings.sermon.line)cc.addCue(new VTTCue(x.begin,x.end,x.text));
    const labels=recordings.sermon.ref;
    labels.forEach((x,i)=>{
     const cue=new VTTCue(x.start,Math.min(x.start+10,labels[i+1]?.start??Infinity),x.text);
     cue.line=1;refs.addCue(cue);
    });
   }
   for(const tr of frame.textTracks)tr.mode=(item.ref&&tr.label==='Scripture')?'showing':'disabled';
  }
  frame.currentTime=seconds;
  if(go)frame.play().catch(()=>el('#notice').textContent='Press play in the video to continue.');
  return;
 }
 frame.title=item.title;
 frame.src='https://www.youtube.com/embed/'+item.id+'?start='+seconds+'&rel=0&playsinline=1&autoplay='+Number(go);
 el('#watch').href='https://www.youtube.com/watch?v='+item.id+'&t='+seconds+'s';
}
function show(){
 const q=field.value.trim(),list=el('#rows'),items=q?find(q):recordings[current][tab];
 list.replaceChildren();list.scrollTop=0;
 el('#notice').textContent=q?(items.length?items.length+' matches in this recording':'No matches here.'):(tab==='line'?'Draft captions. Select a line to play.':'Select a time to play.');
 for(const b of el('#tabs').children)b.setAttribute('aria-pressed',!q&&b.dataset.tab===tab);
 for(const hit of items){
  const t=hit.start,b=button(hit.text,()=>play(t,true)),stamp=document.createElement('time');
  stamp.textContent=Math.floor(t/60)+':'+String(t%60).padStart(2,'0');b.prepend(stamp);list.append(b);
 }
}
function select(key){
 current=key;tab='chapter';field.value='';
 const item=recordings[key];find=meaning.build(Object.keys(labels).flatMap(k=>item[k]||[]));
 for(const b of el('nav').children)b.setAttribute('aria-pressed',b.dataset.key===key);
 el('#title').textContent=item.title;el('#date').textContent=item.date;
 el('#books').hidden=!item.line;el('#tabs').replaceChildren();
 for(const [k,label] of Object.entries(labels))if(item[k]){
  const b=button(label,()=>{field.value='';tab=k;show()});b.dataset.tab=k;el('#tabs').append(b);
 }
 play(0,false);show();
}
for(const [k,item] of Object.entries(recordings)){
 const b=button(item.title,()=>select(k)),line=document.createElement('span');
 b.dataset.key=k;line.textContent=item.date;b.append(line);el('nav').append(b);
}
field.oninput=show;select('sermon');
</script></html>"""


def render(ids):
    engine = (ROOT/'center/semantic.js').read_text().replace('/*NEIGHBORS*/', json.dumps(read('semantic/neighbors.json')).replace('<',r'\u003c'))
    page = PAGE
    if ids is None:
        page = re.sub(r'<iframe .*?</a>', '<video controls playsinline aria-label="Local preview"></video>', page, count=1, flags=re.S)
    return page.replace('ENGINE',engine).replace('DATA', json.dumps(content(ids)).replace('<',r'\u003c'))


def build(ids):
    page = render(ids).encode()
    if OUT.resolve() != OUT:
        raise ValueError('Unexpected site path')
    OUT.mkdir(mode=0o700, exist_ok=True)
    receipts = dict(reversed(line.split('  ',1)) for line in (ROOT/'studio/player.sha256').read_text().splitlines())
    files = {}
    for ext in ('pdf','epub'):
        name = 'Brownsville.' + ext
        data = (ROOT/'book'/name).read_bytes()
        if hashlib.sha256(data).hexdigest() != receipts['book/'+name]:
            raise ValueError('Book checksum mismatch')
        files[name] = data
    files['local.html' if ids is None else 'index.html'] = page
    for name,data in files.items():
        dest = OUT/name
        if dest.is_symlink():
            raise ValueError('Unexpected link')
        if dest.exists() and dest.read_bytes() == data:
            continue
        with storage_budget.reserve(dest,len(data)):
            with tempfile.NamedTemporaryFile(dir=OUT,delete=False) as tmp:
                tmp.write(data)
            os.replace(tmp.name,dest)
    print(OUT/('local.html' if ids is None else 'index.html'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--ids', type=Path)
    source.add_argument('--local', action='store_true')
    args = parser.parse_args()
    if args.local:
        build(None)
    else:
        mapping = json.loads(args.ids.read_text())
        if mapping is None:
            parser.error('Expected a video ID mapping')
        build(mapping)
