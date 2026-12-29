#!/usr/bin/env python3
"""Audit: extern ptr-count by arity.

The ptr-count by return joint pins how many buffers an
exit takes against what it hands back, and the arity
census pins parameter-table length, but neither crosses
the two. A host pre-sizing bounce buffers from signature
length alone wants to know whether arity predicts buffer
count:

- 24 of the 60 joint cells (6 ptr tiers 0/1/2/3/4/6 by
  10 arity tiers 0/1/2/3/4/5/6/9/10/12) are occupied;
  no exit has arity 7, 8 or 11, and none takes exactly
  five ptr.
- Arity does not predict buffers at the short end: the
  modal cell overall is (0 ptr, arity 1) with 37, but
  arity 2 splits 10/22/1 across 0/1/2 ptr and arity 3
  splits 5/10/14/1 across 0/1/2/3 ptr, so a 3-parameter
  exit is more likely to take two buffers than none.
- Long tables are scalar-built as often as buffer-built:
  only 7 exits reach arity 6+, and of those fs_chown
  (arity 6) takes 1 ptr while the widest table,
  spawn_command_ext (arity 12), takes 4 ptr against 8
  scalars; aes-gcm (arity 10, 6 ptr) is the only long
  table where buffers are the majority.
- Buffers are the majority in only 26 of 150 exits, and
  just 6 exits are all-ptr (x25519 at arity 3,
  unix_pair at 2, sigpending and three thr exits at 1);
  every other buffer-taking exit mixes in scalars.

This audit pins the joint table so a new arity tier, a
five-ptr exit, or a long all-buffer table is a visible
host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 24 of 60 joint cells;
- ptr-majority 26, all-ptr 6, arity 6+ only 7 exits;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ptr_count_arity_joint_contract_audit.py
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
    key = (types.count("ptr"), len(types))
    joint[key] += 1
    names.setdefault(key, []).append(name)
ptr_tiers = sorted({a for a, _b in joint})
arity_tiers = sorted({b for _a, b in joint})

check("ptr tiers 0/1/2/3/4/6, arity 0-6/9/10/12, 24 of 60 cells",
      ptr_tiers == [0, 1, 2, 3, 4, 6]
      and arity_tiers == [0, 1, 2, 3, 4, 5, 6, 9, 10, 12]
      and len(joint) == 24,
      str((ptr_tiers, arity_tiers, len(joint))))
check("joint table pinned exact",
      dict(joint) == {
          (0, 0): 14, (0, 1): 37, (0, 2): 10, (0, 3): 5,
          (0, 4): 1, (0, 5): 2, (1, 1): 4, (1, 2): 22,
          (1, 3): 10, (1, 4): 3, (1, 5): 1, (1, 6): 1,
          (2, 2): 1, (2, 3): 14, (2, 4): 12, (2, 5): 2,
          (2, 6): 1, (3, 3): 1, (3, 5): 2, (3, 6): 1,
          (4, 5): 2, (4, 9): 1, (4, 12): 1, (6, 10): 2},
      str(sorted(joint.items())))
check("modal cell is zero-ptr arity-1 with 37",
      joint.most_common(1) == [((0, 1), 37)],
      str(joint.most_common(3)))
check("arity 2 splits 10/22/1 and arity 3 splits 5/10/14/1 by ptr",
      [joint[(a, 2)] for a in (0, 1, 2)] == [10, 22, 1]
      and [joint[(a, 3)] for a in (0, 1, 2, 3)] == [5, 10, 14, 1])
check("no arity 7/8/11 and no five-ptr exit",
      not {7, 8, 11} & set(arity_tiers) and 5 not in ptr_tiers)
check("only 7 exits reach arity 6+",
      sum(v for (_a, b), v in joint.items() if b >= 6) == 7)
check("widest table spawn ext arity 12 takes 4 ptr, 8 scalars",
      names[(4, 12)] == ["sa_std_process_spawn_command_ext"])
check("aes-gcm pair is the only long ptr-majority table",
      sorted(names[(6, 10)])
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"]
      and [n for (a, b), ns in names.items() if b >= 6 and a * 2 > b
           for n in ns] == names[(6, 10)])
check("fs_chown arity 6 takes a single ptr",
      names[(1, 6)] == ["sa_fs_chown"]
      and names[(2, 6)] == ["sa_std_fs_open_options"]
      and names[(3, 6)] == ["sa_unix_execve"])
check("ptr-majority exits are 26 of 150",
      sum(v for (a, b), v in joint.items() if a * 2 > b) == 26)
check("all-ptr exits are exactly six, widest x25519 arity 3",
      sorted(n for (a, b), ns in names.items() if a == b and b > 0
             for n in ns)
      == ["sa_sigpending", "sa_std_net_unix_pair",
          "sa_thr_cond_broadcast", "sa_thr_mutex_lock",
          "sa_thr_mutex_unlock", "sa_x25519"]
      and names[(3, 3)] == ["sa_x25519"])
check("zero-arity exits are 14, all zero-ptr by construction",
      joint[(0, 0)] == 14 and len(names[(0, 0)]) == 14)

check("README index lists ptr-count arity joint audit",
      "scripts/ptr_count_arity_joint_contract_audit.py" in readme)
check("ci.yml runs ptr-count arity joint audit",
      "python3 scripts/ptr_count_arity_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
