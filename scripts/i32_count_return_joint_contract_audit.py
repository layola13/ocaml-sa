#!/usr/bin/env python3
"""Audit: extern i32-count by return-type joint.

The ptr, u64, i64 and f64 counts are each crossed
with return type, but the i32 lane (35 parameters,
the fd/flag lane) never has been. A host marshalling
small signed words wants to know what an exit taking
them answers:

- 9 of the 16 joint cells (i32 counts 0..3 by the
  four return types) are occupied. Row totals are
  124/18/7/1, so only 26 of 150 exits take an i32
  at all, and the 3-i32 row is sa_dup2 alone.
- Exits taking i32 answer only i32 (15) or i64
  (11): every f64 return (20) and both u64 returns
  sit in the 0-i32 row. The 2-or-more tail (8
  exits) answers i32 seven times, the exception
  being sa_std_net_socket_setsockopt_int at i64.
- The modal cell is 0/i64 with 76 of 150, just
  over half the surface; next are 0/i32 at 26 and
  0/f64 at 20, so the whole top three sits in the
  no-i32 row.

This audit pins the joint so a first i32-taking
exit answering f64 or u64, or a second 3-i32 exit,
is a visible host decision rather than a silent
shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 9 of 16 cells
  occupied, row totals 124/18/7/1, return totals
  i32 41, i64 87, f64 20, u64 2;
- full joint table exact; i32-taking exits answer
  only i32/i64 (15/11), f64 and u64 returns sealed
  to the 0-i32 row;
- 2-or-more i32 tail named (8 exits, 7 answering
  i32), 3-i32 row exactly sa_dup2;
- modal cells 0/i64 76, 0/i32 26, 0/f64 20;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_count_return_joint_contract_audit.py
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


rows = [(name, ptypes(params).count("i32"), ret)
        for name, params, ret in decls]
joint = collections.Counter((c, r) for _n, c, r in rows)

check("9 of 16 cells occupied",
      len(joint) == 9, str(sorted(joint.items())))
check("i32 row totals 124/18/7/1",
      [sum(v for (c, _r), v in joint.items() if c == k)
       for k in range(4)] == [124, 18, 7, 1])
check("return totals i32 41, i64 87, f64 20, u64 2",
      {r: sum(v for (_c, rr), v in joint.items() if rr == r)
       for r in ("i32", "i64", "f64", "u64")}
      == {"i32": 41, "i64": 87, "f64": 20, "u64": 2})
check("full joint table exact",
      dict(joint) == {(0, "f64"): 20, (0, "i32"): 26,
                      (0, "i64"): 76, (0, "u64"): 2,
                      (1, "i32"): 8, (1, "i64"): 10,
                      (2, "i32"): 6, (2, "i64"): 1,
                      (3, "i32"): 1},
      str(sorted(joint.items())))
check("i32-taking exits answer only i32/i64, 15/11",
      collections.Counter(r for _n, c, r in rows if c >= 1)
      == {"i32": 15, "i64": 11})
check("f64 and u64 returns sealed to 0-i32 row",
      all(c == 0 for _n, c, r in rows if r in ("f64", "u64")))
check("2-or-more i32 tail exact, 7 of 8 answer i32",
      sorted((n, c, r) for n, c, r in rows if c >= 2)
      == [("sa_dup2", 3, "i32"), ("sa_fchmod", 2, "i32"),
          ("sa_fcntl", 2, "i32"), ("sa_std_net_socket_setsockopt_int", 2, "i64"),
          ("sa_unix_kill", 2, "i32"), ("sa_unix_lockf", 2, "i32"),
          ("sa_unix_setpgid", 2, "i32"), ("sa_unix_waitpid", 2, "i32")])
check("3-i32 row exactly sa_dup2",
      [n for n, c, _r in rows if c == 3] == ["sa_dup2"])
check("35 i32 parameters over 26 exits",
      sum(c for _n, c, _r in rows) == 35
      and sum(1 for _n, c, _r in rows if c >= 1) == 26)
check("modal cells 0/i64 76, 0/i32 26, 0/f64 20",
      joint.most_common(3)
      == [((0, "i64"), 76), ((0, "i32"), 26), ((0, "f64"), 20)],
      str(joint.most_common(3)))

check("README index lists i32-count return joint audit",
      "scripts/i32_count_return_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32-count return joint audit",
      "python3 scripts/i32_count_return_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
