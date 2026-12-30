#!/usr/bin/env python3
"""Audit: extern i32 by f64 by ptr three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and seven three-lane
joints (f64/u64/ptr, i32/i64/f64, i32/i64/ptr,
i32/u64/ptr, i64/u64/ptr, i32/i64/u64,
i32/f64/u64) are pinned. This audit crosses the
fd/flag i32 lane, the float lane and the pointer
buffer lane together -- the trio a wasm host would
marshal if a float ever rode along with a descriptor
or a buffer:

- 15 of the 84 joint cells (i32 counts 0..3 by
  f64 counts 0..2 by ptr counts 0..6) are occupied.
  Lane totals are i32 124/18/7/1, f64 130/18/2
  and ptr 69/41/30/4/4/0/2.
- Only five of the eight presence patterns occur:
  f64 never travels with i32 or with ptr, so all
  20 float exits are f64-only and no exit mixes
  all three lanes. The patterns are ptr-only 67,
  none 37, f64-only 20, i32+ptr 14 and
  i32-only 12.
- The modal cell is 0/0/0 with 37 of 150, ahead
  of 0/0/1 and 0/0/2 tied at 29 and 0/1/0 at 18:
  the no-lane shape dominates, the single and
  double buffer shapes tie for second.

This audit pins the joint so the first exit mixing
a float with a descriptor or buffer lane is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 15 of 84
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at five, f64 with i32 or ptr exactly zero exits;
- modal cells 0/0/0 37, 0/0/1 29, 0/0/2 29;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_f64_ptr_three_lane_joint_contract_audit.py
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
         ptypes(params).count("ptr"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("15 of 84 cells occupied",
      len(joint) == 15, str(sorted(joint.items())))
check("i32 lane totals 124/18/7/1",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("f64 lane totals 130/18/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(3)] == [130, 18, 2])
check("ptr lane totals 69/41/30/4/4/0/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(7)] == [69, 41, 30, 4, 4, 0, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 37, (0, 0, 1): 29,
                      (0, 0, 2): 29, (0, 0, 3): 4,
                      (0, 0, 4): 3, (0, 0, 6): 2,
                      (0, 1, 0): 18, (0, 2, 0): 2,
                      (1, 0, 0): 5, (1, 0, 1): 11,
                      (1, 0, 2): 1, (1, 0, 4): 1,
                      (2, 0, 0): 6, (2, 0, 1): 1,
                      (3, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns five exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, False, True): 67,
          (False, False, False): 37,
          (False, True, False): 20,
          (True, False, True): 14,
          (True, False, False): 12})
check("f64 never travels with i32 or ptr",
      not [n for n, a, b, c in rows if b and (a or c)])
check("modal cells 0/0/0 37, 0/0/1 29, 0/0/2 29",
      joint.most_common(3)
      == [((0, 0, 0), 37), ((0, 0, 1), 29), ((0, 0, 2), 29)],
      str(joint.most_common(3)))

check("README index lists i32 f64 ptr three-lane joint audit",
      "scripts/i32_f64_ptr_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32 f64 ptr three-lane joint audit",
      "python3 scripts/i32_f64_ptr_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
