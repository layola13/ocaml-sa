#!/usr/bin/env python3
"""Audit: the frontend's own Arg/argv surface stays known.

The OCaml frontend's command-line surface was unpinned
(found 2026-12-28): bin holds exactly three .ml files,
and the spelling census (strings, comments and emitted
runtime names included, as in the sibling surface
audits) has Arg exactly twice in main (one is the
Arg.parse capability-list spelling), Arg.parse once,
argv 28 in main and 10 in spawn_plan, and Sys.argv
exactly 3 in main. Arg.usage, current, parse_argv,
parse_expand, read_arg, write_arg, align, expand and
the Unit/Bool/String/Int/Float/Tuple/Rest/Rest_all/
Expand/Symbol spec constructors are zero. The sys
audit pins the Sys filesystem surface and the env
audit pins environment reads, but the entry point's
own Arg/argv spellings were unpinned: one new
Arg.parse_expand or Arg.read_arg slipped into bin
would quietly give compilation an argument-file
expansion surface, surfacing only at review.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 749, bin .ml set exactly the
  known three;
- Arg/argv counts exactly as censused, per file;
- the unused Arg entry points and spec constructors
  appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_arg_surface_audit.py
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
    r"\bArg\b": {'bin/main.ml': 2},
    r"\bArg\.parse\b": {'bin/main.ml': 1},
    r"\bargv\b": {'bin/main.ml': 28, 'bin/spawn_plan.ml': 10},
    r"\bSys\.argv\b": {'bin/main.ml': 3},
}
ZERO = [r"\bArg\.usage\b",
        r"\bArg\.current\b",
        r"\bArg\.parse_argv\b",
        r"\bArg\.parse_expand\b",
        r"\bArg\.read_arg\b",
        r"\bArg\.write_arg\b",
        r"\bArg\.align\b",
        r"\bArg\.expand\b",
        r"\bArg\.Unit\b",
        r"\bArg\.Bool\b",
        r"\bArg\.String\b",
        r"\bArg\.Int\b",
        r"\bArg\.Float\b",
        r"\bArg\.Tuple\b",
        r"\bArg\.Rest\b",
        r"\bArg\.Rest_all\b",
        r"\bArg\.Expand\b",
        r"\bArg\.Symbol\b"]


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
check("tracked census at least 749", len(tracked) >= 749,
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
check("no unused Arg entry points or spec constructors in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_arg_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_arg_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
