#!/usr/bin/env python3
"""Audit: tracked stems stay within their known length shape.

The tracked tree's stem-length surface was unpinned (found
2026-12-28): 711 tracked files hold 609 unique stems (basename
minus final extension), lengths run 1 to 37, single-character
stems are exactly the direct_calls pair a.ml/b.ml, stems of at
most two characters are exactly eight known files, and stems of
at least 30 characters are exactly fourteen scripts audits, the
longest being compile_perf_notty_ledger_claim_audit at 37 (the
longest basename, with .py, is 40). tracked_basename pins repeat
groups, tracked_extension the extension classes and
fixture_pair the same-stem pairings, but none pins stem length:
an audit name growing past every current one, a new
single-character module (a one-letter OCaml module name in any
build glob), or short-name fixture drift would surface only at
review or a real run -- behind the memory gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 712, unique stems at least 610
  (index paths, so an untracked scratch file cannot pad or
  trip the counts);
- stem length bands keep their floors: at most 4 chars 72,
  5-9 chars 180, 10-19 chars 356, 20-29 chars 90, at least
  30 chars 14;
- single-character stems are exactly direct_calls a.ml/b.ml,
  and stems of at most two characters are exactly the known
  eight;
- stems of at least 30 characters are exactly fourteen, all
  scripts audits, no stem over 37, no basename over 40;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_stem_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BAND_FLOORS = {"<=4": 72, "5-9": 180, "10-19": 356,
               "20-29": 90, ">=30": 14}
SHORT = [".github/workflows/ci.yml", "test/cli/wc.cmi",
         "test/cli/wc.cmo", "test/cli/wc.ml",
         "test/projects/direct_calls/a.ml",
         "test/projects/direct_calls/b.ml",
         "test/unix_probes/fs.out", "test/unix_probes/fs.sa"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def stem(path):
    return os.path.splitext(os.path.basename(path))[0]


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
stems = [stem(p) for p in tracked]


def band(n):
    return ("<=4" if n <= 4 else "5-9" if n <= 9 else
            "10-19" if n <= 19 else "20-29" if n <= 29 else ">=30")


bands = collections.Counter(band(len(s)) for s in stems)
long_stems = [p for p in tracked if len(stem(p)) >= 30]

check("tracked census at least 712", len(tracked) >= 712,
      "%d tracked" % len(tracked))
check("unique stems at least 610", len(set(stems)) >= 610,
      "%d unique" % len(set(stems)))
check("stem length bands keep their floors",
      all(bands[k] >= n for k, n in BAND_FLOORS.items()),
      str(dict(bands)))
check("single-character stems are exactly direct_calls a/b",
      sorted(p for p in tracked if len(stem(p)) == 1)
      == ["test/projects/direct_calls/a.ml",
          "test/projects/direct_calls/b.ml"],
      str(sorted(p for p in tracked if len(stem(p)) == 1)))
check("stems of at most two characters are exactly the known eight",
      sorted(p for p in tracked if len(stem(p)) <= 2) == SHORT,
      str(sorted(p for p in tracked if len(stem(p)) <= 2)))
check("stems of at least 30 characters are exactly fourteen",
      len(long_stems) == 14, "%d: %s" % (len(long_stems), long_stems))
check("every long stem is a scripts audit",
      all(p.startswith("scripts/") and p.endswith("_audit.py")
          for p in long_stems), str(long_stems))
check("no stem over 37 characters",
      all(len(s) <= 37 for s in stems),
      str([p for p in tracked if len(stem(p)) > 37]))
check("no basename over 40 characters",
      all(len(os.path.basename(p)) <= 40 for p in tracked),
      str([p for p in tracked if len(os.path.basename(p)) > 40]))
check("this audit itself is tracked",
      "scripts/tracked_stem_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_stem_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_stem_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
