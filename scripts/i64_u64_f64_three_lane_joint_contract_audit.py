#!/usr/bin/env python3
"""Audit: extern i64 by u64 by f64 three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and eight three-lane
joints (f64/u64/ptr, i32/i64/f64, i32/i64/ptr,
i32/u64/ptr, i64/u64/ptr, i32/i64/u64,
i32/f64/u64, i32/f64/ptr) are pinned. This audit
crosses the status i64 lane, the handle/length u64
lane and the float lane together -- the trio a wasm
host would marshal if a float ever rode along with a
status value or a handle:

- 11 of the 60 joint cells (i64 counts 0..3 by
  u64 counts 0..4 by f64 counts 0..2) are occupied.
  Lane totals are i64 134/13/1/2, u64 67/61/16/4/2
  and f64 130/18/2.
- Only five of the eight presence patterns occur:
  f64 never travels with i64 or with u64, so all
  20 float exits are f64-only and no exit mixes
  all three lanes. The patterns are u64-only 81,
  none 33, f64-only 20, i64-only 14 and
  i64+u64 2.
- The modal cell is 0/1/0 with 59 of 150, ahead
  of 0/0/0 at 33 and 0/0/1 at 18: the single
  handle/length shape dominates, the no-lane shape
  is second, the single float third.

This audit pins the joint so the first exit mixing
a float with a status or handle lane is a visible
host decision rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 11 of 60
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at five, f64 with i64 or u64 exactly zero exits;
- modal cells 0/1/0 59, 0/0/0 33, 0/0/1 18;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i64_u64_f64_three_lane_joint_contract_audit.py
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


rows = [(name, ptypes(params).count("i64"),
         ptypes(params).count("u64"),
         ptypes(params).count("f64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("11 of 60 cells occupied",
      len(joint) == 11, str(sorted(joint.items())))
check("i64 lane totals 134/13/1/2",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [134, 13, 1, 2])
check("u64 lane totals 67/61/16/4/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("f64 lane totals 130/18/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(3)] == [130, 18, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 33, (0, 0, 1): 18,
                      (0, 0, 2): 2, (0, 1, 0): 59,
                      (0, 2, 0): 16, (0, 3, 0): 4,
                      (0, 4, 0): 2, (1, 0, 0): 12,
                      (1, 1, 0): 1, (2, 1, 0): 1,
                      (3, 0, 0): 2},
      str(sorted(joint.items())))
check("presence patterns five exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, True, False): 81,
          (False, False, False): 33,
          (False, False, True): 20,
          (True, False, False): 14,
          (True, True, False): 2})
check("f64 never travels with i64 or u64",
      not [n for n, a, b, c in rows if c and (a or b)])
check("modal cells 0/1/0 59, 0/0/0 33, 0/0/1 18",
      joint.most_common(3)
      == [((0, 1, 0), 59), ((0, 0, 0), 33), ((0, 0, 1), 18)],
      str(joint.most_common(3)))

check("README index lists i64 u64 f64 three-lane joint audit",
      "scripts/i64_u64_f64_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i64 u64 f64 three-lane joint audit",
      "python3 scripts/i64_u64_f64_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
