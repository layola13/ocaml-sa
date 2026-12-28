#!/usr/bin/env python3
"""Audit: merge-conflict markers stay out of the tracked tree.

The tracked tree's conflict-marker surface was unpinned (found
2026-12-28): across all 726 tracked files, no line starts with
the seven-character ours/theirs/base markers or the bare
seven-equals separator, and the four-character angle runs appear
nowhere at all (the three-character runs in the reload golden
are its own separators, not conflict markers).  debt_marker
pins debt words, but nobody pins conflict markers:
one bad merge or cherry-pick can carry them into source, docs
or a patch, where they are garbage in prose, a compile break
in code, or silent pollution in a golden -- surfacing only at
build or review, later still under the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 727 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- no tracked line starts with a seven-character conflict
  marker (angle, pipe, or bare equals forms);
- four-character angle runs appear in no tracked file;
- README's scripts index lists this audit; ci.yml runs it.

Markers are built by repetition below, so this audit's own
text carries none of the shapes it pins and the census can
include itself with no exemption.

Run: python3 scripts/conflict_marker_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
MARKERS = ["<" * 7, ">" * 7, "|" * 7, "=" * 7]
RUNS = ["<" * 4, ">" * 4]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_bytes(rel):
    with open(os.path.join(ROOT, rel), "rb") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 727", len(tracked) >= 727,
      "%d tracked" % len(tracked))

marker_hits, run_hits = [], []
for path in tracked:
    text = read_bytes(path).decode("utf-8", "ignore")
    for lineno, line in enumerate(text.splitlines(), 1):
        for marker in MARKERS:
            if line.startswith(marker) and (
                    marker == "=" * 7 and line.rstrip() == marker
                    or marker != "=" * 7):
                marker_hits.append((path, lineno))
    for run in RUNS:
        if run in text:
            run_hits.append((path, run[0]))

check("no line starts with a seven-character conflict marker",
      marker_hits == [], str(marker_hits))
check("four-character angle runs appear nowhere",
      run_hits == [], str(run_hits))
check("this audit itself is tracked",
      "scripts/conflict_marker_surface_audit.py" in tracked)

readme = read_bytes("README.md").decode("utf-8", "ignore")
ci = read_bytes(".github/workflows/ci.yml").decode("utf-8", "ignore")
check("README scripts index lists this audit",
      "scripts/conflict_marker_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/conflict_marker_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
