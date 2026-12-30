#!/usr/bin/env python3
"""Audit: extern i32 by i64 by ptr three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and two three-lane
joints (f64/u64/ptr, i32/i64/f64) are pinned. This
audit crosses the fd/flag i32 lane, the i64 lane
and the pointer buffer lane together -- the three
a wasm host marshals most often side by side:

- 21 of the 112 joint cells (i32 counts 0..3 by
  i64 counts 0..3 by ptr counts 0..6) are occupied.
  Lane totals are i32 124/18/7/1, i64 134/13/1/2
  and ptr 69/41/30/4/4/0/2 (5 ptr never occurs,
  6 ptr is the aes-gcm pair).
- All eight presence patterns occur, but all three
  lanes travel together on only 2 exits:
  sa_fd_read and sa_fd_write, each 1/1/1. The
  patterns are ptr-only 61, none 51, i32+ptr 12,
  i32-only 10, i64+ptr 6, i64-only 6, all-three
  2 and i32+i64 2 (lockf/fcntl, no buffer).
- The modal cell is 0/0/0 with 51 of 150, ahead
  of 0/0/1 and 0/0/2 tied at 26.

This audit pins the joint so a first exit mixing
the three lanes beyond fd_read/fd_write is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 21 of 112
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact,
  all-three exactly fd_read/fd_write at 1/1/1;
- modal cells 0/0/0 51, 0/0/1 26, 0/0/2 26;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_i64_ptr_three_lane_joint_contract_audit.py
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
         ptypes(params).count("ptr"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("21 of 112 cells occupied",
      len(joint) == 21, str(sorted(joint.items())))
check("i32 lane totals 124/18/7/1",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("i64 lane totals 134/13/1/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(4)] == [134, 13, 1, 2])
check("ptr lane totals 69/41/30/4/4/0/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(7)] == [69, 41, 30, 4, 4, 0, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 51, (0, 0, 1): 26, (0, 0, 2): 26,
                      (0, 0, 3): 4, (0, 0, 4): 3, (0, 0, 6): 2,
                      (0, 1, 0): 5, (0, 1, 1): 2, (0, 1, 2): 2,
                      (0, 2, 1): 1, (0, 3, 0): 1, (0, 3, 2): 1,
                      (1, 0, 0): 5, (1, 0, 1): 9, (1, 0, 2): 1,
                      (1, 0, 4): 1, (1, 1, 1): 2,
                      (2, 0, 0): 4, (2, 0, 1): 1, (2, 1, 0): 2,
                      (3, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns all eight exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, False, True): 61,
          (False, False, False): 51,
          (True, False, True): 12,
          (True, False, False): 10,
          (False, True, True): 6,
          (False, True, False): 6,
          (True, True, True): 2,
          (True, True, False): 2})
check("all-three exits exactly fd_read/fd_write at 1/1/1",
      sorted((n, a, b, c) for n, a, b, c in rows if a and b and c)
      == [("sa_fd_read", 1, 1, 1), ("sa_fd_write", 1, 1, 1)])
check("i32+i64 without ptr exactly lockf/fcntl at 2/1/0",
      sorted((n, a, b, c) for n, a, b, c in rows
             if a and b and not c)
      == [("sa_fcntl", 2, 1, 0), ("sa_unix_lockf", 2, 1, 0)])
check("modal cells 0/0/0 51, 0/0/1 26, 0/0/2 26",
      joint.most_common(3)
      == [((0, 0, 0), 51), ((0, 0, 1), 26), ((0, 0, 2), 26)],
      str(joint.most_common(3)))

check("README index lists i32 i64 ptr three-lane joint audit",
      "scripts/i32_i64_ptr_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32 i64 ptr three-lane joint audit",
      "python3 scripts/i32_i64_ptr_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
