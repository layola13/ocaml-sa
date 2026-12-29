#!/usr/bin/env python3
"""Audit: the frontend's own Condition surface stays known.

The thread audit pins bare Condition 8 in main and the
wait/create spellings once each, with signal/broadcast
zero.  The rest of the Condition module surface was
unpinned (found 2026-12-29).  Census: bare Condition
is main 8, dce and spawn_plan zero; the 8 are exactly
the quoted unit name three times (the dependency table
"Condition" with no dependencies, the stdlib unit
list, and the thread-family module match), the dotted
spellings twice (the quoted "Condition.create"
dispatch name once, and Condition.wait once inside a
stock Sys_error message string), and a comment
residual of three, with no plain code call: the
frontend never drives a Condition itself, it only
names the unit and reproduces stock error text.
open Condition, the mangled prefix and
Stdlib.Condition are zero, as are the
t/signal/broadcast entry spellings listed below:
waiting and signalling stay inside the vendored
module and the sa_thr_condition_* primitives the
thread audit already pins.  There is a vendored
stdlib/condition.ml (10 lines, a face over the
runtime condition core).  The lowercase condition
seam is dce 1, main 12, spawn_plan 1.  Tracked paths
carrying condition as a whole token are exactly
stdlib/condition.ml and
test/threads/05_condition_prodcons.ml and
06_condition_barrier.ml (this audit aside), and
exactly 12 tracked non-bin .ml files name Condition,
47 mentions in all (06_condition_barrier 10,
05_condition_prodcons 8).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Condition exactly as censused, per
  file, with the comment residual exact;
- dotted entry census exactly wait/create once each
  in main, the create quoted;
- open/mangled/Stdlib.Condition and the unused
  dotted entries appear nowhere in bin;
- vendored stdlib/condition.ml present;
- lowercase condition seam exactly as censused;
- tracked condition-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Condition exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_condition_surface_audit.py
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
NON_BIN_CONDITION = {'stdlib/condition.ml': 1,
 'test/threads/03_mutex_errors.ml': 4,
 'test/threads/05_condition_prodcons.ml': 8,
 'test/threads/06_condition_barrier.ml': 10,
 'test/threads/08_gc_roots_blocked.ml': 5,
 'test/threads/14_event.ml': 1,
 'test/threads/19_churn_stack.ml': 3,
 'test/threads/20_init_threads.ml': 3,
 'test/threads/22_ococ_shape.ml': 5,
 'test/threads/24_fork_threads.ml': 1,
 'test/threads_smoke/smoke2.ml': 3,
 'test/threads_smoke/smoke3.ml': 3}
ZERO = [
    r"\bCondition__", r"\bStdlib\.Condition\b",
    r"\bCondition\.t\b", r"\bCondition\.signal\b",
    r"\bCondition\.broadcast\b",
]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bCondition\b", texts[p]))
        for p in bin_ml}
check("bare Condition exactly dce 0, main 8, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 8,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Condition"') for p in bin_ml}
check("quoted Condition exactly main 3",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 3,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bCondition\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 3",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 3,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Condition\b", texts[p]))
         for p in bin_ml}
check("open Condition exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bCondition\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Condition entries exactly wait/create 1 in main",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"wait": 1, "create": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
dispatch = {p: texts[p].count('"Condition.create"') for p in bin_ml}
check("quoted Condition.create exactly main 1",
      dispatch == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(dispatch))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Condition/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/condition.ml present",
      "stdlib/condition.ml" in tracked)
lower = {p: len(re.findall(r"\bcondition\b", texts[p]))
         for p in bin_ml}
check("lowercase condition exactly dce 1, main 12, spawn_plan 1",
      lower == {"bin/dce.ml": 1, "bin/main.ml": 12,
                "bin/spawn_plan.ml": 1}, str(lower))
condition_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])condition(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_condition_surface_audit.py")
check("tracked condition-token paths exactly as censused",
      condition_paths == ["stdlib/condition.ml",
                          "test/threads/05_condition_prodcons.ml",
                          "test/threads/06_condition_barrier.ml"],
      str(condition_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bCondition\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Condition mentions exactly as censused",
      non_bin == NON_BIN_CONDITION, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_condition_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_condition_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
