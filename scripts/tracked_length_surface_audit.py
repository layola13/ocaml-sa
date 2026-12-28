#!/usr/bin/env python3
"""Audit: tracked path lengths keep their known distribution.

The tracked tree's path-length surface was unpinned (found
2026-12-28): 713 tracked paths run 7 to 48 chars -- at most 15
chars 43 files, 16-25 chars 245, 26-35 chars 362, 36-45 chars
62, and exactly one over 45 (the 48-char compile_perf notty
ledger claim audit); at least 40 chars are exactly twenty
(seventeen scripts audits, the notty grapheme pair, one threads
case), and at most 10 chars are exactly six root/bin short
names.  tracked_path only caps the longest path at 64 and
tracked_stem only pins stem lengths, so the whole-path long
tail is nobody's: audit names swelling further, or a deep
directory combined with a long name, would surface only at
review or on someone else's checkout -- behind the memory
gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 714 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- length-band floors: <=15 chars 43, 16-25 chars 245,
  26-35 chars 362, 36-45 chars 63;
- paths over 45 chars are exactly the one known 48-char
  audit, and no path exceeds 48 chars;
- paths of at least 40 chars are exactly the known twenty;
- paths of at most 10 chars are exactly the known six, and
  the shortest path stays 7 chars (VERSION);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_length_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
LONG = ["libraries/notty/notty_grapheme_cluster.ml",
        "libraries/notty/notty_grapheme_cluster.mli",
        "scripts/bear_request_ledger_claim_audit.py",
        "scripts/compile_default_output_claim_audit.py",
        "scripts/compile_perf_notty_ledger_claim_audit.py",
        "scripts/conflict_marker_surface_audit.py",
        "scripts/credential_shape_surface_audit.py",
        "scripts/fn_limit_linker_knob_claim_audit.py",
        "scripts/readme_feature_pointer_claim_audit.py",
        "scripts/snapshot_expected_surface_audit.py",
        "scripts/threads_signals_ledger_claim_audit.py",
        "scripts/tracked_basename_surface_audit.py",
        "scripts/tracked_directory_surface_audit.py",
        "scripts/tracked_duplicate_surface_audit.py",
        "scripts/tracked_executable_surface_audit.py",
        "scripts/tracked_extension_surface_audit.py",
        "scripts/tracked_initial_surface_audit.py",
        "scripts/tracked_underscore_surface_audit.py",
        "scripts/tracked_uppercase_surface_audit.py",
        "test/threads/23_concurrent_spawn_stdio.ml"]
SHORT = [".gitignore", "README.md", "VERSION", "bin/dce.ml",
         "bin/dune", "compile.sh"]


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
lens = [len(p) for p in tracked]


def band(lo, hi):
    return sum(lo <= n <= hi for n in lens)


check("tracked census at least 714", len(tracked) >= 714,
      "%d tracked" % len(tracked))
check("paths <=15 chars at least 43", band(0, 15) >= 43,
      "%d" % band(0, 15))
check("paths 16-25 chars at least 245", band(16, 25) >= 245,
      "%d" % band(16, 25))
check("paths 26-35 chars at least 362", band(26, 35) >= 362,
      "%d" % band(26, 35))
check("paths 36-45 chars at least 63", band(36, 45) >= 63,
      "%d" % band(36, 45))
check("paths over 45 chars are exactly the known one",
      [p for p in tracked if len(p) > 45] ==
      ["scripts/compile_perf_notty_ledger_claim_audit.py"],
      str([p for p in tracked if len(p) > 45]))
check("no path over 48 chars", max(lens) <= 48, "%d" % max(lens))
check("paths >=40 chars are exactly the known set",
      sorted(p for p in tracked if len(p) >= 40) == sorted(LONG),
      str(sorted(p for p in tracked if len(p) >= 40)))
check("paths <=10 chars are exactly the known six",
      sorted(p for p in tracked if len(p) <= 10) == sorted(SHORT),
      str(sorted(p for p in tracked if len(p) <= 10)))
check("shortest path stays 7 chars", min(lens) == 7,
      "%d" % min(lens))
check("this audit itself is tracked",
      "scripts/tracked_length_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_length_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_length_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
