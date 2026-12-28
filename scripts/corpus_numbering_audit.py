#!/usr/bin/env python3
"""Audit: numbered test suites keep one case per number.

Six suites name their cases by number (corpus/io/unix/threads as
NN_name, neg as nN_name, uncaught as uN_name) and the number is
the case's identity: CHANGELOG entries and relay reports cite
cases by it. The gate runs each suite by glob, so a duplicated
number runs fine and says nothing (found 2026-12-28): corpus had
122 files numbered 1..121, with 100 taken by both 100_perf_paths
(2026-12-18) and 100_literal_identity (2026-12-19). Citing "100"
named two different cases. The later file moved to 122, the next
free number; the CHANGELOG mention of the old name stays, as
history.

Pinned, 2026-12-28:
- every file in a numbered suite carries the suite's number
  prefix in canonical spelling (zero-padded to two digits for
  corpus/io/unix/threads, bare for neg/uncaught), except the
  named unnumbered residents (io/README.md, io/inputs/,
  threads/run.py);
- one number names exactly one stem in each suite;
- corpus/io/unix/threads/uncaught numbers run 1..max with no
  gaps, so a deleted case cannot leave a silent hole and a new
  case takes max+1;
- neg's gaps are exactly the retired 2/4/9/10/14, pinned so a
  fresh gap (or a retired number quietly reused) goes red;
- sidecar files (.json input specs, .cmi/.cmo fixtures) sit
  beside a same-stem .ml, and no other extensions live in the
  suites.

Run: python3 scripts/corpus_numbering_audit.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


# (suite dir, prefix format, retired numbers or None for gapless,
#  unnumbered residents allowed)
SUITES = [
    ("test/corpus", "%02d_", None, set()),
    ("test/io", "%02d_", None, {"README.md", "inputs"}),
    ("test/unix", "%02d_", None, set()),
    ("test/threads", "%02d_", None, {"run.py"}),
    ("test/neg", "n%d_", {2, 4, 9, 10, 14}, set()),
    ("test/uncaught", "u%d_", None, set()),
]
SIDECAR_EXTS = {".json", ".cmi", ".cmo"}

for suite, fmt, retired, residents in SUITES:
    path = os.path.join(ROOT, suite)
    check("%s exists" % suite, os.path.isdir(path))
    entries = sorted(os.listdir(path))
    stems_by_number = {}
    ml_stems = set()
    sidecars = []
    for name in entries:
        if name in residents:
            check("%s/%s is a named unnumbered resident"
                  % (suite, name), True)
            continue
        stem, ext = os.path.splitext(name)
        m = re.match(r"[a-z]?(\d+)_", name)
        check("%s/%s carries a number prefix" % (suite, name),
              m is not None)
        if m is None:
            continue
        number = int(m.group(1))
        check("%s/%s spells its number canonically" % (suite, name),
              name.startswith(fmt % number))
        check("%s/%s is .ml or a known sidecar" % (suite, name),
              ext == ".ml" or ext in SIDECAR_EXTS)
        stems_by_number.setdefault(number, set()).add(stem)
        if ext == ".ml":
            ml_stems.add(stem)
        else:
            sidecars.append(name)
    for number in sorted(stems_by_number):
        stems = stems_by_number[number]
        check("%s number %d names one case" % (suite, number),
              len(stems) == 1, "stems: %s" % sorted(stems))
    numbers = set(stems_by_number)
    top = max(numbers) if numbers else 0
    gaps = set(range(1, top + 1)) - numbers
    if retired is None:
        check("%s numbers run 1..%d with no gaps" % (suite, top),
              not gaps, "missing: %s" % sorted(gaps))
    else:
        check("%s gaps are exactly the retired %s"
              % (suite, sorted(retired)),
              gaps == retired,
              "gaps: %s" % sorted(gaps))
    for name in sidecars:
        stem = os.path.splitext(name)[0]
        check("%s/%s sits beside %s.ml" % (suite, name, stem),
              stem in ml_stems)
    for resident in sorted(residents):
        check("%s resident %s still exists" % (suite, resident),
              resident in entries)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
