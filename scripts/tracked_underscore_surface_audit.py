#!/usr/bin/env python3
"""Audit: underscores in tracked paths stay in their known homes.

The tracked tree's underscore surface was unpinned (found
2026-12-28): of 709 tracked files 540 paths carry an underscore
and 495 basenames do -- it is the tree's main word separator,
ahead of the hyphen (26 paths, pinned by tracked_hyphen) and
digits (342, pinned by tracked_digit). Directory segments with
an underscore are exactly seven test subdirectories covering 56
paths, scripts/ has exactly one basename without an underscore
(setup-toolchain.sh), no path has a double underscore, no
basename starts or ends its stem with one, and no root file
carries one. OCaml module names and the scripts/CI wiring both
split on underscores, so a new underscore directory, a double
underscore, or a stem-edge underscore would surface only at
review or a real run -- behind the memory gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 710, underscore paths at least 541,
  underscore basenames at least 496 (index entries, so an
  untracked scratch file cannot pad or trip the counts);
- underscore directory segments are exactly the seven known
  test subdirectories with their current path counts, and no
  path carries two underscore directory segments;
- scripts/ basenames without an underscore are exactly
  setup-toolchain.sh;
- no double underscore anywhere, no basename stem starts or
  ends with an underscore, no root file carries one, and a
  single path carries at most five;
- underscore basenames span exactly the nine known kinds with
  at least their current counts;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_underscore_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
DIR_SEGMENTS = {"unix_probes": 27, "gc_pressure": 8,
                "cyclic_probes": 5, "printexc_notty": 5,
                "threads_smoke": 5, "direct_calls": 3,
                "scanf_config": 3}
KIND_FLOORS = {"ml": 327, "py": 121, "json": 32, "mli": 4,
               "cmi": 4, "cmo": 4, "sh": 2, "txt": 1, "c": 1}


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
underscore = [p for p in tracked if "_" in p]
base_under = [p for p in tracked if "_" in os.path.basename(p)]
dir_segments = collections.Counter(
    seg for p in tracked for seg in p.split("/")[:-1] if "_" in seg)


def kind_of(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[1] if "." in base else "(none)"


kinds = collections.Counter(kind_of(p) for p in base_under)

check("tracked census at least 710", len(tracked) >= 710,
      "%d tracked" % len(tracked))
check("underscore paths at least 541", len(underscore) >= 541,
      "%d underscore paths" % len(underscore))
check("underscore basenames at least 496", len(base_under) >= 496,
      "%d underscore basenames" % len(base_under))
check("underscore directory segments are exactly the known seven",
      dict(dir_segments) == DIR_SEGMENTS, str(dict(dir_segments)))
check("no path carries two underscore directory segments",
      not [p for p in tracked
           if sum("_" in seg for seg in p.split("/")[:-1]) > 1],
      str([p for p in tracked
           if sum("_" in seg for seg in p.split("/")[:-1]) > 1]))
check("scripts basenames without underscore are exactly one known",
      [p for p in tracked if p.startswith("scripts/")
       and "_" not in os.path.basename(p)]
      == ["scripts/setup-toolchain.sh"],
      str([p for p in tracked if p.startswith("scripts/")
           and "_" not in os.path.basename(p)]))
check("no double underscore anywhere",
      not [p for p in tracked if "__" in p],
      str([p for p in tracked if "__" in p]))
check("no basename stem starts or ends with an underscore",
      not [p for p in tracked
           if os.path.splitext(os.path.basename(p))[0].startswith("_")
           or os.path.splitext(os.path.basename(p))[0].endswith("_")],
      str([p for p in tracked
           if os.path.splitext(os.path.basename(p))[0].startswith("_")
           or os.path.splitext(os.path.basename(p))[0].endswith("_")]))
check("no root file carries an underscore",
      not [p for p in tracked if "/" not in p and "_" in p],
      str([p for p in tracked if "/" not in p and "_" in p]))
check("a single path carries at most five underscores",
      all(p.count("_") <= 5 for p in tracked),
      str([p for p in tracked if p.count("_") > 5]))
check("underscore basename kinds are exactly the known nine",
      set(kinds) == set(KIND_FLOORS), str(dict(kinds)))
check("underscore basename kind counts at least current floors",
      all(kinds[k] >= n for k, n in KIND_FLOORS.items()),
      str(dict(kinds)))
check("this audit itself is tracked",
      "scripts/tracked_underscore_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_underscore_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_underscore_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
