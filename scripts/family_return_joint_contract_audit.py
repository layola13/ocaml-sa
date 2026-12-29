#!/usr/bin/env python3
"""Audit: extern family by return type.

Families (decl-order census) and return types (return-type
census) are pinned separately elsewhere. A host registering
exits family by family needs the joint: can the return
conversion be one rule per family, or must some families be
handled exit by exit?

- 39 families by 4 returns = 156 cells, only 44 occupied.
  34 families are mono-return, covering 104 of 150 exits:
  16 i64-only, 17 i32-only, math alone f64-only (20), and
  no family is u64-only.
- Only 5 families mix returns, and each mix is a named
  exception set, not a spread: fs i64 13 with sa_fs_mkfifo
  the lone i32; pty i64 10 with sa_pty_spawn_cwd the lone
  i32; term i64 7 with the restore pair
  (sa_term_restore_install, sa_term_restore_set_active)
  i32; thr i32 9 with sa_thr_tls_get the lone u64;
  modstate splits 1/1, get u64 against set i32.
- The std_ layer is uniformly i64: std_net 15, std_process
  8, std_fs 7, std_fd 2 all return i64, 32 of 32, so the
  sa_std surface never asks a host for a narrow or float
  return conversion.
- u64 returns live in exactly two families (thr, modstate)
  and f64 in exactly one (math); i32 appears in 22
  families, i64 in 19, so the narrow signed return is the
  widest-spread conversion a host must wire.

This audit pins the joint table and the five mixed
families so a family gaining a second return width is a
visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 families, joint
  table exact, 44 of 156 cells occupied;
- 34 mono-return families covering 104 exits: 16 i64-only,
  17 i32-only, math f64-only, none u64-only;
- mixed families exactly fs, pty, term, thr, modstate with
  the exception exits named above;
- std_ layer 32 of 32 i64;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/family_return_joint_contract_audit.py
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


tab = {}
for name, _params, ret in decls:
    tab.setdefault(fam(name), collections.Counter())[ret] += 1
joint = {f: dict(c) for f, c in tab.items()}

check("39 families, 44 of 156 joint cells occupied",
      len(joint) == 39
      and sum(len(v) for v in joint.values()) == 44,
      str(sorted(joint.items())))
check("joint table pinned exact for the five mixed families",
      {f: joint[f] for f in ("fs", "pty", "term", "thr", "modstate")}
      == {"fs": {"i64": 13, "i32": 1},
          "pty": {"i64": 10, "i32": 1},
          "term": {"i64": 7, "i32": 2},
          "thr": {"i32": 9, "u64": 1},
          "modstate": {"u64": 1, "i32": 1}},
      str(joint))
check("mixed families are exactly fs, pty, term, thr, modstate",
      sorted(f for f, v in joint.items() if len(v) > 1)
      == ["fs", "modstate", "pty", "term", "thr"])
mono = {f: next(iter(v)) for f, v in joint.items() if len(v) == 1}
check("34 mono-return families covering 104 exits",
      len(mono) == 34
      and sum(sum(joint[f].values()) for f in mono) == 104)
check("mono split 16 i64-only, 17 i32-only, math f64-only, none u64",
      collections.Counter(mono.values())
      == collections.Counter({"i64": 16, "i32": 17, "f64": 1})
      and mono.get("math") == "f64"
      and joint["math"] == {"f64": 20})
check("fs lone i32 is sa_fs_mkfifo, pty lone i32 sa_pty_spawn_cwd",
      [n for n, _p, r in decls if fam(n) == "fs" and r == "i32"]
      == ["sa_fs_mkfifo"]
      and [n for n, _p, r in decls if fam(n) == "pty" and r == "i32"]
      == ["sa_pty_spawn_cwd"])
check("term i32 pair is the restore pair",
      [n for n, _p, r in decls if fam(n) == "term" and r == "i32"]
      == ["sa_term_restore_install", "sa_term_restore_set_active"])
check("thr lone u64 is sa_thr_tls_get, modstate get u64 set i32",
      [n for n, _p, r in decls if fam(n) == "thr" and r == "u64"]
      == ["sa_thr_tls_get"]
      and [(n, r) for n, _p, r in decls if fam(n) == "modstate"]
      == [("sa_modstate_get_u64", "u64"),
          ("sa_modstate_set_u64", "i32")])
check("std_ layer 32 of 32 return i64",
      sum(sum(joint[f].values()) for f in joint
          if f.startswith("std_")) == 32
      and all(joint[f] == {"i64": sum(joint[f].values())}
              for f in joint if f.startswith("std_")))
check("u64 in 2 families, f64 in 1, i32 in 22, i64 in 19",
      {r: sum(1 for v in joint.values() if r in v)
       for r in ("i64", "i32", "f64", "u64")}
      == {"i64": 19, "i32": 22, "f64": 1, "u64": 2})

check("README index lists family return joint audit",
      "scripts/family_return_joint_contract_audit.py" in readme)
check("ci.yml runs family return joint audit",
      "python3 scripts/family_return_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
