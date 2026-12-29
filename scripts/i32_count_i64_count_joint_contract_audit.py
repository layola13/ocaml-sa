#!/usr/bin/env python3
"""Audit: extern i32-count by i64-count joint.

The i32 lane is crossed with return type, ptr and
u64 count, and the i64 lane with ptr, u64, f64 and
return, but the fd/flag lane and the status/handle
lane never have been crossed with each other. A host
marshalling both wants to know whether they travel
together:

- 9 of the 16 joint cells (i32 counts 0..3 by i64
  counts 0..3) are occupied. Row totals are
  124/18/7/1 and column totals 134/13/1/2.
- The lanes travel together on only 4 exits against
  22 i32-only and 12 i64-only, with 112 taking
  neither. The 4 are sa_fd_read and sa_fd_write at
  1 by 1, and sa_fcntl and sa_unix_lockf at 2 by 1;
  no exit carries 2 or more i64 beside an i32.
- The wide-i64 exits (3 at 2 or more) all sit in
  the no-i32 row, and the 2-or-more i32 tail
  (8 exits) carries an i64 only twice, the 3-i32
  row being sa_dup2 alone.
- The modal cell is 0/0 with 112 of 150, ahead of
  1/0 at 16 and 0/1 at 9; the top cell alone covers
  just under three quarters of the surface.

This audit pins the joint so a first wide-i64 exit
also taking i32s, or a fifth co-travelling exit, is
a visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 9 of 16 cells
  occupied, row totals 124/18/7/1, column totals
  134/13/1/2;
- full joint table exact; both lanes 4, i32-only
  22, i64-only 12, neither 112;
- co-travelling exits named, 2-or-more i64 beside
  i32 exactly none;
- 2-or-more i32 tail named, i64-bearing two of
  eight, 3-i32 row exactly sa_dup2;
- modal cells 0/0 112, 1/0 16, 0/1 9;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_count_i64_count_joint_contract_audit.py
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
         ptypes(params).count("i64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b) for _n, a, b in rows)

check("9 of 16 cells occupied",
      len(joint) == 9, str(sorted(joint.items())))
check("i32 row totals 124/18/7/1",
      [sum(v for (a, _b), v in joint.items() if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("i64 column totals 134/13/1/2",
      [sum(v for (_a, b), v in joint.items() if b == k)
       for k in range(4)] == [134, 13, 1, 2])
check("full joint table exact",
      dict(joint) == {(0, 0): 112, (0, 1): 9, (0, 2): 1,
                      (0, 3): 2, (1, 0): 16, (1, 1): 2,
                      (2, 0): 5, (2, 1): 2, (3, 0): 1},
      str(sorted(joint.items())))
check("both 4, i32-only 22, i64-only 12, neither 112",
      (sum(1 for _n, a, b in rows if a and b),
       sum(1 for _n, a, b in rows if a and not b),
       sum(1 for _n, a, b in rows if b and not a),
       sum(1 for _n, a, b in rows if not a and not b))
      == (4, 22, 12, 112))
check("co-travelling exits exact, two at 1 by 1 two at 2 by 1",
      sorted((n, a, b) for n, a, b in rows if a and b)
      == [("sa_fcntl", 2, 1), ("sa_fd_read", 1, 1),
          ("sa_fd_write", 1, 1), ("sa_unix_lockf", 2, 1)])
check("2-or-more i64 beside i32 exactly none",
      [(n, a, b) for n, a, b in rows if b >= 2 and a] == [])
check("2-or-more i32 tail exact, i64-bearing two of eight",
      sorted((n, a, b) for n, a, b in rows if a >= 2)
      == [("sa_dup2", 3, 0), ("sa_fchmod", 2, 0),
          ("sa_fcntl", 2, 1),
          ("sa_std_net_socket_setsockopt_int", 2, 0),
          ("sa_unix_kill", 2, 0), ("sa_unix_lockf", 2, 1),
          ("sa_unix_setpgid", 2, 0),
          ("sa_unix_waitpid", 2, 0)])
check("3-i32 row exactly sa_dup2",
      [n for n, a, _b in rows if a == 3] == ["sa_dup2"])
check("modal cells 0/0 112, 1/0 16, 0/1 9",
      joint.most_common(3)
      == [((0, 0), 112), ((1, 0), 16), ((0, 1), 9)],
      str(joint.most_common(3)))

check("README index lists i32-count i64-count joint audit",
      "scripts/i32_count_i64_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32-count i64-count joint audit",
      "python3 scripts/i32_count_i64_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
