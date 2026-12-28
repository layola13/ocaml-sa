#!/usr/bin/env python3
"""Audit: tracked paths keep their known depth and top-level shape.

The tracked tree's depth surface was unpinned (found 2026-12-28):
714 tracked paths split by segment count into 6 root files, 234
two-segment, 440 three-segment and exactly 34 four-segment paths
(the nine test/projects/ projects plus test/io/inputs/utf8.txt),
and by top level into test 489, scripts 95, stdlib 42, examples
35, docs 20, libraries 16, root 6, patches 5, bin 4 and .github 2.
tracked_directory pins the directory set and the depth cap,
tracked_path caps the deepest path at four segments and
tracked_size pins the top-level set, but none pins how many files
sit at each depth or under each top level: deep files quietly
multiplying, or a whole top level shrinking in a bulk move, would
surface only in review -- behind the memory gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 715 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- segment-count floors: two segments at least 235, three
  segments at least 440;
- four-segment paths are exactly the known 34, and no path runs
  deeper than four segments;
- root files are exactly the known six;
- top-level floors: test 489, scripts 96, stdlib 42, examples 35,
  docs 20, libraries 16, patches 5, bin 4, .github 2, and the
  top-level set is exactly those nine plus the root;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_depth_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
ROOT_FILES = [".gitignore", "CHANGELOG.md", "README.md", "VERSION",
              "compile.sh", "dune-project"]
DEEP = ["test/io/inputs/utf8.txt",
        "test/projects/cyclic/main.ml",
        "test/projects/cyclic/ring.ml",
        "test/projects/cyclic/ring.mli",
        "test/projects/diamond/base.ml",
        "test/projects/diamond/left.ml",
        "test/projects/diamond/main.ml",
        "test/projects/diamond/right.ml",
        "test/projects/direct_calls/a.ml",
        "test/projects/direct_calls/b.ml",
        "test/projects/direct_calls/main.ml",
        "test/projects/functors/main.ml",
        "test/projects/functors/ordered.ml",
        "test/projects/functors/table.ml",
        "test/projects/functors/table.mli",
        "test/projects/interfaces/app.ml",
        "test/projects/interfaces/store.ml",
        "test/projects/interfaces/store.mli",
        "test/projects/labels/geom.ml",
        "test/projects/labels/geom.mli",
        "test/projects/labels/main.ml",
        "test/projects/lazy/config.ml",
        "test/projects/lazy/config.mli",
        "test/projects/lazy/main.ml",
        "test/projects/lazy/stream.ml",
        "test/projects/lazy/stream.mli",
        "test/projects/scanf_config/main.ml",
        "test/projects/scanf_config/parser.ml",
        "test/projects/scanf_config/parser.mli",
        "test/projects/variants/eval.ml",
        "test/projects/variants/eval.mli",
        "test/projects/variants/main.ml",
        "test/projects/variants/tok.ml",
        "test/projects/variants/tok.mli"]
TOP_FLOORS = {"test": 489, "scripts": 96, "stdlib": 42,
              "examples": 35, "docs": 20, "libraries": 16,
              "patches": 5, "bin": 4, ".github": 2}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
segments = collections.Counter(p.count("/") + 1 for p in tracked)
top = collections.Counter(p.split("/")[0] for p in tracked if "/" in p)

check("tracked census at least 715", len(tracked) >= 715,
      "%d tracked" % len(tracked))
check("two-segment paths at least 235", segments[2] >= 235,
      "%d" % segments[2])
check("three-segment paths at least 440", segments[3] >= 440,
      "%d" % segments[3])
check("four-segment paths are exactly the known 34",
      sorted(p for p in tracked if p.count("/") == 3) == sorted(DEEP),
      str(sorted(p for p in tracked if p.count("/") == 3)))
check("no path deeper than four segments",
      max(segments) <= 4, "%d" % max(segments))
check("root files are exactly the known six",
      sorted(p for p in tracked if "/" not in p) == sorted(ROOT_FILES),
      str(sorted(p for p in tracked if "/" not in p)))
check("top-level set is exactly the known nine",
      sorted(top) == sorted(TOP_FLOORS), str(sorted(top)))
for name in sorted(TOP_FLOORS):
    check("top-level %s at least %d" % (name, TOP_FLOORS[name]),
          top[name] >= TOP_FLOORS[name], "%d" % top[name])
check("this audit itself is tracked",
      "scripts/tracked_depth_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_depth_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_depth_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
