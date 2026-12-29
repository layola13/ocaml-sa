#!/usr/bin/env python3
"""Audit: the extern parameter-position census.

A host implementer writing generic marshalling for the
150 @extern declarations tends to assume positional
conventions: handle first, out slot last. The census
says those conventions are mostly true and exactly
where they break:

- 136 declarations take parameters, 14 take none.
  First-parameter types: ptr 48, u64 42, f64 20,
  i32 16, i64 9, and u32 exactly once
  (sa_term_epoll_create). First-parameter names are
  handle 21 times, path 20, x 20 (the math family),
  fd 9; no single first-argument convention covers
  even a sixth of the surface.
- Last-parameter types: ptr 54, u64 29, f64 20,
  i32 14, i64 12, u32 6, and u16 exactly once
  (sa_pty_resize, rows). The commonest last name is
  x 18 times, then out_handle 14 and out 8.
- Out slots (parameters named out or out_*): 62 of
  them across 50 declarations, 61 ptr and 1 u64
  (out_cap in sa_std_net_addr_format, a capacity,
  not a slot). 48 sit in last position, but 14 do
  not: the aes_gcm pair carries out before cap and
  out_len, dir_entries_entry and addr_format carry
  three out-named parameters each, and
  sa_std_net_unix_pair and sa_pipe put out first.
  A host that assumes the out slot is always the
  final argument mis-marshals those 14.
- 10 declarations carry more than one out-named
  parameter, so "the out slot" is not singular
  either.

This audit pins the first/last distributions, the
out-slot count and the exact non-final out set so a
new exit that breaks a positional convention is a
visible decision for host marshalling, not a silent
misalignment.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 136 with
  parameters, 14 without;
- first types ptr48 u64:42 f64:20 i32:16 i64:9
  u32:1, the u32 exactly sa_term_epoll_create;
- last types ptr54 u64:29 f64:20 i32:14 i64:12
  u32:6 u16:1, the u16 exactly sa_pty_resize;
- first names handle21 path20 x20 fd9; last names
  x18 out_handle14 out8;
- 62 out-named parameters in 50 declarations,
  61 ptr plus 1 u64, 48 final, 14 non-final in
  exactly the pinned set; 10 multi-out declarations;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/param_position_contract_audit.py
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


with_params = [(n, params(p)) for n, p, r in decls if params(p)]
check("136 with parameters, 14 without",
      len(with_params) == 136 and len(decls) - len(with_params) == 14,
      str(len(with_params)))

first_types = collections.Counter(ptype(a[0]) for n, a in with_params)
check("first types ptr48 u64:42 f64:20 i32:16 i64:9 u32:1",
      first_types == collections.Counter(
          {"ptr": 48, "u64": 42, "f64": 20, "i32": 16,
           "i64": 9, "u32": 1}),
      str(sorted(first_types.items())))

check("first u32 is exactly sa_term_epoll_create",
      [n for n, a in with_params if ptype(a[0]) == "u32"]
      == ["sa_term_epoll_create"])

last_types = collections.Counter(ptype(a[-1]) for n, a in with_params)
check("last types ptr54 u64:29 f64:20 i32:14 i64:12 u32:6 u16:1",
      last_types == collections.Counter(
          {"ptr": 54, "u64": 29, "f64": 20, "i32": 14,
           "i64": 12, "u32": 6, "u16": 1}),
      str(sorted(last_types.items())))

check("last u16 is exactly sa_pty_resize",
      [n for n, a in with_params if ptype(a[-1]) == "u16"]
      == ["sa_pty_resize"])

first_names = collections.Counter(pname(a[0]) for n, a in with_params)
check("first names handle21 path20 x20 fd9",
      (first_names["handle"], first_names["path"],
       first_names["x"], first_names["fd"]) == (21, 20, 20, 9),
      str(first_names.most_common(4)))

last_names = collections.Counter(pname(a[-1]) for n, a in with_params)
check("last names x18 out_handle14 out8",
      (last_names["x"], last_names["out_handle"],
       last_names["out"]) == (18, 14, 8),
      str(last_names.most_common(3)))

outs = []
for n, a in with_params:
    for i, x in enumerate(a):
        if pname(x) == "out" or pname(x).startswith("out_"):
            outs.append((n, i, len(a), pname(x), ptype(x)))

check("62 out-named parameters in 50 declarations",
      len(outs) == 62 and len(set(o[0] for o in outs)) == 50,
      "%d in %d" % (len(outs), len(set(o[0] for o in outs))))

check("out types 61 ptr plus 1 u64",
      collections.Counter(o[4] for o in outs)
      == collections.Counter({"ptr": 61, "u64": 1}),
      str(collections.Counter(o[4] for o in outs)))

check("48 out parameters final, 14 non-final",
      sum(1 for o in outs if o[1] == o[2] - 1) == 48
      and sum(1 for o in outs if o[1] != o[2] - 1) == 14)

non_final = [(o[0], o[3]) for o in outs if o[1] != o[2] - 1]
check("non-final out set pinned exact",
      non_final == [
          ("sa_aes_gcm_encrypt", "out"),
          ("sa_aes_gcm_decrypt", "out"),
          ("sa_fs_dir_entries_entry", "out_name_ptr"),
          ("sa_fs_dir_entries_entry", "out_name_len"),
          ("sa_std_net_addr_format", "out"),
          ("sa_std_net_addr_format", "out_cap"),
          ("sa_std_net_addr_list_next", "out_ok"),
          ("sa_std_net_tcp_listen", "out_handle"),
          ("sa_std_net_unix_pair", "out_left"),
          ("sa_pty_winsize", "out_cols"),
          ("sa_pty_try_wait", "out_done"),
          ("sa_unix_waitpid", "out"),
          ("sa_pipe", "out"),
          ("sa_std_net_tcp_accept_addr", "out_stream")],
      str(non_final))

multi = [n for n, c in collections.Counter(
    o[0] for o in outs).items() if c > 1]
check("10 multi-out declarations", len(multi) == 10, str(multi))

check("README index lists param position audit",
      "scripts/param_position_contract_audit.py" in readme)
check("ci.yml runs param position audit",
      "python3 scripts/param_position_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
