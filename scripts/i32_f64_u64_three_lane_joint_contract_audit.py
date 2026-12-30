#!/usr/bin/env python3
"""Audit: extern i32 by f64 by u64 three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and six three-lane
joints (f64/u64/ptr, i32/i64/f64, i32/i64/ptr,
i32/u64/ptr, i64/u64/ptr, i32/i64/u64) are pinned.
This audit crosses the fd/flag i32 lane, the float
lane and the handle/length u64 lane together --
the trio a wasm host would marshal if a float ever
rode along with a descriptor or a handle:

- 14 of the 60 joint cells (i32 counts 0..3 by
  f64 counts 0..2 by u64 counts 0..4) are occupied.
  Lane totals are i32 124/18/7/1, f64 130/18/2
  and u64 67/61/16/4/2.
- Only five of the eight presence patterns occur:
  f64 never travels with i32 or with u64, so all
  20 float exits are f64-only and no exit mixes
  all three lanes. The patterns are u64-only 73,
  none 31, f64-only 20, i32-only 16 and
  i32+u64 10.
- The modal cell is 0/0/1 with 54 of 150, ahead
  of 0/0/0 at 31 and 0/1/0 at 18: the single
  handle shape dominates, the unary float shape
  is third.

This audit pins the joint so the first exit mixing
a float with a descriptor or handle lane is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 14 of 60
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at five, f64 with i32 or u64 exactly zero exits;
- modal cells 0/0/1 54, 0/0/0 31, 0/1/0 18;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_f64_u64_three_lane_joint_contract_audit.py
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

decls = re.findall(
    r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\)\s*->\s*([a-z0-9]+)",
    main_ml, re.M)
check("150 extern declarations", len(decls) == 150, str(len(decls)))


def ptypes(params):
    if not params.strip():
        return []
    return [t.rsplit(":", 1)[-1].strip() for t in params.split(",")]


rows = [(name, ptypes(params).count("i32"),
         ptypes(params).count("f64"),
         ptypes(params).count("u64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("14 of 60 cells occupied",
      len(joint) == 14, str(sorted(joint.items())))
check("i32 lane totals 124/18/7/1",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("f64 lane totals 130/18/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(3)] == [130, 18, 2])
check("u64 lane totals 67/61/16/4/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 31, (0, 0, 1): 54,
                      (0, 0, 2): 14, (0, 0, 3): 3,
                      (0, 0, 4): 2,
                      (0, 1, 0): 18, (0, 2, 0): 2,
                      (1, 0, 0): 9, (1, 0, 1): 6,
                      (1, 0, 2): 2, (1, 0, 3): 1,
                      (2, 0, 0): 6, (2, 0, 1): 1,
                      (3, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns five exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, False, True): 73,
          (False, False, False): 31,
          (False, True, False): 20,
          (True, False, False): 16,
          (True, False, True): 10})
check("f64 never travels with i32 or u64",
      not [n for n, a, b, c in rows if b and (a or c)])
check("modal cells 0/0/1 54, 0/0/0 31, 0/1/0 18",
      joint.most_common(3)
      == [((0, 0, 1), 54), ((0, 0, 0), 31), ((0, 1, 0), 18)],
      str(joint.most_common(3)))

check("README index lists i32 f64 u64 three-lane joint audit",
      "scripts/i32_f64_u64_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32 f64 u64 three-lane joint audit",
      "python3 scripts/i32_f64_u64_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
