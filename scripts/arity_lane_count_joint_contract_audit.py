#!/usr/bin/env python3
"""Audit: extern arity by lane-count joint.

The lane-count by return joint pins how many of the
f64, u64 and ptr parameter lanes one exit uses, but
not how wide the whole signature is. A host sizing a
marshalling frame wants arity crossed with lane count:

- 17 of the 52 joint cells (13 arity values 0..12 by
  4 lane counts 0/1/2/3) are occupied. Arity itself
  skips 7, 8 and 11 entirely, and the whole 3-lane
  column is empty, since no exit uses all three
  lanes. The modal cell is arity 1 at 1 lane with 32,
  then arity 3 at 2 lanes with 19 and arity 2 at
  2 lanes with 17.
- Lane count caps width from below: 0-lane exits
  reach at most arity 3 (30 exits, 14 of them nullary)
  and 1-lane exits at most arity 5, so every exit of
  arity 6 or more -- 7 exits, up to the 12-argument
  sa_std_process_spawn_command_ext -- is a 2-lane
  u64+ptr exit. Wide signatures are always buffer
  signatures; there is no wide pure-scalar exit for a
  host to marshal.
- Conversely 2-lane exits start at arity 2 and own
  every arity from 6 up, while arity 4 and 5 are
  nearly all 2-lane (15 of 16 and 6 of 9). Arity
  totals are 14/41/33/30/16/9/3/0/0/1/2/0/1 for
  arity 0..12; lane totals stay 30/56/64/0.

This audit pins the joint so a wide scalar exit, a
3-lane exit, or an exit at a skipped arity is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 17 of 52 cells;
- arity totals as above, lane totals 30/56/64/0;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/arity_lane_count_joint_contract_audit.py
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
    lanes = sum(1 for lane in ("f64", "u64", "ptr")
                if lane in types)
    joint[(len(types), lanes)] += 1
    names.setdefault((len(types), lanes), []).append(name)

check("17 of 52 joint cells occupied", len(joint) == 17,
      str(len(joint)))
check("joint table pinned exact",
      dict(joint) == {
          (0, 0): 14, (1, 0): 9, (1, 1): 32,
          (2, 0): 3, (2, 1): 13, (2, 2): 17,
          (3, 0): 4, (3, 1): 7, (3, 2): 19,
          (4, 1): 1, (4, 2): 15,
          (5, 1): 3, (5, 2): 6,
          (6, 2): 3, (9, 2): 1, (10, 2): 2, (12, 2): 1},
      str(sorted(joint.items())))
check("arity totals skip 7, 8 and 11",
      [sum(v for (arity, _l), v in joint.items() if arity == i)
       for i in range(13)]
      == [14, 41, 33, 30, 16, 9, 3, 0, 0, 1, 2, 0, 1])
check("lane totals are 30/56/64/0 for 0/1/2/3 lanes",
      [sum(v for (_a, lanes), v in joint.items() if lanes == i)
       for i in (0, 1, 2, 3)] == [30, 56, 64, 0])
check("0-lane exits reach at most arity 3, 14 nullary",
      max(arity for (arity, lanes) in joint if lanes == 0) == 3
      and joint[(0, 0)] == 14)
check("1-lane exits reach at most arity 5",
      max(arity for (arity, lanes) in joint if lanes == 1) == 5)
check("every arity >= 6 exit is 2-lane, 7 exits widest 12",
      sum(v for (arity, lanes), v in joint.items()
          if arity >= 6 and lanes == 2) == 7
      and sum(v for (arity, lanes), v in joint.items()
              if arity >= 6 and lanes != 2) == 0
      and names[(12, 2)] == ["sa_std_process_spawn_command_ext"])
check("2-lane exits start at arity 2 and own arity 4/5 nearly all",
      min(arity for (arity, lanes) in joint if lanes == 2) == 2
      and joint[(4, 2)] == 15 and joint[(5, 2)] == 6)
check("modal cells are (1,1) 32 then (3,2) 19 then (2,2) 17",
      joint.most_common(3) == [((1, 1), 32), ((3, 2), 19),
                               ((2, 2), 17)],
      str(joint.most_common(3)))

check("README index lists arity lane-count joint audit",
      "scripts/arity_lane_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs arity lane-count joint audit",
      "python3 scripts/arity_lane_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
