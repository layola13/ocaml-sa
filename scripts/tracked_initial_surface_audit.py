#!/usr/bin/env python3
"""Audit: tracked basenames keep their known initial shape.

The tracked tree's basename-initial surface was unpinned (found
2026-12-28): 1084 tracked files split by basename first character
into 269 digit-initial, 783 lowercase-initial, 30
uppercase-initial and 2 dot-initial. Digit-initial files live
only in the four numbered suites (test/corpus 122, test/io 84,
test/unix 38, test/threads 25) and every one carries a two- or
three-digit number plus underscore; lowercase initials cover
only a through w (x, y, z never start a basename), with j
exactly one file and q exactly three; uppercase-initial is docs and READMEs
plus VERSION. tracked_digit pins where digits may sit anywhere
in a path and tracked_uppercase pins the uppercase set, but
neither pins the initial character: a numbered case landing
outside its suite, an x/y/z-initial file, or an uppercase
non-document would surface only in review -- behind the memory
gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- initial-class floors: digit 269, lowercase 783, uppercase 30;
- digit-initial files live exactly in the four numbered suites
  with per-suite floors, and all match the NN_/NNN_ shape;
- lowercase initial letters are exactly a through w, and the
  j-initial file is exactly the known one, q-initial exactly
  the known three;
- uppercase-initial files are all .md except VERSION;
- dot-initial files are exactly the two .gitignore;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_initial_surface_audit.py
"""
import collections
import os
import re
import string
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
SUITES = {"test/corpus": 122, "test/io": 84,
          "test/unix": 38, "test/threads": 25}
RARE = {"j": ["scripts/jobs_default_claim_audit.py"],
        "q": ["scripts/wasm-browser/query.mjs",
              "scripts/wasm-browser/query.test.mjs",
              "stdlib/queue.ml"]}
DOT = [".gitignore", "test/signals/.gitignore"]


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
initial = {p: os.path.basename(p)[0] for p in tracked}
digit = [p for p in tracked if initial[p].isdigit()]
lower = [p for p in tracked if initial[p].islower()]
upper = [p for p in tracked if initial[p].isupper()]
dot = [p for p in tracked if initial[p] == "."]

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("digit-initial at least 269", len(digit) >= 269, "%d" % len(digit))
check("lowercase-initial at least 783", len(lower) >= 783,
      "%d" % len(lower))
check("uppercase-initial at least 30", len(upper) >= 30, "%d" % len(upper))
check("every initial is digit, letter or dot",
      len(digit) + len(lower) + len(upper) + len(dot) == len(tracked))
by_dir = collections.Counter(os.path.dirname(p) for p in digit)
check("digit-initial lives exactly in the four numbered suites",
      set(by_dir) == set(SUITES), str(sorted(by_dir)))
for d in sorted(SUITES):
    check("digit-initial in %s at least %d" % (d, SUITES[d]),
          by_dir[d] >= SUITES[d], "%d" % by_dir[d])
check("digit-initial basenames all carry NN_/NNN_ numbering",
      all(re.match(r"\d{2,3}_", os.path.basename(p)) for p in digit),
      str([p for p in digit
           if not re.match(r"\d{2,3}_", os.path.basename(p))][:5]))
check("lowercase initials are exactly a through w",
      {initial[p] for p in lower} == set(string.ascii_lowercase[:23]),
      str(sorted({initial[p] for p in lower})))
for ch in sorted(RARE):
    check("%s-initial files are exactly the known set" % ch,
          sorted(p for p in tracked if initial[p] == ch) == RARE[ch],
          str(sorted(p for p in tracked if initial[p] == ch)))
check("uppercase-initial files are all .md except VERSION",
      all(p.endswith(".md") or p == "VERSION" for p in upper),
      str([p for p in upper if not p.endswith(".md") and p != "VERSION"]))
check("dot-initial files are exactly the two .gitignore",
      sorted(dot) == sorted(DOT), str(sorted(dot)))
check("this audit itself is tracked",
      "scripts/tracked_initial_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_initial_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_initial_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
