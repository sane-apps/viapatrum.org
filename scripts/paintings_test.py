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
            others = re.search(r'data-views="([^"]+)"', scene)[1].split()
            self.assertNotIn(url, others)
            self.assertGreaterEqual(len(set(others)), 2)
        self.assertIn(paintings.image("first-light"), openings)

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
            ("scripture/psalms/23", "pastures"),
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
        scene = paintings.scene("/paradise-lost/book-2/", f'<img src="{a}"><img src="{a}"><img src="{b}">')
        self.assertIn(f'<img src="{a}"', scene)
        self.assertIn(f'data-views="{b}"', scene)


if __name__ == "__main__":
    unittest.main()
