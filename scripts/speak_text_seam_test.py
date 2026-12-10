"""spoken_seam: a sentence split across two source chunks is read as one sentence.

Video audit 9 Dec 2026 (outputs/viapatrum/fix-43-20261210/REPORT.md): Cyril, On Adoration
chunks end "For we draw near…" and the next opens "Cyril: …to the holy things", so the
narrator read the speaker label mid-sentence.
Run: python3 -m unittest speak_text_seam_test   (from scripts/)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from speak_text import read_text, speak_text, spoken_greek, spoken_seam  # noqa: E402


class SeamTest(unittest.TestCase):
    def test_continuation_label_dropped(self):
        self.assertEqual(spoken_seam("Cyril: …to the holy things for no other reason."),
                         "to the holy things for no other reason.")
        self.assertEqual(spoken_seam("Palladius: ...of Christ."), "of Christ.")

    def test_bare_ellipsis_and_trailing_ellipsis_kept(self):
        # fragment collections mark real breaks with "…"; those are not a seam label
        self.assertEqual(spoken_seam("…does rancor trouble the mind."), "…does rancor trouble the mind.")
        self.assertEqual(spoken_seam("Such is the status and..."), "Such is the status and...")

    def test_label_without_ellipsis_kept(self):
        # a real change of speaker is still announced
        self.assertEqual(spoken_seam("Cyril: Judas too grew soft."), "Cyril: Judas too grew soft.")

    def test_inner_ellipsis_kept(self):
        self.assertEqual(spoken_seam("every one that is prepared…’ (Leviticus 7:8–9)"),
                         "every one that is prepared…’ (Leviticus 7:8–9)")

    def test_speak_text_reads_seam_as_one_sentence(self):
        said = speak_text("Cyril: …to the holy things")
        self.assertNotIn("Cyril", said)
        self.assertTrue(said.startswith("to the holy things"), said)

    def test_display_text_unchanged(self):
        self.assertEqual(read_text("Cyril: …to the holy things"), "Cyril: …to the holy things")



class GreekTest(unittest.TestCase):
    """Origen, On Prayer: "εὐχή" was read as letter names (-EHXnbXYCHs, 9 Dec 2026 audit)."""

    def test_transliteration(self):
        self.assertEqual(spoken_greek("εὐχή"), "euche")
        self.assertEqual(spoken_greek("προσευχή"), "proseuche")
        self.assertEqual(spoken_greek("καὶ ὅσοι"), "kai hosoi")
        self.assertEqual(spoken_greek("ἄγγελος"), "angelos")
        self.assertEqual(spoken_greek("ῥῆμα"), "rhema")
        self.assertEqual(spoken_greek("Χριστός"), "Christos")

    def test_speak_text_has_no_greek_script(self):
        said = speak_text("Scripture, since εὐχή signifies two things — and likewise προσευχή.")
        self.assertEqual(said, "Scripture, since euche signifies two things — and likewise proseuche.")

    def test_latin_text_and_display_unchanged(self):
        self.assertEqual(spoken_greek("café naïve"), "café naïve")
        self.assertIn("εὐχή", read_text("the name εὐχή is taken"))


if __name__ == "__main__":
    unittest.main()
