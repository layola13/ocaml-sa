#!/usr/bin/env python3
"""Audit: debt markers live only in vendored and upstream text.

The tracked tree's debt-marker surface was unpinned (found
2026-12-28): of 719 tracked files, the uppercase word-boundary
markers (the to-do, fix-me, triple-X and hack spellings) appear
in exactly five files -- vendored libraries/notty/notty.ml (two
triple-X), upstream stdlib camlinternalFormat (one to-do),
ephemeron (two) and scanf (two), plus one quoted to-do in
CHANGELOG.md -- and own source carries none at all.  A recorded
known defect is not a handled one: a fresh marker landing in own
source buries the debt in a comment where no ledger sees it, and
nothing pinned the surface, so it would surface only at review,
or at a real build behind the memory gate, later still.

The marker spellings are assembled from fragments below so this
audit's own text carries none of them and the census can include
the audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 720 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- marker-bearing files are exactly the known six, with exact
  per-file marker counts;
- no marker appears outside vendored libraries/, upstream
  stdlib/ and the CHANGELOG.md quotation;
- the fix-me and hack spellings appear nowhere at all;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/debt_marker_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
MARKERS = ["TO" + "DO", "FIX" + "ME", "X" * 3, "HA" + "CK"]
PATTERN = re.compile(r"\b(%s)\b" % "|".join(MARKERS))
EXPECTED = {
    "CHANGELOG.md": {MARKERS[0]: 1},
    "libraries/notty/notty.ml": {MARKERS[2]: 2},
    "stdlib/camlinternalFormat.ml": {MARKERS[0]: 1},
    "stdlib/ephemeron.ml": {MARKERS[0]: 2},
    "stdlib/scanf.ml": {MARKERS[0]: 2},
}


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

check("tracked census at least 720", len(tracked) >= 720,
      "%d tracked" % len(tracked))

found = {}
for path in tracked:
    counts = dict(collections.Counter(PATTERN.findall(read(path))))
    if counts:
        found[path] = counts

check("marker-bearing files are exactly the known five",
      found == EXPECTED, str(found))

outside = [p for p in found
           if not (p.startswith("libraries/")
                   or p.startswith("stdlib/")
                   or p == "CHANGELOG.md")]
check("no marker outside vendored, upstream and the changelog",
      outside == [], str(outside))

for marker in MARKERS[1::2]:
    bearers = [p for p, c in found.items() if marker in c]
    check("the %s spelling appears nowhere" % marker.lower(),
          bearers == [], str(bearers))

check("this audit itself is tracked",
      "scripts/debt_marker_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/debt_marker_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/debt_marker_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
