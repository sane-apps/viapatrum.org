"""The painted John 1 reader: the World English Bible recording, its word times and the displayed text must agree."""
import gzip
import json
import unittest

import john_page as J

ROWS = json.loads(gzip.decompress((J.DATA.parents[1] / "data/bibles/web.json.gz").read_bytes()))["books"]["John"]["1"]
RAW = json.dumps(ROWS, ensure_ascii=False, separators=(",", ":")).encode()  # as build_site writes data/bible/web/john/1.json
MP3 = (J.DATA / "john1-web-spencer.mp3").read_bytes()
TIMES = json.loads((J.DATA / "john1-web-spencer.timings.json").read_text())


class WebReading(unittest.TestCase):
    def test_every_displayed_word_has_a_time(self):
        rows = J.web_times(RAW, MP3, TIMES)
        J.check_times(rows, dict(ROWS))
        self.assertLessEqual(rows[-1]["e"], TIMES["dur"] + .01)

    def test_changed_text_or_audio_is_refused(self):
        for raw, mp3 in ((RAW.replace(b"Word", b"word", 1), MP3), (RAW, MP3 + b"x")):
            with self.assertRaises(AssertionError):
                J.web_times(raw, mp3, TIMES)

    def test_a_missing_word_time_is_refused(self):
        rows = [dict(r) for r in TIMES["verses"]]
        rows[4]["w"] = rows[4]["w"][:-1]
        with self.assertRaises(AssertionError):
            J.check_times(rows, dict(ROWS))


if __name__ == "__main__":
    unittest.main()
