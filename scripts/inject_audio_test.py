"""Recover an exact leading-row shift without accepting edited words."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inject_audio as ia


class DailyPassage(unittest.TestCase):
    def test_audio_preserves_paragraph_target_and_skips_editorial_notes(self):
        html = '<p><a class="vnum" id="s3">3</a>One.</p><p class="meta">Aside</p><p id="p3:2">Two.</p>'
        wrapped = ia._wrap_reader_chunk(html, ["One.", "Two."], "/audio", "book", {"audio": "book.mp3", "t0": 0, "dur": 2})
        self.assertIn('<p class="meta">Aside</p>', wrapped)
        self.assertIn('<p id="p3:2"><span class="rdl" data-i="1">Two.</span>', wrapped)


class LeadingSentence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.root = root / "works" / "book"
        for sec, text in [("a", "One. Two."), ("b", "Three.")]:
            page = self.root / sec / "index.html"
            page.parent.mkdir(parents=True)
            page.write_text('<div class="body"><p>' + text + '</p></div>')
        self.rows = [{"s": i, "e": i+1, "t": s}
                     for i, s in enumerate(("Extra.", "One.", "Two.", "Three."))]
        self.man = {"passages": {"stem": {"sentences": self.rows, "r2_key": "same.mp3"}}}
        self.opts = {"a": [("stem", 0, 1)], "b": [("stem", 2, 2)]}
        self.sites = {"book": self.opts}
        self.mapped = {"book": {"stem"}}
        for p in (patch.object(ia, "_dist", return_value=root), patch.object(ia, "_PLAIN_CACHE", {}),
                  patch.object(ia, "_PLAIN_MEMO", {})):
            p.start()
            self.addCleanup(p.stop)

    def realign(self):
        ia.realign_direct_stems("book", self.man, self.sites, self.mapped)

    def unchanged(self):
        before = json.dumps(self.sites)
        self.realign()
        self.assertEqual(json.dumps(self.sites), before)

    def test_complete_exact_shift_and_repeat(self):
        self.realign()
        self.assertEqual(self.opts, {"a": [("stem", 1, 2)], "b": [("stem", 3, 3)]})
        self.unchanged()

    def test_revised_word_rejects_entire_shift(self):
        self.rows[3]["t"] = "Changed."
        self.unchanged()

    def test_current_match_is_never_moved(self):
        self.rows[2]["t"] = "Three."
        self.unchanged()

    def test_incomplete_rows_or_ambiguous_cuts_do_not_move(self):
        self.opts["b"].append(("other", 2, 2))
        self.unchanged()
        self.opts["b"].pop()
        self.rows.append(dict(self.rows[-1], s=4, e=5))
        self.unchanged()

    def test_multisite_or_unmapped_source_does_not_move(self):
        self.mapped["other"] = {"stem"}
        self.unchanged()
        self.mapped = {"book": {"another-stem"}}
        self.unchanged()

    def test_missing_page_does_not_move(self):
        (self.root / "b/index.html").unlink()
        self.unchanged()

    def test_overlapping_or_invalid_clock_does_not_move(self):
        self.rows[3]["s"] = 2.5
        self.unchanged()
        self.rows[3]["s"] = 5
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
