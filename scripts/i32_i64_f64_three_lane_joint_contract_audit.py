#!/usr/bin/env python3
"""Audit: extern i32 by i64 by f64 three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and one three-lane joint
(f64/u64/ptr) is pinned. This audit crosses the
fd/flag i32 lane, the i64 lane and the float f64
lane together. A host marshalling all three wants to
know whether they ever travel together:

- 11 of the 48 joint cells (i32 counts 0..3 by i64
  counts 0..3 by f64 counts 0..2) are occupied.
  Lane totals are i32 124/18/7/1, i64 134/13/1/2
  and f64 130/18/2.
- No exit carries all three lanes, and f64 never
  travels with either of the other two: presence
  patterns are none 92, i32-only 22, f64-only 20,
  i64-only 12 and i32+i64 4. The only co-travelling
  pair is i32+i64, on sa_fd_read, sa_fd_write,
  sa_unix_lockf and sa_fcntl.
- The modal cell is 0/0/0 with 92 of 150, ahead of
  0/0/1 (the 18 unary sa_math exits) and 1/0/0
  with 16.

This audit pins the joint so a first exit mixing
the float lane with the fd/flag or i64 lane is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 11 of 48 cells
  occupied, lane totals as above;
- full joint table exact; presence patterns exact,
  all-three exactly none;
- i32+i64 co-travelling exits named exactly;
- modal cells 0/0/0 92, 0/0/1 18, 1/0/0 16;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_i64_f64_three_lane_joint_contract_audit.py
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
         ptypes(params).count("f64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("11 of 48 cells occupied",
      len(joint) == 11, str(sorted(joint.items())))
check("i32 lane totals 124/18/7/1",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("i64 lane totals 134/13/1/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(4)] == [134, 13, 1, 2])
check("f64 lane totals 130/18/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(3)] == [130, 18, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 92, (0, 0, 1): 18, (0, 0, 2): 2,
                      (0, 1, 0): 9, (0, 2, 0): 1, (0, 3, 0): 2,
                      (1, 0, 0): 16, (1, 1, 0): 2,
                      (2, 0, 0): 5, (2, 1, 0): 2,
                      (3, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns none/i32/f64/i64/i32+i64 exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, False, False): 92,
          (True, False, False): 22,
          (False, False, True): 20,
          (False, True, False): 12,
          (True, True, False): 4})
check("all-three exits exactly none",
      [n for n, a, b, c in rows if a and b and c] == [])
check("f64 never travels with i32 or i64",
      [n for n, a, b, c in rows if c and (a or b)] == [])
check("i32+i64 co-travelling exits exact",
      sorted((n, a, b) for n, a, b, _c in rows if a and b)
      == [("sa_fcntl", 2, 1), ("sa_fd_read", 1, 1),
          ("sa_fd_write", 1, 1), ("sa_unix_lockf", 2, 1)])
check("modal cells 0/0/0 92, 0/0/1 18, 1/0/0 16",
      joint.most_common(3)
      == [((0, 0, 0), 92), ((0, 0, 1), 18), ((1, 0, 0), 16)],
      str(joint.most_common(3)))

check("README index lists i32 i64 f64 three-lane joint audit",
      "scripts/i32_i64_f64_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32 i64 f64 three-lane joint audit",
      "python3 scripts/i32_i64_f64_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
