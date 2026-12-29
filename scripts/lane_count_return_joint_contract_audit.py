#!/usr/bin/env python3
"""Audit: extern lane-count by return-type joint.

The three-lane joint pins how many of the f64, u64 and
ptr parameter lanes one exit uses, but not what comes
back. A host marshalling both directions wants the lane
count crossed with the return type:

- 9 of the 16 joint cells (4 lane counts 0/1/2/3 by 4
  return types i32/i64/f64/u64) are occupied. The whole
  3-lane row is empty, since no exit uses all three
  lanes, and the modal cell is 2 lanes returning i64
  at 48, then 1 lane returning i64 at 22.
- f64 returns are sealed to exactly 1 lane: all 20 are
  the pure sa_math scalars, and no 0-lane or 2-lane
  exit returns f64. Float comes back only where float
  went in alone.
- u64 returns are the rarest shape on the surface:
  exactly 2 exits, sa_thr_tls_get at 0 lanes and
  sa_modstate_get_u64 at 1 lane, and no 2-lane exit
  returns u64 either. Two-lane exits (all u64+ptr)
  return only i32 (16) or i64 (48), so the wide
  buffer exits answer with a status or a count, never
  a float or a raw u64.
- Return totals are i64 87, i32 41, f64 20, u64 2;
  i64 is the modal return at every lane count that
  exists (17 of 30, 22 of 56, 48 of 64).

This audit pins the joint so a float or raw-u64 return
appearing on a wide buffer exit, or any 3-lane exit,
is a visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 9 of 16 cells;
- lane rows 30/56/64/0, return totals 41/87/20/2;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/lane_count_return_joint_contract_audit.py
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


joint = collections.Counter()
names = {}
for name, params, ret in decls:
    types = ptypes(params)
    lanes = sum(1 for lane in ("f64", "u64", "ptr")
                if lane in types)
    joint[(lanes, ret)] += 1
    names.setdefault((lanes, ret), []).append(name)

check("9 of 16 joint cells occupied", len(joint) == 9,
      str(len(joint)))
check("joint table pinned exact",
      dict(joint) == {
          (0, "i32"): 12, (0, "i64"): 17, (0, "u64"): 1,
          (1, "f64"): 20, (1, "i32"): 13, (1, "i64"): 22,
          (1, "u64"): 1, (2, "i32"): 16, (2, "i64"): 48},
      str(sorted(joint.items())))
check("lane rows are 30/56/64/0 for 0/1/2/3 lanes",
      [sum(v for (lanes, _r), v in joint.items() if lanes == i)
       for i in (0, 1, 2, 3)] == [30, 56, 64, 0])
check("return totals are i32 41, i64 87, f64 20, u64 2",
      [sum(v for (_l, r), v in joint.items() if r == t)
       for t in ("i32", "i64", "f64", "u64")] == [41, 87, 20, 2])
check("f64 returns sealed to 1 lane, all sa_math",
      joint[(1, "f64")] == 20
      and joint[(0, "f64")] == 0 and joint[(2, "f64")] == 0
      and all(n.startswith("sa_math_")
              for n in names[(1, "f64")]))
check("u64 returns are exactly tls_get and modstate_get_u64",
      names[(0, "u64")] == ["sa_thr_tls_get"]
      and names[(1, "u64")] == ["sa_modstate_get_u64"]
      and joint[(2, "u64")] == 0)
check("2-lane exits return only i32 16 or i64 48",
      joint[(2, "i32")] + joint[(2, "i64")] == 64)
check("modal cells are 2-lane i64 48 then 1-lane i64 22",
      joint.most_common(2) == [((2, "i64"), 48),
                               ((1, "i64"), 22)],
      str(joint.most_common(3)))
check("i64 is modal return at every existing lane count",
      all(joint[(lanes, "i64")] == max(
          joint[(lanes, r)] for r in ("i32", "i64", "f64", "u64"))
          for lanes in (0, 1, 2)))

check("README index lists lane-count return joint audit",
      "scripts/lane_count_return_joint_contract_audit.py"
      in readme)
check("ci.yml runs lane-count return joint audit",
      "python3 scripts/lane_count_return_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
