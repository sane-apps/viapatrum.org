#!/usr/bin/env python3
"""Known-answer tests for reading_calendar.py: the plan reader, the quote cutter, the proof and the publish step.

The last class runs against the real plan and Bible in data/, and against data/reading-calendar.json when a site
build's app export is on hand (FATHERS_APP=<dist>/app/v1, or dist/app/v1)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_calendar as R  # noqa: E402

BSB = {
    "Genesis": {"9": [[1, "a"], [2, "b"]], "10": [[1, "c"]]},
    "Luke": {"1": [[v, "v%d" % v] for v in range(1, 81)]},
    "Exodus": {"11": [[v, "x"] for v in range(1, 11)], "12": [[v, "y"] for v in range(1, 52)]},
    "Jeremiah": {"36": [[1, "j"]], "45": [[1, "k"]]},
    "Psalm": {"90": [[v, "p%d" % v] for v in range(1, 18)]},
}


class ReadingLink(unittest.TestCase):
    def test_open_quoted_paragraph_in_split_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp)
            page = dist / "works/book/part-2/index.html"
            page.parent.mkdir(parents=True)
            page.write_text('<p><a id="su06">24</a>First</p><p id="pu06:2">Quoted</p>')
            self.assertEqual(R.section_href(dist, "book", "u06", 1), "/works/book/part-2/#pu06:2")
            for para in (0, 3):
                self.assertEqual(R.section_href(dist, "book", "u06", para), "/works/book/part-2/#su06")


class PlanReader(unittest.TestCase):
    def test_every_form_the_plan_uses(self):
        self.assertEqual(R.parse_reading("Genesis 9", BSB), [("Genesis", 9, 1, 2)])
        self.assertEqual(R.parse_reading("Genesis 9-10", BSB), [("Genesis", 9, 1, 2), ("Genesis", 10, 1, 1)])
        self.assertEqual(R.parse_reading("Luke 1:39-80", BSB), [("Luke", 1, 39, 80)])
        self.assertEqual(R.parse_reading("Exodus 11:1-12:21", BSB), [("Exodus", 11, 1, 10), ("Exodus", 12, 1, 21)])
        self.assertEqual(R.parse_reading("Jeremiah 36, 45", BSB), [("Jeremiah", 36, 1, 1), ("Jeremiah", 45, 1, 1)])
        self.assertEqual(R.parse_reading("Psalms 90", BSB)[0][0], "Psalm")

    def test_a_reading_the_bible_does_not_have_is_refused(self):
        for bad in ("Genesis 11", "Luke 1:70-90", "Hezekiah 3", "Genesis"):
            with self.assertRaises(ValueError):
                R.parse_reading(bad, BSB)

    def test_year_has_366_keys_and_leap_day_is_outside_the_plan(self):
        days = R.dates_of_year()
        self.assertEqual(len(days), 366)
        self.assertEqual(days[0], ("01-01", 1))
        self.assertEqual(dict(days)["02-29"], None)
        self.assertEqual(dict(days)["03-01"], 60)
        self.assertEqual(days[-1], ("12-31", 365))


class QuoteCutter(unittest.TestCase):
    T = ("He who misfits his conception of God takes the name in vain. For it is written, 'They shall remember thy "
         "name in every generation.' (Psalm 45:17) And so the faithful keep it holy, as the Lord himself taught us "
         "to pray, and as the whole Church has always confessed in every place under heaven.")

    def para(self):
        at = self.T.index("Psalm 45:17")
        return {"t": self.T, "r": [[at, at + len("Psalm 45:17"), "Psalm 45:17"]]}

    def test_a_quote_is_a_slice_of_the_paragraph(self):
        for _score, start, q, label, shown, inside in R.windows(self.para()):
            self.assertEqual(self.T[start:start + len(q)], q)
            self.assertEqual(label, "Psalm 45:17")
            self.assertGreaterEqual(inside, 1)

    def test_the_shown_form_only_drops_the_bracketed_reference(self):
        p = self.para()
        q = self.T[self.T.index("For it is written"):]
        shown = R.display(q, self.T, self.T.index(q), [(r[0], r[1]) for r in p["r"]])
        self.assertNotIn("(Psalm 45:17)", shown)
        self.assertEqual(shown, q.replace(" (Psalm 45:17)", ""))

    def test_labels(self):
        self.assertEqual(R.parse_label("Psalm 45:17"), ("Psalm", 45, [17]))
        self.assertEqual(R.parse_label("Romans 8:28–30"), ("Romans", 8, [28, 29, 30]))
        self.assertEqual(R.parse_label("John 3:5,8"), ("John", 3, [5, 8]))
        self.assertEqual(R.parse_label("1 Corinthians 13"), ("1 Corinthians", 13, None))

    def test_the_verse_text_is_every_verse_the_label_names(self):
        self.assertEqual(R.verse_text(BSB, "Luke 1:5"), "v5")
        self.assertEqual(R.verse_text(BSB, "Luke 1:5–8"), "v5 v6 v7 v8")
        self.assertEqual(R.verse_text(BSB, "Luke 1:5–80").split(), ["v%d" % v for v in range(5, 81)])
        self.assertEqual(R.verse_text(BSB, "Luke 1:5–6,9"), "v5 v6 v9")
        self.assertEqual(R.verse_text(BSB, "Genesis 9:2–10:1"), "b c")
        self.assertIsNone(R.verse_text(BSB, "Luke 1:79–90"))
        self.assertIsNone(R.verse_text(BSB, "Luke 1"))


@unittest.skipUnless((R.DATA / "reading-plan-mcheyne.json").exists(), "no plan file")
class RealData(unittest.TestCase):
    def app(self):
        p = Path(os.environ.get("FATHERS_APP") or R.ROOT / "dist" / "app" / "v1")
        if not (p / "catalog.json").exists() or not R.CAL.exists():
            self.skipTest("no site build or no calendar on hand")
        return p

    def test_a_passage_that_points_outside_itself_or_trails_off_is_refused(self):
        self.assertIn("outside", R.not_fit_to_print("Of these, it is said in the prophet that the Spirit is poured out on all."))
        self.assertIn("outside", R.not_fit_to_print("Through this too, I think, he shows two things about the Lord."))
        self.assertIn("trails off", R.not_fit_to_print("He says the Spirit is poured out, and the following until the end of it."))
        self.assertIsNone(R.not_fit_to_print("On 1 Corinthians 1:22: He shows how absurd it is to rely on learning alone."))
        self.assertIsNone(R.not_fit_to_print("In this life the weapons of righteousness are good works, and nothing else."))

    def test_ranked_passages_come_first_and_a_passage_graded_c_comes_last(self):
        pool = [{"id": x} for x in "abcd"]
        steps = R.pick_order(pool, ["c", "b"], {"c": "C", "a": "A"})
        self.assertEqual([c["id"] for c in steps[0][0]], ["b"])            # ranked, minus the one graded C
        self.assertEqual([c["id"] for c in steps[1][0]], ["a", "d"])       # the rest, in rule order
        self.assertEqual([c["id"] for c in steps[-1][0]], ["c"])           # graded C: only if nothing else is left
        self.assertEqual([c["id"] for c in R.pick_order(pool, ["c", "b"], {})[0][0]], ["c", "b"])

    def test_the_plan_reads_the_whole_bible(self):
        self.assertEqual(R.cmd_plan(None), 0)

    def test_the_calendar_is_proven(self):
        rows, bad = R.check(self.app())
        self.assertEqual(len(rows), 366)
        self.assertEqual(bad, [])

    def test_a_changed_word_is_caught(self):
        app = self.app()
        rows = json.loads(R.CAL.read_text(encoding="utf-8"))["days"]
        rows[40] = dict(rows[40], q=rows[40]["q"].replace(" ", "  ", 1))
        _rows, bad = R.check(app, rows)
        self.assertTrue(any(b.startswith(rows[40]["date"]) and "word for word" in b for b in bad), bad[:3])

    def test_a_repeat_is_caught(self):
        app = self.app()
        rows = json.loads(R.CAL.read_text(encoding="utf-8"))["days"]
        keep = ("q", "qd", "a", "d", "c", "work", "section", "para")
        rows[41] = dict(rows[41], **{k: rows[40][k] for k in keep})
        _rows, bad = R.check(app, rows)
        self.assertTrue(any("same quote as" in b for b in bad), bad[:3])

    def test_a_renumbered_section_keeps_its_quote(self):
        app = self.app()
        rows = json.loads(R.CAL.read_text(encoding="utf-8"))["days"]
        old = dict(rows[40], c="Old Title §999")
        self.assertEqual(R.refresh_citations(app, [old]), [rows[40]])
        changed = dict(old, q=old["q"] + " (changed)")
        self.assertEqual(R.refresh_citations(app, [changed]), [changed])

    def test_publish_re_picks_a_day_whose_source_changed(self):
        """A book revision after the calendar was made must not break the site build: the day gets the next proven quote."""
        app = self.app()
        saved = R.CAL
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = json.loads(saved.read_text(encoding="utf-8"))
            src["days"][40] = dict(src["days"][40], q=src["days"][40]["q"] + " (changed)", qd=src["days"][40]["qd"] + " (changed)")
            (tmp / "cal.json").write_text(json.dumps(src), encoding="utf-8")
            dist = tmp / "dist"
            (dist / "app").mkdir(parents=True)
            os.symlink(app, dist / "app" / "v1")
            for name in ("works", "scripture"):
                if (app.parent.parent / name).exists():
                    os.symlink(app.parent.parent / name, dist / name)
            R.CAL = tmp / "cal.json"
            try:
                n, healed = R.publish(dist, quiet=True)
            finally:
                R.CAL = saved
            self.assertEqual((n, healed), (366, [src["days"][40]["date"]]))
            out = json.loads((dist / "data" / "reading-calendar.json").read_text(encoding="utf-8"))
            self.assertEqual(len(out["days"]), 366)
            self.assertEqual(len({d["q"] for d in out["days"]}), 366)
            self.assertNotIn("(changed)", out["days"][40]["q"])
            self.assertEqual(set(out["days"][0]) - {"rh", "sh"}, set(R.PUBLIC) | {"q"})


if __name__ == "__main__":
    unittest.main()
