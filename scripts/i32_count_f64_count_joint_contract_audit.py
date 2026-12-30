#!/usr/bin/env python3
"""Audit: extern i32-count by f64-count joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise except for one pair: the
fd/flag i32 lane against the float f64 lane. This
audit closes the pairwise set. A host marshalling
both wants to know whether they travel together:

- 6 of the 12 joint cells (i32 counts 0..3 by f64
  counts 0..2) are occupied. Row totals are
  124/18/7/1 and column totals 130/18/2.
- The lanes never travel together: both-lane exits
  are exactly none, against 26 i32-only and 20
  f64-only, with 104 taking neither. The f64 lane
  is exactly the sa_math family (18 unary plus
  atan2 and hypot binary, pure f64 in and out),
  all in the no-i32 row.
- The 2-or-more i32 tail (8 exits) carries no f64
  at all, and the 3-i32 row is sa_dup2 alone; the
  2-f64 column is atan2 and hypot alone.
- The modal cell is 0/0 with 104 of 150, ahead of
  0/1 and 1/0 tied at 18; the top cell alone covers
  just over two thirds of the surface.

This audit pins the joint so a first exit mixing
the fd/flag lane with the float lane is a visible
host decision rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 6 of 12 cells
  occupied, row totals 124/18/7/1, column totals
  130/18/2;
- full joint table exact; both lanes 0, i32-only
  26, f64-only 20, neither 104;
- f64-bearing exits exactly the 20 sa_math exits,
  2-f64 column exactly atan2 and hypot;
- 2-or-more i32 tail named, f64-bearing none of
  eight, 3-i32 row exactly sa_dup2;
- modal cells 0/0 104, 0/1 18, 1/0 18;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_count_f64_count_joint_contract_audit.py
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
         ptypes(params).count("f64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b) for _n, a, b in rows)

check("6 of 12 cells occupied",
      len(joint) == 6, str(sorted(joint.items())))
check("i32 row totals 124/18/7/1",
      [sum(v for (a, _b), v in joint.items() if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("f64 column totals 130/18/2",
      [sum(v for (_a, b), v in joint.items() if b == k)
       for k in range(3)] == [130, 18, 2])
check("full joint table exact",
      dict(joint) == {(0, 0): 104, (0, 1): 18, (0, 2): 2,
                      (1, 0): 18, (2, 0): 7, (3, 0): 1},
      str(sorted(joint.items())))
check("both 0, i32-only 26, f64-only 20, neither 104",
      (sum(1 for _n, a, b in rows if a and b),
       sum(1 for _n, a, b in rows if a and not b),
       sum(1 for _n, a, b in rows if b and not a),
       sum(1 for _n, a, b in rows if not a and not b))
      == (0, 26, 20, 104))
check("co-travelling exits exactly none",
      [(n, a, b) for n, a, b in rows if a and b] == [])
check("f64-bearing exits exactly the 20 sa_math exits",
      sorted(n for n, _a, b in rows if b)
      == ["sa_math_acos", "sa_math_asin", "sa_math_atan",
          "sa_math_atan2", "sa_math_ceil", "sa_math_cos",
          "sa_math_cosh", "sa_math_exp", "sa_math_expm1",
          "sa_math_floor", "sa_math_hypot", "sa_math_log",
          "sa_math_log10", "sa_math_log1p", "sa_math_log2",
          "sa_math_sin", "sa_math_sinh", "sa_math_sqrt",
          "sa_math_tan", "sa_math_tanh"])
check("2-f64 column exactly atan2 and hypot",
      sorted(n for n, _a, b in rows if b == 2)
      == ["sa_math_atan2", "sa_math_hypot"])
check("2-or-more i32 tail exact, f64-bearing none of eight",
      sorted((n, a, b) for n, a, b in rows if a >= 2)
      == [("sa_dup2", 3, 0), ("sa_fchmod", 2, 0),
          ("sa_fcntl", 2, 0),
          ("sa_std_net_socket_setsockopt_int", 2, 0),
          ("sa_unix_kill", 2, 0), ("sa_unix_lockf", 2, 0),
          ("sa_unix_setpgid", 2, 0),
          ("sa_unix_waitpid", 2, 0)])
check("3-i32 row exactly sa_dup2",
      [n for n, a, _b in rows if a == 3] == ["sa_dup2"])
check("modal cells 0/0 104, 1/0 18, 0/1 18",
      joint.most_common(3)
      == [((0, 0), 104), ((1, 0), 18), ((0, 1), 18)],
      str(joint.most_common(3)))

check("README index lists i32-count f64-count joint audit",
      "scripts/i32_count_f64_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32-count f64-count joint audit",
      "python3 scripts/i32_count_f64_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
