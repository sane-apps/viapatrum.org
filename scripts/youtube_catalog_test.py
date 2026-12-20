import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import youtube_catalog as yt


class YouTubeCatalogTest(unittest.TestCase):
    def test_verified_video_and_playlist_inventory(self):
        cat = yt.load_catalog()
        vids = cat["videos"]
        pls = cat["playlists"]
        self.assertEqual(len(vids), 125)
        self.assertEqual(len(pls), 15)
        ids = [v["id"] for v in vids]
        self.assertEqual(len(ids), len(set(ids)))
        for v in vids:
            self.assertEqual(len(v["id"]), 11, v)
            self.assertTrue(v["title"].strip(), v)
            self.assertTrue(v["duration"].strip(), v)

    def test_public_replacements_and_every_listen_destination(self):
        rows = yt.load_catalog()["videos"]
        ids = {r["id"] for r in rows}
        self.assertFalse(ids & {"eNXnXVcdmtM", "v7poNbRG3EU"})
        self.assertTrue({"Py1AxnPJK2s", "Pt6R3Aivo_c", "oJS8I3GO-MQ"} <= ids)
        self.assertIn("44 videos", yt.author_youtube_fact("john-wesley")[1])
        slugs = {v["work_slug"] for v in rows if v["kind"] == "work"}
        listen = yt.listen_extra_groups_html(slugs)
        self.assertIn("Complete poem", listen)
        self.assertIn('class="ls-watch fmt-part fmt-playlist"', listen)
        self.assertIn('href="https://www.youtube.com/playlist?list=PLYzkGznBx9CU"', listen)
        self.assertIn('View playlist', listen)
        self.assertNotIn("Book XIII", listen)
        listen += "".join(yt.listen_watch_link_html(w) for w in slugs)
        for video_id in ids:
            self.assertIn("watch?v=" + video_id, listen)
        absent = "john-wesley-upon-our-lords-sermon-on-the-mount-discourse-xii"
        self.assertIn("KDDDzhpsULg", yt.listen_extra_groups_html(slugs - {absent}))

    def test_single_and_multipart_work_format_bars(self):
        single = yt.work_format_bar_html("ignatius-letters", has_audio=True)
        self.assertIn("Read below", single)
        self.assertIn("Listen (read-along)", single)
        self.assertIn("https://www.youtube.com/watch?v=Sl-SpZDU5-g", single)
        self.assertNotIn("<details", single)

        multi = yt.work_format_bar_html("origen-contra-celsum-book-1", has_audio=True)
        self.assertIn('<details class="fmt-watch-menu">', multi)
        self.assertIn("Watch on YouTube (3 parts)", multi)
        self.assertIn("shvamBd5HyI", multi)
        self.assertIn("wr8qvS8BBOE", multi)
        self.assertIn("KvzHU8GBQa0", multi)
        self.assertIn("PLE2FLcTPvoe0", multi)

        text_only = yt.work_format_bar_html("nonexistent-work", has_audio=False)
        self.assertEqual(text_only, "")

    def test_author_facts_and_extras(self):
        fact = yt.author_youtube_fact("origen")
        self.assertIsNotNone(fact)
        self.assertEqual(fact[0], "YouTube")
        self.assertIn("PLE2FLcTPvoe0", fact[1])

        extras = yt.author_extra_videos_html("basil-of-caesarea", published_slugs={"basil-in-barlaam"})
        self.assertIn("Six Days of Creation", extras)
        self.assertIn("C8G1Y2RnZx0", extras)

    def test_listen_watch_links_and_extras(self):
        lnk = yt.listen_watch_link_html("minucius-felix-octavius", "Octavius")
        self.assertIn("Watch (2)", lnk)
        self.assertIn("W1D4hf84Re0", lnk)

        extras = yt.listen_extra_groups_html(published_slugs={"didache", "ignatius-letters"})
        self.assertIn("Paradise Lost", extras)
        self.assertIn("OPHI2WlK79w", extras)
        self.assertIn("TWh8LZ_ZBgY", extras)


if __name__ == "__main__":
    unittest.main()
