#!/usr/bin/env python3
"""Audit: extern first/last parameter type by return type.

Boundary types and return types are pinned separately
elsewhere. A host marshaller that dispatches on the first
or last argument alone needs the joint: does a boundary
type predict the return conversion?

- 136 declarations have parameters. First-parameter types
  are 6 (u16 never first) by 4 returns = 24 cells, only
  11 occupied. Last-parameter types are all 7 by 4 = 28
  cells, only 13 occupied.
- f64 at either boundary is deterministic: 20 first-f64
  and 20 last-f64 declarations all return f64. The only
  other deterministic boundary cells are singletons:
  first-u32 is sa_term_epoll_create alone (returns i64),
  last-u16 is sa_pty_resize alone (returns i64).
- With parameters, u64 returns need u64 at both
  boundaries at once: sa_modstate_get_u64 is the only
  first-u64 and only last-u64 declaration returning u64
  (first-u64 otherwise i64 35 / i32 6, last-u64 i64 21
  / i32 7). The only other u64 return is parameterless
  sa_thr_tls_get, outside both tables.
- ptr boundaries never return f64 or u64: first-ptr 48
  splits i64 28 / i32 20, last-ptr 54 splits i64 38 /
  i32 16, so ptr predicts the signed-word family but not
  the width.
- Narrow signed boundaries lean same-width: first-i32
  returns i32 12 of 16, first-i64 returns i64 8 of 9
  (lone i32 is sa_term_restore_set_active); last-i32
  i32 11 of 14, last-i64 i64 8 of 12. Last-u32 returns
  i32 only for sa_fs_mkfifo, i64 for the other 5.

This audit pins both joint tables and the lone exceptions
so a boundary type gaining a new return width is a
visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 136 with parameters,
  both joint tables exact, 11 of 24 and 13 of 28 cells;
- f64 boundary deterministic both ends (20 and 20);
- first-u32 singleton sa_term_epoll_create, last-u16
  singleton sa_pty_resize, both return i64;
- with parameters u64 return only sa_modstate_get_u64,
  u64 at both ends; parameterless u64 return only
  sa_thr_tls_get;
- first-i64 returning i32 is sa_term_restore_set_active
  alone, last-u32 returning i32 is sa_fs_mkfifo alone;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/boundary_return_joint_contract_audit.py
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


def types(params):
    return [x.rsplit(":", 1)[-1].strip()
            for x in params.split(",") if x.strip()]


typed = [(name, types(params), ret) for name, params, ret in decls]
with_params = [(n, ps, r) for n, ps, r in typed if ps]
check("136 declarations with parameters",
      len(with_params) == 136, str(len(with_params)))


def joint(pos):
    tab = {}
    for _, ps, ret in with_params:
        tab.setdefault(ps[pos], collections.Counter())[ret] += 1
    return {t: dict(c) for t, c in tab.items()}


first = joint(0)
last = joint(-1)
check("first-type by return joint table pinned exact",
      first == {
          "f64": {"f64": 20},
          "i32": {"i32": 12, "i64": 4},
          "i64": {"i32": 1, "i64": 8},
          "ptr": {"i32": 20, "i64": 28},
          "u32": {"i64": 1},
          "u64": {"i32": 6, "i64": 35, "u64": 1}},
      str(first))
check("last-type by return joint table pinned exact",
      last == {
          "f64": {"f64": 20},
          "i32": {"i32": 11, "i64": 3},
          "i64": {"i32": 4, "i64": 8},
          "ptr": {"i32": 16, "i64": 38},
          "u16": {"i64": 1},
          "u32": {"i32": 1, "i64": 5},
          "u64": {"i32": 7, "i64": 21, "u64": 1}},
      str(last))
check("11 of 24 first cells, 13 of 28 last cells occupied",
      sum(len(v) for v in first.values()) == 11 and len(first) == 6
      and sum(len(v) for v in last.values()) == 13 and len(last) == 7)
check("u16 never first, all 7 types appear last",
      "u16" not in first and len(last) == 7)
check("f64 boundary deterministic at both ends, 20 and 20",
      first["f64"] == {"f64": 20} and last["f64"] == {"f64": 20})
check("first-u32 singleton is sa_term_epoll_create returning i64",
      [n for n, ps, r in with_params if ps[0] == "u32"]
      == ["sa_term_epoll_create"]
      and first["u32"] == {"i64": 1})
check("last-u16 singleton is sa_pty_resize returning i64",
      [n for n, ps, r in with_params if ps[-1] == "u16"]
      == ["sa_pty_resize"]
      and last["u16"] == {"i64": 1})
check("with params u64 return only sa_modstate_get_u64, u64 both ends",
      [(n, ps[0], ps[-1]) for n, ps, r in with_params if r == "u64"]
      == [("sa_modstate_get_u64", "u64", "u64")]
      and [n for n, ps, r in typed if not ps and r == "u64"]
      == ["sa_thr_tls_get"])
check("ptr boundaries return only i64/i32",
      set(first["ptr"]) == {"i64", "i32"}
      and set(last["ptr"]) == {"i64", "i32"}
      and sum(first["ptr"].values()) == 48
      and sum(last["ptr"].values()) == 54)
check("first-i64 returning i32 is sa_term_restore_set_active alone",
      [n for n, ps, r in with_params if ps[0] == "i64" and r == "i32"]
      == ["sa_term_restore_set_active"])
check("last-u32 returning i32 is sa_fs_mkfifo alone",
      [n for n, ps, r in with_params if ps[-1] == "u32" and r == "i32"]
      == ["sa_fs_mkfifo"])

check("README index lists boundary return joint audit",
      "scripts/boundary_return_joint_contract_audit.py" in readme)
check("ci.yml runs boundary return joint audit",
      "python3 scripts/boundary_return_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
