"""Reconcile only the verified Watch catalogue and both entrances, under ship locks."""
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

from brownsville_page import ROOT, PAGES, catalogue, feature, render_full, check_documents


def changes(last, dist, records, check_tree=True):
    if json.loads((last / 'receipt.json').read_text())['verified'] is not True:
        raise ValueError('Previous release needs verification')
    previous = last / 'dist'
    if check_tree:
        omit = ['--exclude=/' + f for f in ('_routes.json', '_redirects', *PAGES)]
        changed = subprocess.check_output(
            ['rsync', '-nric', '--delete', *omit, str(previous) + '/', str(dist) + '/'], timeout=600)
        if changed:
            raise ValueError('Unrelated staged files present. Wait for normal site build.')
    old = {name: (previous / name).read_text() for name in PAGES}
    home, listen, archive = PAGES
    before = set(re.findall(r'(?:youtube\.com/watch\?v=|youtube-nocookie\.com/embed/)([\w-]{11})', old[archive]))
    if before - {v['id'] for v in records.values()}:
        raise ValueError('Published recording removed or replaced')
    new = {home: feature(old[home], True), listen: feature(old[listen], False),
           archive: render_full(old[archive], records)}
    check_documents(new, records)
    # Allow a partially completed run to resume, but reject unrelated edits on all pages
    # before the first replacement, even for the three files excluded from rsync.
    for name in PAGES:
        path = dist / name
        if path.is_symlink() or path.read_text() not in (old[name], new[name]):
            raise ValueError("Unrelated edits in " + name)
    return old, new


def apply(last, dist, records):
    old, new = changes(last, dist, records)
    for name in PAGES:
        page = dist / name
        if page.read_text() == new[name]:
            continue
        with NamedTemporaryFile('w', dir=page.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(new[name])
        try:
            if page.read_text() != old[name] or page.is_symlink():
                raise ValueError("Changed during refresh " + name)
            tmp.chmod(page.stat().st_mode & 0o777)
            os.replace(tmp, page)
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == '__main__':
    apply(ROOT / 'outputs/ship-last', ROOT / 'dist', catalogue())
