#!/usr/bin/env python3
"""Audit: extern f64-count by u64-count.

The f64-by-ptr and u64-by-ptr joints cross each scalar
lane against buffers, but no census crosses the two
scalar lanes against each other. A host deciding whether
float exits ever need integer marshalling beside them
wants the joint:

- 7 of the 15 joint cells (3 f64 tiers 0/1/2 by 5 u64
  tiers 0/1/2/3/4) are occupied, and the occupied cells
  form an L: every f64-bearing exit has zero u64, and
  every u64-bearing exit has zero f64. The scalar lanes
  never travel together -- both-lane count is exactly 0,
  so with the f64-by-ptr joint also at zero the float
  lane is sealed against both other lanes.
- All 20 f64 exits are sa_math_* and all return f64:
  18 take a single f64, only atan2 and hypot take two.
  No exit takes three or more f64.
- The 83 u64 exits split 61/16/4/2 over 1/2/3/4 u64,
  the widest being the aes-gcm pair at 4 u64, and the
  remaining 47 take neither scalar lane, 14 of them
  zero-arity.
- Lane totals are 22 f64 occurrences against 113 u64,
  so the integer lane is five times wider than the
  float island it never touches.

This audit pins the joint so a float exit that grows an
integer parameter, or an integer exit that grows a
float, is a visible host decision rather than a silent
shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 7 of 15 joint cells;
- both lanes 0, f64-only 20, u64-only 83, neither 47;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/f64_count_u64_count_joint_contract_audit.py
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
shapes = {}
rets = {}
for name, params, ret in decls:
    types = ptypes(params)
    key = (types.count("f64"), types.count("u64"))
    joint[key] += 1
    names.setdefault(key, []).append(name)
    shapes[name] = types
    rets[name] = ret
f64_tiers = sorted({a for a, _b in joint})
u64_tiers = sorted({b for _a, b in joint})

check("f64 tiers 0/1/2, u64 tiers 0/1/2/3/4, 7 of 15 cells",
      f64_tiers == [0, 1, 2]
      and u64_tiers == [0, 1, 2, 3, 4]
      and len(joint) == 7,
      str((f64_tiers, u64_tiers, len(joint))))
check("joint table pinned exact",
      dict(joint) == {
          (0, 0): 47, (0, 1): 61, (0, 2): 16, (0, 3): 4,
          (0, 4): 2, (1, 0): 18, (2, 0): 2},
      str(sorted(joint.items())))
check("scalar lanes never travel together: both 0",
      sum(v for (a, b), v in joint.items() if a > 0 and b > 0) == 0)
check("f64-only 20, u64-only 83, neither 47",
      sum(v for (a, b), v in joint.items() if a > 0 and b == 0) == 20
      and sum(v for (a, b), v in joint.items() if a == 0 and b > 0) == 83
      and joint[(0, 0)] == 47)
check("modal cell is 1 u64 with 61, then neither lane with 47",
      joint.most_common(2) == [((0, 1), 61), ((0, 0), 47)],
      str(joint.most_common(3)))
check("all 20 f64 exits are sa_math and return f64",
      all(n.startswith("sa_math_") and rets[n] == "f64"
          for n in names[(1, 0)] + names[(2, 0)])
      and len(names[(1, 0)]) + len(names[(2, 0)]) == 20)
check("only atan2 and hypot take two f64, none takes three",
      sorted(names[(2, 0)]) == ["sa_math_atan2", "sa_math_hypot"]
      and 3 not in f64_tiers)
check("single-f64 exits are pure one-parameter scalars",
      all(shapes[n] == ["f64"] for n in names[(1, 0)]))
check("u64 exits split 61/16/4/2 over 1/2/3/4 u64",
      [joint[(0, b)] for b in (1, 2, 3, 4)] == [61, 16, 4, 2])
check("widest u64 cell is aes-gcm pair at 4 u64, zero f64",
      sorted(names[(0, 4)])
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"])
check("neither scalar lane holds 14 zero-arity exits",
      sum(1 for n in names[(0, 0)] if not shapes[n]) == 14)
check("lane totals are 22 f64 against 113 u64 occurrences",
      sum(a * v for (a, _b), v in joint.items()) == 22
      and sum(b * v for (_a, b), v in joint.items()) == 113)

check("README index lists f64-count u64-count joint audit",
      "scripts/f64_count_u64_count_joint_contract_audit.py" in readme)
check("ci.yml runs f64-count u64-count joint audit",
      "python3 scripts/f64_count_u64_count_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
