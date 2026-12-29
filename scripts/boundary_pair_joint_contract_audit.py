#!/usr/bin/env python3
"""Audit: extern first-parameter by last-parameter type.

The family/first and family/last joints are pinned in
sibling audits, and boundary/return pins each end against
the return. This audit crosses the two ends against each
other: can a host marshaller that sees only the head and
tail types place an exit, and which boundary pairs carry
the registry? Zero-parameter exits have no pair and are
counted apart.

- 136 exits take parameters, 14 take none. First types
  are 6 (u16 never leads), last types 7 (u16 trails
  once): 42 cells, only 17 occupied.
- The load is concentrated: ptr-ptr 26, u64-ptr 21 and
  f64-f64 20 carry 67 of 136, and the top five pairs
  (adding u64-u64 15, ptr-u64 14) carry 96. Only two
  cells are singletons: u64-u16 (sa_pty_resize) and
  u32-ptr (sa_term_epoll_create).
- Diagonal pairs (head type equals tail type) are 76 of
  136, but 41 of those are the arity-1 exits where head
  and tail are the same argument; among multi-parameter
  exits the diagonal is 35 of 95, so most real boundary
  pairs are off-diagonal (60).
- f64 is sealed: f64-f64 is the only pair touching f64
  at either end. u16 trails only after a u64 head, u32
  leads only into a ptr tail, and u32 trails only after
  ptr or u64 heads (3 each).
- ptr and u64 heads tie widest at 5 tail types each (u64
  only reaches 5 through the u16 singleton); a ptr tail
  pairs with 5 head types, widest of any tail. A u64
  tail is narrow, pairing only with ptr and u64 heads.

This audit pins the pair table so a new boundary pair,
or f64/u16/u32 escaping their current corners, is a
visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 136 with parameters,
  14 zero-parameter, 6 first types, 7 last types, 17 of
  42 pair cells occupied;
- diagonal 76 (41 arity-1), off-diagonal 60;
- top pairs ptr-ptr 26, u64-ptr 21, f64-f64 20;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/boundary_pair_joint_contract_audit.py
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


pairs = collections.Counter()
pair_names = {}
zero = []
for name, params, _ret in decls:
    ps = ptypes(params)
    if not ps:
        zero.append(name)
        continue
    key = (ps[0], ps[-1])
    pairs[key] += 1
    pair_names.setdefault(key, []).append(name)
firsts = sorted({a for a, _b in pairs})
lasts = sorted({b for _a, b in pairs})

check("136 with parameters, 14 zero-parameter",
      sum(pairs.values()) == 136 and len(zero) == 14,
      str((sum(pairs.values()), zero)))
check("6 first types, 7 last types, 17 of 42 cells occupied",
      firsts == ["f64", "i32", "i64", "ptr", "u32", "u64"]
      and lasts == ["f64", "i32", "i64", "ptr", "u16", "u32", "u64"]
      and len(pairs) == 17,
      str((firsts, lasts, len(pairs))))
check("pair table pinned exact",
      dict(pairs) == {
          ("ptr", "ptr"): 26, ("u64", "ptr"): 21,
          ("f64", "f64"): 20, ("u64", "u64"): 15,
          ("ptr", "u64"): 14, ("i32", "i32"): 9,
          ("i64", "i64"): 6, ("i32", "i64"): 4,
          ("ptr", "u32"): 3, ("u64", "u32"): 3,
          ("i32", "ptr"): 3, ("i64", "ptr"): 3,
          ("ptr", "i32"): 3, ("ptr", "i64"): 2,
          ("u64", "i32"): 2, ("u64", "u16"): 1,
          ("u32", "ptr"): 1},
      str(sorted(pairs.items())))
check("top three pairs carry 67, top five carry 96",
      sum(v for _k, v in pairs.most_common(3)) == 67
      and sum(v for _k, v in pairs.most_common(5)) == 96)
diag = sum(v for (a, b), v in pairs.items() if a == b)
arity1 = sum(1 for _n, p, _r in decls if len(ptypes(p)) == 1)
check("diagonal 76 of which 41 arity-1, off-diagonal 60",
      diag == 76 and arity1 == 41 and 136 - diag == 60,
      str((diag, arity1)))
check("f64 sealed in f64-f64 at both ends",
      [k for k in pairs if "f64" in k] == [("f64", "f64")]
      and pairs[("f64", "f64")] == 20)
check("singleton cells are u64-u16 resize and u32-ptr epoll",
      sorted(k for k, v in pairs.items() if v == 1)
      == [("u32", "ptr"), ("u64", "u16")]
      and pair_names[("u64", "u16")] == ["sa_pty_resize"]
      and pair_names[("u32", "ptr")] == ["sa_term_epoll_create"])
check("u32 trails only after ptr/u64 heads, 3 each",
      {a: pairs[(a, "u32")] for a in firsts if (a, "u32") in pairs}
      == {"ptr": 3, "u64": 3})
check("ptr head ties widest at 5 tails, table exact",
      {b: pairs[("ptr", b)] for b in lasts if ("ptr", b) in pairs}
      == {"i32": 3, "i64": 2, "ptr": 26, "u32": 3, "u64": 14}
      and max(sum(1 for (a, _b) in pairs if a == h)
              for h in firsts) == 5)
check("u64 head also spans 5 tails, table exact",
      {b: pairs[("u64", b)] for b in lasts if ("u64", b) in pairs}
      == {"i32": 2, "ptr": 21, "u16": 1, "u32": 3, "u64": 15})
check("ptr tail widest at 5 heads, table exact",
      {a: pairs[(a, "ptr")] for a in firsts if (a, "ptr") in pairs}
      == {"i32": 3, "i64": 3, "ptr": 26, "u32": 1, "u64": 21}
      and max(sum(1 for (_a, b) in pairs if b == t)
              for t in lasts) == 5)
check("u64 tail pairs only with ptr/u64 heads",
      {a: pairs[(a, "u64")] for a in firsts if (a, "u64") in pairs}
      == {"ptr": 14, "u64": 15})
check("signed heads stay signed or ptr: i32/i64 rows exact",
      {b: pairs[("i32", b)] for b in lasts if ("i32", b) in pairs}
      == {"i32": 9, "i64": 4, "ptr": 3}
      and {b: pairs[("i64", b)] for b in lasts
           if ("i64", b) in pairs} == {"i64": 6, "ptr": 3})

check("README index lists boundary pair joint audit",
      "scripts/boundary_pair_joint_contract_audit.py" in readme)
check("ci.yml runs boundary pair joint audit",
      "python3 scripts/boundary_pair_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
