#!/usr/bin/env python3
"""Audit: extern f64 by u64 by ptr three-lane joint.

The three pairwise joints each cross two of the f64,
u64 and ptr parameter lanes, but no census crosses all
three at once. A host deciding how many marshalling
lanes one exit can demand wants the triple joint:

- 19 of the 105 joint cells (3 f64 tiers 0/1/2 by 5 u64
  tiers 0/1/2/3/4 by 7 ptr tiers 0/1/2/3/4/5/6) are
  occupied, and no exit uses all three lanes: the
  lane-count distribution is 30 exits on no lane, 56 on
  exactly one lane and 64 on exactly two, three-lane
  count exactly 0.
- The only lane pair that ever travels together is
  u64+ptr, all 64 two-lane exits. The 20 f64 exits are
  pure single-lane sa_math scalars, so float marshalling
  never shares an exit with anything.
- Ptr tier 5 is empty: ptr counts jump from 4 (the
  ecdsa verify pair and the spawn/pty pair) straight to
  6, only the aes-gcm pair, which is also the widest
  exit overall at 4 u64 plus 6 ptr.
- Lane totals are 22 f64 against 113 u64 against 141
  ptr occurrences; the modal cell is no-lane at 30,
  then 1 u64 plus 1 ptr at 27.

This audit pins the triple joint so an exit that grows
a third lane, or a float exit that stops travelling
alone, is a visible host decision rather than a silent
shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 19 of 105 cells;
- lane counts 30/56/64/0 for 0/1/2/3 lanes;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/f64_u64_ptr_three_lane_joint_contract_audit.py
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
for name, params, _ret in decls:
    types = ptypes(params)
    key = (types.count("f64"), types.count("u64"),
           types.count("ptr"))
    joint[key] += 1
    names.setdefault(key, []).append(name)

check("19 of 105 joint cells occupied", len(joint) == 19,
      str(len(joint)))
check("joint table pinned exact",
      dict(joint) == {
          (0, 0, 0): 30, (0, 0, 1): 12, (0, 0, 2): 4,
          (0, 0, 3): 1, (0, 1, 0): 16, (0, 1, 1): 27,
          (0, 1, 2): 15, (0, 1, 3): 1, (0, 1, 4): 2,
          (0, 2, 0): 2, (0, 2, 1): 2, (0, 2, 2): 11,
          (0, 2, 3): 1, (0, 3, 0): 1, (0, 3, 3): 1,
          (0, 3, 4): 2, (0, 4, 6): 2, (1, 0, 0): 18,
          (2, 0, 0): 2},
      str(sorted(joint.items())))

lanes = collections.Counter()
for key, v in joint.items():
    lanes[sum(1 for x in key if x > 0)] += v
check("lane counts 30/56/64/0 for 0/1/2/3 lanes",
      [lanes[i] for i in (0, 1, 2, 3)] == [30, 56, 64, 0],
      str(sorted(lanes.items())))
check("no exit uses all three lanes",
      sum(v for (a, b, c), v in joint.items()
          if a > 0 and b > 0 and c > 0) == 0)
check("only travelling pair is u64+ptr, all 64 two-lane exits",
      sum(v for (a, b, c), v in joint.items()
          if a == 0 and b > 0 and c > 0) == 64)
check("all 20 f64 exits travel alone as pure scalars",
      joint[(1, 0, 0)] + joint[(2, 0, 0)] == 20
      and all(n.startswith("sa_math_")
              for n in names[(1, 0, 0)] + names[(2, 0, 0)]))
check("ptr tier 5 empty, widest ptr cell is aes-gcm at 6",
      all(c != 5 for (_a, _b, c) in joint)
      and sorted(names[(0, 4, 6)])
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"])
check("modal cells are no-lane 30 then 1u64+1ptr 27",
      joint.most_common(2) == [((0, 0, 0), 30),
                               ((0, 1, 1), 27)],
      str(joint.most_common(3)))
check("lane totals are 22 f64, 113 u64, 141 ptr occurrences",
      sum(a * v for (a, _b, _c), v in joint.items()) == 22
      and sum(b * v for (_a, b, _c), v in joint.items()) == 113
      and sum(c * v for (_a, _b, c), v in joint.items()) == 141)

check("README index lists three-lane joint audit",
      "scripts/f64_u64_ptr_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs three-lane joint audit",
      "python3 scripts/f64_u64_ptr_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
