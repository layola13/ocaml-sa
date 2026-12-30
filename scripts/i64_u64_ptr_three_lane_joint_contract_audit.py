#!/usr/bin/env python3
"""Audit: extern i64 by u64 by ptr three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and four three-lane
joints (f64/u64/ptr, i32/i64/f64, i32/i64/ptr,
i32/u64/ptr) are pinned. This audit crosses the
signed i64 lane, the handle/length u64 lane and
the pointer buffer lane together -- the three a
wasm host marshals side by side when a signed
offset or timestamp rides with a handle and a
buffer:

- 24 of the 140 joint cells (i64 counts 0..3 by
  u64 counts 0..4 by ptr counts 0..6) are occupied.
  Lane totals are i64 134/13/1/2, u64 67/61/16/4/2
  and ptr 69/41/30/4/4/0/2 (5 ptr never occurs,
  6 ptr is the aes-gcm pair at 4 u64).
- Only seven of the eight presence patterns occur:
  i64 and u64 never travel together without a ptr,
  so the signed lane meets the handle lane only
  through a buffer. All three lanes travel together
  on exactly 2 exits: sa_std_fs_file_seek at 1/1/1
  and sa_fs_set_times_ms at 2/1/1. The patterns are
  u64+ptr 62, none 42, u64-only 19, ptr-only 11,
  i64-only 8, i64+ptr 6 and all-three 2.
- The modal cell is 0/0/0 with 42 of 150, ahead
  of 0/1/1 at 25 and 0/1/0 at 16: the plain
  handle-plus-buffer shape is the workhorse once
  the signed lane is absent.

This audit pins the joint so a new exit mixing
the three lanes, or the first i64+u64 exit with
no buffer, is a visible host decision rather than
a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 24 of 140
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at seven, all-three exactly the two named exits;
- modal cells 0/0/0 42, 0/1/1 25, 0/1/0 16;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i64_u64_ptr_three_lane_joint_contract_audit.py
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
         ptypes(params).count("ptr"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("24 of 140 cells occupied",
      len(joint) == 24, str(sorted(joint.items())))
check("i64 lane totals 134/13/1/2",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [134, 13, 1, 2])
check("u64 lane totals 67/61/16/4/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("ptr lane totals 69/41/30/4/4/0/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(7)] == [69, 41, 30, 4, 4, 0, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 42, (0, 0, 1): 9,
                      (0, 0, 2): 1, (0, 0, 3): 1,
                      (0, 1, 0): 16, (0, 1, 1): 25,
                      (0, 1, 2): 15, (0, 1, 3): 1,
                      (0, 1, 4): 2,
                      (0, 2, 0): 2, (0, 2, 1): 2,
                      (0, 2, 2): 11, (0, 2, 3): 1,
                      (0, 3, 0): 1, (0, 3, 3): 1,
                      (0, 3, 4): 2, (0, 4, 6): 2,
                      (1, 0, 0): 7, (1, 0, 1): 3,
                      (1, 0, 2): 2, (1, 1, 1): 1,
                      (2, 1, 1): 1,
                      (3, 0, 0): 1, (3, 0, 2): 1},
      str(sorted(joint.items())))
check("presence patterns seven exact, i64+u64 without ptr absent",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, True, True): 62,
          (False, False, False): 42,
          (False, True, False): 19,
          (False, False, True): 11,
          (True, False, False): 8,
          (True, False, True): 6,
          (True, True, True): 2})
check("all-three exits exactly the two named",
      sorted((n, a, b, c) for n, a, b, c in rows if a and b and c)
      == [("sa_fs_set_times_ms", 2, 1, 1),
          ("sa_std_fs_file_seek", 1, 1, 1)])
check("i64+u64 never travels without ptr",
      not [n for n, a, b, c in rows if a and b and not c])
check("modal cells 0/0/0 42, 0/1/1 25, 0/1/0 16",
      joint.most_common(3)
      == [((0, 0, 0), 42), ((0, 1, 1), 25), ((0, 1, 0), 16)],
      str(joint.most_common(3)))

check("README index lists i64 u64 ptr three-lane joint audit",
      "scripts/i64_u64_ptr_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i64 u64 ptr three-lane joint audit",
      "python3 scripts/i64_u64_ptr_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
