#!/usr/bin/env python3
"""Audit: extern i64-count by ptr-count joint.

The u64 count and the f64 count are both crossed
with the ptr count, and the i64 count is crossed
with return type, but the signed word lane has
never been crossed with the buffer lane. A host
marshalling both wants to know whether they travel
together:

- 12 of the 28 joint cells (i64 counts 0..3 by ptr
  counts 0..6) are occupied. Row totals are
  134/13/1/2 and column totals 69/41/30/4/4/0/2,
  so ptr count 5 is an empty column and the wide
  buffer tail (3 or more ptr) is sealed to the
  0-i64 row: all 10 such exits take no i64.
- The 16 i64-taking exits split exactly even:
  8 travel with a buffer and 8 without. With a
  buffer they stay narrow, at most 2 ptr
  (sa_setitimer, sa_getitimer, sa_thr_cond_wait);
  the 2-i64 exit sa_fs_set_times_ms carries
  exactly 1 ptr and the 3-i64 pair splits
  sa_ioctl at 0 ptr against sa_setitimer at 2.
- The modal cell is 0 i64 by 0 ptr with 61, then
  0/1 at 36 and 0/2 at 27: the three modal cells
  are all in the no-i64 row and cover 124 of 150.
  The largest i64 cell is 1/0 at only 7.

This audit pins the joint so a wide-buffer exit
gaining an i64 parameter, or the even 8/8 split
moving, is a visible host decision rather than a
silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 12 of 28 cells
  occupied, row totals 134/13/1/2, column totals
  69/41/30/4/4/0/2;
- 3-or-more ptr sealed to 0 i64 (10 exits);
  i64 exits split 8 with ptr, 8 without;
- modal cells 0/0 61, 0/1 36, 0/2 27; largest
  i64 cell 1/0 at 7; 2-ptr i64 trio exact;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i64_count_ptr_count_joint_contract_audit.py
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
         ptypes(params).count("ptr"))
        for name, params, _ret in decls]
joint = collections.Counter((i, p) for _n, i, p in rows)

check("12 of 28 cells occupied",
      len(joint) == 12, str(sorted(joint.items())))
check("i64 row totals 134/13/1/2",
      [sum(v for (i, _p), v in joint.items() if i == k)
       for k in range(4)] == [134, 13, 1, 2])
check("ptr column totals 69/41/30/4/4/0/2",
      [sum(v for (_i, p), v in joint.items() if p == k)
       for k in range(7)] == [69, 41, 30, 4, 4, 0, 2])
check("full joint table exact",
      dict(joint) == {(0, 0): 61, (0, 1): 36, (0, 2): 27,
                      (0, 3): 4, (0, 4): 4, (0, 6): 2,
                      (1, 0): 7, (1, 1): 4, (1, 2): 2,
                      (2, 1): 1, (3, 0): 1, (3, 2): 1},
      str(sorted(joint.items())))
check("3-or-more ptr sealed to 0 i64, 10 exits",
      all(i == 0 for _n, i, p in rows if p >= 3)
      and sum(1 for _n, _i, p in rows if p >= 3) == 10)
check("i64 exits split 8 with ptr, 8 without",
      sum(1 for _n, i, p in rows if i >= 1 and p >= 1) == 8
      and sum(1 for _n, i, p in rows if i >= 1 and p == 0) == 8)
check("2-ptr i64 trio exact, none wider",
      sorted(n for n, i, p in rows if i >= 1 and p == 2)
      == ["sa_getitimer", "sa_setitimer", "sa_thr_cond_wait"]
      and max(p for _n, i, p in rows if i >= 1) == 2)
check("2-or-more i64 tail exact shapes",
      sorted((n, i, p) for n, i, p in rows if i >= 2)
      == [("sa_fs_set_times_ms", 2, 1),
          ("sa_ioctl", 3, 0), ("sa_setitimer", 3, 2)])
check("modal cells 0/0 61, 0/1 36, 0/2 27",
      joint.most_common(3) == [((0, 0), 61), ((0, 1), 36),
                               ((0, 2), 27)],
      str(joint.most_common(3)))
check("largest i64 cell 1/0 at 7",
      max((v, k) for k, v in joint.items() if k[0] >= 1)
      == (7, (1, 0)))
check("neither lane 61, ptr-only 73",
      sum(1 for _n, i, p in rows if i == 0 and p == 0) == 61
      and sum(1 for _n, i, p in rows if i == 0 and p >= 1) == 73)

check("README index lists i64-count ptr-count joint audit",
      "scripts/i64_count_ptr_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs i64-count ptr-count joint audit",
      "python3 scripts/i64_count_ptr_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
