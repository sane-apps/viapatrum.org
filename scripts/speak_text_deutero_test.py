"""Deuterocanonical citations get the same spoken form as the other books ("thirteen verse one").

QC gate repair spec 2026-12-05 class F4: "(Sirach 13:1)" was spoken with the numbers run together
and both listeners wrote "131" (cyril-adoration-12-pt1, 15-pt2; Baruch 4:4 in 13-pt1).
Run: python3 -m unittest speak_text_deutero_test   (from scripts/)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from speak_text import speak_text  # noqa: E402


class DeuteroTest(unittest.TestCase):
    def test_books_get_verse(self):
        self.assertIn("Sirach 13 verse 1", speak_text("whoever touches pitch (Sirach 13:1)."))
        self.assertIn("Baruch 4 verse 4", speak_text("Blessed are we (Baruch 4:4)."))
        self.assertIn("Tobit 12 verse 7", speak_text("(Tobit 12:7)"))
        self.assertIn("Sirach 13 verse 15 to 16", speak_text("(Sirach 13:15-16)"))
        self.assertIn("Second Maccabees 7 verse 28", speak_text("(2 Maccabees 7:28)"))

    def test_canonical_unchanged(self):
        self.assertIn("Romans 7 verse 14", speak_text("(Romans 7:14)"))

    def test_ordinary_wisdom_untouched(self):
        self.assertEqual(speak_text("the wisdom 2 Corinthians speaks of"), "the wisdom 2 Corinthians speaks of")


if __name__ == "__main__":
    unittest.main()
