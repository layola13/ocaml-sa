#!/usr/bin/env python3
"""Audit: the extern return-type census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) marshals seven parameter
types (ptr/u64/i64/f64/i32/u32/u16) but the return side
is much narrower -- only four types ever come back:

- Return distribution: i64 x87, i32 x41, f64 x20,
  u64 x2. No ptr, u32, u16 or void return exists, so
  a host never hands back a raw pointer or a narrow
  unsigned; every result is a signed 64/32-bit word,
  a double, or one of two u64 readings.
- f64 returns are exactly the math family: all 20
  sa_math_* declarations return f64 and nothing else
  does. A host's float-return path is math-only.
- u64 returns are exactly two named declarations:
  sa_modstate_get_u64 (key: u64) and sa_thr_tls_get
  (no parameters). Every other integer result is
  signed, so sign extension on the return path is
  the default and the two u64 exceptions are where
  a host must not sign-extend.
- Parameterless declarations split by return: of the
  14 no-parameter exits, 11 return i64, 2 return i32
  (sa_unix_fork, sa_unix_setsid) and 1 returns u64
  (sa_thr_tls_get); none returns f64.

This audit pins the distribution, the f64/math
identity, the u64 pair and the parameterless split
so a new declaration returning ptr/void/u32, or a
third u64, is a visible decision for host marshalling.

Pinned, 2026-12-30:
- exactly 150 extern declarations; return types
  i64:87 i32:41 f64:20 u64:2, nothing else;
- f64 return set == sa_math_* set (20);
- u64 return set exactly {sa_modstate_get_u64,
  sa_thr_tls_get};
- parameterless split i64:11 i32:2 u64:1, the i32
  pair exactly fork/setsid;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/return_type_contract_audit.py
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

dist = collections.Counter(r for _n, _p, r in decls)
check("return distribution i64:87 i32:41 f64:20 u64:2 only",
      dict(dist) == {"i64": 87, "i32": 41, "f64": 20, "u64": 2},
      str(sorted(dist.items())))
check("no ptr/u32/u16/void return",
      not ({"ptr", "u32", "u16", "void"} & set(dist)),
      str(sorted(dist)))
check("f64 return set == sa_math_* set (20)",
      {n for n, _p, r in decls if r == "f64"}
      == {n for n, _p, _r in decls if n.startswith("sa_math_")}
      and sum(1 for _n, _p, r in decls if r == "f64") == 20)
check("u64 return set exactly modstate_get_u64/thr_tls_get",
      {n for n, _p, r in decls if r == "u64"}
      == {"sa_modstate_get_u64", "sa_thr_tls_get"},
      str([n for n, _p, r in decls if r == "u64"]))

noparam = [(n, r) for n, p, r in decls if not p.strip()]
check("14 parameterless, split i64:11 i32:2 u64:1",
      len(noparam) == 14
      and dict(collections.Counter(r for _n, r in noparam))
      == {"i64": 11, "i32": 2, "u64": 1},
      str(noparam))
check("parameterless i32 pair exactly fork/setsid",
      {n for n, r in noparam if r == "i32"}
      == {"sa_unix_fork", "sa_unix_setsid"})

check("README index lists return type audit",
      "scripts/return_type_contract_audit.py" in readme)
check("ci.yml runs return type audit",
      "python3 scripts/return_type_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
