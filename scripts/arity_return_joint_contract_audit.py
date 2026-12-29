#!/usr/bin/env python3
"""Audit: the extern arity by return-type joint census.

Arity and return type are pinned separately elsewhere. A
host (sunny's JS host, xiaohuoche's WASM host) sizing its
marshaller table by arity needs the joint: at a given
parameter count, which return conversions can occur?

- 10 arities (0-6, 9, 10, 12) by 4 return types is 40
  cells, only 21 occupied.
- Arity 1 is the only arity with all four returns
  (i64 11 / i32 11 / f64 18 / u64 1). f64 returns live
  only at arity 1-2, u64 returns only at arity 0-1, so
  from arity 3 up all 62 declarations return i64 or i32.
- Arity 4 is almost all i64 (15 of 16); the lone i32 is
  sa_thr_create. Arity 5 i32 is the ecdsa verify pair,
  arity 6 i32 is sa_unix_execve alone.
- The wide tail splits: arity 9/10 (pty_spawn_cwd, the
  aes_gcm pair) all return i32, arity 12
  (spawn_command_ext) returns i64. i64 never appears at
  arity 9/10 and i32 never at arity 12.
- Arity 0 returns i64 11 / i32 2 (fork, setsid) / u64 1
  (thr_tls_get), never f64.

This audit pins the joint matrix and the lone exceptions
so a wide f64 or u64 return, or a second arity-4 i32, is
a visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, joint matrix exact,
  21 of 40 cells occupied;
- arity 1 alone shows all four returns; arity >= 3
  returns only i64/i32 (62 declarations);
- f64 arities {1, 2}, u64 arities {0, 1}, i64 arities
  {0,1,2,3,4,5,6,12}, i32 arities {0,1,2,3,4,5,6,9,10};
- arity-4 i32 is sa_thr_create alone, arity-6 i32 is
  sa_unix_execve alone;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/arity_return_joint_contract_audit.py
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


def arity(params):
    return len([x for x in params.split(",") if x.strip()])


typed = [(name, arity(params), ret) for name, params, ret in decls]

joint = {}
for _, a, ret in typed:
    joint.setdefault(a, collections.Counter())[ret] += 1
joint = {a: dict(c) for a, c in joint.items()}
check("arity by return joint matrix pinned exact",
      joint == {
          0: {"i64": 11, "i32": 2, "u64": 1},
          1: {"i64": 11, "i32": 11, "f64": 18, "u64": 1},
          2: {"i64": 23, "i32": 8, "f64": 2},
          3: {"i64": 17, "i32": 13},
          4: {"i64": 15, "i32": 1},
          5: {"i64": 7, "i32": 2},
          6: {"i64": 2, "i32": 1},
          9: {"i32": 1},
          10: {"i32": 2},
          12: {"i64": 1}},
      str(joint))
check("21 of 40 cells occupied",
      sum(len(v) for v in joint.values()) == 21
      and len(joint) == 10)
check("arity 1 alone shows all four returns",
      [a for a, v in joint.items() if len(v) == 4] == [1])
check("arity >= 3 returns only i64/i32, 62 declarations",
      set(r for _, a, r in typed if a >= 3) == {"i64", "i32"}
      and sum(1 for _, a, _ in typed if a >= 3) == 62)
check("return-type arity sets pinned",
      {r: sorted(set(a for _, a, ret in typed if ret == r))
       for r in ["i64", "i32", "f64", "u64"]}
      == {"i64": [0, 1, 2, 3, 4, 5, 6, 12],
          "i32": [0, 1, 2, 3, 4, 5, 6, 9, 10],
          "f64": [1, 2],
          "u64": [0, 1]})
check("arity-4 i32 is sa_thr_create alone",
      [n for n, a, r in typed if a == 4 and r == "i32"]
      == ["sa_thr_create"])
check("arity-5 i32 is the ecdsa verify pair",
      sorted(n for n, a, r in typed if a == 5 and r == "i32")
      == ["sa_ecdsa_p256_verify", "sa_ecdsa_p384_verify"])
check("arity-6 i32 is sa_unix_execve alone",
      [n for n, a, r in typed if a == 6 and r == "i32"]
      == ["sa_unix_execve"])
check("wide tail: arity 9/10 all i32, arity 12 i64",
      sorted((n, a, r) for n, a, r in typed if a >= 9)
      == [("sa_aes_gcm_decrypt", 10, "i32"),
          ("sa_aes_gcm_encrypt", 10, "i32"),
          ("sa_pty_spawn_cwd", 9, "i32"),
          ("sa_std_process_spawn_command_ext", 12, "i64")])
check("arity-0 non-i64 set pinned",
      sorted((n, r) for n, a, r in typed if a == 0 and r != "i64")
      == [("sa_thr_tls_get", "u64"),
          ("sa_unix_fork", "i32"),
          ("sa_unix_setsid", "i32")])

check("README index lists arity return joint audit",
      "scripts/arity_return_joint_contract_audit.py" in readme)
check("ci.yml runs arity return joint audit",
      "python3 scripts/arity_return_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
