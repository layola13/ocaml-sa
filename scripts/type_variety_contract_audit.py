#!/usr/bin/env python3
"""Audit: the extern per-declaration type-variety census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) meets seven parameter
types in total, but no single declaration comes close
to using them all. The variety census:

- Distinct types per declaration: 0 types 14 (the
  parameterless exits), 1 type 52, 2 types 63,
  3 types 17, 4 types exactly 4, and none with 5 or
  more. The four 4-type declarations are
  sa_std_fs_file_seek, sa_std_net_socket_getsockopt_int,
  sa_std_net_socket_setsockopt and
  sa_std_process_spawn_command_ext; a generic
  marshaller never juggles more than four kinds in
  one call.
- Single-type declarations by type: f64 20 (the math
  family), u64 12, i32 8, ptr 6, i64 6. u32 and u16
  never stand alone: they only ride along with other
  types, so a host sees them only in mixed company.
- Pure homogeneous multi-parameter declarations are
  rare: exactly 11, from sa_x25519 (ptr,ptr,ptr) and
  sa_ioctl / sa_dup2 (three i64 / three i32) down to
  pairs like sa_math_atan2. Most repetition is mixed:
  60 declarations repeat some type, accounting for
  120 parameter slots beyond the distinct count, out
  of 365 parameters in total.
- The deepest repetition is the aes_gcm pair, six
  ptr parameters each; six more declarations repeat
  one type four times (ecdsa verify pair, chown pair,
  spawn_command_ext, pty_spawn_cwd). No declaration
  repeats a type five times: the depth ladder is
  6, then 4, with 5 empty. 35 multi-parameter
  declarations repeat nothing at all.

This audit pins the variety distribution, the 4-type
provenance, the homogeneous set and the repetition
depths so a new declaration mixing five types, or
repeating one type five times, is a visible decision
for host marshalling.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 365 parameters;
- distinct-type distribution 0:14 1:52 2:63 3:17 4:4,
  none at 5 or more;
- 4-type declarations exactly file_seek,
  getsockopt_int, setsockopt, spawn_command_ext;
- single-type by type f64:20 u64:12 i32:8 ptr:6
  i64:6, u32 and u16 never single;
- 11 homogeneous multi-parameter declarations;
- 60 declarations with a repeat, 120 excess slots,
  max repeat 6 (aes_gcm pair), six at 4, none at 5,
  35 repeat-free multi-parameter declarations;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/type_variety_contract_audit.py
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
check("365 parameters in total",
      sum(len(t) for _, t in typed) == 365,
      str(sum(len(t) for _, t in typed)))

variety = collections.Counter(len(set(t)) for _, t in typed)
check("distinct-type distribution 0:14 1:52 2:63 3:17 4:4",
      dict(variety) == {0: 14, 1: 52, 2: 63, 3: 17, 4: 4},
      str(sorted(variety.items())))
check("no declaration mixes 5 or more types",
      max(variety) == 4, str(max(variety)))

four = sorted(n for n, t in typed if len(set(t)) == 4)
check("4-type declarations pinned",
      four == ["sa_std_fs_file_seek",
               "sa_std_net_socket_getsockopt_int",
               "sa_std_net_socket_setsockopt",
               "sa_std_process_spawn_command_ext"],
      str(four))

single = collections.Counter(t[0] for _, t in typed
                             if len(set(t)) == 1)
check("single-type by type f64:20 u64:12 i32:8 ptr:6 i64:6",
      dict(single) == {"f64": 20, "u64": 12, "i32": 8,
                       "ptr": 6, "i64": 6},
      str(sorted(single.items())))
check("u32 and u16 never stand alone",
      "u32" not in single and "u16" not in single)

homog = sorted(n for n, t in typed
               if len(t) > 1 and len(set(t)) == 1)
check("11 homogeneous multi-parameter declarations",
      homog == ["sa_dup2", "sa_fchmod", "sa_fs_file_truncate",
                "sa_ioctl", "sa_math_atan2", "sa_math_hypot",
                "sa_modstate_set_u64", "sa_std_net_unix_pair",
                "sa_unix_kill", "sa_unix_setpgid", "sa_x25519"],
      str(homog))

with_repeat = [n for n, t in typed if len(t) > len(set(t))]
excess = sum(len(t) - len(set(t)) for _, t in typed)
check("60 declarations repeat a type, 120 excess slots",
      len(with_repeat) == 60 and excess == 120,
      "%d %d" % (len(with_repeat), excess))

depth = {}
for n, t in typed:
    if t:
        depth[n] = max(collections.Counter(t).values())
check("max repeat 6 exactly the aes_gcm pair",
      sorted(n for n, d in depth.items() if d == 6)
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt"])
check("no declaration repeats a type 5 times",
      all(d != 5 for d in depth.values()))
check("six declarations repeat one type 4 times",
      sorted(n for n, d in depth.items() if d == 4)
      == ["sa_ecdsa_p256_verify", "sa_ecdsa_p384_verify",
          "sa_fs_chown", "sa_fs_fchown", "sa_pty_spawn_cwd",
          "sa_std_process_spawn_command_ext"],
      str(sorted(n for n, d in depth.items() if d == 4)))
check("35 repeat-free multi-parameter declarations",
      sum(1 for _, t in typed
          if len(t) >= 2 and len(t) == len(set(t))) == 35)

check("README index lists type variety audit",
      "scripts/type_variety_contract_audit.py" in readme)
check("ci.yml runs type variety audit",
      "python3 scripts/type_variety_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
