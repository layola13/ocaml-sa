#!/usr/bin/env python3
"""Audit: the extern parameter type-transition census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) marshals parameters left
to right, so what matters is not only which types a
declaration mixes (the co-occurrence census) but which
type may follow which. The directed census:

- 95 declarations take two or more parameters, giving
  229 adjacent parameter pairs. Seven types allow 49
  directed transitions; only 25 ever occur, 24 never.
- Two transitions dominate: ptr -> u64 63 times and
  u64 -> ptr 53 times, 116 of 229 pairs -- over half
  of all adjacency is the pointer/length alternation.
  The next commonest, ptr -> ptr at 19, is not close.
- Same-type adjacency totals 49: ptr->ptr 19,
  u32->u32 9, i32->i32 7, u64->u64 and i64->i64 5
  each, u16->u16 and f64->f64 2 each.
- Direction is not symmetric. Six type pairs run one
  way only, sharpest ptr/u32: u32 -> ptr occurs 9
  times, ptr -> u32 never. The others are i32 -> i64
  (2, never back), u64 -> u16 (2), and singletons
  u32 -> i64, u64 -> i64, u16 -> ptr.
- f64 is a closed loop: its only outgoing transition
  is f64 -> f64, twice (atan2/hypot), and nothing
  transitions into f64 except f64 itself. u16 is
  nearly as closed: out only to u16 (2) and ptr (1),
  in only from u64 (2) and u16 (2).

This audit pins the full 25-entry transition matrix,
the 24 zero transitions and the six one-way pairs so
a new declaration whose parameter order invents a
transition (ptr -> u32, anything -> f64) is a visible
decision for host marshalling, not a silent one.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 95 multi-parameter,
  229 adjacent pairs;
- 25 of 49 directed transitions occur, 24 never;
- ptr->u64 63, u64->ptr 53, together 116 of 229;
- same-type adjacency 49 with the breakdown above;
- six one-way pairs, ptr->u32 zero against u32->ptr 9;
- f64 only self-transitions, twice; u16 out-degree
  only u16/ptr, in-degree only u64/u16;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/type_transition_contract_audit.py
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
check("95 multi-parameter declarations",
      sum(1 for _, t in typed if len(t) >= 2) == 95)

trans = collections.Counter()
for _, t in typed:
    for a, b in zip(t, t[1:]):
        trans[(a, b)] += 1
check("229 adjacent pairs", sum(trans.values()) == 229,
      str(sum(trans.values())))
check("25 of 49 directed transitions occur",
      len(trans) == 25, str(len(trans)))

expected = {
    ("f64", "f64"): 2,
    ("i32", "i32"): 7, ("i32", "i64"): 2, ("i32", "ptr"): 7,
    ("i32", "u32"): 4, ("i32", "u64"): 1,
    ("i64", "i64"): 5, ("i64", "ptr"): 4,
    ("ptr", "i32"): 2, ("ptr", "i64"): 3, ("ptr", "ptr"): 19,
    ("ptr", "u64"): 63,
    ("u16", "ptr"): 1, ("u16", "u16"): 2,
    ("u32", "i32"): 2, ("u32", "i64"): 1, ("u32", "ptr"): 9,
    ("u32", "u32"): 9, ("u32", "u64"): 2,
    ("u64", "i32"): 8, ("u64", "i64"): 1, ("u64", "ptr"): 53,
    ("u64", "u16"): 2, ("u64", "u32"): 15, ("u64", "u64"): 5,
}
check("transition matrix pinned exactly",
      dict(trans) == expected,
      str(sorted(set(trans.items()) ^ set(expected.items()))))

types = ["f64", "i32", "i64", "ptr", "u16", "u32", "u64"]
missing = [(a, b) for a in types for b in types
           if (a, b) not in trans]
check("24 zero transitions", len(missing) == 24, str(missing))
check("ptr->u64 63 and u64->ptr 53, together 116 of 229",
      trans[("ptr", "u64")] == 63 and trans[("u64", "ptr")] == 53
      and trans[("ptr", "u64")] + trans[("u64", "ptr")] == 116)
check("same-type adjacency 49",
      sum(v for (a, b), v in trans.items() if a == b) == 49)

one_way = sorted(
    (a, b, trans[(a, b)], trans[(b, a)])
    for i, a in enumerate(types) for b in types[i + 1:]
    if (trans[(a, b)] == 0) != (trans[(b, a)] == 0))
check("six one-way pairs pinned",
      one_way == [("i32", "i64", 2, 0), ("i64", "u32", 0, 1),
                  ("i64", "u64", 0, 1), ("ptr", "u16", 0, 1),
                  ("ptr", "u32", 0, 9), ("u16", "u64", 0, 2)],
      str(one_way))
check("ptr->u32 never, u32->ptr 9",
      trans[("ptr", "u32")] == 0 and trans[("u32", "ptr")] == 9)

check("f64 only self-transitions, twice",
      [k for k in trans if "f64" in k] == [("f64", "f64")]
      and trans[("f64", "f64")] == 2)
check("u16 out only to u16/ptr, in only from u64/u16",
      sorted(b for a, b in trans if a == "u16") == ["ptr", "u16"]
      and sorted(a for a, b in trans if b == "u16")
      == ["u16", "u64"])

check("README index lists type transition audit",
      "scripts/type_transition_contract_audit.py" in readme)
check("ci.yml runs type transition audit",
      "python3 scripts/type_transition_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
