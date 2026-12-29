#!/usr/bin/env python3
"""Audit: extern u64-count by ptr-count.

The ptr-count joints pin buffers against return type and
arity, but no census crosses the two parameter lanes a
host marshals differently: u64 (handles, lengths, tagged
integers) against ptr (bounce buffers). A host deciding
whether one lane predicts the other wants the joint:

- 17 of the 30 joint cells (5 u64 tiers 0-4 by 6 ptr
  tiers 0/1/2/3/4/6) are occupied; no exit takes five
  or more u64, and none takes exactly five ptr.
- The lanes travel together more often than apart: 64
  exits take both u64 and ptr, against 19 u64-only and
  17 ptr-only, while 50 take neither (14 zero-arity
  plus 36 built from i32/i64/f64 scalars alone, 18 of
  them a single f64).
- The modal cell is (0 u64, 0 ptr) with 50, then the
  paired (1, 1) with 27; the positive diagonal
  (1,1)/(2,2)/(3,3) carries 39 exits, so equal lane
  counts are common but far from a rule.
- Multi-buffer exits almost always carry a u64: of the
  exits with 2+ ptr only 5 have no u64, and the sole
  3-ptr zero-u64 exit is x25519. Conversely 22 exits
  take 2+ u64 and 17 of those also take 2+ ptr.
- The widest joint cell is (4 u64, 6 ptr), the aes-gcm
  pair alone; next is (3, 4) with spawn_command_ext
  and pty_spawn_cwd. The only 3-u64 zero-ptr exit is
  term_epoll_ctl, and ecdsa verify is the only shape
  with more ptr than u64 by three (1 u64, 4 ptr).

This audit pins the joint table so a five-u64 exit, a
multi-buffer exit with no integer lane, or a new widest
cell is a visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 17 of 30 joint cells;
- both lanes 64, u64-only 19, ptr-only 17, neither 50;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/u64_count_ptr_count_joint_contract_audit.py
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
for name, params, _ret in decls:
    types = ptypes(params)
    key = (types.count("u64"), types.count("ptr"))
    joint[key] += 1
    names.setdefault(key, []).append(name)
    shapes[name] = types
u64_tiers = sorted({a for a, _b in joint})
ptr_tiers = sorted({b for _a, b in joint})

check("u64 tiers 0-4, ptr tiers 0/1/2/3/4/6, 17 of 30 cells",
      u64_tiers == [0, 1, 2, 3, 4]
      and ptr_tiers == [0, 1, 2, 3, 4, 6]
      and len(joint) == 17,
      str((u64_tiers, ptr_tiers, len(joint))))
check("joint table pinned exact",
      dict(joint) == {
          (0, 0): 50, (0, 1): 12, (0, 2): 4, (0, 3): 1,
          (1, 0): 16, (1, 1): 27, (1, 2): 15, (1, 3): 1,
          (1, 4): 2, (2, 0): 2, (2, 1): 2, (2, 2): 11,
          (2, 3): 1, (3, 0): 1, (3, 3): 1, (3, 4): 2,
          (4, 6): 2},
      str(sorted(joint.items())))
check("modal cell is neither lane with 50, then paired 1/1 with 27",
      joint.most_common(2) == [((0, 0), 50), ((1, 1), 27)],
      str(joint.most_common(3)))
check("both lanes 64, u64-only 19, ptr-only 17, neither 50",
      sum(v for (a, b), v in joint.items() if a > 0 and b > 0) == 64
      and sum(v for (a, b), v in joint.items() if a > 0 and b == 0) == 19
      and sum(v for (a, b), v in joint.items() if a == 0 and b > 0) == 17
      and joint[(0, 0)] == 50)
check("neither lane is 14 zero-arity plus 18 single-f64 of 36 scalar",
      sum(1 for n in names[(0, 0)] if not shapes[n]) == 14
      and sum(1 for n in names[(0, 0)] if shapes[n] == ["f64"]) == 18)
check("positive diagonal carries 39 exits",
      sum(v for (a, b), v in joint.items() if a == b > 0) == 39
      and [joint[(a, a)] for a in (1, 2, 3)] == [27, 11, 1])
check("lane totals are 113 u64 against 141 ptr occurrences",
      sum(a * v for (a, _b), v in joint.items()) == 113
      and sum(b * v for (_a, b), v in joint.items()) == 141)
check("only 5 exits take 2+ ptr with no u64, x25519 alone at 3 ptr",
      sum(v for (a, b), v in joint.items() if a == 0 and b >= 2) == 5
      and names[(0, 3)] == ["sa_x25519"])
check("22 exits take 2+ u64 and 17 of those take 2+ ptr",
      sum(v for (a, _b), v in joint.items() if a >= 2) == 22
      and sum(v for (a, b), v in joint.items()
              if a >= 2 and b >= 2) == 17)
check("widest cell is aes-gcm pair at 4 u64 and 6 ptr",
      sorted(names[(4, 6)])
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"])
check("next widest is spawn ext and pty spawn cwd at 3 u64 4 ptr",
      sorted(names[(3, 4)])
      == ["sa_pty_spawn_cwd", "sa_std_process_spawn_command_ext"])
check("sole 3-u64 zero-ptr exit is term epoll ctl",
      names[(3, 0)] == ["sa_term_epoll_ctl"]
      and names[(3, 3)] == ["sa_unix_execve"])
check("ecdsa verify pair alone sits at 1 u64 and 4 ptr",
      sorted(names[(1, 4)])
      == ["sa_ecdsa_p256_verify", "sa_ecdsa_p384_verify"]
      and names[(1, 3)] == ["sa_std_net_tcp_listen"]
      and names[(2, 3)] == ["sa_fs_dir_entries_entry"])
check("no five-u64 and no five-ptr exit",
      5 not in u64_tiers and 5 not in ptr_tiers)

check("README index lists u64-count ptr-count joint audit",
      "scripts/u64_count_ptr_count_joint_contract_audit.py" in readme)
check("ci.yml runs u64-count ptr-count joint audit",
      "python3 scripts/u64_count_ptr_count_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
