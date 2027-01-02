"""Offline publication regression tests. Run with python3 scripts/brownsville_page_test.py."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import brownsville_page as page
import brownsville_refresh as refresh


class Archive(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.last, self.dist = self.root / 'last', self.root / 'dist'
        self.files = {
            'index.html': '<head></head><ul class="vp-focus"></ul><li><a href="/about/">About Via Patrum</a></li>',
            'listen/index.html': '<head></head><h1>Listen</h1>',
            'brownsville/index.html': '<head></head>' + page.WATCH + '<video>Preview</video>'
                '<a href="https://www.youtube.com/watch?v=abc12345678">Off-site</a></div>' + page.END + 'scenes',
        }
        self.records = {key: dict(id=vid, title=title, description='A short introduction.\n00:00 Opening', seconds=secs)
                        for key, vid, title, secs in [
                            ('sermon', 'abc12345678', 'Pilot', 3381),
                            ('worship', 'xyz87654321', 'Singing & music', 434)]}
        for base in (self.last / 'dist', self.dist):
            for name, content in self.files.items():
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
        (self.last / 'receipt.json').write_text(json.dumps({'verified': True}))

    def written(self):
        return {n: (self.dist / n).read_text() for n in page.PAGES}

    def apply(self):
        refresh.apply(self.last, self.dist, self.records)
        written = self.written()
        page.check_documents(written, self.records)
        return written

    def test_upgrade_and_retry(self):
        written = self.apply()
        html = written[page.PAGES[-1]]
        self.assertNotIn('<video', html)
        self.assertNotIn('watch?v=', html)
        self.assertEqual(html.count('youtube-nocookie.com/embed/'), 2)
        self.assertIn('title="Pilot · 56:21"', html)
        self.assertIn('title="Singing &amp; music · 7:14"', html)
        self.assertIn('Singing &amp; music', html)
        self.assertTrue(html.endswith('scenes'))
        self.assertEqual(written, self.apply())
        for name, doc in written.items():
            (self.last / 'dist' / name).write_text(doc)
        self.assertEqual(written, self.apply())

    def test_youtube_provides_every_thumbnail_and_play_button(self):
        html = self.apply()[page.PAGES[-1]]
        section = html[html.index(page.WATCH):html.index(page.END)]
        self.assertEqual(section.count('<iframe loading="lazy"'), len(self.records))
        self.assertEqual(section.count('enablejsapi=1'), len(self.records))
        for marker in ('<template', '<button', '<img ', 'autoplay=1', 'i.ytimg.com', 'poster=', 'button.launch'):
            self.assertNotIn(marker, section)
        for record in self.records.values():
            self.assertEqual(section.count('/embed/' + record['id'] + '?'), 1)
        self.assertIn('https://www.youtube.com/iframe_api', section)

    def test_reference_clock_belongs_to_the_exact_edition(self):
        self.records['sermon']['id'] = page.PILOT_ID
        film = page.film('sermon', self.records['sermon'])
        self.assertIn('cc_load_policy=1', film)
        self.assertIn('data-readings=', film)
        self.assertNotIn('data-readings=', page.film('worship', self.records['worship']))
        self.assertNotIn('data-readings=', page.film('edit-other', self.records['worship']))
        self.assertNotIn('cc_load_policy', page.film('worship', self.records['worship']))
        def current(t):
            return [r for a,b,r in page.READINGS if a <= t < b]
        self.assertEqual(current(139.0), ['Revelation 19:6'])
        self.assertEqual(current(143.2), ['Revelation 19:6'])
        self.assertEqual(current(157), ['Revelation 19:7'])
        self.assertEqual(current(190), [])
        self.assertEqual(len(page.READINGS), 20)
        self.assertTrue(all(0 <= a < b < 3381 for a,b,_ in page.READINGS))
        self.assertTrue(all(r[1] <= s[0] for r,s in zip(page.READINGS, page.READINGS[1:])))

    def test_partial_interruption_resumes(self):
        _, expected = refresh.changes(self.last, self.dist, self.records)
        (self.dist / page.PAGES[0]).write_text(expected[page.PAGES[0]])
        self.assertEqual(expected, self.apply())

    def test_add_another_full_recording(self):
        self.records['edit-04-a'] = dict(id='3_Qa-b1GmZX', title='New <title> | Test', seconds=3675,
                                         description='Opening <script>alert(1)</script>')
        html = self.apply()[page.PAGES[-1]]
        self.assertEqual(html.count('youtube-nocookie.com/embed/'), 3)
        self.assertIn('/embed/3_Qa-b1GmZX?', html)
        self.assertIn('title="New &lt;title&gt; · 1:01:15"', html)
        self.assertNotIn('<script>alert(', html)
        self.assertNotIn('<title>', html)
        self.assertEqual(html, page.render_full(html, self.records))

    def test_invalid_identity_or_time(self):
        for change in (dict(id='abc12345678'), dict(id='junk'), dict(seconds=0), dict(seconds=True)):
            with self.subTest(change=change):
                with patch.dict(self.records['worship'], change), self.assertRaises(ValueError):
                    self.apply()
        self.assertEqual(self.files, self.written())

    def test_detect_regression_or_misdirection(self):
        docs = self.apply()
        archive = page.PAGES[-1]
        for name, before, after in [(page.PAGES[0], 'Watch videos', 'Listen'),
                                    (page.PAGES[1], 'brownsville-feature', 'missing'),
                                    (archive, '/embed/abc12345678', '/embed/xyz87654321'),
                                    (archive, '<iframe ', '<a '),
                                    (archive, page.PLAYER_JS, ''),
                                    (archive, '<iframe ', '<template><iframe '),
                                    (archive, '<iframe ', '<button class="launch">Play</button><iframe '),
                                    (archive, '<iframe ', '<img src="fake.jpg"><iframe '),
                                    (archive, '<iframe ', '<a href="https://www.youtube.com/watch?v=xyz87654321">watch</a>')]:
            bad = {**docs, name: docs[name].replace(before, after)}
            with self.subTest(before=before[:20]), self.assertRaises(ValueError):
                page.check_documents(bad, self.records)

    def test_recording_cannot_silently_disappear(self):
        self.records['sermon']['id'] = 'def45678901'
        with self.assertRaisesRegex(ValueError, "removed or replaced"):
            self.apply()
        self.assertEqual(self.files, self.written())

    def test_never_overwrites_unrelated_edits_or_unverified_releases(self):
        for name in (*page.PAGES, 'extra.css'):
            path = self.dist / name
            path.write_text("unrelated")
            before = self.written()
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.apply()
            self.assertEqual(before, self.written())
            if name in self.files:
                path.write_text(self.files[name])
            else:
                path.unlink()
        (self.last / 'receipt.json').write_text('{"verified":false}')
        with self.assertRaises(ValueError):
            self.apply()

    def test_normal_build_and_refresh_agree(self):
        source = self.root / 'catalogue'
        source.mkdir()
        for name in page.FILES:
            (source / name).write_text(self.files[page.PAGES[-1]] if name == 'index.html' else name)
        (source / 'published.json').write_text(json.dumps(self.records))
        home = self.dist / page.PAGES[0]
        home.write_text('<link href="/assets/site.css?v=abc"><a class="skip"></a></header>' + home.read_text()
                        + '<footer class="site-footer"></footer>')
        with patch.object(page, 'SOURCE', source):
            page.attach_brownsville(self.dist)
            page.verify_dist(self.dist)
            first = self.written()
            page.attach_brownsville(self.dist)
            self.assertEqual(self.written(), first)

    def test_resolve_source_finds_worktree_and_env(self):
        main_repo = self.root / 'main-repo'
        main_source = main_repo / 'data' / 'brownsville'
        main_source.mkdir(parents=True)
        (main_source / 'index.html').write_text('<html></html>')
        git_common = main_repo / '.git'
        wt_gitdir = git_common / 'worktrees' / 'feature'
        wt_gitdir.mkdir(parents=True)
        (wt_gitdir / 'commondir').write_text('../..\n')
        wt_root = self.root / 'wt-feature'
        wt_root.mkdir()
        (wt_root / '.git').write_text(f'gitdir: {wt_gitdir}\n')
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('BROWNSVILLE_DATA_DIR', None)
            self.assertEqual(page.resolve_source(main_repo), main_source)
            self.assertEqual(page.resolve_source(wt_root), main_source)
        override = self.root / 'custom-bv'
        with patch.dict(os.environ, {'BROWNSVILLE_DATA_DIR': str(override)}):
            self.assertEqual(page.resolve_source(wt_root), override)

    def test_missing_source_skips_when_optional_and_fails_when_required(self):
        missing = self.root / 'no-such-brownsville'
        before = self.written()
        with patch.object(page, 'SOURCE', missing):
            self.assertFalse(page.source_ready())
            self.assertFalse(page.attach_brownsville(self.dist, required=False))
            self.assertEqual(self.written(), before)
            with self.assertRaises(FileNotFoundError):
                page.attach_brownsville(self.dist, required=True)


if __name__ == '__main__':
    unittest.main()
