#!/usr/bin/env python3
"""Library pass: the worksheet-note gate, the site-catalogue guard, Logos
Bible links, the ebook/Word skip keys, which files assemble lists, the upload
ledger, and honest copy on /downloads/ (2026-10-06 audits).

  python3 scripts/library_sync_test.py
"""
import hashlib
import io
import json
import re
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import downloads_page as dp  # noqa: E402
import library_sync as ls  # noqa: E402


def docx_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
    return buf.getvalue()


class EraZips(unittest.TestCase):
    def test_large_writers_get_their_own_zip(self):
        # 2026-10-09: Cyril of Alexandria pushed Nicaea to Chalcedon past 2 GB.
        self.assertEqual(ls.audio_zip_of({"author": "Cyril of Alexandria", "slug": "cyril-x", "year": 444}), "cyril-alexandria")
        self.assertEqual(ls.audio_zip_of({"author": "Cyril of Jerusalem", "slug": "cyril-y", "year": 386}), "nicaea-to-chalcedon")
        self.assertEqual(ls.audio_zip_of({"author": "Didymus the Blind", "slug": "didymus-fragmenta-psalmos", "year": 390}), "didymus-psalms")
        self.assertEqual(ls.audio_zip_of({"author": "Hesychius of Jerusalem", "slug": "h", "year": 450}), "nicaea-to-chalcedon-late")
        # 2026-11-17: Later writers hit 2.30 GB; Wesley has his own zip, other later writers stay.
        self.assertEqual(ls.audio_zip_of({"author": "John Wesley", "slug": "w", "year": 1739}), "john-wesley")
        self.assertEqual(ls.audio_zip_of({"author": "Louis Le Blanc de Beaulieu", "slug": "le-blanc-theses-theologicae", "year": 1675}), "louis-le-blanc")
        self.assertEqual(ls.audio_zip_of({"author": "John Davenant", "slug": "d", "year": 1641}), "later-writers")
        self.assertEqual(ls.audio_zip_of({"author": "John of Damascus", "slug": "j", "year": 749}), "after-chalcedon")
        # 2026-12-09: Before Nicaea hit 2.40 GB; Origen has his own zip, Tertullian stays.
        self.assertEqual(ls.audio_zip_of({"author": "Origen of Alexandria", "slug": "origen-on-prayer", "year": 254}), "origen")
        self.assertEqual(ls.audio_zip_of({"author": "Tertullian", "slug": "t", "year": 220}), "before-nicaea")

    def test_every_routed_zip_is_declared(self):
        keys = {k for k, _, _ in ls.AUDIO_ZIPS}
        for author in ("Cyril of Alexandria", "Didymus the Blind", "Origen", "Origen of Alexandria",
                       "John Wesley", "Louis Le Blanc de Beaulieu"):
            self.assertIn(ls.audio_zip_of({"author": author, "slug": "x", "year": 400}), keys)


class Gate(unittest.TestCase):
    BAD = ["Homilia X CLOSEOUT", "True OET from PG 70 Greek", "Pass A ≠ Pass B", "Melito skipped; never",
           "PD.TN 3", "Unit 3 rem", "Locked Greek in translations/x_open_source.json", "Machine draft tip-checked"]

    def test_each_pattern_hits(self):
        for t in self.BAD:
            self.assertTrue(ls.gate_hits(f"Some English. {t} More."), t)

    # 2026-10-07: shapes found in real shelf files (fix-wave instructions in
    # the English, the locked Greek, About scope notes).
    BAD_2026_10_07 = ['Keep the English unchanged: "and likewise"', "Add to translator_notes: u01-rem-close",
                      "Reading the locked Greek in open English:", "Man. Post. Cap. II GAR Deinde habitus",
                      "Cap. IX PLAC vs GAR 3", "Opening tip — Long-s and column joins", "Cap. 9 complete. Liber I still open.",
                      "Art. I-XV. Not whole Philosophia (213 pp).", "(Greek · Philocalia §§1–27 SERIES)"]

    def test_2026_10_07_patterns_hit(self):
        for t in self.BAD_2026_10_07:
            self.assertTrue(ls.gate_hits(f"Some English. {t} More."), t)

    def test_clean_text_passes(self):
        for t in ["Passover, as Paul says in Romans 5:12.", "Unit of the Trinity", "a pass in the hills", "Pass. A man said",
                  "upon the tip of the skin", "When the gates are locked, he commands entry", "the door is still open",
                  "Keep the commandments", "not wholly", "a garden"]:
            self.assertEqual(ls.gate_hits(t), [], t)

    def test_wrapped_pdf_text_hits(self):
        self.assertTrue(ls.gate_hits("the translator wrote Pass\nA here"))

    def test_word_zip_docx_and_readme(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.zip"
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("Book/README.txt", "Add the Word file in Logos.")
                z.writestr("Book/Book.docx", docx_bytes("TN 2 True OET; Pass A ≠ Pass B."))
            good = Path(d) / "good.zip"
            with zipfile.ZipFile(good, "w") as z:
                z.writestr("Book/README.txt", "Add the Word file in Logos.")
                z.writestr("Book/Book.docx", docx_bytes("[[Romans 5:12 &gt;&gt; Bible:Romans 5:12]]"))
            note = Path(d) / "note.zip"
            with zipfile.ZipFile(note, "w") as z:
                z.writestr("Book/description.txt", "Locked Greek in book.json")
            self.assertTrue(ls.gate_hits(ls.file_text(bad)))
            self.assertEqual(ls.gate_hits(ls.file_text(good)), [])
            self.assertTrue(ls.gate_hits(ls.file_text(note)))

    def test_epub_xhtml(self):
        with tempfile.TemporaryDirectory() as d:
            ep = Path(d) / "b.epub"
            with zipfile.ZipFile(ep, "w") as z:
                z.writestr("mimetype", "application/epub+zip")
                z.writestr("OEBPS/t.xhtml", "<html><body><h3>Close CLOSE</h3><p>Homily X CLOSE<b>OUT</b></p></body></html>")
            self.assertTrue(ls.gate_hits(ls.file_text(ep)))

    def test_gate_cli_fails_on_a_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.zip"
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("B/B.docx", docx_bytes("Melito skipped"))
            r = subprocess.run([sys.executable, str(HERE / "library_sync.py"), "gate", str(bad)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class LogosGuide(unittest.TestCase):
    def test_guide_texts_pass_the_worksheet_gate(self):
        import logos_guide as lg
        for text in (lg.readme_text(), lg.guide_text(240), lg.ai_prompt(240), lg.page_body(240)):
            self.assertEqual(ls.gate_hits(text), [], text[:60])
        self.assertEqual(ls.WORD_README, lg.readme_text())

    def test_books_csv_and_extras_written_once(self):
        import csv
        import logos_guide as lg
        with tempfile.TemporaryDirectory() as d:
            book = Path(d) / "b.zip"
            with zipfile.ZipFile(book, "w") as z:
                z.writestr("Ammonius - Fragments on John/README.txt", "x")
                z.writestr("Ammonius - Fragments on John/description.txt", "Ammonius, Fragments on John.\n")
                z.writestr("Ammonius - Fragments on John/Fragments on John.docx",
                           title_page("Text.", "Fragments on John", "Ammonius"))
            rows = list(csv.DictReader(io.StringIO(lg.books_csv([(book, "Fragments on John - Ammonius.zip")]))))
            self.assertEqual(rows, [{"zip": "Fragments on John - Ammonius.zip", "folder": "Ammonius - Fragments on John",
                                     "word_file": "Fragments on John.docx", "title": "Fragments on John",
                                     "authors": "Ammonius", "description": "Ammonius, Fragments on John."}])
            with mock.patch.object(ls, "OUT", Path(d)):
                first = ls.logos_extras([(book, "Fragments on John - Ammonius.zip")])
                stamps = [p.stat().st_mtime_ns for p, _ in first]
                again = ls.logos_extras([(book, "Fragments on John - Ammonius.zip")])
            self.assertEqual([a for _, a in again], [lg.CSV_NAME, lg.GUIDE_NAME])
            self.assertEqual([p.stat().st_mtime_ns for p, _ in again], stamps)  # unchanged text, no rewrite


    def test_csv_takes_title_from_document_not_shortened_folder(self):
        import csv
        title = 'A very long title: ' + 'on John ' * 10 + 'and Acts'
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "a.zip"
            path.write_bytes(word_zip_bytes("Text.", title))
            rows = list(csv.DictReader(io.StringIO(ls.logos_guide.books_csv([(path, "A.zip")]))))
            self.assertEqual(rows[0]["title"], title)
            self.assertNotIn("and Acts", rows[0]["folder"])
            self.assertEqual(rows[0]["authors"], "Writer")


class SiteCatalogue(unittest.TestCase):
    def test_missing_catalogue_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as cm:
                ls.site_catalog(Path(d))
            self.assertIn("BLOCKED", str(cm.exception))



class NoPass(unittest.TestCase):
    """Downloads are free (owner 2026-10-22): no price, no checkout link and
    no Lemon Squeezy commands are left in the shelf tools."""

    def test_pass_commands_are_gone(self):
        for cmd in ("set-checkout", "go-live"):
            r = subprocess.run([sys.executable, str(HERE / "library_sync.py"), cmd], capture_output=True, text=True,
                               env={**os.environ, "LIBRARY_STATE": tempfile.mkdtemp()}, timeout=60)
            self.assertNotEqual(r.returncode, 0, cmd)
            self.assertIn("invalid choice", r.stderr, cmd)

    def test_no_price_in_the_catalogue_code(self):
        src = (HERE / "library_sync.py").read_text(encoding="utf-8")
        for word in ("PRICE_USD", "price_usd", "checkout_url", "lemonsqueezy"):
            self.assertNotIn(word, src)


class Voice(unittest.TestCase):
    """Text inside the files uses the owner's voice: modern English, never new English."""

    def test_readme_and_narration_note(self):
        import logos_guide as lg
        import build_audiobooks as ba
        for text in (lg.readme_text(), ba.NARRATION_NOTE, (HERE / "library_sync.py").read_text(encoding="utf-8")):
            self.assertNotIn("New English translation", text)
            self.assertNotIn("new English translation", text)
        self.assertIn("modern English", lg.readme_text())
        self.assertIn("modern English", ba.NARRATION_NOTE)
        self.assertIn("A modern English translation from Via Patrum.", (HERE / "library_sync.py").read_text(encoding="utf-8"))

    def test_note_change_does_not_reencode_the_shelf(self):
        """inputs_hash keeps the note every built file was keyed with, so a new
        wording reaches the files through --retag, not a full re-encode."""
        import hashlib
        import build_audiobooks as ba
        plan = {"title": "T", "author": "A", "slug": "s", "chapters": []}
        h = hashlib.sha256()
        h.update(ba.ENCODE_VERSION.encode())
        h.update(json.dumps(["T", "A", "s", "The narration is a computer voice reading our new English."]).encode())
        self.assertEqual(ba.inputs_hash(plan), h.hexdigest())
        self.assertEqual(ba.tags_for(plan)["comment"], ba.note_for("s"))
        self.assertTrue(ba.note_for("s").startswith(ba.NARRATION_NOTE))


class LogosLinks(unittest.TestCase):
    def test_scripture_spans_become_bible_links(self):
        t = "as it is written (Luke 2:22–24) and (Lev 12:2)."
        a = t.index("Luke")
        b = a + len("Luke 2:22–24")
        c = t.index("Lev")
        para = {"t": t, "r": [[a, b, "Luke 2:22–24"], [c, c + 8, "Leviticus 12:2"]]}
        out = ls.linked(para, lambda s: s)
        self.assertIn("[[Luke 2:22–24 >> Bible:Luke 2:22-24]]", out)
        self.assertIn("[[Lev 12:2 >> Bible:Leviticus 12:2]]", out)


    def test_only_an_exact_reviewed_paragraph_can_supply_a_missing_span(self):
        text = "A quotation (Baruch 3:3)."
        cite = {("a", "one"): (hashlib.sha256(text.encode()).hexdigest(), "Baruch 3:3")}
        with mock.patch.object(ls, "REVIEWED_WORD_CITES", cite):
            expected = "A quotation ([[Baruch 3:3 >> Bible:Baruch 3:3]])."
            self.assertEqual(ls.linked({"t": text}, str, "a", "one"), expected)
            for slug, section, raw in [("b", "one", text), ("a", "two", text), ("a", "one", text + "!")]:
                self.assertEqual(ls.linked({"t": raw}, str, slug, section), raw)
            para = {"t": text, "r": [(text.index("Baruch"), text.index(")"), "Baruch 3:3")]}
            self.assertEqual(ls.linked(para, str, "a", "one"), expected)


class SkipKey(unittest.TestCase):
    """build_ebooks and the Word step skip a book whose text and page are unchanged."""

    def site(self, d, body):
        page = Path(d) / "works" / "a" / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(body)
        return Path(d)

    PAGE = ('<html><head><link href="/assets/site.css?v={v}"></head><body><main>'
            '<header class="reader-mast"><h1>On Prayer</h1><p class="latin-title">De oratione</p>'
            '<p class="meta">Origen · c. 233 AD · PG 11</p></header>{player}'
            '<p class="dl"><small>{size}</small></p>'
            '<details class="reader-about"><summary>About this text</summary><p>{about}</p></details>'
            '<section class="reader-sec"><h2 class="reader-head"><span class="reader-title">{head}</span></h2>'
            '<p><a class="vnum" id="s1">1</a><span class="rdl" data-i="0">Bless, Master.</span></p></section>'
            '</main></body></html>')

    def page(self, v="1e3ab26209", player='<div class="rdl-player" data-audio="x.mp3"></div>', size="571 KB",
             about="Translated from the Greek.", head="The first prayer"):
        return self.PAGE.format(v=v, player=player, size=size, about=about, head=head)

    def test_css_query_is_not_in_the_key(self):
        """Only what the book takes from the page counts: not ?v= hashes, the
        audio player or download sizes."""
        import build_ebooks as be
        with tempfile.TemporaryDirectory() as d:
            key = lambda body: be.page_key(self.site(d, body), "a")  # noqa: E731
            base = key(self.page())
            self.assertEqual(key(self.page(v="99ffee0011")), base)
            self.assertEqual(key(self.page(player="", size="572 KB")), base)
            self.assertNotEqual(key(self.page(about="Translated from the Latin.")), base)
            self.assertNotEqual(key(self.page(head="The second prayer")), base)
            self.assertNotEqual(key(self.page().replace("On Prayer", "On Praying")), base)  # title in the masthead

    def test_listen_and_watch_controls_do_not_change_a_book(self):
        import build_ebooks as be
        with tempfile.TemporaryDirectory() as d:
            def key(extra):
                bar = '<div class="work-formats" role="group">Read below' + extra + '</div>'
                return be.page_key(self.site(d, self.page().replace("</header>", bar + "</header>")), "a")
            expected = be.page_key(self.site(d, self.page()), "a")
            self.assertEqual(key('<a class="fmt-listen">Listen</a>'), expected)
            self.assertEqual(key('<a class="fmt-watch">▶ Watch on YouTube · 8:06 ↗</a>'), expected)
            self.assertEqual(key('<a class="fmt-watch">▶ Watch on YouTube · 8:07 ↗</a>'), expected)
            self.assertEqual(key('<details class="fmt-watch-menu"><a>Part 2</a></details>'), expected)
            changed = self.page().replace("</header>", '<div class="edition">Another author</div></header>')
            self.assertNotEqual(expected, be.page_key(self.site(d, changed), "a"))

    def test_old_media_keys_still_require_the_exact_page_and_edition(self):
        import build_ebooks as be
        with tempfile.TemporaryDirectory() as d:
            bar = '<div class="work-formats">Read below<a>Listen</a></div>'
            html = self.page().replace("</header>", bar + "</header>")
            site = self.site(d, html)
            facts = json.dumps(be.page_facts(site, "a"), sort_keys=True, ensure_ascii=False).encode()
            raw = be.parse_html(html).find(be.tag_cls("header", "reader-mast")).text()
            old = hashlib.sha256(be.squash(raw).encode() + facts).hexdigest()[:12]
            new = be.page_key(site, "a")
            self.assertNotEqual(old, new)
            def check(key, rev="body"):
                return be.up_to_date(key, rev, site, "a", "bd5ea93e6eea", None, compatible=ls.compatible_word)
            expected = True, f"body:{new}:bd5ea93e6eea"
            prior = f"body:{old}:70929184e579"
            self.assertEqual(check(f"body:{old}:bd5ea93e6eea"), expected)
            self.assertEqual(check(prior), expected)
            self.assertFalse(check(prior, "another-edition")[0])
            self.assertFalse(check(f"body:{old}:unknown")[0])
            self.assertFalse(check("body:badpage:bd5ea93e6eea")[0])
            for original in ("On Prayer", "Origen", "233 AD", "Translated from the Greek.", "The first prayer"):
                self.site(d, html.replace(original, "Different text"))
                self.assertFalse(check(prior)[0])
                self.assertFalse(check(expected[1])[0])


    def test_old_style_key_is_accepted_only_for_the_same_page(self):
        import build_ebooks as be
        with tempfile.TemporaryDirectory() as d:
            site = self.site(d, '<link href="/assets/site.css?v=1e3ab26209"><p>Bless, Master.</p>')
            old = f"h1:{be.page_key(site, 'a', legacy=True)}:oldver"
            self.assertEqual(be.up_to_date(old, "h1", site, "a", "newver", "oldver"),
                             (True, f"h1:{be.page_key(site, 'a')}:newver"))
            self.assertFalse(be.up_to_date(old, "h2", site, "a", "newver", "oldver")[0])  # English changed
            self.assertFalse(be.up_to_date(old, "h1", site, "a", "newver", "other")[0])  # another builder
            self.site(d, '<link href="/assets/site.css?v=1e3ab26209"><p>Grant your blessing.</p>')
            self.assertFalse(be.up_to_date(old, "h1", site, "a", "newver", "oldver")[0])  # page changed

    def test_versions_leave_out_the_run_code(self):
        import build_ebooks as be
        src = Path(be.__file__).read_bytes()
        self.assertEqual(src.count(be.RUN_MARK), 1)
        self.assertRegex(be.builder_version(), r"^[0-9a-f]{12}$")
        self.assertRegex(ls.word_version(), r"^[0-9a-f]{12}$")
        self.assertIn(b"def page_key(", src.split(be.RUN_MARK, 1)[1])  # skip-key code is below the mark
        self.assertIn(b"def build_one(", src.split(be.RUN_MARK, 1)[0])  # book-making code is above it
        text = Path(ls.__file__).read_text()
        part = text[text.index(ls.WORD_MARK):text.index("\ndef word(")]
        self.assertIn("def word_build_one(", part)
        self.assertNotIn("def assemble(", part)
        self.assertNotIn("def upload(", part)
        self.assertNotIn("def word_version(", part)  # the version code sits below the hashed range
        self.assertNotIn("LEGACY_WORD_VERSION =", part)

    def test_old_key_survives_a_new_site_asset_hash(self):
        """The next style edit changes ?v= on site.css; a key made from the
        2026-10-06 page must still count, or all 343 books rebuild once."""
        import build_ebooks as be
        old_page = ('<link href="/assets/site.css?v=1e3ab26209"><script src="/assets/site.js?v=1e3ab26209"></script>'
                    '<meta content="/assets/og/works/a.png?v=2e17849e54"><p>Bless, Master.</p>')
        with tempfile.TemporaryDirectory() as d:
            site = self.site(d, old_page)
            old = f"h1:{be.page_key(site, 'a', legacy=True)}:oldver"
            self.site(d, old_page.replace("1e3ab26209", "d6908023ce"))
            self.assertEqual(be.up_to_date(old, "h1", site, "a", "newver", "oldver"),
                             (True, f"h1:{be.page_key(site, 'a')}:newver"))
            self.site(d, old_page.replace("1e3ab26209", "d6908023ce").replace("Bless, Master.", "Grant your blessing."))
            self.assertFalse(be.up_to_date(old, "h1", site, "a", "newver", "oldver")[0])  # the words changed

    def test_word_version_ignores_its_own_code(self):
        text = Path(ls.__file__).read_text()
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d) / "library_sync.py"
            def version_of(src):
                copy.write_text(src)
                with mock.patch.object(ls, "__file__", str(copy)):
                    return ls.word_version()
            base = version_of(text)
            edited = text.replace("    h = hashlib.sha256()\n    src = Path(__file__)",
                                  "    h = hashlib.sha256()  # edited\n    src = Path(__file__)", 1)
            edited = edited.replace(f'LEGACY_WORD_VERSION = "{ls.LEGACY_WORD_VERSION}"', 'LEGACY_WORD_VERSION = ""')
            self.assertNotEqual(edited, text)
            self.assertEqual(version_of(edited), base)
            maker = text.replace("def word_build_one(", "# edited\ndef word_build_one(", 1)
            self.assertNotEqual(version_of(maker), base)  # Word-making code still counts


class WordRekey(unittest.TestCase):
    def test_rekey_rewrites_old_keys_and_builds_nothing(self):
        import build_ebooks as be
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out, app = root / "downloads", root / "site" / "app" / "v1"
            app.mkdir(parents=True)
            (app / "catalog.json").write_text(json.dumps({"authors": [{"slug": "x", "name": "W"}], "works": [
                {"slug": "a", "title": "A", "author": "x", "hash": "h-a"},
                {"slug": "b", "title": "B", "author": "x", "hash": "h-b"}]}))
            for slug in ("a", "b"):
                page = root / "site" / "works" / slug / "index.html"
                page.parent.mkdir(parents=True)
                page.write_text('<link href="/assets/site.css?v=1e3ab26209"><p>Text.</p>')
            z = out / "word" / "a.zip"
            z.parent.mkdir(parents=True)
            z.write_bytes(word_zip_bytes("Text.", writer="W"))
            site_dir = root / "site"
            old = f"h-a:{be.page_key(site_dir, 'a', legacy=True)}:{ls.LEGACY_WORD_VERSION}"
            man = out / "manifest-word.json"
            man.write_text(json.dumps({"works": {"a": {"key": old, "bytes": z.stat().st_size, "sha256": ls.sha256(z)}},
                                       "held": {"b": "old failure"}}))
            log = io.StringIO()
            with mock.patch.multiple(ls, OUT=out, WORD_MANIFEST=man), mock.patch("sys.stdout", log):
                self.assertEqual(ls.word(app, "", 1, False, rekey=True), 0)
            got = json.loads(man.read_text())
            self.assertEqual(got["works"]["a"]["key"], f"h-a:{be.page_key(site_dir, 'a')}:{ls.word_version()}")
            self.assertEqual(got["held"], {"b": "old failure"})
            self.assertFalse((out / "word" / "b.zip").exists())
            self.assertIn("1 keys current, 1 would build; nothing built", log.getvalue())


    def test_known_word_transition_keeps_only_unchanged_approved_editions(self):
        prev = "hash:page:70929184e579"
        after = "hash:page:64344f71b5d6"
        self.assertTrue(ls.compatible_word(prev, after, "a"))
        self.assertFalse(ls.compatible_word(prev, after, "cyril-fragmentum-baruch"))
        self.assertFalse(ls.compatible_word(prev, after.replace("hash", "changed"), "a"))
        self.assertFalse(ls.compatible_word(prev, after.replace("page", "changed"), "a"))
        self.assertFalse(ls.compatible_word(prev, after + "changed", "a"))


class ReviewedQuotes(unittest.TestCase):
    def test_transition_does_not_reuse_an_edition_needing_a_new_link(self):
        old = "hash:page:70929184e579"
        prev = "hash:page:64344f71b5d6"
        current = "hash:page:bd5ea93e6eea"
        for source in (old,prev):
            self.assertFalse(ls.compatible_word(source, current, "evagrius-de-magistris"))
            self.assertFalse(ls.compatible_word(source, current+"1","unchanged"))
            self.assertTrue(ls.compatible_word(source, current,"unchanged"))
        self.assertFalse(ls.compatible_word(old, current,"cyril-fragmentum-baruch"))
        self.assertTrue(ls.compatible_word(prev, current,"cyril-fragmentum-baruch"))

    def test_quote_bound_to_exact_text_location_and_no_original_span(self):
        import hashlib
        from unittest import mock
        t = "Moses speaks. The words of the Gospel remain."
        key = ("work", "section")
        display = "words of the Gospel"
        verified = (hashlib.sha256(t.encode()).hexdigest(), t.index(display), display, "John 1:1")
        with mock.patch.dict(ls.REVIEWED_WORD_QUOTES,{key:verified}):
            expected = t.replace(display, "[[words of the Gospel >> Bible:John 1:1]]")
            self.assertEqual(ls.linked({"t":t}, str, *key), expected)
            self.assertEqual(ls.linked({"t":t+"!"}, str, *key), t+"!")
            self.assertEqual(ls.linked({"t":t}, str, "other", "section"), t)
            self.assertEqual(ls.linked({"t":t}, str, "work", "other"), t)
            self.assertEqual(ls.linked({"t":t,"r":[(0,5,"Exodus 3:1")]},str,*key),
                             t.replace("Moses","[[Moses >> Bible:Exodus 3:1]]"))
            ls.REVIEWED_WORD_QUOTES[key] = (verified[0], 1, *verified[2:])
            self.assertEqual(ls.linked({"t":t}, str, *key),t)


class Fixture(unittest.TestCase):
    """A temporary outputs/downloads with library_sync's paths pointed at it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "downloads"
        self.app = Path(self.tmp.name) / "app"
        self.out.mkdir()
        (self.app / "works").mkdir(parents=True)
        self.patch = mock.patch.multiple(ls, OUT=self.out, CATALOG=self.out / "library.json", LEDGER=self.out / "uploaded.json",
                                         GATE_CACHE=self.out / ".gate-cache.json", WORD_MANIFEST=self.out / "manifest-word.json")
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def put(self, rel, data):
        p = self.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p


def epub_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("OEBPS/t.xhtml", f"<html><body><p>{text}</p></body></html>")
    return buf.getvalue()


def title_page(text, title, writer):
    from xml.sax.saxutils import escape
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("docProps/core.xml", '<meta xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f'<dc:title>{escape(title)}</dc:title><dc:creator>{escape(writer)}</dc:creator></meta>')
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:p><w:pPr><w:pStyle w:val="Subtitle"/></w:pPr>'
                   f'<w:r><w:t>{escape(writer)}</w:t></w:r></w:p><w:p><w:r><w:t>{escape(text)}</w:t>'
                   '</w:r></w:p></w:body></w:document>')
    return buf.getvalue()


def word_zip_bytes(text: str, title: str = "A", writer: str = "Writer") -> bytes:
    folder = ls.safe_folder(f"{writer} - {title}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{folder}/README.txt", "Add the Word file in Logos.")
        z.writestr(f"{folder}/Book.docx", title_page(text, title, writer))
    return buf.getvalue()


class WordBuild(Fixture):
    def test_missing_citation_stays_held_until_source_or_builder_changes(self):
        import build_ebooks as be
        slug = "a"
        path = self.app / "works" / "a.json"
        cat = self.app / "catalog.json"
        hold = "no Bible datatype links found"

        def book(text):
            path.write_text(json.dumps({"sections": [{"id": "1", "p": [{"t": text}]}]}))
            cat.write_text(json.dumps({"works": [{"slug": slug, "author": "b", "title": "A",
                                                   "hash": ls.sha256(path)[:12]}], "authors": []}))

        book("No chapter and verse given.")
        # The worker has already verified the file. Test scheduling decisions independently.
        with mock.patch("concurrent.futures.ProcessPoolExecutor") as pool, \
                mock.patch.object(be, "licence_line", return_value="test"), \
                mock.patch.object(ls, "word_version", return_value="rev1") as ver:
            seen = []
            def attempt(fn, jobs):
                for job in jobs:
                    seen.append(job["key"])
                    yield {"slug": slug, "ok": False, "why": hold}
            pool.return_value.__enter__.return_value.map.side_effect = attempt
            def run(n, force=False):
                self.assertEqual(ls.word(self.app, "", 1, force), 0)
                man = ls.load(ls.WORD_MANIFEST)
                self.assertEqual(len(seen), n)
                self.assertNotIn(slug, man["works"])
                self.assertEqual(man["held"][slug], hold)
            run(1)
            run(1)
            book("A revised reading.")
            run(2)
            run(2)
            ver.return_value = "rev2"
            run(3)
            run(4, force=True)
            path.write_text("corrupt")
            run(5)
            run(6)

    def test_other_word_failures_retry_and_a_success_clears_the_hold(self):
        import build_ebooks as be
        p = self.app / "works/a.json"
        p.write_text('{"sections":[]}')
        cat = {"works": [{"slug": "a", "author": "b", "title": "A", "hash": ls.sha256(p)[:12]}], "authors": []}
        (self.app / "catalog.json").write_text(json.dumps(cat))
        self.put(".word-build/from-a-different-run", b"preserve")
        answers = iter([{"ok": False, "why": "no cover (run build_ebooks.py)"},
                        {"ok": False, "why": "no Bible datatype links found; another issue"},
                        {"ok": False, "why": "no Bible datatype links found"},
                        {"ok": True, "entry": {"key": "new"}}])
        with mock.patch("concurrent.futures.ProcessPoolExecutor") as pool, \
                mock.patch.object(be, "licence_line", return_value="test"):
            def attempt(fn, jobs):
                return [dict(next(answers), slug=j["work"]["slug"]) for j in jobs]
            pool.return_value.__enter__.return_value.map.side_effect = attempt
            for force in (False, False, False, False, True):
                self.assertEqual(ls.word(self.app, "", 1, force), 0)
        man = ls.load(ls.WORD_MANIFEST)
        self.assertNotIn("a", man["held"])
        self.assertNotIn("a", man.get("held_inputs", {}))
        self.assertEqual(man["works"]["a"], {"key": "new"})
        self.assertEqual((self.out / ".word-build/from-a-different-run").read_bytes(), b"preserve")

    def test_actual_docx_preserves_heading_and_holds_an_uncited_revision(self):
        import build_ebooks as be
        import logos_readiness as check

        def job(para):
            body = {"slug": "a", "sections": [{"id": "1", "p": [para]}]}
            blob = json.dumps(body).encode()
            (self.app / "works/a.json").write_bytes(blob)
            return {"work": {"slug": "a", "hash": hashlib.sha256(blob).hexdigest()[:12]}, "author": {},
                    "app_dir": str(self.app), "site_dir": str(self.app.parent), "licence": "test",
                    "built": "2026-12-20", "key": "a"}

        book = {"title": "Example", "subtitle": "", "author": "Writer", "author_dates": "c. 200",
                "url": "https://viapatrum.org/works/a/", "about": [], "author_bio": "", "intro": [],
                "edition": "", "period": "", "notes": [], "original_english": "", "built": "2026-12-20",
                "parts": [{"title": "", "chunks": [{"title": "Chapter [1]", "range": "", "supplied": [],
                                                       "sections": [{"id": "1"}]}]}]}
        self.put("covers/a.jpg", b"fixture")
        with mock.patch.object(be, "assemble", return_value=(book, [])):
            approved = job({"t": "Luke 2:2", "r": [[0, 8, "Luke 2:2"]]})
            result = ls.word_build_one(approved)
            self.assertTrue(result["ok"], result)
            path = self.out / "word/a.zip"
            digest = ls.sha256(path)
            with zipfile.ZipFile(path) as z:
                with zipfile.ZipFile(io.BytesIO(z.read("Writer - Example/Example.docx"))) as doc:
                    xml = doc.read("word/document.xml")
            self.assertIn(b"Chapter [1]", xml)
            self.assertIn(b"[[@Headword:Chapter (1)]]", xml)
            self.assertEqual(list(check.body_of(xml)), ["[[Luke 2:2 >> Bible:Luke 2:2]]"])
            result = ls.word_build_one(job({"t": "No citation."}))
            self.assertFalse(result["ok"])
            self.assertIn("no Bible datatype links", result["why"])
            self.assertIn("differs from catalog", ls.word_build_one(approved)["why"])
            self.assertEqual(ls.sha256(path), digest)


class Assemble(Fixture):
    def build(self, epubs, words, audio=None, book_hash=None, word_hash=None, audio_failed=None, site_sections=None,
              text_mismatch=None):
        works = sorted(set(epubs) | set(words) | set(audio or {}))
        (self.app / "catalog.json").write_text(json.dumps({
            "authors": [{"slug": "x", "name": "Writer", "year": 200}],
            "works": [{"slug": s, "title": s.upper(), "author": "x", "hash": f"h-{s}",
                       "sections": (site_sections or {}).get(s, 4)} for s in works]}))
        books = {}
        for slug, text in epubs.items():
            p = self.put(f"epub/{slug}.epub", epub_bytes(text))
            books[slug] = {"hash": (book_hash or {}).get(slug, f"h-{slug}"), "epub": {"sha256": ls.sha256(p)}}
        (self.out / "manifest-books.json").write_text(json.dumps({"works": books}))
        wman = {}
        for slug, text in words.items():
            p = self.put(f"word/{slug}.zip", word_zip_bytes(text, slug.upper()))
            wman[slug] = {"key": f"{(word_hash or {}).get(slug, f'h-{slug}')}:page:ver", "bytes": p.stat().st_size,
                          "sha256": ls.sha256(p)}
        (self.out / "manifest-word.json").write_text(json.dumps({"works": wman}))
        aman = {}
        for slug, (narrated, total, missing) in (audio or {}).items():
            p = self.put(f"audio/{slug}.m4b", b"m4b" * 10)
            aman[slug] = {"bytes": p.stat().st_size, "sha256": ls.sha256(p), "duration_s": 600,
                          "sections_narrated": narrated, "sections_total": total, "missing_sections": missing}
            (self.app / "works" / f"{slug}.json").write_text(json.dumps(
                {"sections": [{"id": f"u0{i}", "n": str(i)} for i in range(1, total + 1)]}))
        (self.out / "manifest-audio.json").write_text(json.dumps({"works": aman, "failed": audio_failed or {},
                                                                 "text_mismatch": text_mismatch or {}}))
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            rc = ls.assemble(self.app)
        return rc, json.loads((self.out / "library.json").read_text()), out.getvalue()

    def files(self, data):
        return {w["slug"]: sorted(w["files"]) for w in data["works"]}

    def test_one_dirty_file_does_not_drop_the_other_formats(self):
        rc, data, log = self.build({"a": "Homily X CLOSEOUT", "b": "Clean English."},
                                   {"a": "Clean English.", "b": "Clean English."})
        self.assertEqual(rc, 0, log)  # the rest still uploads
        self.assertEqual(data["dirty"], {"epub": ["a"]})
        self.assertEqual(self.files(data), {"a": ["word"], "b": ["epub", "word"]})
        bundles = {b["kind"]: b["count"] for b in data["bundles"]}
        self.assertEqual(bundles, {"epub": 1, "word": 2})
        with zipfile.ZipFile(self.out / "bundles" / "via-patrum-library-epub.zip") as z:
            self.assertEqual(len(z.namelist()), 1)
        self.assertIn("HELD epub a.epub", log)

    def test_older_english_is_refused(self):
        rc, data, log = self.build({"a": "New English.", "b": "New English."}, {"a": "New English.", "b": "New English."},
                                   book_hash={"a": "h-old"}, word_hash={"b": "h-old"})
        self.assertEqual(self.files(data), {"a": ["word"], "b": ["epub"]})
        self.assertIn("refused epub/a.epub: built from older English", log)
        self.assertIn("refused word/b.zip: built from older English", log)

    def test_file_changed_after_build_is_refused(self):
        self.build({"a": "New English."}, {})
        self.put("epub/a.epub", epub_bytes("Changed by hand."))
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            ls.assemble(self.app)
        self.assertEqual(json.loads((self.out / "library.json").read_text())["works"], [])
        self.assertIn("not the file build_ebooks recorded", out.getvalue())

    def test_word_zip_changed_after_build_is_refused(self):
        self.build({}, {"a": "New English."})
        before = (self.out / "word" / "a.zip").stat().st_size
        self.put("word/a.zip", word_zip_bytes("Old English."))  # same size, other bytes
        self.assertEqual((self.out / "word" / "a.zip").stat().st_size, before)
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            ls.assemble(self.app)
        self.assertEqual(json.loads((self.out / "library.json").read_text())["works"], [])
        self.assertIn("refused word/a.zip: not the file the word step recorded", out.getvalue())

    def test_file_built_under_another_writer_is_refused(self):
        # 2026-10-23 audit: martyr acts built before the site fixed their
        # writer went on the shelf as Origen's; the row takes the site's writer.
        self.build({"a": "New English.", "b": "New English."}, {})
        man = json.loads((self.out / "manifest-books.json").read_text())
        man["works"]["a"]["author"] = "Origen of Alexandria"
        man["works"]["b"]["author"] = "Writer"
        (self.out / "manifest-books.json").write_text(json.dumps(man))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Origen of Alexandria - C/README.txt", "Add the Word file in Logos.")
            z.writestr("Origen of Alexandria - C/C.docx", docx_bytes("New English."))
        p = self.put("word/c.zip", buf.getvalue())
        (self.out / "manifest-word.json").write_text(json.dumps({"works": {"c": {
            "key": "h-c:page:ver", "bytes": p.stat().st_size, "sha256": ls.sha256(p)}}}))
        cat = json.loads((self.app / "catalog.json").read_text())
        cat["works"].append({"slug": "c", "title": "C", "author": "x", "hash": "h-c", "sections": 4})
        (self.app / "catalog.json").write_text(json.dumps(cat))
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            ls.assemble(self.app)
        data = json.loads((self.out / "library.json").read_text())
        self.assertEqual(self.files(data), {"b": ["epub"]})
        self.assertEqual(data["works"][0]["author"], "Writer")
        self.assertIn("refused epub/a.epub: built under the writer 'Origen of Alexandria'", out.getvalue())
        self.assertIn("refused word/c.zip: built under 'Origen of Alexandria'", out.getvalue())
        self.assertEqual(ls.writer_changed({"author": "Gregory\u2019s"}, {"author": "Gregory's"}), "")

    def test_audio_lists_missing_sections_and_refuses_stale_files(self):
        rc, data, log = self.build({}, {}, audio={"short": (3, 4, ["u02"]), "full": (4, 4, []), "failed": (4, 4, []),
                                                  "reshaped": (4, 4, [])},
                                   audio_failed={"failed": "TimeoutError"}, site_sections={"reshaped": 5})
        audio = {w["slug"]: w["files"]["audio"] for w in data["works"]}
        self.assertEqual(sorted(audio), ["full", "short"])
        self.assertEqual(audio["short"]["missing"], ["2"])
        self.assertEqual(audio["full"]["missing"], [])
        self.assertIn("audio/failed.m4b: its last rebuild failed", log)
        self.assertIn("audio/reshaped.m4b: planned for 4 sections, the site has 5", log)

    def test_audio_from_older_wording_is_marked(self):
        rc, data, log = self.build({}, {}, audio={"old": (4, 4, []), "new": (4, 4, [])},
                                   text_mismatch={"old": {"sections_matching_now": 1}})
        audio = {w["slug"]: w["files"]["audio"] for w in data["works"]}
        self.assertTrue(audio["old"]["older_text"])
        self.assertFalse(audio["new"]["older_text"])

    def ledger_from(self, data):
        ledger = {}
        for w in data["works"]:
            for item in w["files"].values():
                ledger[item["key"]] = item["sha256"]
        for b in data["bundles"]:
            ledger[b["key"]] = b["sha256"]
        ls.LEDGER.write_text(json.dumps(ledger))
        return ledger

    def assemble_again(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            rc = ls.assemble(self.app)
        return rc, json.loads(ls.CATALOG.read_text()), out.getvalue()

    def test_uploaded_file_stays_when_the_local_copy_is_gone(self):
        rc, data, log = self.build({"a": "Clean English."}, {})
        self.assertEqual(rc, 0, log)
        sha = data["works"][0]["files"]["epub"]["sha256"]
        zip_sha = next(b["sha256"] for b in data["bundles"] if b["kind"] == "epub")
        self.ledger_from(data)
        (self.out / "epub" / "a.epub").unlink()
        (self.out / "bundles" / "via-patrum-library-epub.zip").unlink()
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        self.assertEqual(self.files(data), {"a": ["epub"]})
        epub = data["works"][0]["files"]["epub"]
        self.assertEqual(epub["sha256"], sha)
        self.assertTrue(epub["uploaded"])
        kept = next(b for b in data["bundles"] if b["kind"] == "epub")
        self.assertEqual(kept["sha256"], zip_sha)
        self.assertTrue(kept["uploaded"])

    def test_missing_file_with_a_different_ledger_sha_is_dropped(self):
        rc, data, log = self.build({"a": "Clean English."}, {})
        self.assertEqual(rc, 0, log)
        ledger = self.ledger_from(data)
        ledger["epub/a.epub"] = "nope"
        ls.LEDGER.write_text(json.dumps(ledger))
        (self.out / "epub" / "a.epub").unlink()
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        self.assertEqual(data["works"], [])

    def test_uploaded_audiobook_stays_when_the_local_copy_is_gone(self):
        rc, data, log = self.build({}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        sha = data["works"][0]["files"]["audio"]["sha256"]
        era = next(b for b in data["bundles"] if b["kind"] == "audio")
        self.ledger_from(data)
        (self.out / "audio" / "a.m4b").unlink()
        (self.out / era["key"]).unlink()
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        self.assertEqual(self.files(data), {"a": ["audio"]})
        audio = data["works"][0]["files"]["audio"]
        self.assertEqual(audio["sha256"], sha)
        self.assertEqual(audio["duration_s"], 600)
        self.assertTrue(audio["uploaded"])
        kept = [b for b in data["bundles"] if b["kind"] == "audio"]
        self.assertEqual([b["key"] for b in kept], [era["key"]])
        self.assertEqual(kept[0]["sha256"], era["sha256"])
        self.assertTrue(kept[0]["uploaded"])

    def test_low_disk_keeps_the_uploaded_audio_zip_and_still_writes_the_shelf(self):
        """2026-10-20: too little disk for the era zips made assemble exit, so
        library.json was never written and 25 new works got no downloads."""
        rc, data, log = self.build({"a": "Clean English."}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        era = next(b for b in data["bundles"] if b["kind"] == "audio")
        self.ledger_from(data)
        (self.out / era["key"]).unlink()  # a rebuild would need the full size free
        with mock.patch.object(ls, "FREE_MIN", 10 ** 18):
            rc, data, log = self.build({"a": "Clean English.", "b": "Clean English."}, {},
                                       audio={"a": (4, 4, []), "b": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        self.assertIn("WARN", log)
        self.assertEqual(self.files(data), {"a": ["audio", "epub"], "b": ["audio", "epub"]})
        kept = [b for b in data["bundles"] if b["kind"] == "audio"]
        self.assertEqual([(b["key"], b["sha256"], b["count"]) for b in kept], [(era["key"], era["sha256"], 1)])

    def test_word_hold_supersedes_local_file_and_previous_remote_upload(self):
        for local in (True, False):
            with self.subTest(local=local):
                _, data, _ = self.build({"a": "Text."}, {"a": "Text."})
                self.ledger_from(data)
                if not local:
                    (self.out / "word/a.zip").unlink()
                man = ls.load(ls.WORD_MANIFEST)
                man["held"] = {"a": "no Bible datatype links found"}
                ls.save(ls.WORD_MANIFEST, man)
                _, checked, _ = self.assemble_again()
                self.assertEqual(self.files(checked), {"a": ["epub"]})
                self.assertFalse(any(b["kind"] == "word" for b in checked["bundles"]))

    def test_missing_word_cannot_retain_an_obsolete_edition_or_incomplete_bundle(self):
        _, data, _ = self.build({}, {"a": "Text.", "b": "Other."})
        self.ledger_from(data)
        for slug in "ab":
            (self.out / "word" / (slug + ".zip")).unlink()
        cat = ls.load(self.app / "catalog.json")
        cat["works"][0]["hash"] = "new-edition"
        ls.save(self.app / "catalog.json", cat)
        _, checked, _ = self.assemble_again()
        self.assertEqual(self.files(checked), {"b": ["word"]})
        self.assertFalse(any(b["kind"] == "word" for b in checked["bundles"]))

    def test_word_collection_compares_digests_even_when_count_and_mtime_match(self):
        _, data, _ = self.build({}, {"a": "Text."})
        self.ledger_from(data)
        old = data["bundles"][0]
        path = self.put("word/a.zip", word_zip_bytes("Edit."))
        os.utime(path, (946684800, 946684800))
        man = ls.load(ls.WORD_MANIFEST)
        man["works"]["a"].update(bytes=path.stat().st_size, sha256=ls.sha256(path))
        ls.save(ls.WORD_MANIFEST, man)
        _, checked, _ = self.assemble_again()
        new = checked["bundles"][0]
        self.assertNotEqual(new["sha256"], old["sha256"])
        self.assertFalse(new["uploaded"])
        with zipfile.ZipFile(self.out / new["key"]) as z:
            self.assertEqual(z.read(checked["works"][0]["files"]["word"]["name"]), path.read_bytes())

    def test_dates_alone_can_invalidate_an_unchanged_word_file(self):
        _, data, _ = self.build({}, {"a": "Text."})
        self.ledger_from(data)
        cat = ls.load(self.app / "catalog.json")
        cat["authors"][0]["dates"] = "c. 195 AD"
        ls.save(self.app / "catalog.json", cat)
        self.assertEqual(self.assemble_again()[1]["works"], [])
        (self.out / "word/a.zip").unlink()
        ls.save(ls.CATALOG, data)
        self.assertEqual(self.assemble_again()[1]["works"], [])

    def test_uploaded_word_stays_when_the_local_zip_is_gone(self):
        rc, data, log = self.build({}, {"a": "Clean English."})
        self.assertEqual(rc, 0, log)
        sha = data["works"][0]["files"]["word"]["sha256"]
        self.ledger_from(data)
        (self.out / "word" / "a.zip").unlink()
        (self.out / "bundles" / "via-patrum-library-logos-word.zip").unlink()
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        self.assertEqual(self.files(data), {"a": ["word"]})
        word = data["works"][0]["files"]["word"]
        self.assertEqual(word["sha256"], sha)
        self.assertTrue(word["uploaded"])
        kept = next(b for b in data["bundles"] if b["kind"] == "word")
        self.assertTrue(kept["uploaded"])

    def test_ledger_matched_zip_is_kept_when_members_are_still_local(self):
        rc, data, log = self.build({}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        era = next(b for b in data["bundles"] if b["kind"] == "audio")
        sha = era["sha256"]
        self.ledger_from(data)
        os.utime(self.out / "audio" / "a.m4b", None)  # newer than the zip, so a rebuild would run
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        kept = next(b for b in data["bundles"] if b["kind"] == "audio")
        self.assertEqual(kept["sha256"], sha)
        self.assertEqual(ls.sha256(self.out / era["key"]), sha)

    def test_ledger_matched_library_zip_is_kept_when_members_are_still_local(self):
        rc, data, log = self.build({"a": "Clean English."}, {})
        self.assertEqual(rc, 0, log)
        era = next(b for b in data["bundles"] if b["kind"] == "epub")
        sha = era["sha256"]
        self.ledger_from(data)
        os.utime(self.out / "epub" / "a.epub", None)
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        kept = next(b for b in data["bundles"] if b["kind"] == "epub")
        self.assertEqual(kept["sha256"], sha)
        self.assertEqual(ls.sha256(self.out / era["key"]), sha)

    def shrink_kept(self, kind):
        """The catalogue says the uploaded zip of this kind holds fewer books."""
        data = json.loads(ls.CATALOG.read_text())
        for b in data["bundles"]:
            if b["kind"] == kind:
                b["count"] -= 1
        ls.CATALOG.write_text(json.dumps(data))

    def test_kept_library_zip_that_lacks_books_is_rebuilt(self):
        # 2026-10-14: "All 317 books as EPUB" stayed beside 319 EPUBs.
        rc, data, log = self.build({"a": "Clean English."}, {})
        self.assertEqual(rc, 0, log)
        self.ledger_from(data)
        self.shrink_kept("epub")
        os.utime(self.out / "epub" / "a.epub", None)
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        zipped = next(b for b in data["bundles"] if b["kind"] == "epub")
        self.assertEqual(zipped["count"], 1)

    def test_same_count_different_edition_never_keeps_the_previous_collection(self):
        rc, first, log = self.build({"a": "Former page."}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        self.ledger_from(first)
        rc, _, log = self.build({"a": "Revised page."}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        audio = self.put("audio/a.m4b", b"new" * 10)
        m = self.out / "manifest-audio.json"
        data = json.loads(m.read_text())
        data["works"]["a"]["sha256"] = ls.sha256(audio)
        m.write_text(json.dumps(data))
        os.utime(audio, (946684800, 946684800))
        rc, after, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        for kind in ("epub", "audio"):
            before = next(b for b in first["bundles"] if b["kind"] == kind)
            newer = next(b for b in after["bundles"] if b["kind"] == kind)
            self.assertEqual(before["count"], newer["count"])
            self.assertNotEqual(before["sha256"], newer["sha256"])
            self.assertFalse(newer["uploaded"])
            with zipfile.ZipFile(self.out / newer["key"]) as z:
                member = z.read(z.namelist()[0])
                source = after["works"][0]["files"][kind]["key"]
                self.assertEqual(member, (self.out / source).read_bytes())

    def test_kept_audio_zip_that_lacks_books_is_rebuilt(self):
        rc, data, log = self.build({}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        self.ledger_from(data)
        self.shrink_kept("audio")
        os.utime(self.out / "audio" / "a.m4b", None)
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        zipped = next(b for b in data["bundles"] if b["kind"] == "audio")
        self.assertEqual(zipped["count"], 1)

    def test_uploaded_zip_stays_listed_when_the_zip_file_is_gone(self):
        rc, data, log = self.build({}, {}, audio={"a": (4, 4, [])})
        self.assertEqual(rc, 0, log)
        era = next(b for b in data["bundles"] if b["kind"] == "audio")
        self.ledger_from(data)
        (self.out / era["key"]).unlink()
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        kept = next(b for b in data["bundles"] if b["kind"] == "audio")
        self.assertEqual(kept["sha256"], era["sha256"])
        self.assertFalse((self.out / era["key"]).exists())

    def test_uploaded_library_zip_stays_listed_when_the_zip_file_is_gone(self):
        rc, data, log = self.build({"a": "Clean English."}, {})
        self.assertEqual(rc, 0, log)
        era = next(b for b in data["bundles"] if b["kind"] == "epub")
        self.ledger_from(data)
        (self.out / era["key"]).unlink()
        rc, data, log = self.assemble_again()
        self.assertEqual(rc, 0, log)
        kept = next(b for b in data["bundles"] if b["kind"] == "epub")
        self.assertEqual(kept["sha256"], era["sha256"])
        self.assertFalse((self.out / era["key"]).exists())

    def test_changed_local_word_is_still_refused_when_the_upload_matches(self):
        self.build({}, {"a": "New English."})
        data = json.loads(ls.CATALOG.read_text())
        self.ledger_from(data)
        before = (self.out / "word" / "a.zip").stat().st_size
        self.put("word/a.zip", word_zip_bytes("Old English."))
        self.assertEqual((self.out / "word" / "a.zip").stat().st_size, before)
        rc, data, log = self.assemble_again()
        self.assertEqual(data["works"], [])
        self.assertIn("not the file the word step recorded", log)


class Upload(Fixture):
    def test_word_bundle_selector_does_not_touch_other_formats_or_send_changed_bytes(self):
        files = [self.put(key, b"approved") for key in (ls.WORD_BUNDLE, "bundles/other.zip")]
        data = {"works": [], "bundles": [{"key": str(p.relative_to(self.out)), "sha256": ls.sha256(p)} for p in files]}
        ls.save(ls.CATALOG, data)
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test"}), \
                mock.patch.object(ls, "put_direct", return_value=8) as put, mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(ls.upload("http://127.0.0.1:9", "word-bundle", True, 1), 0)
            put.assert_called_once_with("test", files[0], ls.WORD_BUNDLE)
            ls.save(ls.LEDGER, {})
            files[0].write_bytes(b"tampered")
            with self.assertRaisesRegex(SystemExit, "changed after assemble"):
                ls.upload("http://127.0.0.1:9", "word-bundle", True, 1)
            self.assertEqual(put.call_count, 1)

    def test_failed_size_check_stays_out_of_the_ledger(self):
        good = self.put("epub/a.epub", b"a" * 100)
        bad = self.put("epub/b.epub", b"b" * 100)
        held = self.put("word/c.zip", b"c" * 100)
        self.put("epub/c.epub", b"e" * 100)
        f = lambda k, p: {"key": k, "name": k, "bytes": 100, "sha256": ls.sha256(p), "uploaded": False}  # noqa: E731
        ls.CATALOG.write_text(json.dumps({"bundles": [], "dirty": {"word": ["c"]}, "works": [
            {"slug": "a", "files": {"epub": f("epub/a.epub", good)}},
            {"slug": "b", "files": {"epub": f("epub/b.epub", bad)}},
            {"slug": "c", "files": {"word": f("word/c.zip", held), "epub": f("epub/c.epub", self.out / "epub/c.epub")}}]}))
        sent = []
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test"}), \
                mock.patch.object(ls, "put_direct", lambda token, path, key: sent.append(key) or (-1 if key == "epub/b.epub" else 100)), \
                mock.patch("sys.stdout", out):
            rc = ls.upload("http://127.0.0.1:9", "", True, 2)
        ledger = json.loads(ls.LEDGER.read_text())
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(ledger), ["epub/a.epub", "epub/c.epub"])  # b failed its size check
        self.assertNotIn("word/c.zip", sent)  # held by the worksheet gate, never sent
        self.assertIn("epub/b.epub", sent)  # but its failure did not stop the others
        data = json.loads(ls.CATALOG.read_text())
        self.assertFalse(data["works"][1]["files"]["epub"]["uploaded"])
        self.assertIn("NOT UPLOADED epub/b.epub: size check failed", out.getvalue())

    def failing_put(self, stop_after=10):
        for slug in "abc":
            self.put(f"epub/{slug}.epub", slug.encode() * 100)
        ls.CATALOG.write_text(json.dumps({"bundles": [], "works": [
            {"slug": s, "files": {"epub": {"key": f"epub/{s}.epub", "name": s,
                                           "sha256": ls.sha256(self.out / f"epub/{s}.epub")}}} for s in "abc"]}))

        def put(token, path, key):
            if key == "epub/a.epub":
                raise SystemExit(f"direct upload failed: {key}")
            return 100

        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test"}), \
                mock.patch.object(ls, "put_direct", put), \
                mock.patch.object(ls, "STOP_AFTER", stop_after), mock.patch("sys.stdout", out):
            rc = ls.upload("http://127.0.0.1:9", "", True, 1)
        return rc, json.loads(ls.LEDGER.read_text()), out.getvalue()

    def test_failed_put_fails_that_file_only(self):
        rc, ledger, log = self.failing_put()
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(ledger), ["epub/b.epub", "epub/c.epub"])
        self.assertIn("NOT UPLOADED epub/a.epub: upload failed: direct upload failed", log)

    def test_upload_stops_after_repeated_failures(self):
        rc, ledger, log = self.failing_put(stop_after=1)
        self.assertEqual((rc, ledger), (1, {}))
        self.assertIn("NOT UPLOADED epub/b.epub: not tried: upload stopped after 1 failures", log)

    def test_mismatched_size_stays_out_of_the_ledger(self):
        p = self.put("epub/a.epub", b"a" * 100)
        ls.CATALOG.write_text(json.dumps({"bundles": [], "works": [
            {"slug": "a", "files": {"epub": {"key": "epub/a.epub", "name": "a", "sha256": ls.sha256(p)}}}]}))
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test"}), \
                mock.patch.object(ls, "put_file", lambda *a: None), \
                mock.patch.object(ls, "call", lambda *a, **k: {"size": 99}), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(ls.upload("http://127.0.0.1:9", "", False, 1), 1)
        self.assertEqual(json.loads(ls.LEDGER.read_text()), {})

    def test_direct_put_reads_the_stored_size_from_the_reply(self):
        """Real put_direct against a fake Cloudflare reply. The REST API
        answers HEAD with 405, so nothing may send one (2026-10-06)."""
        p = self.put("epub/a.epub", b"a" * 100)
        ls.CATALOG.write_text(json.dumps({"bundles": [], "works": [
            {"slug": "a", "files": {"epub": {"key": "epub/a.epub", "name": "a", "sha256": ls.sha256(p)}}}]}))
        methods = []

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout=None):
            methods.append(req.get_method())
            if req.get_method() != "PUT":
                raise urllib.error.HTTPError(req.full_url, 405, "Method Not Allowed", {}, None)
            return Reply(json.dumps({"success": True, "result": {"key": "epub/a.epub", "size": len(req.data)}}).encode())

        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test"}), \
                mock.patch("urllib.request.urlopen", urlopen), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(ls.upload("http://127.0.0.1:9", "", True, 1), 0)
        self.assertEqual(methods, ["PUT"])
        self.assertEqual(json.loads(ls.LEDGER.read_text()), {"epub/a.epub": ls.sha256(p)})

    def test_direct_put_without_a_size_is_not_ledgered(self):
        p = self.put("epub/a.epub", b"a" * 100)
        ls.CATALOG.write_text(json.dumps({"bundles": [], "works": [
            {"slug": "a", "files": {"epub": {"key": "epub/a.epub", "name": "a", "sha256": ls.sha256(p)}}}]}))

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test"}), \
                mock.patch("urllib.request.urlopen", lambda req, timeout=None: Reply(b'{"success": true, "result": {}}')), \
                mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(ls.upload("http://127.0.0.1:9", "", True, 1), 1)
        self.assertEqual(json.loads(ls.LEDGER.read_text()), {})


def lib_with(works, bundles=(), dirty=None, ledger=None):
    """A Library over a temp library.json. The upload ledger matches every
    listed file unless a ledger is given."""
    d = tempfile.mkdtemp()
    p = Path(d) / "library.json"
    bundles = [{"sha256": "s-" + b["key"], **b} for b in bundles]
    p.write_text(json.dumps({"works": works, "bundles": bundles,
                             "dirty": dirty or {}}))
    if ledger is None:
        ledger = {x["key"]: x["sha256"] for w in works for x in w["files"].values()} | {b["key"]: b["sha256"] for b in bundles}
    (Path(d) / "uploaded.json").write_text(json.dumps(ledger))
    return dp.Library(p)


def work(slug, kinds, part_only="", scope=""):
    f = {k: {"key": f"{k}/{slug}.x", "bytes": 1000, "name": slug, "uploaded": True, "duration_s": 600,
             "sha256": f"s-{k}/{slug}.x"} for k in kinds}
    return {"slug": slug, "title": slug.title(), "author": "A", "files": f, "part_only": part_only, "scope": scope}


class Copy(unittest.TestCase):
    def test_pitch_says_every_only_for_full_formats(self):
        lib = lib_with([work("a", ["epub", "pdf", "word"]), work("b", ["epub", "pdf"])])
        self.assertEqual(lib.pitch(), "Every book as EPUB and PDF, plus Word for Logos. Free to download.")

    def test_pitch_all_three(self):
        lib = lib_with([work("a", ["epub", "pdf", "word", "audio"])])
        self.assertEqual(lib.pitch(), "Every book as EPUB, PDF and Word for Logos, plus audiobooks. Free to download.")

    def test_lede_counts(self):
        works = [work("a", ["epub", "pdf", "word", "audio"]), work("b", ["epub", "pdf"])]
        n = dp.counts(works)
        self.assertEqual(dp.lede(works, n, 3), "2 works as EPUB and PDF, 1 also as Word for Logos, and 1 audiobook, 3 hours in all")
        self.assertEqual(dp.lede(works[1:], dp.counts(works[1:]), 0, 3), "1 of the site's 3 works as EPUB and PDF")
        # No format on every book: the shelf's share of the site comes first.
        split = [work("a", ["epub"]), work("b", ["pdf"])]
        self.assertEqual(dp.lede(split, dp.counts(split), 0, 5),
                         "2 of the site's 5 works: 1 as EPUB and PDF")
        one = [work("a", ["epub", "pdf", "audio"])]
        self.assertEqual(dp.lede(one, dp.counts(one), 1), "1 work as EPUB and PDF, and 1 audiobook, 1 hour in all")
        many = [work(f"w{i}", ["epub", "pdf", "audio"]) for i in range(2)]
        self.assertEqual(dp.lede(many, dp.counts(many), 1203), "2 works as EPUB and PDF, and 2 audiobooks, 1,203 hours in all")

    def test_lede_names_the_site_total_when_no_format_is_full(self):
        """2026-10-23: 347 of 372 live works were on the shelf and no format
        covered all 347, so the lede never said works were missing."""
        works = [work("a", ["epub", "pdf", "word", "audio"]), work("b", ["epub", "pdf", "audio"]), work("c", ["audio"])]
        n = dp.counts(works)
        self.assertEqual(dp.lede(works, n, 4, 5),
                         "3 of the site's 5 works: 2 as EPUB and PDF, 1 as Word for Logos, and 3 audiobooks, 4 hours in all")
        self.assertEqual(dp.lede(works, n, 4), "2 works as EPUB and PDF, 1 as Word for Logos, and 3 audiobooks, 4 hours in all")
        self.assertEqual(dp.lede(works, n, 4, 3), dp.lede(works, n, 4))

    def test_file_is_listed_only_when_the_ledger_holds_its_sha(self):
        """library.json says uploaded, but the bucket holds another version
        (the ledger's sha differs) or none: the shelf must not link it."""
        works = [work("a", ["epub", "pdf"]), work("b", ["epub"])]
        ledger = {"epub/a.x": "s-epub/a.x", "pdf/a.x": "an-older-build", "bundles/e.zip": "older"}
        lib = lib_with(works, bundles=[{"kind": "epub", "uploaded": True, "key": "bundles/e.zip"}], ledger=ledger)
        self.assertEqual(set(lib.by_slug["a"]["files"]), {"epub"})
        self.assertNotIn("b", lib.by_slug)
        self.assertEqual(lib.bundles(), [])
        no_sha = work("c", ["epub"])
        no_sha["files"]["epub"]["sha256"] = ""
        self.assertFalse(lib_with([no_sha], ledger={"epub/c.x": ""}).by_slug)

    def test_pitch_never_pairs_the_work_count_with_a_shorter_format(self):
        works = [work("a", ["epub", "pdf", "word", "audio"]), work("b", ["epub", "pdf", "audio"]), work("c", ["audio"])]
        self.assertEqual(lib_with(works).pitch(),
                         "2 books as EPUB and PDF, 1 as Word for Logos and 3 audiobooks. Free to download.")
        one = [work("a", ["epub"]), work("b", ["audio"])]
        self.assertEqual(lib_with(one).pitch(), "1 book as EPUB and 1 audiobook. Free to download.")

    def test_dirty_file_is_hidden_not_its_format(self):
        lib = lib_with([work("a", ["epub", "word"]), work("b", ["epub", "word"])],
                       bundles=[{"kind": "word", "uploaded": True, "key": "bundles/w.zip"}], dirty={"word": ["a"]})
        self.assertNotIn("word", lib.by_slug["a"]["files"])
        self.assertIn("epub", lib.by_slug["a"]["files"])
        self.assertIn("word", lib.by_slug["b"]["files"])
        self.assertEqual(len(lib.bundles()), 1)  # library_sync built it without a's file
        self.assertNotIn("/dl/word/", lib.work_block("a"))
        self.assertIn("/dl/word/", lib.work_block("b"))

    def test_old_list_form_hides_the_format(self):
        lib = lib_with([work("a", ["epub", "word"])], bundles=[{"kind": "word", "uploaded": True, "key": "bundles/w.zip"}],
                       dirty=["word"])
        self.assertNotIn("word", lib.by_slug["a"]["files"])
        self.assertEqual(lib.bundles(), [])

    def test_short_audiobook_names_missing_sections(self):
        w = work("a", ["epub", "audio"])
        w["files"]["audio"].update(sections=40, narrated=37, missing=["30", "31", "37"])
        full = work("b", ["audio"])
        full["files"]["audio"].update(sections=5, narrated=5, missing=[])
        lib = lib_with([w, full])
        row = dp._row(lib.by_slug["a"])
        self.assertIn('<span class="dl-scope">Audiobook: § 30, 31 and 37 not narrated yet</span>', row)
        self.assertIn('title="Narrated: 37 of 40 sections"', row)
        self.assertIn("Audiobook: § 30, 31 and 37 not narrated yet.", lib.work_block("a"))
        self.assertNotIn("not narrated", dp._row(lib.by_slug["b"]))
        self.assertNotIn("not narrated", lib.work_block("b"))

    def test_audiobook_from_older_wording_says_so(self):
        w = work("a", ["epub", "audio"])
        w["files"]["audio"].update(sections=4, narrated=4, missing=[], older_text=True)
        lib = lib_with([w, work("b", ["epub"])])
        self.assertIn("Audiobook: narrated from an earlier wording; the text on the site is newer", dp._row(lib.by_slug["a"]))
        self.assertIn("narrated from an earlier wording", lib.work_block("a"))
        pages = {}
        with tempfile.TemporaryDirectory() as d:
            dp.build(Path(d), lib, lambda title, body, **kw: body, lambda path, html: pages.__setitem__(path.name, html),
                     covers_dir=Path(d), sort_key=lambda w: w["slug"], author_dates=lambda *a: "")
        self.assertIn("A few audiobooks were narrated from an earlier wording", pages["index.html"])

    def test_short_audiobook_without_a_list_still_says_so(self):
        self.assertEqual(dp.short_audio({"sections": 8, "narrated": 7}), "7 of 8 sections narrated")
        many = dp.short_audio({"sections": 99, "narrated": 90, "missing": [str(i) for i in range(1, 10)]})
        self.assertEqual(many, "§ 1, 2, 3, 4, 5 and 4 more not narrated yet")

    def test_work_block_is_free_and_says_part_only(self):
        lib = lib_with([work("a", ["epub"], part_only="homilies 5–6 of 50")])
        html = lib.work_block("a")
        self.assertNotIn("keep-lk", html)
        self.assertNotIn('style="', html)
        self.assertIn('Keep this book <br><span class="keep-sub">free to download</span>', html)
        self.assertNotIn("$", html)
        self.assertIn("Part only: homilies 5–6 of 50", html)

    def test_part_only_never_prints_internal_scope(self):
        lib = lib_with([work("a", ["epub"], scope="Complete as transmitted in the copy-text edition."),
                        work("b", ["epub"], part_only="Complete as transmitted in the copy-text."),
                        work("c", ["epub"], part_only="SERIES CLOSEOUT ff436005; true OET."),
                        work("d", ["epub"], part_only="Tip: Psalms 1–22.3 from locked PG 12 Greek catena"),
                        work("e", ["epub"], part_only="Homilies 5 and 6 of 50")])
        for slug in "abcd":
            self.assertNotIn("Part only", lib.work_block(slug), slug)
            self.assertNotIn("Part only", dp._row(lib.by_slug[slug]), slug)
        self.assertIn("Part only: Homilies 5 and 6 of 50", lib.work_block("e"))
        self.assertIn("Part only: Homilies 5 and 6 of 50", dp._row(lib.by_slug["e"]))

    def test_logos_faq_clause_only_when_some_lack_word(self):
        def page(works):
            pages = {}
            with tempfile.TemporaryDirectory() as d:
                dp.build(Path(d), lib_with(works), lambda title, body, **kw: body, lambda path, html: pages.__setitem__(path.parent.name, html),
                         covers_dir=Path(d), sort_key=lambda w: w["slug"], author_dates=lambda *a: "")
            self.assertIn("lg-prompt-text", pages["logos"])  # the Logos guide is written beside it
            return pages["downloads"]
        self.assertNotIn("until it has a linked Bible reference", page([work("a", ["epub", "pdf", "word"]), work("b", ["epub", "pdf", "word"])]))
        self.assertIn("A work has no Word file until it has a linked Bible reference", page([work("a", ["epub", "pdf", "word"]), work("b", ["epub", "pdf"])]))

    def test_build_drops_unpublished_and_audio_bits(self):
        lib = lib_with([work("a", ["epub", "pdf"]), work("b", ["epub", "pdf"])])
        pages = {}
        with tempfile.TemporaryDirectory() as d:
            n = dp.build(Path(d), lib, lambda title, body, **kw: body + json.dumps(kw.get("jsonld")) + kw.get("description", ""),
                         lambda path, html: pages.__setitem__(path.name, html), covers_dir=Path(d),
                         sort_key=lambda w: w["slug"], author_dates=lambda *a: "", published={"a", "c"})
            files = json.loads((Path(d) / "data" / "library-files.json").read_text())
        self.assertEqual(n, 1)
        html = pages["index.html"]
        self.assertNotIn("/works/b/", html)
        self.assertNotIn("data-all-audio", html)
        self.assertNotIn("With audiobook", html)
        self.assertNotIn("0 audiobooks", html)
        self.assertNotIn("Audible", html)
        self.assertIn("1 of the site's 2 works as EPUB and PDF", html)
        self.assertIn('"@type": "Collection"', html)
        self.assertIn('"image": "https://viapatrum.org/', html)
        self.assertNotIn("PreOrder", html)
        self.assertNotIn("word for word", html)
        self.assertNotIn("epub/b.x", files)

    def test_writers_closed_and_single_works_are_one_row(self):
        works = [dict(work(s, ["epub", "audio"]), author=who, year=y) for s, who, y in
                 (("a", "Ann", 200), ("b", "Bo", 390), ("c", "Bo", 390))]
        html = dp.shelf(works, lambda *a: "", lambda w: w["year"])
        self.assertEqual(html.count("<details>"), 1)  # Bo, closed; Ann's one work is her row
        self.assertIn('<span class="dl-gc">2 works</span>', html)
        self.assertEqual(html.count("dl-solo"), 1)
        self.assertEqual(re.findall(r'data-era="(\d)"', html), ["0", "1"])
        self.assertEqual(html.count('href="/dl/'), 6)

    def test_preface_comes_before_book_one(self):
        works = [dict(work(t, ["epub"]), title=t, author="Origen", year=254) for t in
                 ("Against Celsus, Book I", "Against Celsus, Book II", "Against Celsus, Preface", "On Prayer")]
        html = dp.shelf(works, lambda *a: "", lambda w: w["year"])
        self.assertEqual(re.findall(r'dl-title"[^>]*>([^<]+)', html),
                         ["Against Celsus, Preface", "Against Celsus, Book I", "Against Celsus, Book II", "On Prayer"])

    def test_audio_zips_name_writers_first_under_their_era(self):
        works = [{"author": "Didymus the Blind", "year": 398}, {"author": "Josué de la Place (Placeus)", "year": 1655}]
        zips = [{"era": e, "label": l, "key": f"bundles/{e}.zip", "count": 1, "bytes": 10} for e, l in (
            ("placeus", "Josué de la Place"), ("nicaea-to-chalcedon-late", "400 AD to Chalcedon"), ("nicaea-to-chalcedon", "Nicaea to 400 AD"), ("new-writer", "Someone New"),
            ("didymus-psalms", "Didymus the Blind on the Psalms"), ("before-nicaea", "Before Nicaea"))]
        html = dp.audio_zip_table(zips, works, lambda w: w["year"])
        self.assertEqual(re.findall(r'rowgroup" colspan="3">([^<]+)|audio">([^<]+)', html), [
            ("Before Nicaea", ""), ("", "All writers"),
            ("Nicaea to Chalcedon", ""), ("", "Didymus the Blind on the Psalms"), ("", "All other writers, 325 to 400 AD"), ("", "All other writers, 400 to 451 AD"),
            ("Later writers who read the Fathers", ""), ("", "Josué de la Place"),
            ("More audiobooks", ""), ("", "Someone New")])
        self.assertEqual(dp.audio_zip_table([], works, lambda w: w["year"]), "")

    def test_shelf_has_no_pass_leftovers(self):
        works = [work("a", ["epub", "pdf", "word"]), work("b", ["epub", "pdf"])]
        lib = lib_with(works, bundles=[{"kind": "word", "key": "bundles/w.zip", "bytes": 10, "count": 1, "name": "w.zip",
                                        "uploaded": True}])
        pages = {}
        with tempfile.TemporaryDirectory() as d:
            dp.build(Path(d), lib, lambda title, body, **kw: body, lambda path, html: pages.__setitem__(path.parent.name, html),
                     covers_dir=Path(d), sort_key=lambda w: w["slug"], author_dates=lambda *a: "")
        html = pages["downloads"]
        self.assertNotIn("dl-lk", html)
        self.assertNotIn("data-state", html)
        self.assertNotIn("dl-buy", html)
        self.assertNotIn("new, translated", html)
        self.assertIn("modern English translations", html)
        self.assertIn("All Word books for Logos", html)
        self.assertIn("<strong>All Word books for Logos</strong>", pages["logos"])
        self.assertNotIn("Every book for Logos (Word)", pages["logos"])
        block = lib.work_block("a")
        self.assertIn("See the whole shelf.", block)
        self.assertNotIn("Every book is on the shelf", block)


if __name__ == "__main__":
    unittest.main(verbosity=1)
