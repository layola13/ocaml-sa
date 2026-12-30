#!/usr/bin/env python3
"""Audit: extern i64 by f64 by ptr three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and nine three-lane
joints are pinned. This audit crosses the last trio:
the status i64 lane, the float lane and the pointer
buffer lane -- the trio a wasm host would marshal if
a float ever rode along with a status value or a
buffer:

- 14 of the 84 joint cells (i64 counts 0..3 by
  f64 counts 0..2 by ptr counts 0..6) are occupied.
  Lane totals are i64 134/13/1/2, f64 130/18/2
  and ptr 69/41/30/4/4/0/2.
- Only five of the eight presence patterns occur:
  f64 never travels with i64 or with ptr, so all
  20 float exits are f64-only and no exit mixes
  all three lanes. The patterns are ptr-only 73,
  none 41, f64-only 20, i64+ptr 8 and i64-only 8.
- The modal cell is 0/0/0 with 41 of 150, ahead
  of 0/0/1 at 36 and 0/0/2 at 27: the no-lane
  shape dominates, then single and double pointer.

This audit pins the joint so the first exit mixing
a float with a status or buffer lane is a visible
host decision rather than a silent shape change,
and completes the ten three-lane joints.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 14 of 84
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at five, f64 with i64 or ptr exactly zero exits;
- modal cells 0/0/0 41, 0/0/1 36, 0/0/2 27;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i64_f64_ptr_three_lane_joint_contract_audit.py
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
         ptypes(params).count("f64"),
         ptypes(params).count("ptr"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("14 of 84 cells occupied",
      len(joint) == 14, str(sorted(joint.items())))
check("i64 lane totals 134/13/1/2",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [134, 13, 1, 2])
check("f64 lane totals 130/18/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(3)] == [130, 18, 2])
check("ptr lane totals 69/41/30/4/4/0/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(7)] == [69, 41, 30, 4, 4, 0, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 41, (0, 0, 1): 36,
                      (0, 0, 2): 27, (0, 0, 3): 4,
                      (0, 0, 4): 4, (0, 0, 6): 2,
                      (0, 1, 0): 18, (0, 2, 0): 2,
                      (1, 0, 0): 7, (1, 0, 1): 4,
                      (1, 0, 2): 2, (2, 0, 1): 1,
                      (3, 0, 0): 1, (3, 0, 2): 1},
      str(sorted(joint.items())))
check("presence patterns five exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, False, True): 73,
          (False, False, False): 41,
          (False, True, False): 20,
          (True, False, True): 8,
          (True, False, False): 8})
check("f64 never travels with i64 or ptr",
      not [n for n, a, b, c in rows if b and (a or c)])
check("modal cells 0/0/0 41, 0/0/1 36, 0/0/2 27",
      joint.most_common(3)
      == [((0, 0, 0), 41), ((0, 0, 1), 36), ((0, 0, 2), 27)],
      str(joint.most_common(3)))

check("README index lists i64 f64 ptr three-lane joint audit",
      "scripts/i64_f64_ptr_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i64 f64 ptr three-lane joint audit",
      "python3 scripts/i64_f64_ptr_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
