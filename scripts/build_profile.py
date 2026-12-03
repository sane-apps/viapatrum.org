#!/usr/bin/env python3
"""Measure where build_site.py spends its time, without slowing it down.

Why: on 3 Dec 2026 a full build took 35 to 43 minutes inside the scheduled
publish, and nothing recorded which part was slow. The first measured run
showed the build itself needs about 6 minutes; the scheduled job was running
at background priority, which made everything about six times slower. Keep
this tool for the next time a build looks slow: measure before changing code.

How: a second thread looks at the build's call stack four times a second and
counts what it sees. The build itself runs unchanged, into its own folder, so
a publish in progress is never touched.

Run (a full build; give it the machine to itself):

    FATHERS_DIST=/path/to/scratch-dist python3 scripts/build_profile.py outputs/build-profile/NAME.json

Read the result:

    python3 scripts/build_profile.py --report outputs/build-profile/NAME.json

This file never runs a build on import or on --report.
"""
from __future__ import annotations

import collections
import json
import os
import runpy
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts" / "build_site.py"
INTERVAL = 0.25
SAVE_EVERY = 120


class Sampler:
    """Counts, per sample: the line of build() running, each function on the
    stack (once), the innermost function, and the innermost build_site.py function."""

    def __init__(self, out: Path) -> None:
        self.out = out
        self.main = threading.main_thread().ident
        self.stop = threading.Event()
        self.samples = 0
        self.build_line: collections.Counter = collections.Counter()
        self.on_stack: collections.Counter = collections.Counter()
        self.leaf: collections.Counter = collections.Counter()
        self.site_leaf: collections.Counter = collections.Counter()
        self.pairs: collections.Counter = collections.Counter()
        self.started = time.time()
        self.thread = threading.Thread(target=self._run, name="build-sampler", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def finish(self) -> None:
        self.stop.set()
        self.thread.join(timeout=5)
        self.save()

    def _run(self) -> None:
        last_save = time.time()
        while not self.stop.wait(INTERVAL):
            frame = sys._current_frames().get(self.main)
            if frame is not None:
                self._count(frame)
            if time.time() - last_save > SAVE_EVERY:
                self.save()
                last_save = time.time()

    def _count(self, frame) -> None:
        self.samples += 1
        seen = set()
        leaf = None
        site_leaf = None
        build_line = None
        top_call = None  # the function build() called directly
        below = None
        while frame is not None:
            code = frame.f_code
            file = code.co_filename
            short = Path(file).name
            name = f"{short}:{code.co_name}"
            if leaf is None:
                leaf = name
            in_site = file.endswith("build_site.py")
            if in_site and site_leaf is None:
                site_leaf = f"{code.co_name}:{frame.f_lineno}"
            if in_site and code.co_name == "build":
                build_line = frame.f_lineno
                top_call = below
            if name not in seen:
                seen.add(name)
                self.on_stack[name] += 1
            below = name
            frame = frame.f_back
        self.leaf[leaf or "?"] += 1
        self.site_leaf[site_leaf or "(outside build_site.py)"] += 1
        self.build_line[build_line or 0] += 1
        self.pairs[f"{build_line or 0} -> {top_call or '(build itself)'}"] += 1

    def save(self) -> None:
        self.out.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "started": time.strftime("%Y-%m-%d %I:%M:%S %p", time.localtime(self.started)),
            "seconds": round(time.time() - self.started, 1),
            "interval": INTERVAL,
            "samples": self.samples,
            "build_line": {str(k): v for k, v in self.build_line.most_common()},
            "build_line_call": dict(self.pairs.most_common(120)),
            "on_stack": dict(self.on_stack.most_common(150)),
            "leaf": dict(self.leaf.most_common(80)),
            "site_leaf": dict(self.site_leaf.most_common(120)),
        }
        tmp = self.out.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(self.out)


def report(path: Path, top: int = 25) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    total = max(1, data["samples"])
    step = data["interval"]

    def rows(counts: dict, limit: int) -> list[str]:
        out = []
        for key, count in list(counts.items())[:limit]:
            out.append(f"  {count * step / 60:6.1f} min  {100 * count / total:5.1f}%  {key}")
        return out

    lines = [f"build sampled from {data['started']}: {data['seconds'] / 60:.1f} minutes, {total} samples",
             "", "Time by line of build() and the function it called there:"]
    lines += rows(data["build_line_call"], top)
    lines += ["", "Time with each function somewhere on the stack:"]
    lines += rows(data["on_stack"], top)
    lines += ["", "Time by innermost function:"]
    lines += rows(data["leaf"], top)
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--report":
        print(report(Path(argv[1])))
        return 0
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__)
        return 2
    if not os.environ.get("FATHERS_DIST"):
        print("BLOCKED: set FATHERS_DIST to a scratch folder; a measuring run must not rebuild the live dist/",
              file=sys.stderr)
        return 2
    sampler = Sampler(Path(argv[0]).resolve())
    sys.argv = [str(BUILD)]
    sys.path.insert(0, str(BUILD.parent))
    sampler.start()
    try:
        runpy.run_path(str(BUILD), run_name="__main__")
    finally:
        sampler.finish()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
