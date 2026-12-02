#!/usr/bin/env python3
"""The app's content digest must change when only catalog rows change.

The app skips a sync when catalog "content" is unchanged (Library.swift), so a
Listen flag, title or topic change with the same bodies has to move it.
Run: python3 scripts/app_export_test.py
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import app_export

# Just enough of build_site for write(): plain text through, no Scripture refs.
FAKE_B = SimpleNamespace(
    BIBLE_ORDER=["Genesis", "John"],
    AUTHOR_BIOS={},
    display_author=lambda name: name,
    author_hub_slug=lambda name: name.lower().replace(" ", "-"),
    author_dates_display=lambda name, key: "",
    author_sort_year=lambda name, _x, key: 300,
    work_book=lambda slug: slug,
    section_ordinals=lambda sections: {},
    shown_section=lambda section, ordinals: str(section),
    public_head=lambda head: head,
    display_head=lambda s, w: str(s.get("head") or "").replace(" GAR 3 tip", ""),
    excerpt_is_anf=lambda x: str(x.get("confidence") or "") == "seed_anf",
    clean_reader_notation=lambda text: text,
    strip_logos_markup=lambda text: text,
    _scripture_matches=lambda text: [],
    public_reader_title=lambda title, slug=None: title,
    excerpt_paragraphs=lambda x: x.get("paras") or [],
    public_citation=lambda cite, work: cite,
    _plain_tag=lambda h: h,
)


def work(**over) -> dict:
    w = {"slug": "athanasius-on-the-incarnation", "title": "On the Incarnation", "author": "Athanasius",
         "has_audio": False, "related_topics": ["t1"], "first_english": False,
         "sections": [{"section": "1", "head": "", "english": ["In the beginning was the Word."]}]}
    w.update(over)
    return w


def content(works: list[dict], topic_title: str = "Grace") -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        dist = Path(tmp) / "dist"
        app_export.write(dist, Path(tmp), FAKE_B, works=works,
                         by_topic={"t1": [{"id": "x1", "author": "Athanasius", "paras": ["Grace is given."]}]},
                         topic_meta={"t1": {"title": topic_title, "locus_title": "Salvation"}},
                         tax={"loci": [{"topics": [{"id": "t1"}]}]}, sc_entries={}, wrong_cites={})
        catalog = json.loads((dist / "app" / "v1" / "catalog.json").read_text(encoding="utf-8"))
        body = (dist / "app" / "v1" / "works" / "athanasius-on-the-incarnation.json").read_text(encoding="utf-8")
        return {"content": catalog["content"], "body": body, "work": catalog["works"][0]}


class HeadTest(unittest.TestCase):
    def test_section_head_is_the_reader_heading(self):
        """The app (and the shelf files built from it) use display_head, the
        reader's H2 rule, never the raw head (Placeus worksheet tags)."""
        w = work(sections=[{"section": "1", "head": "On imputation GAR 3 tip", "english": ["Text."]}])
        body = json.loads(content([w])["body"])
        self.assertEqual(body["sections"][0]["head"], "On imputation")


class ContentDigestTest(unittest.TestCase):
    def test_same_input_same_digest(self) -> None:
        self.assertEqual(content([work()])["content"], content([work()])["content"])

    def test_audio_flag_alone_changes_digest(self) -> None:
        before, after = content([work()]), content([work(has_audio=True)])
        self.assertEqual(before["body"], after["body"])  # the text did not change
        self.assertEqual(before["work"]["hash"], after["work"]["hash"])
        self.assertNotEqual(before["content"], after["content"])

    def test_title_and_topics_change_digest(self) -> None:
        base = content([work()])["content"]
        self.assertNotEqual(base, content([work(title="De Incarnatione")])["content"])
        self.assertNotEqual(base, content([work(related_topics=[])])["content"])
        self.assertNotEqual(base, content([work()], topic_title="Divine grace")["content"])


def topic_json(rows: list[dict]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        dist = Path(tmp) / "dist"
        app_export.write(dist, Path(tmp), FAKE_B, works=[work()], by_topic={"t1": rows},
                         topic_meta={"t1": {"title": "Grace", "locus_title": "Salvation"}},
                         tax={"loci": [{"topics": [{"id": "t1"}]}]}, sc_entries={}, wrong_cites={})
        return json.loads((dist / "app" / "v1" / "topics" / "t1.json").read_text(encoding="utf-8"))


class PartOnlyTest(unittest.TestCase):
    def test_partial_work_carries_part_only(self) -> None:
        row = content([work(scope="Homilies 5 and 6  of 50")])["work"]
        self.assertEqual(row["part_only"], "Homilies 5 and 6 of 50")

    def test_whole_work_has_no_part_only(self) -> None:
        self.assertNotIn("part_only", content([work()])["work"])
        self.assertNotIn("part_only", content([work(scope="  ")])["work"])

    def test_part_only_alone_changes_digest(self) -> None:
        self.assertNotEqual(content([work()])["content"], content([work(scope="Codices 1–17 of 279")])["content"])


class ContentStreamFieldsTest(unittest.TestCase):
    """2026-10-07 audit: the app said less than the reader page did."""

    def test_head_uses_display_head(self) -> None:
        seen = []
        fake = SimpleNamespace(**{**vars(FAKE_B), "display_head": lambda s, w: seen.append(w["slug"]) or "Clean"})
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            app_export.write(dist, Path(tmp), fake, works=[work(sections=[{"section": "1", "head": "Cap. I: PLAC x",
                                                                          "english": ["Text."]}])],
                             by_topic={}, topic_meta={}, tax={"loci": []}, sc_entries={}, wrong_cites={})
            body = json.loads((dist / "app/v1/works/athanasius-on-the-incarnation.json").read_text(encoding="utf-8"))
        self.assertEqual(body["sections"][0]["head"], "Clean")
        self.assertEqual(seen, ["athanasius-on-the-incarnation"])

    def test_older_flag_uses_site_rule(self) -> None:
        fake_rule = lambda x: x.get("source", "").startswith("https://www.newadvent.org/fathers/")
        global FAKE_B
        saved = FAKE_B
        FAKE_B = SimpleNamespace(**{**vars(saved), "excerpt_is_anf": fake_rule})
        try:
            rows = [{"id": "a", "author": "Cyprian", "paras": ["One."], "confidence": "seed_edition",
                     "source": "https://www.newadvent.org/fathers/050701.htm"}]
            self.assertTrue(topic_json(rows)["excerpts"][0]["older"])
        finally:
            FAKE_B = saved


class UndatedAuthorTest(unittest.TestCase):
    """build_site sorts an author no source dates at 9999 (Georgius Peccator).
    The app showed that as the year "9,999" under "100th century"; the feed
    flags him undated so the Timeline can group him under Undated."""

    def authors(self, sort_year: int) -> list[dict]:
        global FAKE_B
        saved = FAKE_B
        FAKE_B = SimpleNamespace(**{**vars(saved), "author_sort_year": lambda name, _x, key: sort_year})
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dist = Path(tmp) / "dist"
                app_export.write(dist, Path(tmp), FAKE_B, works=[work()], by_topic={}, topic_meta={},
                                 tax={"loci": []}, sc_entries={}, wrong_cites={})
                return json.loads((dist / "app/v1/catalog.json").read_text(encoding="utf-8"))["authors"]
        finally:
            FAKE_B = saved

    def test_sentinel_year_is_flagged_undated(self) -> None:
        (a,) = self.authors(9999)
        self.assertTrue(a["undated"])
        self.assertEqual(a["year"], 9999)  # kept for app builds that predate "undated"

    def test_dated_author_is_not_undated(self) -> None:
        (a,) = self.authors(1641)
        self.assertFalse(a["undated"])
        self.assertEqual(a["year"], 1641)
        self.assertIsInstance(a["year"], int)


class KeepReadingTest(unittest.TestCase):
    """Owner 16 Nov 2026: a topic quote led nowhere; Next only moved to another
    writer. Each quote now names its published book (and chapter when the site
    matched one) so the app can offer Keep reading."""

    SLUG = "athanasius-on-the-incarnation"  # work() exports section "1"

    def row(self, **reader) -> dict:
        x = {"id": "q", "author": "Athanasius", "paras": ["Grace is given."], **reader}
        return topic_json([x])["excerpts"][0]

    def test_matched_chapter_gives_book_and_chapter(self) -> None:
        r = self.row(_reader_slug=self.SLUG, _reader_section="1")
        self.assertEqual((r["work"], r["section"]), (self.SLUG, "1"))

    def test_book_without_chapter_opens_the_book(self) -> None:
        r = self.row(_reader_slug=self.SLUG)
        self.assertEqual(r["work"], self.SLUG)
        self.assertNotIn("section", r)

    def test_chapter_the_app_lacks_falls_back_to_the_book(self) -> None:
        r = self.row(_reader_slug=self.SLUG, _reader_section="99")
        self.assertEqual(r["work"], self.SLUG)
        self.assertNotIn("section", r)

    def test_unpublished_book_gives_no_link(self) -> None:
        r = self.row(_reader_slug="hermas-shepherd", _reader_section="1")
        self.assertNotIn("work", r)
        self.assertNotIn("section", r)

    def test_unmatched_quote_gives_no_link(self) -> None:
        r = self.row()
        self.assertNotIn("work", r)
        self.assertNotIn("section", r)

class BookOrderTest(unittest.TestCase):
    """The app puts one writer's quotes in book order (More from this writer,
    29 Nov 2026). Citations name one book several ways, so each quote carries
    one name for its book and its place in it."""

    def row(self, **fields) -> dict:
        x = {"id": "q", "author": "Barnabas", "paras": ["This is the way of light."], **fields}
        return topic_json([x])["excerpts"][0]

    def test_book_and_place(self) -> None:
        r = self.row(work="Epistle of Barnabas", locus="19.1-2")
        self.assertEqual((r["book"], r["at"]), ("barnabas", "19.1-2"))

    def test_one_name_however_the_book_is_spelled(self) -> None:
        keys = {app_export.book_key(FAKE_B, t) for t in
                ("Epistle to the Smyrnaeans", "Letter to the Smyrnaeans", "Smyrnaeans", "The Smyrnaeans")}
        self.assertEqual(keys, {"smyrnaeans"})

    def test_a_generic_title_keeps_its_word(self) -> None:
        self.assertEqual(app_export.book_key(FAKE_B, "Shepherd"), "shepherd")
        self.assertEqual(app_export.book_key(FAKE_B, "Epistle 63"), "63")

    def test_no_work_no_fields(self) -> None:
        r = self.row()
        self.assertNotIn("book", r)
        self.assertNotIn("at", r)

    def test_book_without_place(self) -> None:
        r = self.row(work="Fragments")
        self.assertEqual(r["book"], "fragments")
        self.assertNotIn("at", r)


class WriterOrderTest(unittest.TestCase):
    """One writer's quotes in book order, for "More from this writer" on the
    website's quote pages (2 Dec 2026). Same cases as the app's own tests
    (ViaPatrum Tests/PassagesTests.swift): the two must not drift apart."""

    def x(self, pid: str, cite: str, work: str = "", locus: str = "", author: str = "Barnabas", **more) -> dict:
        return {"id": pid, "author": author, "citation": cite, "work": work, "locus": locus,
                "paras": ["Text."], **more}

    def test_citation_splits_into_book_and_numbers(self) -> None:
        for cite, want in (("Epistle of Barnabas 19.1-2", ("epistle of barnabas", [19, 1, 2])),
                           ("Against Marcion 4.12", ("against marcion", [4, 12])),
                           ("Shepherd, Mandate 6", ("shepherd, mandate", [6])),
                           ("1 Clement 13", ("1 clement", [13])),
                           ("Church History 5.14 (Montanus / prophetesses)", ("church history", [5, 14])),
                           ("Letter to Cyprian (Ep. 74/75)", ("letter to cyprian", [])),
                           ("Fragments", ("fragments", []))):
            self.assertEqual(app_export.cite_key(cite), want, cite)

    def test_one_book_in_chapter_order_however_it_is_cited(self) -> None:
        rows = [self.x("b11", "Barnabas 11", "Epistle of Barnabas", "11"),
                self.x("b19", "Epistle of Barnabas 19.1-2", "Epistle of Barnabas", "19.1-2"),
                self.x("b10", "Epistle of Barnabas 10", "Epistle of Barnabas", "10"),
                self.x("b5", "Epistle 5", "Epistle of Barnabas", "5")]
        self.assertEqual([x["id"] for x in app_export.writer_order(FAKE_B, rows)["barnabas"]],
                         ["b5", "b10", "b11", "b19"])

    def test_chapter_two_comes_before_chapter_nineteen_without_a_book_name(self) -> None:
        rows = [self.x("b19a", "Epistle of Barnabas 19.1-2"), self.x("d1", "Teaching 1.1-2", author="Didache"),
                self.x("b2", "Epistle of Barnabas 2.6"), self.x("b19b", "Epistle of Barnabas 19.3-5"),
                self.x("b11", "Epistle of Barnabas 11.1")]
        by = app_export.writer_order(FAKE_B, rows)
        self.assertEqual([x["id"] for x in by["barnabas"]], ["b2", "b11", "b19a", "b19b"])
        self.assertEqual([x["id"] for x in by["didache"]], ["d1"])

    def test_a_book_name_without_a_place_uses_the_citations_numbers(self) -> None:
        self.assertEqual(app_export.passage_sort_key("against celsus", "", "Against Celsus 7.10", "x")[:2],
                         ("against celsus", [7, 10]))

    def test_each_quote_once_and_only_what_the_app_gets(self) -> None:
        rows = [self.x("q", "On Prayer 2", author="Origen"), self.x("q", "On Prayer 2", author="Origen"),
                self.x("copy", "On Prayer 3", author="Origen", _repeat=True),
                {"id": "empty", "author": "Origen", "citation": "On Prayer 4", "paras": []}]
        self.assertEqual([x["id"] for x in app_export.writer_order(FAKE_B, rows)["origen"]], ["q"])

    def test_the_app_file_and_the_order_use_the_same_book_and_place(self) -> None:
        x = self.x("q", "Barnabas 19", "Epistle of Barnabas", "19.1-2")
        row = topic_json([x])["excerpts"][0]
        self.assertEqual((row["book"], row["at"]), app_export.book_at(FAKE_B, x))


if __name__ == "__main__":
    unittest.main()
