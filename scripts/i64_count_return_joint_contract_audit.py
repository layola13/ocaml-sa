#!/usr/bin/env python3
"""Audit: extern i64-count by return-type joint.

The u64 count is crossed with return type, and so
are lane count and ptr count, but not the i64
count. The signed word lane is the rarest wide
lane (21 parameters against 113 u64 and 141 ptr),
so a host marshalling it wants to know whether
taking i64 parameters predicts the answer:

- 8 of the 16 joint cells (i64 counts 0..3 by
  returns i32/i64/f64/u64) are occupied. Count
  totals are 134/13/1/2, so this is overwhelmingly
  a no-i64 surface: only 16 exits take any i64
  parameter at all.
- f64 and u64 returns are sealed to the 0-i64
  row: all 20 f64 and both u64 returns sit there.
  Any exit taking an i64 parameter answers only
  i32 or i64, and the tail is narrower still:
  2 or more i64 parameters (sa_fs_set_times_ms
  at 2, sa_setitimer and sa_ioctl at 3) answer
  i64 without exception.
- The 1-i64 row splits 9 i64 against 4 i32, the
  i32 four being sa_term_restore_set_active,
  sa_thr_cond_wait, sa_unix_lockf and sa_fcntl --
  the status-answering shape. The i64 share rises
  monotonically along the count axis: 75/134 at 0,
  9/13 at 1, then 1/1 and 2/2.
- The modal cell is 0 i64 answering i64 with 75,
  exactly half the whole surface; next are 0/i32
  at 37 and 0/f64 at 20, so the three modal cells
  are all in the no-i64 row and cover 132 of 150.

This audit pins the joint so an f64 or u64 return
appearing on an i64-taking exit, or the wide-i64
tail changing answer, is a visible host decision
rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 8 of 16 cells
  occupied, count totals 134/13/1/2;
- f64 and u64 returns all at 0 i64; tail at 2 or
  more exact three exits answering i64;
- modal cells 0/i64 75, 0/i32 37, 0/f64 20;
  1-i64 i32 four exact;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i64_count_return_joint_contract_audit.py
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


rows = [(name, ptypes(params).count("i64"), ret)
        for name, params, ret in decls]
joint = collections.Counter((c, r) for _n, c, r in rows)

check("8 of 16 cells occupied",
      len(joint) == 8, str(sorted(joint.items())))
check("i64 count totals 134/13/1/2",
      [sum(v for (c, _r), v in joint.items() if c == i)
       for i in range(4)] == [134, 13, 1, 2])
check("full joint table exact",
      dict(joint) == {(0, "f64"): 20, (0, "i32"): 37,
                      (0, "i64"): 75, (0, "u64"): 2,
                      (1, "i32"): 4, (1, "i64"): 9,
                      (2, "i64"): 1, (3, "i64"): 2},
      str(sorted(joint.items())))
check("21 i64 parameters over 16 exits",
      sum(c for _n, c, _r in rows) == 21
      and sum(1 for _n, c, _r in rows if c >= 1) == 16)
check("f64 and u64 returns sealed to 0 i64",
      [joint.get((c, "f64"), 0) for c in range(4)]
      == [20, 0, 0, 0]
      and [joint.get((c, "u64"), 0) for c in range(4)]
      == [2, 0, 0, 0])
check("any i64 parameter answers only i32 or i64",
      all(r in ("i32", "i64") for _n, c, r in rows if c >= 1))
check("2-or-more tail exact three exits answering i64",
      sorted((n, c) for n, c, _r in rows if c >= 2)
      == [("sa_fs_set_times_ms", 2), ("sa_ioctl", 3),
          ("sa_setitimer", 3)]
      and all(r == "i64" for _n, c, r in rows if c >= 2))
check("1-i64 row splits 9 i64 against exact i32 four",
      joint[(1, "i64")] == 9
      and sorted(n for n, c, r in rows if c == 1 and r == "i32")
      == ["sa_fcntl", "sa_term_restore_set_active",
          "sa_thr_cond_wait", "sa_unix_lockf"])
check("modal cells 0/i64 75, 0/i32 37, 0/f64 20",
      joint.most_common(3) == [((0, "i64"), 75),
                               ((0, "i32"), 37),
                               ((0, "f64"), 20)],
      str(joint.most_common(3)))
check("i64 answers rise along count axis 75/9/1/2",
      [joint.get((c, "i64"), 0) for c in range(4)]
      == [75, 9, 1, 2])

check("README index lists i64-count return joint audit",
      "scripts/i64_count_return_joint_contract_audit.py"
      in readme)
check("ci.yml runs i64-count return joint audit",
      "python3 scripts/i64_count_return_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
