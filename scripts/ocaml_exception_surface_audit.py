#!/usr/bin/env python3
"""Audit: the frontend's own exception surface stays known.

The OCaml frontend's raising/exit surface was unpinned
(found 2026-12-28): bin holds exactly three .ml files,
and the spelling census (strings, comments and emitted
runtime names included, as in the sibling surface
audits) is failwith 71 (dce 20, main 51), invalid_arg
20, raise 93, raise_notrace 1, exit 140, at_exit 14.
Builtin exception spellings: Failure 25,
Invalid_argument 13, Not_found 8, End_of_file 18,
Division_by_zero 7, Stack_overflow 21, Out_of_memory
11, Match_failure 21, Assert_failure 5, Sys_error 16,
Unix_error 17, Undefined_recursive_module 6.
Pervasives, register_exception, reraise and
print_backtrace are all zero. The format/runtime
audits pin Printexc's own surface, but the raising and
exit spellings themselves were unpinned: one casual
new silent exit, swallowed-exception helper or extra
exception constructor slipped into bin would quietly
change frontend failure semantics, surfacing only at
review -- later still behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 740, bin .ml set exactly the
  known three (index paths, so an untracked scratch
  file cannot pad or trip the counts);
- raising/exit and builtin-exception counts exactly
  as censused, per file;
- Pervasives/register_exception/reraise/
  print_backtrace spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_exception_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
EXACT = {
    r"\bfailwith\b": {"bin/dce.ml": 20, "bin/main.ml": 51},
    r"\binvalid_arg\b": {"bin/dce.ml": 2, "bin/main.ml": 18},
    r"\braise\b": {"bin/dce.ml": 27, "bin/main.ml": 64,
                    "bin/spawn_plan.ml": 2},
    r"\braise_notrace\b": {"bin/main.ml": 1},
    r"\bexit\b": {"bin/dce.ml": 7, "bin/main.ml": 124,
                   "bin/spawn_plan.ml": 9},
    r"\bat_exit\b": {"bin/dce.ml": 1, "bin/main.ml": 13},
    r"\bFailure\b": {"bin/main.ml": 25},
    r"\bInvalid_argument\b": {"bin/main.ml": 13},
    r"\bNot_found\b": {"bin/dce.ml": 2, "bin/main.ml": 6},
    r"\bEnd_of_file\b": {"bin/dce.ml": 1, "bin/main.ml": 17},
    r"\bDivision_by_zero\b": {"bin/dce.ml": 1, "bin/main.ml": 6},
    r"\bStack_overflow\b": {"bin/dce.ml": 4, "bin/main.ml": 17},
    r"\bOut_of_memory\b": {"bin/main.ml": 11},
    r"\bMatch_failure\b": {"bin/main.ml": 21},
    r"\bAssert_failure\b": {"bin/main.ml": 5},
    r"\bSys_error\b": {"bin/main.ml": 16},
    r"\bUnix_error\b": {"bin/dce.ml": 3, "bin/main.ml": 13,
                         "bin/spawn_plan.ml": 1},
    r"\bUndefined_recursive_module\b": {"bin/main.ml": 6},
}
ZERO = [
    r"\bPervasives\b", r"\bregister_exception\b",
    r"\breraise\b", r"\bprint_backtrace\b",
    r"\buncaught_exception_handler\b",
]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 740", len(tracked) >= 740,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))

texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))

zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no Pervasives/register/reraise/print-backtrace in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_exception_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_exception_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
