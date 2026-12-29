#!/usr/bin/env python3
"""Audit: the extern first/last parameter type census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) reads the first slot as
the receiver/handle and the last slot as the usual
out/options position, so the boundary types are the
shape a host switch dispatches on. The census:

- 136 declarations take at least one parameter, 14
  take none. First-slot types: ptr 48, u64 42, f64 20,
  i32 16, i64 9, u32 exactly 1 (sa_term_epoll_create),
  u16 never first.
- Last-slot types: ptr 54, u64 29, f64 20, i32 14,
  i64 12, u32 6, u16 exactly 1 (sa_pty_resize). Every
  type can end a declaration; only u16 cannot start
  one, and u32 starts exactly one.
- 95 multi-parameter declarations give 17 distinct
  first->last type pairs. ptr->ptr leads at 22,
  u64->ptr 21, ptr->u64 14; the remaining 14 pairs
  share 38. First and last type agree in 35 of 95
  (ptr 22, u64 5, i32 5, f64 2, i64 1).
- Counting single-parameter declarations too (where
  first is last by construction), first equals last
  in 76 of 136; the 41 single-parameter declarations
  are f64 18, u64 10, i64 5, i32 4, ptr 4 -- never
  u32 or u16 alone.

This audit pins the boundary distributions, the 17
first->last pairs and the u16-never-first /
u32-first-once facts so a new declaration that starts
with u16, or starts a second u32-first exit, is a
visible decision for host dispatch, not a silent one.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 136 with
  parameters, 14 without, 95 multi-parameter;
- first-slot distribution ptr 48 / u64 42 / f64 20 /
  i32 16 / i64 9 / u32 1 / u16 0;
- last-slot distribution ptr 54 / u64 29 / f64 20 /
  i32 14 / i64 12 / u32 6 / u16 1;
- 17 multi-parameter first->last pairs pinned exact;
- multi-parameter first=last 35, overall 76 of 136;
- u32-first is sa_term_epoll_create alone, u16-last
  is sa_pty_resize alone;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/type_boundary_contract_audit.py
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


def param_types(params):
    return [x.rsplit(":", 1)[-1].strip()
            for x in params.split(",") if x.strip()]


typed = [(name, param_types(params)) for name, params, _ in decls]
withp = [(n, t) for n, t in typed if t]
multi = [(n, t) for n, t in typed if len(t) >= 2]
single = [(n, t) for n, t in typed if len(t) == 1]
check("136 with parameters, 14 without",
      len(withp) == 136 and len(typed) - len(withp) == 14)
check("95 multi-parameter, 41 single-parameter",
      len(multi) == 95 and len(single) == 41)

first = collections.Counter(t[0] for _, t in withp)
check("first-slot distribution pinned",
      dict(first) == {"ptr": 48, "u64": 42, "f64": 20,
                      "i32": 16, "i64": 9, "u32": 1},
      str(dict(first)))
last = collections.Counter(t[-1] for _, t in withp)
check("last-slot distribution pinned",
      dict(last) == {"ptr": 54, "u64": 29, "f64": 20,
                     "i32": 14, "i64": 12, "u32": 6, "u16": 1},
      str(dict(last)))
check("u16 never first, every type can be last",
      first["u16"] == 0 and len(last) == 7)
check("u32-first is sa_term_epoll_create alone",
      [n for n, t in withp if t[0] == "u32"]
      == ["sa_term_epoll_create"])
check("u16-last is sa_pty_resize alone",
      [n for n, t in withp if t[-1] == "u16"]
      == ["sa_pty_resize"])

pairs = collections.Counter((t[0], t[-1]) for _, t in multi)
check("17 multi-parameter first->last pairs",
      len(pairs) == 17, str(len(pairs)))
check("first->last pair matrix pinned exactly",
      dict(pairs) == {
          ("ptr", "ptr"): 22, ("u64", "ptr"): 21,
          ("ptr", "u64"): 14, ("u64", "u64"): 5,
          ("i32", "i32"): 5, ("i32", "i64"): 4,
          ("ptr", "u32"): 3, ("u64", "u32"): 3,
          ("i32", "ptr"): 3, ("i64", "ptr"): 3,
          ("ptr", "i32"): 3, ("ptr", "i64"): 2,
          ("u64", "i32"): 2, ("f64", "f64"): 2,
          ("u64", "u16"): 1, ("u32", "ptr"): 1,
          ("i64", "i64"): 1},
      str(sorted(pairs.items())))

same_multi = collections.Counter(
    t[0] for _, t in multi if t[0] == t[-1])
check("multi-parameter first=last 35 pinned",
      sum(same_multi.values()) == 35
      and dict(same_multi) == {"ptr": 22, "u64": 5,
                               "i32": 5, "f64": 2, "i64": 1},
      str(dict(same_multi)))
check("first=last overall 76 of 136",
      sum(1 for _, t in withp if t[0] == t[-1]) == 76)
check("single-parameter types pinned, never u32/u16",
      dict(collections.Counter(t[0] for _, t in single))
      == {"f64": 18, "u64": 10, "i64": 5, "i32": 4,
          "ptr": 4})

check("README index lists type boundary audit",
      "scripts/type_boundary_contract_audit.py" in readme)
check("ci.yml runs type boundary audit",
      "python3 scripts/type_boundary_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
