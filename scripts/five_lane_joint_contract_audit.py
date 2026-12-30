#!/usr/bin/env python3
"""Audit: extern five-lane joint (i32/i64/u64/f64/ptr).

All ten three-lane joints of the five parameter lanes
are pinned. This audit crosses all five at once, the
full parameter-count shape a wasm host marshals:

- 39 of the 1680 joint cells (i32 0..3 by i64 0..3
  by u64 0..4 by f64 0..2 by ptr 0..6) are occupied.
  Lane totals are i32 124/18/7/1, i64 134/13/1/2,
  u64 67/61/16/4/2, f64 130/18/2 and
  ptr 69/41/30/4/4/0/2.
- Only 14 of the 32 presence patterns occur. The
  modal pattern is u64+ptr at 54 of 150, then
  f64-only 20, u64-only 17 and none 14. f64 never
  travels with any other lane; no exit uses more
  than three lanes at once.
- The modal cell is 0/0/1/0/1 with 20 of 150,
  ahead of 0/0/0/1/0 at 18 and 0/0/1/0/2 at 15:
  one handle plus one buffer dominates.
- Distinct parameter type sequences number 56,
  and 69 with the return lane included; returns
  split i64 87, i32 41, f64 20, u64 2.

This audit pins the joint so a new full shape --
a float riding with anything, a fourth lane on
one exit, a new count cell -- is a visible host
decision rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 of 1680
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact
  at 14, f64 with any other lane exactly zero;
- modal cells 0/0/1/0/1 20, 0/0/0/1/0 18,
  0/0/1/0/2 15; distinct sequences 56 / 69;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/five_lane_joint_contract_audit.py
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


LANES = ["i32", "i64", "u64", "f64", "ptr"]
rows = [(name, tuple(ptypes(params).count(lane) for lane in LANES), ret)
        for name, params, ret in decls]
joint = collections.Counter(key for _n, key, _r in rows)

check("39 of 1680 cells occupied",
      len(joint) == 39, str(sorted(joint.items())))
for idx, (lane, totals) in enumerate([
        ("i32", [124, 18, 7, 1]),
        ("i64", [134, 13, 1, 2]),
        ("u64", [67, 61, 16, 4, 2]),
        ("f64", [130, 18, 2]),
        ("ptr", [69, 41, 30, 4, 4, 0, 2])]):
    check("%s lane totals %s" % (lane, "/".join(map(str, totals))),
          [sum(1 for _n, key, _r in rows if key[idx] == k)
           for k in range(len(totals))] == totals)
check("full joint table exact",
      dict(joint) == {
          (0, 0, 0, 0, 0): 14, (0, 0, 0, 0, 1): 5,
          (0, 0, 0, 0, 2): 1, (0, 0, 0, 0, 3): 1,
          (0, 0, 0, 1, 0): 18, (0, 0, 0, 2, 0): 2,
          (0, 0, 1, 0, 0): 14, (0, 0, 1, 0, 1): 20,
          (0, 0, 1, 0, 2): 15, (0, 0, 1, 0, 3): 1,
          (0, 0, 1, 0, 4): 2, (0, 0, 2, 0, 0): 2,
          (0, 0, 2, 0, 1): 1, (0, 0, 2, 0, 2): 10,
          (0, 0, 2, 0, 3): 1, (0, 0, 3, 0, 0): 1,
          (0, 0, 3, 0, 3): 1, (0, 0, 3, 0, 4): 1,
          (0, 0, 4, 0, 6): 2, (0, 1, 0, 0, 0): 5,
          (0, 1, 0, 0, 1): 1, (0, 1, 0, 0, 2): 2,
          (0, 1, 1, 0, 1): 1, (0, 2, 1, 0, 1): 1,
          (0, 3, 0, 0, 0): 1, (0, 3, 0, 0, 2): 1,
          (1, 0, 0, 0, 0): 4, (1, 0, 0, 0, 1): 3,
          (1, 0, 1, 0, 0): 1, (1, 0, 1, 0, 1): 5,
          (1, 0, 2, 0, 1): 1, (1, 0, 2, 0, 2): 1,
          (1, 0, 3, 0, 4): 1, (1, 1, 0, 0, 1): 2,
          (2, 0, 0, 0, 0): 3, (2, 0, 0, 0, 1): 1,
          (2, 0, 1, 0, 0): 1, (2, 1, 0, 0, 0): 2,
          (3, 0, 0, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns fourteen exact",
      collections.Counter(tuple(v > 0 for v in key)
                          for _n, key, _r in rows)
      == {(False, False, True, False, True): 54,
          (False, False, False, True, False): 20,
          (False, False, True, False, False): 17,
          (False, False, False, False, False): 14,
          (True, False, False, False, False): 8,
          (True, False, True, False, True): 8,
          (False, False, False, False, True): 7,
          (False, True, False, False, False): 6,
          (True, False, False, False, True): 4,
          (False, True, False, False, True): 4,
          (True, True, False, False, True): 2,
          (False, True, True, False, True): 2,
          (True, False, True, False, False): 2,
          (True, True, False, False, False): 2})
check("f64 never travels with any other lane",
      not [n for n, key, _r in rows
           if key[3] and any(key[i] for i in (0, 1, 2, 4))])
check("no exit uses more than three lanes",
      max(sum(1 for v in key if v) for _n, key, _r in rows) == 3)
check("modal cells 0/0/1/0/1 20, 0/0/0/1/0 18, 0/0/1/0/2 15",
      joint.most_common(3)
      == [((0, 0, 1, 0, 1), 20), ((0, 0, 0, 1, 0), 18),
          ((0, 0, 1, 0, 2), 15)],
      str(joint.most_common(3)))
check("distinct param sequences 56, with return 69",
      len(set(tuple(ptypes(p)) for _n, p, _r in decls)) == 56
      and len(set((tuple(ptypes(p)), r)
                  for _n, p, r in decls)) == 69)
check("return split i64 87 i32 41 f64 20 u64 2",
      collections.Counter(r for _n, _k, r in rows)
      == {"i64": 87, "i32": 41, "f64": 20, "u64": 2})

check("README index lists five-lane joint audit",
      "scripts/five_lane_joint_contract_audit.py" in readme)
check("ci.yml runs five-lane joint audit",
      "python3 scripts/five_lane_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
