#!/usr/bin/env python3
"""Audit: the extern parameter type-pair census.

A host implementer writing generic marshalling for the
150 @extern declarations works parameter by parameter,
but the useful unit is the adjacent pair: ptr followed
by u64 is a byte string with its length, u64 followed
by ptr is a handle with an out slot or buffer. The
census says the pair vocabulary is small and skewed:

- 95 declarations take at least two parameters, 55
  take fewer (14 none, 41 one), so 229 adjacent type
  pairs exist in total and they use only 25 distinct
  ordered pairs.
- ptr->u64 occurs 63 times and u64->ptr 53 times;
  those two shapes alone are 116 of 229 pairs, over
  half. The next shapes are ptr->ptr 19, u64->u32 15,
  u32->u32 9, u32->ptr 9, u64->i32 8. Seven pair
  shapes with at least 8 occurrences cover 176 pairs.
- Four pair shapes occur exactly once: u32->i64,
  u64->i64, u16->ptr, i32->u64. A generic marshaller
  tuned on the common shapes still meets these.
- f64 is isolated: 22 f64 parameters exist but the
  only adjacent pair involving f64 is f64->f64,
  twice. Floats never sit next to a pointer or an
  integer in any declaration, so float marshalling
  never interleaves with handle or length words.
- Same-type adjacency is 49 of 229 pairs; the other
  180 change width or kind at every step.
- By name the vocabulary is far wider: 160 distinct
  adjacent name pairs, the commonest path->path_len
  19 times, then path_len->mode, argv->argv_len,
  path_len->out_handle 4 each. Type pairs compress
  229 sites to 25 shapes; names do not compress.

This audit pins the pair distribution, the f64
isolation and the name-pair head so a new exit that
introduces a new adjacency shape is a visible
decision for host marshalling, not a silent surprise.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 95 with at least
  two parameters, 55 with fewer;
- 229 adjacent type pairs, 25 distinct, head
  ptr->u64:63 u64->ptr:53 ptr->ptr:19 u64->u32:15
  u32->u32:9 u32->ptr:9 u64->i32:8;
- 7 shapes with at least 8 occurrences covering 176;
- 4 singleton shapes pinned exact;
- f64 pairs exactly f64->f64 twice, 22 f64 params;
- same-type adjacency 49;
- 160 distinct name pairs, path->path_len 19;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/param_pair_contract_audit.py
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


def params(p):
    return [x.strip() for x in p.split(",")] if p.strip() else []


def pname(x):
    return x.split(":")[0].strip().lstrip("&*")


def ptype(x):
    return x.split(":")[1].strip()


multi = [(n, params(p)) for n, p, r in decls if len(params(p)) >= 2]
check("95 with at least two parameters, 55 with fewer",
      len(multi) == 95 and len(decls) - len(multi) == 55,
      str(len(multi)))

pairs = collections.Counter()
for n, a in multi:
    ts = [ptype(x) for x in a]
    for i in range(len(ts) - 1):
        pairs[(ts[i], ts[i + 1])] += 1

check("229 adjacent type pairs, 25 distinct",
      sum(pairs.values()) == 229 and len(pairs) == 25,
      "%d in %d" % (sum(pairs.values()), len(pairs)))

head = {("ptr", "u64"): 63, ("u64", "ptr"): 53,
        ("ptr", "ptr"): 19, ("u64", "u32"): 15,
        ("u32", "u32"): 9, ("u32", "ptr"): 9,
        ("u64", "i32"): 8}
check("pair head ptr->u64:63 u64->ptr:53 ptr->ptr:19 "
      "u64->u32:15 u32->u32:9 u32->ptr:9 u64->i32:8",
      all(pairs[k] == v for k, v in head.items()),
      str(pairs.most_common(7)))

check("top two shapes cover 116 of 229",
      pairs[("ptr", "u64")] + pairs[("u64", "ptr")] == 116)

big = [v for v in pairs.values() if v >= 8]
check("7 shapes with at least 8 occurrences covering 176",
      len(big) == 7 and sum(big) == 176,
      "%d covering %d" % (len(big), sum(big)))

singletons = sorted(k for k, v in pairs.items() if v == 1)
check("4 singleton shapes pinned exact",
      singletons == [("i32", "u64"), ("u16", "ptr"),
                     ("u32", "i64"), ("u64", "i64")],
      str(singletons))

f64_pairs = {k: v for k, v in pairs.items() if "f64" in k}
check("f64 pairs exactly f64->f64 twice",
      f64_pairs == {("f64", "f64"): 2}, str(f64_pairs))

f64_params = sum(1 for n, p, r in decls
                 for x in params(p) if ptype(x) == "f64")
check("22 f64 parameters", f64_params == 22, str(f64_params))

same = sum(v for (a, b), v in pairs.items() if a == b)
check("same-type adjacency 49", same == 49, str(same))

name_pairs = collections.Counter()
for n, a in multi:
    for i in range(len(a) - 1):
        name_pairs[(pname(a[i]), pname(a[i + 1]))] += 1

check("160 distinct name pairs", len(name_pairs) == 160,
      str(len(name_pairs)))
check("commonest name pair path->path_len 19",
      name_pairs[("path", "path_len")] == 19
      and name_pairs.most_common(1)
      == [(("path", "path_len"), 19)],
      str(name_pairs.most_common(3)))

check("README index lists param pair audit",
      "scripts/param_pair_contract_audit.py" in readme)
check("ci.yml runs param pair audit",
      "python3 scripts/param_pair_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
