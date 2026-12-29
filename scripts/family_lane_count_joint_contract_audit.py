#!/usr/bin/env python3
"""Audit: extern family by lane-count joint.

Family is crossed with arity and with return type
elsewhere, and lane count with arity and return, but
not family with lane count. A host registering exits
family by family wants to know whether a family name
predicts how many of the f64, u64 and ptr parameter
lanes its exits use:

- 53 of the 156 joint cells (39 families by 4 lane
  counts 0/1/2/3) are occupied; the 3-lane column is
  empty everywhere, since no exit uses all three
  lanes. Lane totals stay 30/56/64/0, spread over
  15/18/20/0 families.
- 28 families are mono-lane, covering 59 of 150
  exits, but 22 of them are singletons. The multi-
  exit mono families are math (20 at 1 lane, the
  whole f64 lane), std_fs (7 at 2 lanes), signal
  (4 at 0), aes and ecdsa (2 at 2) and modstate
  (2 at 1). So family predicts lane count well only
  where the family is math or std_fs; the bulk --
  std_net 15, fs 14, pty 11 -- all split 1/2 lanes
  with the 2-lane cell modal (12, 10 and 7).
- Only term, thr and unix span 3 lane counts, each
  0/1/2, and unix is the mirror of the surface:
  7 of its 9 exits are 0-lane while 2-lane is the
  global mode. env and std_process skip 1 lane
  entirely (0/2 splits of 2/4 and 4/4), so a family
  can jump from scalar-free to buffer exits with
  nothing between.
- 11 families are purely 2-lane (19 exits, std_fs
  carrying 7); the modal cells overall are math at
  1 lane with 20, std_net at 2 with 12 and fs at
  2 with 10.

This audit pins the joint so a family gaining a new
lane count, or a 3-lane exit appearing at all, is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 families,
  53 of 156 cells occupied;
- 28 mono-lane families covering 59 exits, 22 of
  them singletons, multi-exit mono exact;
- term/thr/unix alone span 3 lane counts; env and
  std_process skip 1 lane;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/family_lane_count_joint_contract_audit.py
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


def fam(n):
    parts = n.split("_")
    return "std_" + parts[2] if n.startswith("sa_std_") else parts[1]


def ptypes(params):
    if not params.strip():
        return []
    return [t.rsplit(":", 1)[-1].strip() for t in params.split(",")]


tab = {}
for name, params, _ret in decls:
    types = ptypes(params)
    lanes = sum(1 for lane in ("f64", "u64", "ptr")
                if lane in types)
    tab.setdefault(fam(name), collections.Counter())[lanes] += 1
joint = {f: dict(c) for f, c in tab.items()}

check("39 families, 53 of 156 cells occupied, no 3-lane exit",
      len(joint) == 39
      and sum(len(v) for v in joint.values()) == 53
      and all(3 not in v for v in joint.values()),
      str(sorted(joint.items())))
check("lane totals 30/56/64/0 over 15/18/20/0 families",
      [sum(v.get(i, 0) for v in joint.values())
       for i in range(4)] == [30, 56, 64, 0]
      and [sum(1 for v in joint.values() if i in v)
           for i in range(4)] == [15, 18, 20, 0])
mono = [f for f, v in joint.items() if len(v) == 1]
check("28 mono-lane families covering 59 exits",
      len(mono) == 28
      and sum(sum(joint[f].values()) for f in mono) == 59)
check("22 mono families are singletons; multi-exit mono exact",
      sum(1 for f in mono if sum(joint[f].values()) == 1) == 22
      and {f: joint[f] for f in mono if sum(joint[f].values()) > 1}
      == {"aes": {2: 2}, "ecdsa": {2: 2}, "math": {1: 20},
          "modstate": {1: 2}, "signal": {0: 4},
          "std_fs": {2: 7}})
check("term, thr, unix alone span 3 lane counts, tables exact",
      sorted(f for f, v in joint.items() if len(v) == 3)
      == ["term", "thr", "unix"]
      and joint["term"] == {0: 1, 1: 4, 2: 4}
      and joint["thr"] == {0: 1, 1: 7, 2: 2}
      and joint["unix"] == {0: 7, 1: 1, 2: 1})
check("env and std_process skip 1 lane entirely",
      joint["env"] == {0: 2, 2: 4}
      and joint["std_process"] == {0: 4, 2: 4}
      and sorted(f for f, v in joint.items()
                 if 0 in v and 2 in v and 1 not in v)
      == ["env", "std_process"])
check("bulk families split 1/2 lanes, 2-lane cell modal",
      joint["std_net"] == {1: 3, 2: 12}
      and joint["fs"] == {1: 4, 2: 10}
      and joint["pty"] == {1: 4, 2: 7})
check("11 purely 2-lane families covering 19 exits",
      sorted(f for f, v in joint.items() if set(v) == {2})
      == ["access", "aes", "chmod", "crypto", "ecdsa", "io",
          "lstat", "md5", "sigprocmask", "stat", "std_fs"]
      and sum(joint[f][2] for f, v in joint.items()
              if set(v) == {2}) == 19)
cells = collections.Counter(
    {(f, lanes): c for f, v in joint.items()
     for lanes, c in v.items()})
check("modal cells math/1 20, std_net/2 12, fs/2 10",
      cells.most_common(3) == [(("math", 1), 20),
                               (("std_net", 2), 12),
                               (("fs", 2), 10)],
      str(cells.most_common(3)))

check("README index lists family lane-count joint audit",
      "scripts/family_lane_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs family lane-count joint audit",
      "python3 scripts/family_lane_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
