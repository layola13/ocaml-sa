#!/usr/bin/env python3
"""Audit: extern ptr-count by return type.

The ptr+len census pins each pointer's size contract and
the return audits pin the four return types, but neither
crosses how many buffers an exit takes against what it
hands back. A host sizing its bounce buffers wants to
know whether buffer count predicts the return conversion:

- 69 of 150 exits take no ptr at all, 41 take one, 30
  take two, and only 10 take three or more (3 ptr x4,
  4 ptr x4, 6 ptr x2; no exit takes exactly five).
- f64 and u64 returns live entirely in the zero-ptr
  zone: all 20 f64 and both u64 returns take no buffer,
  so any exit that touches host memory returns i32 or
  i64, never a float or an unsigned word.
- i64 dominates the low-buffer zone (31/27/26 at 0/1/2
  ptr) then collapses: at 3+ ptr i64 is 3 of 10 while
  i32 is 7 of 10, and the two widest exits (aes-gcm
  encrypt/decrypt, 6 ptr each) both return i32 status.
- i32 is the only return present at every ptr count
  (16/14/4/2/3/2); i64 never reaches 6 ptr.

This audit pins the joint table so a buffer-taking exit
returning f64/u64, or a new ptr-count tier, is a visible
host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, ptr counts
  0/1/2/3/4/6 with totals 69/41/30/4/4/2, 13 of 24
  joint cells occupied;
- f64 20 and u64 2 all at zero ptr;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ptr_count_return_joint_contract_audit.py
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
    key = (ptypes(params).count("ptr"), ret)
    joint[key] += 1
    names.setdefault(key, []).append(name)
counts = sorted({a for a, _r in joint})
returns = sorted({r for _a, r in joint})

check("ptr counts 0/1/2/3/4/6, returns f64/i32/i64/u64, 13 of 24 cells",
      counts == [0, 1, 2, 3, 4, 6]
      and returns == ["f64", "i32", "i64", "u64"]
      and len(joint) == 13,
      str((counts, returns, len(joint))))
check("joint table pinned exact",
      dict(joint) == {
          (0, "f64"): 20, (0, "i32"): 16, (0, "i64"): 31,
          (0, "u64"): 2, (1, "i32"): 14, (1, "i64"): 27,
          (2, "i32"): 4, (2, "i64"): 26, (3, "i32"): 2,
          (3, "i64"): 2, (4, "i32"): 3, (4, "i64"): 1,
          (6, "i32"): 2},
      str(sorted(joint.items())))
totals = collections.Counter()
for (a, _r), v in joint.items():
    totals[a] += v
check("ptr-count totals 69/41/30/4/4/2, none at five",
      dict(totals) == {0: 69, 1: 41, 2: 30, 3: 4, 4: 4, 6: 2}
      and 5 not in totals,
      str(sorted(totals.items())))
check("f64 and u64 returns all zero-ptr",
      joint[(0, "f64")] == 20 and joint[(0, "u64")] == 2
      and not [k for k in joint if k[1] in ("f64", "u64") and k[0] > 0])
check("buffer-taking exits return only i32/i64, 81 of them",
      sum(v for (a, _r), v in joint.items() if a > 0) == 81
      and {r for (a, r) in joint if a > 0} == {"i32", "i64"})
check("i64 dominates 0-2 ptr then collapses at 3+",
      [joint[(a, "i64")] for a in (0, 1, 2)] == [31, 27, 26]
      and sum(v for (a, r), v in joint.items() if a >= 3 and r == "i64") == 3
      and sum(v for (a, r), v in joint.items() if a >= 3 and r == "i32") == 7)
check("i32 present at every ptr count, i64 never at six",
      all((a, "i32") in joint for a in counts)
      and (6, "i64") not in joint)
check("widest exits are aes-gcm pair at 6 ptr returning i32",
      sorted(names[(6, "i32")])
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"])
check("4-ptr tier is ecdsa pair plus pty i32, spawn ext i64",
      sorted(names[(4, "i32")])
      == ["sa_ecdsa_p256_verify", "sa_ecdsa_p384_verify",
          "sa_pty_spawn_cwd"]
      and names[(4, "i64")] == ["sa_std_process_spawn_command_ext"])
check("u64 returns are the two zero-ptr word getters",
      sorted(names[(0, "u64")])
      == ["sa_modstate_get_u64", "sa_thr_tls_get"])

check("README index lists ptr-count return joint audit",
      "scripts/ptr_count_return_joint_contract_audit.py" in readme)
check("ci.yml runs ptr-count return joint audit",
      "python3 scripts/ptr_count_return_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
