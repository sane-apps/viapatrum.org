"""Called with both site locks held. Only change the existing public Watch cards."""
import json, subprocess, sys
from pathlib import Path
from brownsville_page import render_full

root=Path(__file__).resolve().parents[1]
last=root/'outputs/ship-last'
dist=root/'dist'
if __name__=='__main__':
    if not json.loads((last/'receipt.json').read_text())['verified']:
        sys.exit('Previous release needs verification')
    changed=subprocess.check_output(['rsync','-nric','--delete','--exclude=/_routes.json','--exclude=/_redirects','--exclude=/brownsville/index.html',str(last/'dist')+'/',str(dist)+'/'],timeout=600)
    if changed:
        sys.exit('Unrelated staged files present. Wait for normal site build.')
    page=dist/'brownsville/index.html'
    baseline=(last/'dist/brownsville/index.html').read_text()
    records=json.loads((root/'data/brownsville/published.json').read_text())
    missing={k:v for k,v in records.items() if 'watch?v='+v['id'] not in baseline}
    content=render_full(baseline,missing)
    if page.read_text() not in (baseline,content):
        sys.exit('Unrelated page edits present')
    tmp=page.with_suffix('.new')
    tmp.write_text(content)
    tmp.replace(page)
