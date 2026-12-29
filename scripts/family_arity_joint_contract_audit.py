#!/usr/bin/env python3
"""Audit: extern family by arity.

Families and arities are pinned separately elsewhere. A host
registering exits family by family needs the joint: does a
family name predict how many arguments its exits take, or
must arity be read exit by exit?

- 39 families by 10 live arities (0,1,2,3,4,5,6,9,10,12)
  = 390 cells, only 74 occupied. Arity 7, 8 and 11 do not
  exist anywhere.
- 25 families are mono-arity but cover only 28 of 150
  exits: 22 of them are singletons, and the multi-exit
  mono families are aes (2 at arity 10), ecdsa (2 at 5)
  and std_fd (2 at 2). Unlike return type, where 34
  mono families cover 104 exits, family does NOT predict
  arity for the bulk of the surface.
- fs is the widest family: 6 arities, 1..6 contiguous,
  14 exits. pty, thr and unix each span 5 arities; pty
  jumps 4 to 9 (sa_pty_spawn_cwd alone past 4), thr and
  unix both start at 0. std_fs and std_process span 4
  each, std_process 0..12 with the 12-parameter spawn
  alone past 3.
- Arity 3 is the widest-spread arity, present in 20
  families, then arity 2 in 17 and arity 1 in 13; arity
  0 in 7. Arity 6 and up is 7 exits in 6 families (aes
  pair at 10, spawn at 12, pty_spawn_cwd at 9, and
  chown / execve / std_fs_open_options at 6).
- math is nearly mono: 18 unary plus atan2/hypot binary,
  so the biggest family is also the most uniform; the
  next biggest, std_net 15, spreads 2..5 with 6 at 4.

This audit pins the joint table so a family gaining a new
arity, or a new arity appearing at all, is a visible host
decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 families, 10 live
  arities, 74 of 390 joint cells occupied;
- 25 mono-arity families covering 28 exits, 22 of them
  singletons;
- fs widest at 6 arities 1..6; pty/thr/unix at 5;
- arity spread 3:20, 2:17, 1:13, 0:7, 4:6, 5:5, 6:3,
  9:1, 10:1, 12:1 families;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/family_arity_joint_contract_audit.py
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


def arity(params):
    return 0 if not params.strip() else params.count(",") + 1


tab = {}
for name, params, _ret in decls:
    tab.setdefault(fam(name), collections.Counter())[arity(params)] += 1
joint = {f: dict(c) for f, c in tab.items()}
live = sorted({a for v in joint.values() for a in v})

check("39 families, 10 live arities, 74 of 390 cells occupied",
      len(joint) == 39
      and live == [0, 1, 2, 3, 4, 5, 6, 9, 10, 12]
      and sum(len(v) for v in joint.values()) == 74,
      str((live, sorted(joint.items()))))
check("no arity 7, 8 or 11 anywhere",
      not ({7, 8, 11} & set(live)))
mono = [f for f, v in joint.items() if len(v) == 1]
check("25 mono-arity families covering only 28 exits",
      len(mono) == 25
      and sum(sum(joint[f].values()) for f in mono) == 28)
check("22 mono families are singletons; multi-exit mono exact",
      sum(1 for f in mono if sum(joint[f].values()) == 1) == 22
      and {f: joint[f] for f in mono if sum(joint[f].values()) > 1}
      == {"aes": {10: 2}, "ecdsa": {5: 2}, "std_fd": {2: 2}})
check("fs widest: 6 arities 1..6 contiguous, 14 exits",
      joint["fs"] == {1: 2, 2: 3, 3: 2, 4: 4, 5: 2, 6: 1}
      and max(len(v) for v in joint.values()) == 6)
check("pty, thr, unix span 5 arities each, tables exact",
      joint["pty"] == {1: 1, 2: 3, 3: 4, 4: 2, 9: 1}
      and joint["thr"] == {0: 1, 1: 6, 2: 1, 3: 1, 4: 1}
      and joint["unix"] == {0: 2, 1: 2, 2: 2, 3: 2, 6: 1}
      and sorted(f for f, v in joint.items() if len(v) == 5)
      == ["pty", "thr", "unix"])
check("pty past arity 4 is sa_pty_spawn_cwd alone at 9",
      [n for n, p, _r in decls if fam(n) == "pty" and arity(p) > 4]
      == ["sa_pty_spawn_cwd"])
check("std_process spans 0..12, spawn alone past 3",
      joint["std_process"] == {0: 4, 2: 2, 3: 1, 12: 1}
      and [n for n, p, _r in decls
           if fam(n) == "std_process" and arity(p) > 3]
      == ["sa_std_process_spawn_command_ext"])
check("arity family spread pinned exact",
      {a: sum(1 for v in joint.values() if a in v) for a in live}
      == {0: 7, 1: 13, 2: 17, 3: 20, 4: 6, 5: 5, 6: 3,
          9: 1, 10: 1, 12: 1})
check("arity 6 and up is 7 exits in 6 families, named",
      sorted((n, arity(p)) for n, p, _r in decls if arity(p) >= 6)
      == sorted([("sa_aes_gcm_encrypt", 10),
                 ("sa_aes_gcm_decrypt", 10),
                 ("sa_std_fs_open_options", 6),
                 ("sa_fs_chown", 6),
                 ("sa_std_process_spawn_command_ext", 12),
                 ("sa_pty_spawn_cwd", 9),
                 ("sa_unix_execve", 6)]))
check("math near-mono 18 unary + 2 binary; std_net spreads 2..5",
      joint["math"] == {1: 18, 2: 2}
      and joint["std_net"] == {2: 3, 3: 4, 4: 6, 5: 2})

check("README index lists family arity joint audit",
      "scripts/family_arity_joint_contract_audit.py" in readme)
check("ci.yml runs family arity joint audit",
      "python3 scripts/family_arity_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
