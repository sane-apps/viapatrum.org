"""Offline publication regression tests. Run with python3 scripts/brownsville_page_test.py."""
import json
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
        self.assertIn('Play · 56:21', html)
        self.assertIn('Play · 7:14', html)
        self.assertIn('Singing &amp; music', html)
        self.assertTrue(html.endswith('scenes'))
        self.assertEqual(written, self.apply())
        for name, doc in written.items():
            (self.last / 'dist' / name).write_text(doc)
        self.assertEqual(written, self.apply())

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
        self.assertIn('Play · 1:01:15', html)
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
                                    (archive, '<template>', '<a href="https://www.youtube.com/watch?v=xyz87654321">watch</a>')]:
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


if __name__ == '__main__':
    unittest.main()
