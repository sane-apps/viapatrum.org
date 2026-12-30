#!/usr/bin/env python3
"""Builder rules from the 2026-10-06 red-team audit (package P1b). No site build.

Run: ~/SaneApps/clients/translations/.venv/bin/python scripts/builder_gate_test.py
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_site  # noqa: E402

BSB = json.loads(gzip.decompress((HERE.parent / "data/bibles/bsb.json.gz").read_bytes()))["books"]


def chapter(book: str, chap: int):
    return BSB[book][str(chap)]


class ReadingOrderTest(unittest.TestCase):
    def ordered(self, slug, *ids):
        rows = [{"section": x, "english": ["unit " + str(x)]} for x in ids]
        ordered = build_site.reading_order(slug, rows)
        self.assertCountEqual([id(s) for s in rows], [id(s) for s in ordered])
        return [s["section"] for s in ordered]

    def test_letters_open_with_the_greeting(self):
        self.assertEqual(self.ordered("martyrdom-polycarp", "2", "epilogus_alius", "praef", "1"),
                         ["praef", "1", "2", "epilogus_alius"])
        self.assertEqual(self.ordered("polycarp-philippians", "1", "praef"), ["praef", "1"])
        self.assertEqual(self.ordered("clement-rome-corinthians", "1", "preface"), ["preface", "1"])

    def test_ignatius_keeps_each_greeting_with_its_own_letter(self):
        self.assertEqual(self.ordered("ignatius-letters", "5.praef", "1.11", "1.praef", "1.2", "5.1"),
                         ["1.praef", "1.2", "1.11", "5.praef", "5.1"])
        self.assertEqual(build_site.section_ordinals(["5.praef", "5.1"])["5.praef"], "5. Preface")

    def test_shared_loci_distinguish_fragments_in_reading_order(self):
        ids = ["2-5-10-collective-04", "2-5-10", "4-1-1",
               "4-2-2-collective-17", "4-2-2-collective-18", "4-2-2"]
        rows = [{"section": sid} for sid in ids]
        labels = build_site.section_ordinals(rows)
        self.assertEqual([build_site.shown_section(sid, labels) for sid in ids], [
            "2.5.10 (1 of 2)", "2.5.10 (2 of 2)", "4.1.1",
            "4.2.2 (1 of 3)", "4.2.2 (2 of 3)", "4.2.2 (3 of 3)",
        ])
        nav = build_site.prev_next_nav("julian-collective-letter", rows, 4)
        self.assertIn('href="/works/julian-collective-letter/4-2-2-collective-17/">← §4.2.2 (1 of 3)', nav)
        self.assertIn('href="/works/julian-collective-letter/4-2-2/">§4.2.2 (3 of 3) →', nav)
        self.assertEqual(build_site.section_ordinals(ids[:1]), {})

    def test_photius_reads_codices_in_numeric_order_across_source_files(self):
        self.assertEqual(self.ordered("photius-bibliotheca", "10", "17", "1", "9"), ["1", "9", "10", "17"])

    def test_cyril_reads_the_prologue_then_all_five_books(self):
        correct = ["prologue", "logos1-open", "logos1-rem-mid", "logos1-rem-close",
                   "logos5-open", "book2-open", "book2-rem-early", "book2-tomos2-open",
                   "book3-tomos5-rem-close", "book4-logos3-open", "book5-part2-rem-close"]
        self.assertEqual(self.ordered("cyril-isaiah", *reversed(correct)), correct)
        labels = build_site.section_ordinals(correct)
        self.assertEqual([labels[k] for k in correct[:3]], ["Prologue", "1", "2"])

    def test_review_new_or_conflicting_loci_without_resorting_other_works(self):
        self.assertEqual(self.ordered("other", "31", "praef", "2"), ["31", "praef", "2"])
        with self.assertRaisesRegex(ValueError, "Unplaced"):
            self.ordered("cyril-isaiah", "book2", "logos1-open")
        with self.assertRaisesRegex(ValueError, "same position"):
            self.ordered("photius-bibliotheca", "01", "1")
        with self.assertRaisesRegex(ValueError, "same position"):
            self.ordered("cyril-isaiah", "book2-open", "book2-tomos1-open")


class SharedBookIntroTest(unittest.TestCase):
    def test_lamentations_gets_its_own_intro(self):
        # Its book folder (origen-jeremiah-samuel) has a Jeremiah/1 Samuel intro.
        html = build_site.work_intro_html("origen-lamentations-fragments")
        self.assertIn("Lamentations", html)
        self.assertNotIn("Homily on 1 Samuel", html)


class VerseClipTest(unittest.TestCase):
    """Desks never name a verse past the chapter's end (66 desks on 50 pages)."""

    def test_past_end_goes_to_chapter(self) -> None:
        for book, chap, verse in (("Hebrews", 2, "26"), ("Ecclesiastes", 1, "28"),
                                  ("Psalm", 103, "37"), ("Daniel", 4, "158")):
            self.assertEqual(build_site.clip_verse_to_chapter(verse, chapter(book, chap)), ("", True), (book, chap))

    def test_real_verses_stay(self) -> None:
        self.assertEqual(build_site.clip_verse_to_chapter("18", chapter("Hebrews", 2)), ("18", False))
        self.assertEqual(build_site.clip_verse_to_chapter("16-26", chapter("Hebrews", 2)), ("16-26", False))
        self.assertEqual(build_site.clip_verse_to_chapter("", chapter("Hebrews", 2)), ("", False))

    def test_no_text_loaded_clips_nothing(self) -> None:
        self.assertEqual(build_site.clip_verse_to_chapter("40", None), ("40", False))


class ListenCountTest(unittest.TestCase):
    def test_every_page_that_plays_is_counted(self) -> None:
        slugs = build_site.playing_slugs({
            "work": "julian-to-florus",
            "sites": ["julian-collective-letter", "julian-to-florus"],
        }, "julian-of-eclanum")
        self.assertEqual(slugs, {"julian-collective-letter", "julian-to-florus"})

    def test_a_recording_that_plays_nowhere_is_not_a_work(self) -> None:
        self.assertEqual(build_site.playing_slugs(
            {"work": "(no public page plays this audio)", "sites": []},
            "origen-letters"), set())

    def test_an_unlabelled_manifest_counts_its_work(self) -> None:
        self.assertEqual(build_site.playing_slugs({"work": "didache"}, "didache"), {"didache"})

    def test_a_broken_manifest_counts_the_folder(self) -> None:
        self.assertEqual(build_site.playing_slugs(None, "didache"), {"didache"})


class ExcerptDuplicateTest(unittest.TestCase):
    def test_same_passage_has_one_main_page(self) -> None:
        text = ["For how shall we not regard it fearful, if he that knows God shall not recognise the Lord. " * 2]
        xs = [{"id": "clem_paed_1_9_benefit", "author": "Clement", "english": text},
              {"id": "auto_paed_attributes_chapter_9_x", "author": "Clement", "english": text},
              {"id": "auto_nov_one_chapter_31", "author": "Novatian", "english": ["one rendering " * 10]},
              {"id": "novatian_trin_31_monarchy", "author": "Novatian", "english": ["another rendering " * 10]}]
        self.assertEqual(build_site.excerpt_duplicates(xs), {
            "auto_paed_attributes_chapter_9_x": "clem_paed_1_9_benefit",
            "auto_nov_one_chapter_31": "novatian_trin_31_monarchy"})


class OneBookOneNameTest(unittest.TestCase):
    """The Epistle of Barnabas was cited three ways; on a quote page the reader
    saw "Barnabas, Barnabas 11" (29 Nov 2026)."""

    def test_barnabas_citations_name_the_epistle(self):
        for raw, want in (("Barnabas 11", "Epistle of Barnabas 11"),
                          ("Barnabas — Epistle 18.1-2", "Epistle of Barnabas 18.1-2"),
                          ("Barnabas — 19.1-2", "Epistle of Barnabas 19.1-2"),
                          ("Barnabas (Epistle) — Epistle of Barnabas 10", "Epistle of Barnabas 10")):
            self.assertEqual(build_site.public_citation(raw, "Epistle of Barnabas"), want)

    def test_another_writers_epistle_is_untouched(self):
        self.assertEqual(build_site.public_citation("Epistle 63", "Epistle 63"), "Epistle 63")


class WriterNavTest(unittest.TestCase):
    """A quote page must let the reader go on with the same writer, not only to the
    next writer on the topic (owner 29 Nov and 2 Dec 2026: "same nav everywhere")."""

    def setUp(self) -> None:
        self.xs = [{"id": f"lact_{n}", "author": "Lactantius", "citation": f"Divine Institutes 2.{n}",
                    "work": "Divine Institutes"} for n in (15, 16, 17)]
        self.passages = {"lactantius": self.xs}
        self.pos = {x["id"]: ("lactantius", n) for n, x in enumerate(self.xs)}

    def nav(self, x: dict) -> str:
        return build_site.writer_nav_html(x, "Lactantius", self.passages, self.pos)

    def test_middle_quote_steps_both_ways_and_counts(self) -> None:
        html = self.nav(self.xs[1])
        self.assertIn('class="pn prev" href="/e/lact_15/"', html)
        self.assertIn('class="pn next" href="/e/lact_17/"', html)
        self.assertIn('href="/authors/lactantius/#in-book-order">2 of 3 passages</a>', html)
        self.assertIn("More from Lactantius, in book order.", html)

    def test_a_book_not_published_says_so(self) -> None:
        self.assertIn("The whole book is not in the library yet.", self.nav(self.xs[1]))

    def test_a_published_book_is_offered_at_this_place(self) -> None:
        x = {**self.xs[1], "_reader_href": "/works/lactantius-divine-institutes/#s-2-16",
             "_reader_title": "Divine Institutes"}
        html = self.nav(x)
        self.assertIn('<a href="/works/lactantius-divine-institutes/#s-2-16">read on in the whole book, '
                      "<em>Divine Institutes</em></a>", html)
        self.assertNotIn("not in the library", html)

    def test_first_and_last_have_one_way_only(self) -> None:
        self.assertIn('<span class="pn prev"></span>', self.nav(self.xs[0]))
        self.assertIn('<span class="pn next"></span>', self.nav(self.xs[2]))

    def test_the_writers_page_lists_them_in_the_order_given(self) -> None:
        html = build_site.in_book_order_html(self.xs)
        self.assertIn('id="in-book-order"', html)
        self.assertIn("3 passages", html)
        self.assertLess(html.index("/e/lact_15/"), html.index("/e/lact_17/"))
        self.assertEqual(build_site.in_book_order_html(self.xs[:1]), "")
        self.assertEqual(build_site.in_book_order_html(None), "")

    def test_a_writers_only_quote_gets_no_row(self) -> None:
        one = {"id": "solo", "author": "Papias", "citation": "Fragments"}
        self.assertEqual(build_site.writer_nav_html(one, "Papias", {"papias": [one]}, {"solo": ("papias", 0)}), "")
        self.assertEqual(build_site.writer_nav_html({"id": "copy"}, "Papias", {}, {}), "")


class BookInLocusTest(unittest.TestCase):
    def test_stromata_book_file_names_its_book(self) -> None:
        x = {"locus": "14", "citation": "Clement of Alexandria — Stromata 14",
             "source": "sources/chapters/clement-of-alexandria-stromata-5.json"}
        build_site.add_book_to_locus(x)
        self.assertEqual((x["locus"], x["citation"]), ("5.14", "Clement of Alexandria — Stromata 5.14"))
        y = {"locus": "14", "citation": "Clement — Stromata 14", "source": "sources/greek/clement_stromata.xml"}
        build_site.add_book_to_locus(y)
        self.assertEqual(y["locus"], "14")


class TitleAndDateTest(unittest.TestCase):
    def test_second_clement_files_with_the_apostolic_fathers(self) -> None:
        self.assertEqual(build_site.era_band(150, "anonymous-2-clement", catalogue=True), "Apostolic")

    def test_file_stem_title_is_not_a_latin_subtitle(self) -> None:
        # 2026-10-23: "Montanus-Lucius", "Perpetua", "Lyons" sat under English H1s.
        slug = "test-stem-subtitle"
        build_site._BRIEF_TITLES[slug] = "The Passion of Montanus and Lucius"
        build_site.STEM_TITLE_SLUGS.add(slug)
        try:
            self.assertEqual(build_site.public_reader_latin_subtitle("Montanus-Lucius", slug=slug), "")
        finally:
            build_site._BRIEF_TITLES.pop(slug, None)
            build_site.STEM_TITLE_SLUGS.discard(slug)

    def test_brief_title_drops_a_word_the_catalogue_bans_in_the_h1(self) -> None:
        # 2026-10-08 13:49: the ship built, then died on this H1.
        slug = "test-scholia-heading"
        build_site._BRIEF_TITLES[slug] = "Scholia on the Apocalypse (Greek)"
        try:
            self.assertEqual(
                build_site.public_reader_title("Scholia in Apocalypsem", slug=slug),
                "Notes on the Apocalypse")
        finally:
            build_site._BRIEF_TITLES.pop(slug, None)

    def test_english_section_title_is_not_a_latin_subtitle(self) -> None:
        # 2026-10-08 14:21: the ship built, then died on this subtitle.
        slug = "test-ignatius-subtitle"
        build_site._BRIEF_TITLES[slug] = "The Letters of Ignatius"
        try:
            self.assertEqual(
                build_site.public_reader_latin_subtitle(
                    "The Letters of Ignatius: Ephesians", slug=slug),
                "")
            self.assertEqual(
                build_site.public_reader_latin_subtitle(
                    "Scholia in Apocalypsem", slug=slug),
                "Scholia in Apocalypsem")
        finally:
            build_site._BRIEF_TITLES.pop(slug, None)

    def test_latin_work_title_is_not_a_section_heading(self) -> None:
        w = {"slug": "theophilus-alex-fragmenta-matthaeum", "title": "Fragmenta in Matthaeum"}
        self.assertEqual(build_site.display_head({"section": "u01-open", "head": "Fragmenta in Matthaeum"}, w), "")
        # A real thought title on the same work stays.
        self.assertEqual(build_site.display_head({"section": "u01-rem", "head": "The two sons"}, w), "The two sons")

    def test_guessed_period_is_not_a_date(self) -> None:
        self.assertEqual(build_site.guessless_period("c. 9th cent.?"), "")
        self.assertEqual(build_site.guessless_period("c. 345–412"), "c. 345–412")
        self.assertEqual(build_site.guessless_period(None), "")
        # Georgius Peccator has no author dates: Works must not place him in the 9th century.
        self.assertEqual(build_site.author_sort_year("Georgius Peccator", "c. 9th cent.?", "georgius-peccator"), 9999)
        self.assertEqual(build_site.work_era({"author": "Georgius Peccator", "author_slug": "georgius-peccator",
                                              "period": "c. 9th cent.?"}), "Unknown")


class CleanupPassTest(unittest.TestCase):
    """2026-10-14 site audit fixes (docs/WRAPUP_PLAN_2026-10-14.md, Phase 1)."""

    def test_editor_gloss_after_asterisks_is_not_shown(self):
        x = {"english": "it uses its own. ****** Sleep rests the flesh; the soul keeps moving."}
        self.assertEqual(build_site.excerpt_paragraphs(x), ["it uses its own."])
        self.assertEqual(build_site.excerpt_paragraphs({"english": ["a", "b ******"]}), ["a", "b"])

    def test_cyprian_has_one_author_page(self):
        self.assertEqual(build_site.canonical_author_slug("cyprian-of-carthage", "Cyprian of Carthage"), "cyprian")
        self.assertEqual(build_site.canonical_author_slug(None, "Cyprian of Carthage"), "cyprian")

    def test_text_authors_are_not_bylines(self):
        self.assertEqual(build_site.title_by("The Martyrdom of Justin", "Acts of the Martyrs", "acts-of-the-martyrs"),
                         "The Martyrdom of Justin (Acts of the Martyrs)")
        self.assertEqual(build_site.title_by("On Prayer", "Origen of Alexandria", "origen"), "On Prayer by Origen of Alexandria")
        # The Diognetus author is "Letter to Diognetus"; the work is "The Epistle to Diognetus".
        self.assertEqual(build_site.title_by("The Epistle to Diognetus", "Letter to Diognetus",
                                             "mathetes-epistle-to-diognetus"), "The Epistle to Diognetus")
        self.assertEqual(build_site.title_by("The Didache", "The Didache", "didache"), "The Didache")
        self.assertIn(build_site.text_name_core("Letter to Diognetus"), "epistle to diognetus 7")

    def test_fragment_titles_follow_the_house_rule(self):
        for slug in ("cyril-solutiones-vat-447", "dionysius-corinth-fragments"):
            self.assertNotIn("(", build_site.PUBLIC_ENGLISH_TITLES[slug])

    def test_intro_years_use_ad_and_bc(self):
        self.assertEqual(build_site.bc_ad_prose("between 238 and 244 CE; 4 BCE"), "between 238 and 244 AD; 4 BC")
        self.assertEqual(build_site.bc_ad_prose("the CEO in 1999"), "the CEO in 1999")

    def test_builder_notes_leave_era_banners(self):
        note = ("Le Blanc wrote in the mid-seventeenth century. This is not a patristic work. It is a public-domain "
                "Latin Reformed retrieval on the same Fathers-site pipeline. The 1675 Pitt folio is Public Domain "
                "Mark 1.0. Do not treat the site as ante-Nicene only.")
        self.assertEqual(build_site.public_note(note),
                         "Le Blanc wrote in the mid-seventeenth century. This is not a patristic work.")
        self.assertEqual(build_site.public_note("English follows X CLOSED + Y CLOSED. No modern English. Next: Z (PDF 584-)."),
                         "No modern English.")

    def test_scope_status_leaves_about_notes(self):
        """2026-10-23: these About lines failed the shelf's worksheet gate and
        kept five works' EPUB and PDF off the shelf."""
        crocius = ("English follows the Latin of Liber I Cap. 10. No modern English was copied. Cap. 11 "
                   "(CAPUT UNDECIMUM / De S. Theologiae distributione) begins. Cap. 9 complete. Liber I still open. "
                   "No Internet Archive copy was located.")
        self.assertEqual(build_site.public_note(crocius), "English follows the Latin of Liber I Cap. 10. No modern "
                         "English was copied. No Internet Archive copy was located.")
        self.assertEqual(build_site.public_note("Wing B887. Not whole Philosophia (213 pp). Exercitatio Tertia is included."),
                         "Wing B887. Exercitatio Tertia is included.")
        self.assertEqual(build_site.scrub_intro_worksheet("<p>His fragments, from the locked text in Patrologia Graeca 39.</p>"),
                         "<p>His fragments, from the text in Patrologia Graeca 39.</p>")
        html = build_site.text_history_html({"joins": [{"where": "Opening tip", "note": "Long-s expanded."}]})
        self.assertIn('<span class="where">Opening</span>', html)
        self.assertNotIn("tip", html)

    def test_translator_gap_notes_in_source_panels_show_as_a_lacuna(self):
        out = build_site.public_source_text("μὴ γνωσθέν [text rough; sense: x]. [T-ILLEGIBLE: probably y (per apparatus); not rendered.] τίς")
        self.assertNotIn("ILLEGIBLE", out)
        self.assertNotIn("rough", out)
        self.assertIn("[…]", out)

    def test_a_section_that_repeats_an_earlier_one_is_dropped(self):
        same = "Paul names his chains first to give weight to his request for Onesimus."
        secs = [{"section": "a", "english": [same]}, {"section": "b", "english": [same + " "]},
                {"section": "c", "english": ["Something else entirely, long enough to count."]}]
        self.assertEqual([x["section"] for x in build_site.drop_repeated_sections(secs)], ["a", "c"])

    def test_ignatius_letter_excerpts_find_the_letters_reader(self):
        text = "truly of the line of David according to the flesh, Son of God by the will and power of God, truly born of a virgin"
        work = {"slug": "ignatius-letters", "title": "The Letters of Ignatius: Ephesians", "author": "Ignatius of Antioch",
                "author_slug": "ignatius-of-antioch", "sections": [{"section": "6.1", "english": [text]}]}
        x = {"id": "t", "author": "Ignatius of Antioch", "work": "Epistle to the Smyrnaeans", "locus": "1", "english": [text]}
        hit = build_site.excerpt_reader_sections([x], [work]).get("t")
        self.assertIsNotNone(hit)
        self.assertEqual(hit[1]["section"], "6.1")

    def _celsus(self, *chapters):
        # chapters: (book, chapter, english) -> one reader per book, as published
        works = {}
        for book, ch, text in chapters:
            w = works.setdefault(book, {"slug": f"origen-contra-celsum-book-{book}", "title": f"Against Celsus, Book {book}",
                                        "author": "Origen", "author_slug": "origen", "sections": []})
            w["sections"].append({"section": ch, "english": [text]})
        return list(works.values())

    CELSUS_A = "Celsus says the Christians teach in secret because they fear the penalty of death hanging over them"
    CELSUS_B = "the prophets foretold the coming of the Word in the flesh long before the birth from the virgin"

    def test_against_celsus_book_and_chapter_finds_that_book(self):
        works = self._celsus(("1", "5", self.CELSUS_A), ("3", "5", self.CELSUS_B))
        x = {"id": "c", "author": "Origen", "work": "Contra Celsum", "locus": "1.5", "english": [self.CELSUS_A]}
        hit = build_site.excerpt_reader_sections([x], works).get("c")
        self.assertEqual((hit[0]["slug"], hit[1]["section"]), ("origen-contra-celsum-book-1", "5"))

    def test_against_celsus_bare_chapter_goes_to_the_book_whose_words_match(self):
        works = self._celsus(("1", "36", self.CELSUS_A), ("3", "36", self.CELSUS_B))
        x = {"id": "c", "author": "Origen", "work": "Against Celsus", "locus": "36", "english": [self.CELSUS_B]}
        hit = build_site.excerpt_reader_sections([x], works).get("c")
        self.assertEqual((hit[0]["slug"], hit[1]["section"]), ("origen-contra-celsum-book-3", "36"))

    def test_against_celsus_bare_chapter_with_no_clear_book_gives_no_link(self):
        works = self._celsus(("1", "36", self.CELSUS_A), ("3", "36", self.CELSUS_A))
        x = {"id": "c", "author": "Origen", "work": "Against Celsus", "locus": "36", "english": [self.CELSUS_A]}
        self.assertNotIn("c", build_site.excerpt_reader_sections([x], works))

    def test_cyprian_unity_quotes_find_the_catholic_church_title(self):
        text = "the Lord speaks to Peter saying I say unto thee that thou art Peter and upon this rock I will build my church"
        work = {"slug": "cyprian-on-the-unity-of-the-church", "title": "On the Unity of the Catholic Church",
                "author": "Cyprian of Carthage", "author_slug": "cyprian-of-carthage",
                "sections": [{"section": "4", "english": [text]}]}
        x = {"id": "u", "author": "Cyprian", "work": "On the Unity of the Church", "locus": "4", "english": [text]}
        hit = build_site.excerpt_reader_sections([x], [work]).get("u")
        self.assertEqual(hit[1]["section"], "4")

    def test_first_clement_quotes_find_the_book(self):
        text = "let us fix our eyes on the blood of Christ and understand how precious it is to his Father"
        work = {"slug": "clement-rome-corinthians", "title": "First Clement: The Letter to the Corinthians",
                "author": "Clement of Rome", "author_slug": "clement-of-rome",
                "sections": [{"section": "7", "english": [text]}]}
        x = {"id": "k", "author": "Clement of Rome", "work": "1 Clement", "locus": "7", "english": [text]}
        hit = build_site.excerpt_reader_sections([x], [work]).get("k")
        self.assertEqual((hit[0]["slug"], hit[1]["section"]), ("clement-rome-corinthians", "7"))

    def test_shepherd_quotes_open_the_book_without_a_chapter(self):
        work = {"slug": "hermas-shepherd", "title": "The Shepherd of Hermas", "author": "Hermas",
                "author_slug": "hermas", "sections": [{"section": "6", "english": ["Some other part of the book entirely."]}]}
        x = {"id": "h", "author": "Hermas", "work": "Shepherd — Mandates", "locus": "Mandate 6",
             "english": ["Hear now about faith. There are two angels with a person."]}
        build_site.EXCERPT_WORK_ONLY.pop("h", None)
        self.assertNotIn("h", build_site.excerpt_reader_sections([x], [work]))
        self.assertEqual(build_site.EXCERPT_WORK_ONLY["h"]["slug"], "hermas-shepherd")

    def test_barnabas_book_joins_the_writer_its_quotes_use(self):
        self.assertEqual(build_site.canonical_author_slug(None, "Anonymous (Epistle of Barnabas)"), "barnabas")
        text = "this then is the way of light if anyone wants to travel the way to the appointed place"
        work = {"slug": "barnabas-epistle", "title": "The Epistle of Barnabas",
                "author": "Anonymous (Epistle of Barnabas)", "author_slug": "anonymous-epistle-of-barnabas",
                "sections": [{"section": "19", "english": [text]}]}
        x = {"id": "b", "author": "Barnabas", "work": "Epistle of Barnabas", "locus": "19.1-2", "english": [text]}
        build_site.EXCERPT_WORK_ONLY.pop("b", None)
        hit = build_site.excerpt_reader_sections([x], [work]).get("b")
        # "19.1-2" is a part of chapter 19, not a section key: the quote opens the book.
        self.assertTrue(hit is not None or build_site.EXCERPT_WORK_ONLY.get("b", {}).get("slug") == "barnabas-epistle")

    def test_long_text_after_a_lacuna_mark_stays(self):
        tail = "text after a gap " * 20
        self.assertIn(tail.strip(), build_site.excerpt_paragraphs({"english": "before ****** " + tail})[0])


class BuildGateTest(unittest.TestCase):
    """build_site.py takes outputs/build.lock and keeps the 15 GB floor."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="p1b-gate-"))
        (self.tmp / "scripts").mkdir()
        (self.tmp / "outputs").mkdir()
        shutil.copy(HERE / "ship_lock.py", self.tmp / "scripts" / "ship_lock.py")
        shutil.copy(HERE / "ship.sh", self.tmp / "scripts" / "ship.sh")
        self.root = build_site.ROOT
        self.free = build_site._free_gb
        build_site.ROOT = self.tmp
        self.sleeper = subprocess.Popen(["sleep", "60"])
        out = subprocess.run(["python3", str(self.tmp / "scripts/ship_lock.py"),
                              str(self.tmp / "outputs/build.lock"), str(self.sleeper.pid)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        os.environ.pop("FATHERS_BUILD_LOCK_HELD", None)

    def tearDown(self) -> None:
        build_site.ROOT = self.root
        build_site._free_gb = self.free
        os.environ.pop("FATHERS_BUILD_LOCK_HELD", None)
        self.sleeper.kill()
        self.sleeper.wait()
        time.sleep(2.5)  # ship_lock.py's holder polls every 2 s, then exits
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_second_taker_is_blocked(self) -> None:
        with self.assertRaises(SystemExit) as cm:
            build_site._build_gate()
        self.assertIn("BLOCKED", str(cm.exception))

    def test_caller_that_holds_the_lock_passes(self) -> None:
        build_site._free_gb = lambda: 99
        os.environ["FATHERS_BUILD_LOCK_HELD"] = str(self.sleeper.pid)
        build_site._build_gate()  # no exit

    def test_stale_holder_pid_does_not_pass(self) -> None:
        dead = subprocess.Popen(["true"])
        dead.wait()
        os.environ["FATHERS_BUILD_LOCK_HELD"] = str(dead.pid)
        with self.assertRaises(SystemExit):
            build_site._build_gate()

    def test_live_pid_that_is_not_the_holder_is_blocked(self) -> None:
        """A stale or inherited value naming some live process (launchd is pid 1)
        must not let a second build run beside the real holder."""
        build_site._free_gb = lambda: 99
        other = subprocess.Popen(["sleep", "60"])
        try:
            for pid in (1, other.pid, os.getpid()):
                os.environ["FATHERS_BUILD_LOCK_HELD"] = str(pid)
                with self.assertRaises(SystemExit, msg=f"pid {pid}") as cm:
                    build_site._build_gate()
                self.assertIn("BLOCKED", str(cm.exception))
        finally:
            other.kill()
            other.wait()

    def test_ship_sh_rejects_a_live_pid_that_is_not_the_holder(self) -> None:
        env = {**os.environ, "FATHERS_BUILD_LOCK_HELD": "1", "SANE_HEAVY_LOCK": "off"}
        r = subprocess.run(["bash", str(self.tmp / "scripts/ship.sh"), "--dry-run"], cwd=self.tmp,
                           capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("holds outputs/build.lock", r.stderr)
        self.assertNotIn("held by the caller", r.stdout)

    def test_ship_sh_disk_floor_stops_before_anything(self) -> None:
        """Under 15 GB, ship.sh exits 1 before any step and leaves ship-last alone."""
        last = self.tmp / "outputs/ship-last"
        last.mkdir()
        (last / "keep").write_text("x")
        env = {**os.environ, "FATHERS_BUILD_LOCK_HELD": str(self.sleeper.pid), "FATHERS_FREE_GB_TEST": "3", "SANE_HEAVY_LOCK": "off"}
        r = subprocess.run(["bash", str(self.tmp / "scripts/ship.sh"), "--dry-run"], cwd=self.tmp,
                           capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("held by the caller", r.stdout)  # got past the lock to the floor
        self.assertIn("3 GB free; a ship needs 15 GB", r.stderr)
        self.assertNotIn("==>", r.stdout)
        self.assertTrue((last / "keep").exists())
        self.assertEqual(sorted(x.name for x in (self.tmp / "outputs").iterdir()),
                         ["build.lock", "ship-last", "ship.lock"])

    def test_disk_floor(self) -> None:
        build_site._free_gb = lambda: 14
        os.environ["FATHERS_BUILD_LOCK_HELD"] = str(self.sleeper.pid)
        with self.assertRaises(SystemExit) as cm:
            build_site._build_gate()
        self.assertIn("15 GB", str(cm.exception))

    def test_ship_sh_is_blocked_by_a_build(self) -> None:
        """ship.sh in a scratch root stops at the build lock, before any step."""
        env = {**{k: v for k, v in os.environ.items() if k != "FATHERS_BUILD_LOCK_HELD"}, "SANE_HEAVY_LOCK": "off"}  # a live ship must not stall the dry run
        r = subprocess.run(["bash", str(self.tmp / "scripts/ship.sh"), "--dry-run"], cwd=self.tmp,
                           capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("holds outputs/build.lock", r.stderr)
        self.assertNotIn("==>", r.stdout)  # no step started


class PublicationProcessTest(unittest.TestCase):
    """Holds and the certified-book import must fail closed (2026-10-08)."""

    def test_a_hold_that_matches_nothing_is_named(self) -> None:
        """A part slug that no loader emits must not sit on the list as a decoy."""
        self.assertNotIn("origen-letters-africanus-rem", build_site.FORCED_WITHHOLD)
        self.assertIn("origen-letters", build_site.FORCED_WITHHOLD)
        real = build_site.FORCED_WITHHOLD
        build_site.FORCED_WITHHOLD = {**real, "not-a-book-or-work": "test"}
        try:
            self.assertEqual(
                build_site.dead_withhold_slugs(set(real)),
                ["not-a-book-or-work"],
            )
        finally:
            build_site.FORCED_WITHHOLD = real

    def test_missing_pipeline_refuses_to_publish(self) -> None:
        real = build_site._load_work_pipeline

        def boom():
            raise ImportError("gone")

        build_site._load_work_pipeline = boom
        try:
            with self.assertRaises(SystemExit) as cm:
                build_site._certified_books()
            self.assertIn("BLOCKED", str(cm.exception))
            self.assertIn("work_pipeline", str(cm.exception))
        finally:
            build_site._load_work_pipeline = real

    def test_origen_rows_drop_the_reuse_footer(self) -> None:
        rows = [
            {"section": "1", "title": "Created",
             "english": ["The Lord created me as the beginning of his ways."]},
            {"section": "2", "title": "Free use is permitted",
             "english": ["The free use is permitted."]},
            {"section": "3", "title": "mid",
             "english": ["[Source too fragmentary to translate; the line is a footer."]},
            {"section": "4", "title": "close",
             "english": ["It was the source. [Fragmentary remnant; the link is lost.]"]},
            {"section": "5", "title": "Origin",
             "english": ["He speaks of the origin of the word."]},
        ]
        src = {
            "1": {"greek": "Κύριος ἔκτισέν με ἀρχὴν ὁδῶν αὐτοῦ."},
            "2": {"greek": "Επιτρέπεται η ελεύθερη χρήση"},
            "3": {"greek": "ση του υλικού με αναφορά στ"},
            "4": {"greek": "ην πηγή προέλευσής του."},
            "5": {"greek": "ην πηγή προέλευσής του."},
        }
        out = build_site._origen_rows(rows, src)
        self.assertEqual([row["section"] for row in out], ["1"])


class MartyrActsTest(unittest.TestCase):
    """2026-10-23 audit: every martyr act showed the group date c. 165, two
    acts were live twice, and old intro templates named the wrong writer."""

    def act(self, slug: str) -> dict:
        return {"slug": slug, "author": "Acts of the Martyrs", "author_slug": "acts-of-the-martyrs",
                "period": build_site.WORK_DATES[slug]}

    def test_each_act_shows_its_own_date(self):
        self.assertEqual(build_site.WORK_DATES["cyprian"], "258")
        self.assertEqual(build_site.WORK_DATES["irenaeus"], "304")
        self.assertEqual(build_site.mast_meta_line(self.act("cyprian"), "")[0],
                         "Acts of the Martyrs · written 258 AD")
        # Justin's year is the group's first year; it is still shown.
        self.assertEqual(build_site.mast_meta_line(self.act("acts-of-justin"), "PG 6")[0],
                         "Acts of the Martyrs · written c. 165 AD · PG 6")

    def test_group_sorts_by_its_first_year(self):
        self.assertEqual(build_site.author_dates_display("Acts of the Martyrs", "acts-of-the-martyrs"), "c. 165–304 AD")
        self.assertEqual(build_site.author_sort_year("Acts of the Martyrs", slug="acts-of-the-martyrs"), 165)
        self.assertEqual(build_site.author_sort_year("Cyril of Alexandria", slug="cyril-of-alexandria"), 444)

    def test_second_copies_are_held_and_redirected(self):
        for old, shown in build_site.SECOND_COPY_OF.items():
            self.assertIn(old, build_site.FORCED_WITHHOLD)
            self.assertNotIn(shown, build_site.FORCED_WITHHOLD)

    def test_perpetua_files_under_its_own_page(self):
        name = build_site.display_author("Perpetua, Saturus, and the Redactor")
        self.assertEqual(build_site.canonical_author_slug(None, name), "passion-of-perpetua-and-felicity")

    def test_intro_fixes_still_match_their_books(self):
        for slug, fixes in build_site.INTRO_FIXES.items():
            text = (build_site.BOOKS / slug / "intro.md").read_text(encoding="utf-8")
            for old, new in fixes:
                self.assertTrue(old in text or new in text, f"{slug}: {old[:50]!r} no longer in intro.md")
        self.assertNotIn("(c. 165)", build_site.work_intro_html("conon-gardener"))
        self.assertNotIn("fl. c. 170", build_site.work_intro_html("montanus-lucius"))
        # Polycarp's dates are now c. 69–c. 155; the intro's old floruit must not survive.
        self.assertNotIn("fl. c. 155", build_site.work_intro_html("polycarp-philippians"))

    def test_teaser_is_not_printed_twice(self):
        self.assertTrue(build_site.blurb_repeats_intro(
            "This account was put together by Perpetua.", ["This account was put together by Perpetua. She wrote."]))
        self.assertFalse(build_site.blurb_repeats_intro("Another line.", ["This account was put together."]))
        self.assertFalse(build_site.blurb_repeats_intro("", ["Anything."]))



class StaleCitationFlagTests(unittest.TestCase):
    """A September sweep flag holds only while its judged clause is still in the current English (2026-11-11)."""

    def run_with(self, clause, english):
        import tempfile, json as _json
        from pathlib import Path as _P
        root = _P(tempfile.mkdtemp())
        books = root / "books"
        (books / "bk" / "translations").mkdir(parents=True)
        (books / "bk" / "translations" / "x_english.json").write_text(
            _json.dumps([{"section": "7", "english": [english]}]), encoding="utf-8")
        (root / "outputs").mkdir()
        (root / "outputs" / "jev-cite-sweep-20260925.jsonl").write_text(_json.dumps(
            {"stratum": "POS_DIRECT", "book": "bk", "section": "7", "display": "Lamentations 1:2",
             "clause": clause, "choice": "contradicts", "confidence": 0.9}) + "\n", encoding="utf-8")
        real = build_site.BOOKS
        build_site.BOOKS = books
        try:
            return build_site.flagged_wrong_citations()
        finally:
            build_site.BOOKS = real

    def test_flag_holds_while_clause_is_present(self):
        got = self.run_with("She weeps bitterly in the night", "She weeps bitterly in the night (Lamentations 1:2).")
        self.assertIn(("Lamentations", 1, "2"), got[("bk", "7")])

    def test_flag_drops_when_clause_was_rewritten(self):
        got = self.run_with("She weeps bitterly in the night", "Weeping, she wept in the night (Lamentations 1:2).")
        self.assertNotIn(("bk", "7"), got)




class LectioSketch12Test(unittest.TestCase):
    def test_psalm_lxx_label(self) -> None:
        self.assertEqual(build_site.psalm_lxx_label(1), "")
        self.assertEqual(build_site.psalm_lxx_label(8), "")
        self.assertEqual(build_site.psalm_lxx_label(23), "LXX 22")
        self.assertEqual(build_site.psalm_lxx_label(116), "LXX 114\u2013115")
        self.assertEqual(build_site.psalm_lxx_label(147), "LXX 146\u2013147")
        self.assertEqual(build_site.psalm_lxx_label(150), "")

    def test_chapter_summary_text(self) -> None:
        self.assertIn("genealogy", build_site.chapter_summary_text("matthew", 1).lower())
        self.assertIn("divinity", build_site.chapter_summary_text("john", 1).lower())
        self.assertTrue(len(build_site.chapter_summary_text("psalms", 23)) > 10)
        self.assertEqual(build_site.chapter_summary_text("job", 1), "")

    def test_gospel_latin_button_only_on_gospels(self) -> None:
        btn = build_site.gospel_latin_button("John", 1)
        self.assertIn("data-tr=\"vul\"", btn)
        self.assertIn(">Latin</button>", btn)
        self.assertIn("Clementine", btn)
        self.assertEqual(build_site.gospel_latin_button("Psalm", 23), "")
        self.assertEqual(build_site.gospel_latin_button("Genesis", 1), "")

    def test_check_status_strip_html(self) -> None:
        h_checked = build_site.check_status_strip_html({"slug": "didache"}, True)
        self.assertIn("data-checked=\"true\"", h_checked)
        self.assertIn("2 independent AI checkers", h_checked)
        self.assertIn("#about-this-text", h_checked)
        h_unchecked = build_site.check_status_strip_html({"slug": "other"}, False)
        self.assertIn("data-checked=\"false\"", h_unchecked)
        self.assertIn("not yet re-checked", h_unchecked)
        h_orig = build_site.check_status_strip_html({"slug": "w", "english_original": True}, False)
        self.assertIn("data-checked=\"orig\"", h_orig)
        self.assertIn("Original English text", h_orig)



class DailyBookTest(unittest.TestCase):
    """Today's passage leads into its whole book at that passage (owner 2 Dec 2026)."""

    def rows(self, with_book: int, without: int) -> list[dict]:
        return ([{"h": f"/e/b{i}/", "rh": f"/works/w/#s{i}"} for i in range(with_book)]
                + [{"h": f"/e/n{i}/"} for i in range(without)])

    def test_only_rows_with_a_book_when_there_are_enough(self):
        kept = build_site.daily_rows_in_library(self.rows(build_site.DAILY_BOOK_MIN, 200))
        self.assertEqual(len(kept), build_site.DAILY_BOOK_MIN)
        self.assertTrue(all(r.get("rh") for r in kept))

    def test_every_row_stays_when_too_few_lead_into_a_book(self):
        rows = self.rows(build_site.DAILY_BOOK_MIN - 1, 200)
        self.assertEqual(build_site.daily_rows_in_library(rows), rows)

    def test_the_first_button_opens_the_book_or_the_passage(self):
        book = build_site.daily_read_button({"h": "/e/x/", "rh": "/works/w/#s3"})
        self.assertIn('href="/works/w/#s3"', book)
        self.assertIn(">Keep reading this book</a>", book)
        self.assertIn("vp-daily-h", book)
        plain = build_site.daily_read_button({"h": "/e/x/"})
        self.assertIn('href="/e/x/"', plain)
        self.assertIn(">Read the passage</a>", plain)


class BookFindTest(unittest.TestCase):
    """The reader page carries a search box for that book (owner 2 Dec 2026); site.js fills it."""

    def test_the_box_is_a_labelled_search_form_hidden_until_the_script_runs(self):
        h = build_site.BOOK_FIND_HTML
        self.assertIn('role="search"', h)
        self.assertIn("data-book-find hidden", h)
        self.assertIn('<label for="book-find-q">Search this book</label>', h)
        self.assertIn('id="book-find-q"', h)
        self.assertIn('role="status"', h)

    def test_the_script_and_styles_know_the_box(self):
        root = Path(build_site.__file__).resolve().parents[1]
        js = (root / "assets" / "site.js").read_text(encoding="utf-8")
        css = (root / "assets" / "site.css").read_text(encoding="utf-8")
        for needle in ("[data-book-find]", "section.reader-sec", "book-find-here", "[data-book-find-link]"):
            self.assertIn(needle, js)
        for needle in (".book-find input", ".book-find-hits", ".book-find-here"):
            self.assertIn(needle, css)

    def test_the_box_matches_only_where_a_word_starts(self):
        """'arrow' finds 'arrows', never the middle of 'marrow' (2 Dec 2026; the app's BookSearch.wordStart)."""
        root = Path(build_site.__file__).resolve().parents[1]
        js = (root / "assets" / "site.js").read_text(encoding="utf-8")
        self.assertIn("wordStart(x.folded, q)", js)
        self.assertNotIn("x.folded.indexOf(q)", js)
        self.assertNotIn("x.folded.includes(w)", js)

    def test_a_reader_opened_at_a_passage_jumps_there_and_stays(self):
        """Today's 'Keep reading this book' opens /works/x/#sN. The script jumps to the passage at once and again
        when fonts and page have settled, unless the reader has scrolled (3 Dec 2026: the animated scroll could
        stop past the passage; browser check outputs/pkg-book-find/land-fonts.cjs)."""
        root = Path(build_site.__file__).resolve().parents[1]
        js = (root / "assets" / "site.js").read_text(encoding="utf-8")
        body = js[js.index("const landOnPassage"):js.index("landOnPassage();")]
        for needle in ('el.closest(".reader-sec, .pl-line")', 'behavior: "instant"', "document.fonts.ready.then(land)",
                       '"load", settled', "!touched"):
            self.assertIn(needle, body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
