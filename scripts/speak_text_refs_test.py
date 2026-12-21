"""Spoken alternate references and context, preserving the reader's text."""
import unittest

import build_audio
from speak_text import expand_references, read_text, speak_text


class SpokenReferences(unittest.TestCase):
    def test_dual_numbering(self):
        self.assertIn('Psalm 52 verse 8 (LXX 51 verse 10)', speak_text('(Psalm 52:8 (LXX 51:10))'))
        self.assertIn('LXX 117 verse 24', speak_text('(Psalm 118:24 (LXX 117:24))'))
        self.assertIn('LXX 40 verse 25', speak_text('(Job 41:1, LXX 40:25).'))
        self.assertIn('Hebrew 80 verse 1', speak_text('(Psalm 79:2 (Hebrew 80:1))'))
        self.assertIn('Vulgate 144 verse 13', speak_text('(LXX/Vulgate 144:13)'))

    def test_ranges_and_context(self):
        for dash in '-–—−‑':
            text = '(Psalm 74:13%s14, LXX 73:13%s14)' % (dash, dash)
            self.assertEqual(speak_text(text), '(Psalm 74 verse 13 to 14, LXX 73 verse 13 to 14)')
        self.assertIn('Wisdom of Solomon 11 verse 23 to 12 verse 2',
                      speak_text('Wisdom of Solomon 11:23–12:2'))
        self.assertIn('Fourth Esdras 7 verse 30', speak_text('4 Esdras 7:30'))
        self.assertIn('Third Kingdoms 13 verse 21 to 22', speak_text('3 Kingdoms 13:21-22'))

    def test_continuations(self):
        self.assertEqual(speak_text('(John 5:28; 6:39–40; 11:24)'),
                         '(John 5 verse 28; 6 verse 39 to 40; 11 verse 24)')
        self.assertIn('60 verse 4',speak_text('(Psalm 59:6 LXX; 60:4 in English Bibles)'))
        self.assertIn('119 verse 18',speak_text('(Psalm 118:18 [119:18])'))
        self.assertIn('Romans 5 verse 12 and 6 verse 23',speak_text('Romans 5:12 and 6:23'))

    def test_no_numeric_collapse_or_invented_book(self):
        for text in ('At 12:30 p.m. we pray.', '3:1 ratio', 'At 1:20:30', 'Wisdom 2 Corinthians speaks of'):
            self.assertNotIn('verse', speak_text(text))
            self.assertNotRegex(speak_text(text),r'\d,\d')
        self.assertEqual(speak_text('Wisdom 2 Corinthians speaks of'), 'Wisdom 2 Corinthians speaks of')
        self.assertIn('Jo 17 verse 1',speak_text('Jo 17:1'))
        self.assertNotIn('John',speak_text('Jo 17:1'))

    def test_chapter_headings_and_number_lists(self):
        self.assertIn('4 verse 21 to 5 verse 2', speak_text('4:21–5:2, “What do you want?”'))
        self.assertIn('12 verse 3d',speak_text('These things are real (12:3d).'))
        self.assertIn('6 verse 8',speak_text('Regarding 6:8, what surplus?'))
        self.assertIn('38 verse 37', speak_text('Job asks (38:37).'))
        for label in ['The score 3:1', 'At 12:30', 'Time 1:20', 'Psalm 32:6 at 3:15 PM']:
            self.assertNotRegex(speak_text(label),r'(?:3 verse (?:1|15)\b|12 verse 30|1 verse 20)')

    def test_bracketed_psalm_must_keep_two_separate_chapters(self):
        text = '(Psalm 13:2 [14:2]).'
        self.assertEqual(read_text(text), text)
        self.assertEqual(build_audio.speak_text(text),
                         '(Psalm thirteen verse two, Psalm fourteen verse two).')
        self.assertIn('Psalm 79 verse 3, Psalm 80 verse 2', speak_text('(Psalm 79:3 [80:2])'))
        self.assertIn('[LXX 54 verse 7]', speak_text('Psalm 55:6 [LXX 54:7]'))
        self.assertNotIn('Psalm', speak_text('Romans 5:6 [6:7]'))
        self.assertEqual(expand_references('Psalm 88:9 [note]'), 'Psalm 88 verse 9 [note]')

    def test_unknown_citation_cannot_become_one_number(self):
        spoken = build_audio.speak_text('(Zzz 21:711)')
        self.assertNotIn('thousand',spoken)
        self.assertIn('colon', spoken)

    def test_display_preserved_and_actual_utterance(self):
        for chunk, expected in [('LXX 51:10', 'fifty-one verse ten'), ('LXX 117:24','seventeen verse twenty-four'),
                                ('LXX 21:7','twenty-one verse seven'), ('LXX 40:25','forty verse twenty-five'),
                                ('LXX 91:13-14','ninety-one verse thirteen to fourteen'),
                                ('LXX 73:13–14','seventy-three verse thirteen to fourteen')]:
            with self.subTest(chunk=chunk):
                self.assertIn(':',read_text(chunk))
                rendered=build_audio.speak_text('The reading ('+chunk+').')
                self.assertIn(expected,rendered)
                self.assertNotIn('thousand',rendered)
                self.assertNotRegex(rendered,r'\d+')
