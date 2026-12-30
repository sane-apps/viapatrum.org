"""The site uses the right pictures, including routes with their own readers."""
import re
import unittest

import paintings


class PaintingsTest(unittest.TestCase):
    def test_each_public_section_opens_with_its_own_painting(self):
        openings = set()
        for section in paintings.FRONTS:
            if section in ("404.html", "e"):
                continue
            route = f"/{section}/" if section else "/"
            scene = paintings.scene(route)
            url = re.search(r'<img src="([^"]+)"', scene)[1]
            self.assertNotIn(url, openings, route)
            openings.add(url)
            if not section:
                continue
            others = re.search(r'data-views="([^"]+)"', scene)[1].split()
            self.assertNotIn(url, others)
            self.assertGreaterEqual(len(set(others)), 2)
        self.assertIn(paintings.image("quill"), openings)

    def test_daily_pictures_and_reader_stops(self):
        refs = paintings.daily_art()
        self.assertEqual(refs["/scripture/john/20/#v8"], [paintings.image("john-20-08"), "left"])
        self.assertNotEqual(refs["/scripture/malachi/4/#v2"], refs["/scripture/john/20/#v8"])
        self.assertIn('data-views="" data-daily-art=', paintings.scene("/"))
        for ref, (url, side) in refs.items():
            route, _, verse = ref.partition("#")
            self.assertIn(url, paintings.stops_for(route).values(), ref)
            self.assertIn(side, ("left", "right"))
            self.assertRegex(verse, r"^v[1-9]\d*$")
        for route in paintings.ILLUSTRATIONS:
            keys = paintings.stops_for(route)
            if route.startswith("/scripture/"):
                verses = [int(key[1:]) for key in keys]
                self.assertEqual(verses, sorted(set(verses)), route)
            self.assertIn('data-views="" data-stops=', paintings.scene(route), route)
        work = "/works/hermas-shepherd/"
        self.assertIn("s3:3", paintings.stops_for(work))
        self.assertIn("s3:3", paintings.stops_for(work + "3/"))
        self.assertNotIn("s3:3", paintings.stops_for(work + "4/"))

    def test_opening_painting_follows_the_first_section_on_the_page(self):
        route = "/works/fragment/"
        self.addCleanup(paintings.ILLUSTRATIONS.pop, route)
        paintings.ILLUSTRATIONS[route] = {"sintro:1": "harp", "s1:1": "quill"}
        first = '<a class="vnum" id="sintro"></a>'
        opening = f'<img src="{paintings.image("harp")}"'
        self.assertIn(opening, paintings.scene(route, first))
        self.assertNotIn(opening, paintings.scene(route, '<a class="vnum" id="spreface"></a>' + first))
        self.assertIn(opening, paintings.scene(route + "intro/"))

    def test_same_chapter_keeps_its_view_across_visits(self):
        scene = paintings.scene("/scripture/matthew/5/")
        self.assertEqual(scene, paintings.scene("/scripture/matthew/5/"))
        self.assertNotEqual(scene, paintings.scene("/scripture/matthew/6/"))
        for chapter, first in [(2, "bethlehem"), (4, "wilderness"), (5, "mount"), (21, "jerusalem"), (27, "watch"), (28, "garden")]:
            self.assertIn(f'<img src="{paintings.image(first)}"', paintings.scene(f"/scripture/matthew/{chapter}/"))

        self.assertEqual(paintings.scripture("john", "21").split()[0], "galilee")

    def test_paintings_follow_the_subject_and_the_church_comparison(self):
        for slug, first in (
            ("works/athanasius-epistula-monachos", "desert"),
            ("works/origen-psalms-fragments-greek", "harp"),
            ("works/evagrius-institutio-monachos", "desert"),
            ("explore/jesus-rise-bodily-dead", "garden"),
            ("explore/receive-communion-often", "vineyard"),
            ("explore/pray-dead-there-purgatory", "harp"),
            ("topics/heaven-hell-intermediate", "watch"),
            ("scripture/1-samuel/16", "harp"),
            ("scripture/2-samuel/5", "jerusalem"),
            ("scripture/psalms/23", "psalms-23-01"),
            ("scripture/psalms/65", "pastures"),
        ):
            self.assertIn(f'<img src="{paintings.image(first)}"', paintings.scene(f"/{slug}/"), slug)
        overview = paintings.scene("/explore/", '<link href="/assets/beliefs.css?v=234">')
        self.assertIn(f'<img src="{paintings.image("jerusalem")}"', overview)
        self.assertNotEqual(overview, paintings.scene("/creeds/"))
        for route in ("/explore/eucharist-presence/", "/explore/old-testament-canon/"):
            before_move = paintings.scene(route, '<link href="/assets/beliefs.css?v=234">')
            self.assertIn(f'<img src="{paintings.image("council")}"', before_move)
            self.assertNotEqual(before_move, paintings.scene(route))
        self.assertNotIn(paintings.image("font"), paintings.scene("/topics/sexual-marriage/"))
        chapters = [paintings.scene(f"/works/le-blanc-theses-theologicae/{i}/") for i in range(15)]
        self.assertEqual(len({re.search(r'<img src="([^"]+)"', scene)[1] for scene in chapters}), 3)

    def test_dedicated_readers_keep_their_scene_changes(self):
        for route in ("/scripture/john/1/read/", "/paradise-lost/book-1/"):
            self.assertEqual(paintings.scene(route), "")
        a, b = (f"/assets/paradise-lost/book-2/scene-{n}.webp" for n in (1, 2))
        figures = "".join(f'<figure class="pl-scene-fig" id="plate-{i}"><img src="{src}"></figure>'
                          for i, src in enumerate((a, b), 1))
        scene = paintings.scene("/paradise-lost/book-2/", figures)
        self.assertIn(f'<img src="{a}"', scene)
        self.assertIn('data-views="" data-stops=', scene)
        self.assertIn(b, scene)


if __name__ == "__main__":
    unittest.main()
