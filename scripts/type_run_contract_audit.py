#!/usr/bin/env python3
"""Audit: the extern parameter type-run census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) may try to compress
marshalling by type runs -- one converter per run of
same-typed parameters, or a per-declaration type set.
The census says runs barely exist on this surface:

- Longest same-type run per declaration: 0 params x14,
  run 1 x101, run 2 x27, run 3 x6, run 4 x2. So 101
  declarations change type at every step, and no run
  exceeds 4. The two run-4 declarations are exactly
  sa_fs_chown and sa_fs_fchown (four u32 in a row:
  uid/gid and their follow flags); run 3 is six named
  declarations (x25519 ptrs, open_options u32s,
  dir_entries_entry ptrs, setitimer/ioctl i64s,
  dup2 i32s).
- Distinct types per declaration: 0 x14, 1 x52, 2 x63,
  3 x17, 4 x4, never more. But the 52 single-type
  declarations are mostly trivial: 41 take one
  parameter. Only 11 multi-parameter declarations are
  homogeneous (x25519, modstate_set_u64,
  fs_file_truncate, unix_pair, ioctl, unix_kill,
  unix_setpgid, dup2, fchmod, atan2, hypot), pinned
  exact below. The four 4-type declarations are
  file_seek, getsockopt_int, setsockopt and
  spawn_command_ext -- the widest type vocabulary a
  host marshaller must interleave in one call.
- Type presence across declarations is lopsided: u64
  appears in 83 declarations, ptr in 81, i32 in 26,
  f64 in 20, u32 in 17, i64 in 16, u16 in 2. ptr and
  u64 together cover 64 declarations; 50 declarations
  contain neither (14 parameterless readings, the
  math family, and the i32 process/signal family),
  so a host dispatching only on ptr/u64 shapes still
  owes a third of the surface another path.

This audit pins the run distribution, the homogeneous
set, the 4-type set and per-type presence so a new
declaration that introduces a long same-type run, a
fifth type in one call, or a new homogeneous shape is
a visible decision for host marshalling.

Pinned, 2026-12-30:
- exactly 150 extern declarations; longest-run
  distribution 0:14 1:101 2:27 3:6 4:2, run-4 exactly
  chown/fchown, run-3 exactly the six named;
- distinct-type distribution 0:14 1:52 2:63 3:17 4:4;
  11 multi-parameter homogeneous declarations and
  four 4-type declarations, both pinned exact;
- type presence u64:83 ptr:81 i32:26 f64:20 u32:17
  i64:16 u16:2; ptr+u64 together 64, neither 50;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/type_run_contract_audit.py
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

rows = []
for name, params, _ret in decls:
    types = [p.rsplit(":", 1)[-1].strip()
             for p in params.split(",") if p.strip()]
    rows.append((name, types))


def max_run(types):
    if not types:
        return 0
    best = cur = 1
    for a, b in zip(types, types[1:]):
        cur = cur + 1 if a == b else 1
        best = max(best, cur)
    return best


runs = collections.Counter(max_run(t) for _n, t in rows)
check("longest-run distribution 0:14 1:101 2:27 3:6 4:2",
      dict(runs) == {0: 14, 1: 101, 2: 27, 3: 6, 4: 2},
      str(sorted(runs.items())))
check("run-4 exactly chown/fchown u32 quads",
      {n for n, t in rows if max_run(t) == 4}
      == {"sa_fs_chown", "sa_fs_fchown"},
      str([n for n, t in rows if max_run(t) == 4]))
check("run-3 set pinned exact (6)",
      {n for n, t in rows if max_run(t) == 3}
      == {"sa_x25519", "sa_std_fs_open_options",
          "sa_fs_dir_entries_entry", "sa_setitimer",
          "sa_ioctl", "sa_dup2"},
      str([n for n, t in rows if max_run(t) == 3]))

distinct = collections.Counter(len(set(t)) for _n, t in rows)
check("distinct-type distribution 0:14 1:52 2:63 3:17 4:4",
      dict(distinct) == {0: 14, 1: 52, 2: 63, 3: 17, 4: 4},
      str(sorted(distinct.items())))
check("multi-param homogeneous set pinned exact (11)",
      {n for n, t in rows if len(t) >= 2 and len(set(t)) == 1}
      == {"sa_x25519", "sa_modstate_set_u64",
          "sa_fs_file_truncate", "sa_std_net_unix_pair",
          "sa_ioctl", "sa_unix_kill", "sa_unix_setpgid",
          "sa_dup2", "sa_fchmod", "sa_math_atan2",
          "sa_math_hypot"},
      str([n for n, t in rows
           if len(t) >= 2 and len(set(t)) == 1]))
check("41 single-parameter declarations",
      sum(1 for _n, t in rows if len(t) == 1) == 41,
      str(sum(1 for _n, t in rows if len(t) == 1)))
check("4-type set pinned exact (4)",
      {n for n, t in rows if len(set(t)) == 4}
      == {"sa_std_fs_file_seek",
          "sa_std_net_socket_getsockopt_int",
          "sa_std_net_socket_setsockopt",
          "sa_std_process_spawn_command_ext"},
      str([n for n, t in rows if len(set(t)) == 4]))

presence = {ty: sum(1 for _n, t in rows if ty in t)
            for ty in ("u64", "ptr", "i32", "f64",
                       "u32", "i64", "u16")}
check("type presence u64:83 ptr:81 i32:26 f64:20 u32:17 i64:16 u16:2",
      presence == {"u64": 83, "ptr": 81, "i32": 26,
                   "f64": 20, "u32": 17, "i64": 16, "u16": 2},
      str(presence))
check("ptr+u64 together 64, neither 50",
      sum(1 for _n, t in rows if "ptr" in t and "u64" in t) == 64
      and sum(1 for _n, t in rows
              if "ptr" not in t and "u64" not in t) == 50,
      "%d/%d" % (sum(1 for _n, t in rows
                     if "ptr" in t and "u64" in t),
                 sum(1 for _n, t in rows
                     if "ptr" not in t and "u64" not in t)))

check("README index lists type run audit",
      "scripts/type_run_contract_audit.py" in readme)
check("ci.yml runs type run audit",
      "python3 scripts/type_run_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
