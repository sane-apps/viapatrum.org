#!/usr/bin/env python3
"""build_profile.py: the sampler counts where a build spends its time, and a
measuring run can never rebuild the live dist/ (3 Dec 2026). Offline; runs a
toy build_site.py from a temp folder, never the real one."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import build_profile

TOY = textwrap.dedent('''
    import time
    def slow_part():
        end = time.time() + 1.6
        while time.time() < end:
            sum(range(500))
    def quick_part():
        end = time.time() + 0.3
        while time.time() < end:
            sum(range(500))
    def build():
        quick_part()
        slow_part()
    if __name__ == "__main__":
        build()
''')


class SamplerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.toy = self.tmp / "build_site.py"
        self.toy.write_text(TOY)
        self.out = self.tmp / "profile" / "run.json"

    def run_toy(self):
        argv = list(sys.argv)
        try:
            with mock.patch.object(build_profile, "BUILD", self.toy), \
                    mock.patch.dict(os.environ, {"FATHERS_DIST": str(self.tmp / "dist")}):
                self.assertEqual(build_profile.main([str(self.out)]), 0)
        finally:
            sys.argv = argv
            if str(self.toy.parent) in sys.path:
                sys.path.remove(str(self.toy.parent))
        return json.loads(self.out.read_text())

    def test_slow_part_gets_most_of_the_time(self):
        data = self.run_toy()
        self.assertGreaterEqual(data["samples"], 5)
        slow = data["on_stack"].get("build_site.py:slow_part", 0)
        quick = data["on_stack"].get("build_site.py:quick_part", 0)
        self.assertGreater(slow, quick * 2, data["on_stack"])
        self.assertGreater(slow / data["samples"], 0.6)
        # Time is filed under the line of build() that was running.
        top = next(iter(data["build_line_call"]))
        self.assertIn("build_site.py:slow_part", top)

    def test_report_reads_a_saved_run(self):
        self.run_toy()
        text = build_profile.report(self.out)
        self.assertIn("build_site.py:slow_part", text)
        self.assertIn("min", text)

    def test_refuses_to_run_without_a_scratch_folder(self):
        with mock.patch.object(build_profile, "BUILD", self.toy), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FATHERS_DIST", None)
            self.assertEqual(build_profile.main([str(self.out)]), 2)
        self.assertFalse(self.out.exists())

    def test_no_arguments_prints_help_and_runs_nothing(self):
        env = {k: v for k, v in os.environ.items() if k != "FATHERS_DIST"}
        done = subprocess.run([sys.executable, str(Path(build_profile.__file__))], capture_output=True, text=True,
                              env=env, timeout=30)
        self.assertEqual(done.returncode, 2)
        self.assertIn("Measure where build_site.py spends its time", done.stdout)


if __name__ == "__main__":
    unittest.main()
