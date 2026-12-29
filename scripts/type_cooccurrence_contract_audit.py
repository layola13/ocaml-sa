#!/usr/bin/env python3
"""Audit: the extern parameter type co-occurrence census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) meets seven parameter
types, so 21 type pairs could in principle share one
declaration. Only 12 ever do; 9 pairs never co-occur,
and the matrix is far from uniform:

- ptr+u64 dominates: 64 declarations mix a pointer
  with a u64 (byte string plus length, handle plus
  out slot). The runner-up, u32+u64, has only 16,
  then i32+ptr 14 and ptr+u32 12. A generic
  marshaller tuned for ptr/u64 mixing covers the
  bulk of the multi-type surface.
- f64 co-occurs with nothing: all six f64 pairs are
  zero, because the 20 math declarations take f64
  parameters only. A float never shares a signature
  with a pointer, handle or flag word.
- u16 is nearly as isolated: it co-occurs only with
  ptr (1 declaration, sa_pty_spawn_cwd) and u64
  (2, spawn_cwd and sa_pty_resize), never with
  i32/i64/u32. Terminal geometry rides with a
  handle and a path, nothing else.
- The rarest live pair is i64+u32, exactly one
  declaration (sa_std_fs_file_seek, which is also
  one of only two i64+u64 declarations, with
  sa_fs_set_times_ms). Signed 64-bit parameters
  almost never mix with unsigned widths.
- 84 declarations carry at least two distinct
  parameter types and account for 138 pair
  incidences; the other 66 (52 single-type, 14
  parameterless) contribute none.

This audit pins the full 12-pair matrix, the 9 zero
pairs and the rare-pair provenance so a new
declaration mixing f64 with anything, or u16 with a
signed width, is a visible decision for host
marshalling.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 7 parameter
  types, 21 possible pairs, 12 present, 9 absent;
- pair matrix exactly ptr+u64:64 u32+u64:16
  i32+ptr:14 ptr+u32:12 i32+u64:10 i64+ptr:8
  i32+i64:4 i32+u32:4 i64+u64:2 u16+u64:2
  i64+u32:1 ptr+u16:1;
- absent pairs exactly the six f64 pairs plus
  i32+u16, i64+u16, u16+u32;
- i64+u32 provenance exactly sa_std_fs_file_seek;
  ptr+u16 exactly sa_pty_spawn_cwd;
- 84 multi-type declarations, 138 incidences;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/type_cooccurrence_contract_audit.py
"""

import collections
import itertools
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
    return {x.rsplit(":", 1)[-1].strip()
            for x in params.split(",") if x.strip()}


all_types = set()
pairs = collections.Counter()
where = collections.defaultdict(list)
multi = 0
for name, params, _ret in decls:
    types = param_types(params)
    all_types |= types
    if len(types) >= 2:
        multi += 1
    for pair in itertools.combinations(sorted(types), 2):
        pairs[pair] += 1
        where[pair].append(name)

check("7 parameter types", len(all_types) == 7, str(sorted(all_types)))
check("12 of 21 pairs present", len(pairs) == 12, str(len(pairs)))

expected = {
    ("ptr", "u64"): 64, ("u32", "u64"): 16,
    ("i32", "ptr"): 14, ("ptr", "u32"): 12,
    ("i32", "u64"): 10, ("i64", "ptr"): 8,
    ("i32", "i64"): 4, ("i32", "u32"): 4,
    ("i64", "u64"): 2, ("u16", "u64"): 2,
    ("i64", "u32"): 1, ("ptr", "u16"): 1,
}
expected = {tuple(sorted(k)): v for k, v in expected.items()}
check("pair matrix pinned", dict(pairs) == expected,
      str(sorted(pairs.items())))

absent = {p for p in itertools.combinations(sorted(all_types), 2)
          if p not in pairs}
check("9 absent pairs: six f64 plus i32/i64/u32 with u16",
      absent == {tuple(sorted(p)) for p in [
          ("f64", "i32"), ("f64", "i64"), ("f64", "ptr"),
          ("f64", "u16"), ("f64", "u32"), ("f64", "u64"),
          ("i32", "u16"), ("i64", "u16"), ("u16", "u32")]},
      str(sorted(absent)))
check("f64 co-occurs with nothing",
      all("f64" not in p for p in pairs))
check("i64+u32 exactly sa_std_fs_file_seek",
      where[tuple(sorted(("i64", "u32")))]
      == ["sa_std_fs_file_seek"],
      str(where[tuple(sorted(("i64", "u32")))]))
check("ptr+u16 exactly sa_pty_spawn_cwd",
      where[tuple(sorted(("ptr", "u16")))] == ["sa_pty_spawn_cwd"],
      str(where[tuple(sorted(("ptr", "u16")))]))
check("84 multi-type declarations, 138 pair incidences",
      multi == 84 and sum(pairs.values()) == 138,
      "%d %d" % (multi, sum(pairs.values())))

check("README index lists type co-occurrence audit",
      "scripts/type_cooccurrence_contract_audit.py" in readme)
check("ci.yml runs type co-occurrence audit",
      "python3 scripts/type_cooccurrence_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
