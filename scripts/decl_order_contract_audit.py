#!/usr/bin/env python3
"""Audit: the extern declaration-order census.

The 150 @extern declarations in bin/main.ml look like one
tidy block a reader can scan family by family. They are
not grouped, and they are not sorted:

- The block folds into 52 family runs over 39 families
  (a run is a maximal stretch of one family, std_ layer
  counted as its own family). 31 families sit in a single
  run, but 8 are split: env in 4 runs, fs, term and time
  in 3 each, std_fs, std_net, std_process and pty in 2
  each. A reader who finds the first env run and stops
  has seen 1 of the 6 env exits; the fs reader who stops
  at the first fs run misses the lone fs exit at index
  128, and the std_net reader misses index 129, the
  nonblocking exit appended long after the main net run.
- Only three big families are one contiguous run each:
  math 20 at the very end (indices 130-149), thr 10 and
  unix 9. pty looks contiguous at 10 but has an eleventh
  exit stranded at index 95, after the signal block.
- Run sizes: 30 singletons, then 2:8 3:3 4:1 5:4 8:1
  9:1 10:2 14:1 20:1. Most of the block is single exits
  and pairs, not family sections.
- The block is not alphabetical either: 54 of the 149
  adjacent pairs descend. First declaration is
  sa_io_write_all, last is sa_math_hypot. Order is
  accretion history, not an index.

This audit pins the run structure so a new exit appended
in a place that splits a family further, or a reordering
that changes what a scanning reader sees, is a visible
decision instead of a silent trap for host registration
and review.

Pinned, 2026-12-30:
- exactly 150 extern declarations;
- 52 runs over 39 families, 31 single-run families;
- split families exactly env 4, fs/term/time 3,
  std_fs/std_net/std_process/pty 2;
- run-size distribution 1:30 2:8 3:3 4:1 5:4 8:1 9:1
  10:2 14:1 20:1;
- math one run of 20 at the end, thr one run of 10,
  unix one run of 9;
- stranded indices: fs last at 128, std_net last at
  129, pty last at 95;
- 54 adjacent descents; first sa_io_write_all, last
  sa_math_hypot;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/decl_order_contract_audit.py
"""

import collections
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

names = [m.group(1) for m in re.finditer(
    r"^@extern (sa_[a-z0-9_]+)\(", main_ml, re.M)]
check("150 extern declarations", len(names) == 150, str(len(names)))


def fam(n):
    parts = n.split("_")
    return "std_" + parts[2] if n.startswith("sa_std_") else parts[1]


runs = []
for n in names:
    f = fam(n)
    if not runs or runs[-1][0] != f:
        runs.append([f, 1])
    else:
        runs[-1][1] += 1

check("52 family runs", len(runs) == 52, str(len(runs)))
fam_runs = collections.Counter(f for f, _ in runs)
check("39 families, 31 single-run",
      len(fam_runs) == 39
      and sum(1 for v in fam_runs.values() if v == 1) == 31,
      str(sorted(fam_runs.items())))
split = {k: v for k, v in fam_runs.items() if v > 1}
check("split families env4 fs/term/time3 std_fs/std_net/std_process/pty2",
      split == {"env": 4, "fs": 3, "term": 3, "time": 3,
                "std_fs": 2, "std_net": 2,
                "std_process": 2, "pty": 2},
      str(sorted(split.items())))

sizes = collections.Counter(s for _, s in runs)
check("run sizes 1:30 2:8 3:3 4:1 5:4 8:1 9:1 10:2 14:1 20:1",
      sizes == collections.Counter(
          {1: 30, 2: 8, 3: 3, 4: 1, 5: 4, 8: 1, 9: 1,
           10: 2, 14: 1, 20: 1}),
      str(sorted(sizes.items())))

check("math one run of 20, last run of the block",
      runs[-1] == ["math", 20] and fam_runs["math"] == 1)
check("thr one run of 10, unix one run of 9",
      [s for f, s in runs if f == "thr"] == [10]
      and [s for f, s in runs if f == "unix"] == [9])


def last_index(target):
    return max(i for i, n in enumerate(names) if fam(n) == target)


check("stranded last indices fs128 std_net129 pty95",
      (last_index("fs"), last_index("std_net"),
       last_index("pty")) == (128, 129, 95),
      str((last_index("fs"), last_index("std_net"),
           last_index("pty"))))

descents = sum(1 for a, b in zip(names, names[1:]) if a > b)
check("54 adjacent descents of 149, not alphabetical",
      descents == 54, str(descents))
check("first sa_io_write_all, last sa_math_hypot",
      names[0] == "sa_io_write_all"
      and names[-1] == "sa_math_hypot")

check("README index lists decl order audit",
      "scripts/decl_order_contract_audit.py" in readme)
check("ci.yml runs decl order audit",
      "python3 scripts/decl_order_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
