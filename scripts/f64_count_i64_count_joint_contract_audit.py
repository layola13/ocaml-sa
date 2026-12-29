#!/usr/bin/env python3
"""Audit: extern f64-count by i64-count joint.

The f64 count is crossed with ptr count, u64 count
and return type, and the i64 count with ptr, u64
and return, but the float lane and the signed
64-bit lane have never been crossed with each
other. A host marshalling floats and signed words
wants to know whether they ever share an exit:

- 6 of the 12 joint cells (f64 counts 0..2 by i64
  counts 0..3) are occupied, and the two lanes are
  completely disjoint: no exit takes both. Row
  totals are 130/18/2 and column totals
  134/13/1/2, so every f64 exit sits in the 0-i64
  column and every i64 exit in the 0-f64 row.
- The 20 f64 exits are exactly the sa_math family:
  18 unary functions at 1/0 and the two binary
  ones, sa_math_atan2 and sa_math_hypot, at 2/0,
  all answering f64 and taking nothing else. The
  16 i64 exits answer i64 and the 2-or-more tail
  is sa_fs_set_times_ms at 0/2 plus sa_setitimer
  and sa_ioctl at 0/3.
- The modal cell is 0/0 with 114 of 150: three
  quarters of the surface takes neither lane. The
  next cells are 1/0 at 18 and 0/1 at 13.

This audit pins the joint so a first exit mixing
the float and signed lanes, or a non-math f64
parameter, is a visible host decision rather than
a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 6 of 12 cells
  occupied, row totals 130/18/2, column totals
  134/13/1/2;
- lanes disjoint: both on 0 exits, f64-only 20,
  i64-only 16, neither 114;
- f64 exits exactly the 20 sa_math names, all
  f64-only parameters answering f64; 2-f64 pair
  named; 2-or-more i64 tail named;
- modal cells 0/0 114, 1/0 18, 0/1 13;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/f64_count_i64_count_joint_contract_audit.py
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


rows = [(name, ptypes(params).count("f64"),
         ptypes(params).count("i64"))
        for name, params, _ret in decls]
joint = collections.Counter((f, i) for _n, f, i in rows)

check("6 of 12 cells occupied",
      len(joint) == 6, str(sorted(joint.items())))
check("f64 row totals 130/18/2",
      [sum(v for (f, _i), v in joint.items() if f == k)
       for k in range(3)] == [130, 18, 2])
check("i64 column totals 134/13/1/2",
      [sum(v for (_f, i), v in joint.items() if i == k)
       for k in range(4)] == [134, 13, 1, 2])
check("full joint table exact",
      dict(joint) == {(0, 0): 114, (0, 1): 13, (0, 2): 1,
                      (0, 3): 2, (1, 0): 18, (2, 0): 2},
      str(sorted(joint.items())))
check("lanes disjoint, both on 0 exits",
      not [n for n, f, i in rows if f >= 1 and i >= 1])
check("f64-only 20, i64-only 16, neither 114",
      sum(1 for _n, f, i in rows if f >= 1 and i == 0) == 20
      and sum(1 for _n, f, i in rows if f == 0 and i >= 1) == 16
      and sum(1 for _n, f, i in rows if f == 0 and i == 0) == 114)
check("f64 exits exactly the sa_math family, pure f64 to f64",
      sorted(n for n, f, _i in rows if f >= 1)
      == sorted(n for n, _p, _r in decls
                if n.startswith("sa_math_"))
      and all(set(ptypes(p)) == {"f64"} and r == "f64"
              for _n, p, r in decls if "f64" in ptypes(p)))
check("2-f64 pair exact",
      sorted(n for n, f, _i in rows if f == 2)
      == ["sa_math_atan2", "sa_math_hypot"])
check("2-or-more i64 tail exact shapes",
      sorted((n, f, i) for n, f, i in rows if i >= 2)
      == [("sa_fs_set_times_ms", 0, 2),
          ("sa_ioctl", 0, 3), ("sa_setitimer", 0, 3)])
check("modal cells 0/0 114, 1/0 18, 0/1 13",
      joint.most_common(3)
      == [((0, 0), 114), ((1, 0), 18), ((0, 1), 13)],
      str(joint.most_common(3)))

check("README index lists f64-count i64-count joint audit",
      "scripts/f64_count_i64_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs f64-count i64-count joint audit",
      "python3 scripts/f64_count_i64_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
