#!/usr/bin/env python3
"""Audit: the parameter-name census.

A host implementing the backend exits (sunny's JS host,
xiaohuoche's WASM host) reads 150 extern declarations and
365 parameters. The names look like a vocabulary a host
could key marshaling on. They are not one:

- 365 parameters carry only 150 distinct names. 85 names
  occur once (the exit's private vocabulary, hand-read);
  34 names occur at least 3 times and cover 218 of the
  365 parameters. The head of the vocabulary is handle
  x21, path x20, x x20, path_len x19, out_handle x15,
  out x13.
- A name does not fix a width: 15 names are reused with
  different types. sig is i32, ptr and u32; value is i32,
  ptr and u64; handle is u64 twenty times and i64 once;
  fd is i32 eight times and i64 once; len and cap are
  mostly u64 with i64 exceptions. A host that marshals by
  name instead of by the declared type gets exactly these
  wrong, silently.
- The out family is the one name shape that does mean
  something: out and out_* occur 62 times, 61 of them ptr
  slots the host writes through, and the sole exception
  is out_cap, a u64 capacity going in, not a slot. The
  30 distinct out names are pinned by count below.
- The & prefix is near-universal on pointers: 140 of the
  141 ptr parameters are written &name, and the only
  exception is thr_create's *entry, the function pointer.
  No non-ptr parameter carries &. So &name in a
  declaration always means a ptr the host may dereference,
  and *entry is the one ptr that is code, not data.

This audit pins the vocabulary size, the frequency shape,
the multi-type names with their exact type splits, the
out family and the & rule, so a new exit that reuses a
name at a new width, or breaks the out/& shapes, is a
visible decision instead of a silent trap.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 365 parameters, 150
  distinct parameter names;
- frequency distribution 1:85 2:31 3:15 4:6 5:4 6:2 9:1
  13:1 15:1 19:1 20:2 21:1; 34 names at >= 3 covering
  218 parameters;
- the 15 multi-type names exactly as pinned below;
- out/out_* 62 occurrences, 61 ptr plus out_cap u64 in
  sa_std_net_addr_format, 30 distinct names;
- 140 of 141 ptr parameters &-prefixed, *entry in
  sa_thr_create the only exception, no & on non-ptr;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/param_name_contract_audit.py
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

exts = re.findall(r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\) -> (\w+)",
                  main_ml, re.M)
check("150 extern declarations", len(exts) == 150, str(len(exts)))

# (extern, raw name as written, bare name, type)
params = []
for name, plist, _ret in exts:
    for x in plist.split(","):
        x = x.strip()
        if not x:
            continue
        raw, ty = x.rsplit(":", 1)
        raw = raw.strip()
        params.append((name, raw, raw.lstrip("&"), ty.strip()))

check("365 parameters", len(params) == 365, str(len(params)))

names = collections.Counter(bare for _e, _r, bare, _t in params)
check("150 distinct parameter names", len(names) == 150,
      str(len(names)))

freq = collections.Counter(names.values())
check("name frequency distribution exactly pinned",
      freq == collections.Counter(
          {1: 85, 2: 31, 3: 15, 4: 6, 5: 4, 6: 2, 9: 1,
           13: 1, 15: 1, 19: 1, 20: 2, 21: 1}),
      str(sorted(freq.items())))

check("34 names occur >= 3 times covering 218 parameters",
      sum(1 for v in names.values() if v >= 3) == 34
      and sum(v for v in names.values() if v >= 3) == 218)

check("vocabulary head handle21 path20 x20 path_len19 "
      "out_handle15 out13",
      [names[n] for n in ("handle", "path", "x", "path_len",
                          "out_handle", "out")]
      == [21, 20, 20, 19, 15, 13],
      str([names[n] for n in ("handle", "path", "x",
                              "path_len", "out_handle", "out")]))

by_name = collections.defaultdict(collections.Counter)
for _e, _r, bare, ty in params:
    by_name[bare][ty] += 1

MULTI = {
    "arg": {"i64": 2, "u64": 1},
    "cap": {"i64": 1, "u64": 4},
    "data": {"ptr": 1, "u64": 1},
    "events": {"ptr": 1, "u32": 1},
    "fd": {"i32": 8, "i64": 1},
    "file": {"ptr": 1, "u64": 4},
    "flags": {"i32": 2, "u32": 2},
    "handle": {"i64": 1, "u64": 20},
    "how": {"i32": 1, "u32": 1},
    "key": {"ptr": 2, "u64": 2},
    "len": {"i64": 2, "u64": 4},
    "mode": {"i32": 3, "u32": 2},
    "sig": {"i32": 1, "ptr": 2, "u32": 1},
    "timeout_ms": {"i32": 2, "i64": 1},
    "value": {"i32": 1, "ptr": 2, "u64": 1},
}
got_multi = {n: dict(c) for n, c in by_name.items() if len(c) > 1}
check("exactly the 15 pinned multi-type names",
      got_multi == MULTI,
      str(sorted(set(got_multi) ^ set(MULTI))))
for n in sorted(MULTI):
    check("name %s type split exactly pinned" % n,
          dict(by_name[n]) == MULTI[n],
          str(dict(by_name[n])))

out = [p for p in params
       if p[2] == "out" or p[2].startswith("out_")]
check("out/out_* 62 occurrences, 30 distinct names",
      len(out) == 62
      and len(set(p[2] for p in out)) == 30,
      "%d occ %d names" % (len(out),
                           len(set(p[2] for p in out))))
check("out family 61 ptr slots, sole exception out_cap u64",
      collections.Counter(p[3] for p in out)
      == collections.Counter({"ptr": 61, "u64": 1})
      and [(p[0], p[2]) for p in out if p[3] != "ptr"]
      == [("sa_std_net_addr_format", "out_cap")],
      str([(p[0], p[2], p[3]) for p in out if p[3] != "ptr"]))

ptrs = [p for p in params if p[3] == "ptr"]
check("141 ptr parameters, 140 &-prefixed",
      len(ptrs) == 141
      and sum(1 for p in ptrs if p[1].startswith("&")) == 140)
check("sole &-less ptr is *entry in sa_thr_create",
      [(p[0], p[1]) for p in ptrs
       if not p[1].startswith("&")]
      == [("sa_thr_create", "*entry")],
      str([(p[0], p[1]) for p in ptrs
           if not p[1].startswith("&")]))
check("no & prefix on a non-ptr parameter",
      not [p for p in params
           if p[1].startswith("&") and p[3] != "ptr"])

check("README index lists param name audit",
      "scripts/param_name_contract_audit.py" in readme)
check("ci.yml runs param name audit",
      "python3 scripts/param_name_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
