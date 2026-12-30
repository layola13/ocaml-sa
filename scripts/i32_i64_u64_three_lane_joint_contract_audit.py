#!/usr/bin/env python3
"""Audit: extern i32 by i64 by u64 three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and five three-lane
joints (f64/u64/ptr, i32/i64/f64, i32/i64/ptr,
i32/u64/ptr, i64/u64/ptr) are pinned. This audit
crosses the three integer lanes together -- the
fd/flag i32 lane, the signed i64 lane and the
handle/length u64 lane, the trio a wasm host
marshals when no buffer or float rides along:

- 18 of the 80 joint cells (i32 counts 0..3 by
  i64 counts 0..3 by u64 counts 0..4) are occupied.
  Lane totals are i32 124/18/7/1, i64 134/13/1/2
  and u64 67/61/16/4/2.
- Only seven of the eight presence patterns occur:
  all three integer lanes never travel together on
  one exit, so a host never marshals i32, i64 and
  u64 in one call. The patterns are u64-only 71,
  none 41, i32-only 12, i64-only 10, i32+u64 10,
  i32+i64 4 and i64+u64 2.
- The modal cell is 0/0/1 with 52 of 150, ahead
  of 0/0/0 at 41 and 0/0/2 at 14: the single
  handle shape dominates the integer-only view.

This audit pins the joint so the first exit mixing
all three integer lanes is a visible host decision
rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 18 of 80
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at seven, all-three exactly zero exits;
- modal cells 0/0/1 52, 0/0/0 41, 0/0/2 14;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_i64_u64_three_lane_joint_contract_audit.py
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
         ptypes(params).count("i64"),
         ptypes(params).count("u64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("18 of 80 cells occupied",
      len(joint) == 18, str(sorted(joint.items())))
check("i32 lane totals 124/18/7/1",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("i64 lane totals 134/13/1/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(4)] == [134, 13, 1, 2])
check("u64 lane totals 67/61/16/4/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 41, (0, 0, 1): 52,
                      (0, 0, 2): 14, (0, 0, 3): 3,
                      (0, 0, 4): 2,
                      (0, 1, 0): 8, (0, 1, 1): 1,
                      (0, 2, 1): 1, (0, 3, 0): 2,
                      (1, 0, 0): 7, (1, 0, 1): 6,
                      (1, 0, 2): 2, (1, 0, 3): 1,
                      (1, 1, 0): 2,
                      (2, 0, 0): 4, (2, 0, 1): 1,
                      (2, 1, 0): 2,
                      (3, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns seven exact, all-three absent",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, False, True): 71,
          (False, False, False): 41,
          (True, False, False): 12,
          (False, True, False): 10,
          (True, False, True): 10,
          (True, True, False): 4,
          (False, True, True): 2})
check("all three integer lanes never travel together",
      not [n for n, a, b, c in rows if a and b and c])
check("modal cells 0/0/1 52, 0/0/0 41, 0/0/2 14",
      joint.most_common(3)
      == [((0, 0, 1), 52), ((0, 0, 0), 41), ((0, 0, 2), 14)],
      str(joint.most_common(3)))

check("README index lists i32 i64 u64 three-lane joint audit",
      "scripts/i32_i64_u64_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32 i64 u64 three-lane joint audit",
      "python3 scripts/i32_i64_u64_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
