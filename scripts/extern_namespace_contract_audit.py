#!/usr/bin/env python3
"""Audit: the extern namespace census.

A host implementing the backend exits (sunny's JS host,
xiaohuoche's WASM host) registers 150 names. The names
look like a clean two-level namespace. They are not one:

- Only 32 of the 150 carry the sa_std_ prefix, in four
  subfamilies: net 15, process 8, fs 7, fd 2. The other
  118 hang directly under sa_. std_ marks where the exit
  came from (the sa_std layer), not a capability tier a
  host can route on: sa_std_net_tcp_connect and the lone
  sa_net_tcp_stream_shutdown are the same socket family
  split across the two layers.
- Three family names occur in both layers: fs (sa_fs_*
  14 against sa_std_fs_* 7), fd (3 against 2) and net
  (1 against 15). Stripping std_ happens not to collide
  any full name today, but a host that keys its registry
  by family-after-stripping merges two different exit
  sets and will silently misfile the next std exit.
- 18 names have no family segment at all: two-token bare
  POSIX names (sa_pipe, sa_stat, sa_fcntl, sa_umask and
  kin) plus sa_md5 and sa_x25519. A host that parses
  sa_<family>_<verb> gets family=pipe, verb=missing for
  exactly these.
- 12 names carry digits, and the digits are load-bearing
  (md5, x25519, p256/p384, log2/log10, expm1/log1p,
  atan2, dup2, the two u64 modstate exits): a host that
  normalizes or strips digits aliases distinct exits.
- Token counts run 2 to 7 (2:18 3:57 4:41 5:25 6:7
  7:2); the longest name is 37 characters,
  sa_std_net_tcp_stream_set_nonblocking. Registry keys
  must be the full name, never a truncated prefix.

This audit pins the layer split, the family distribution
in both layers, the three cross-layer families, the bare
two-token set and the digit set, so a new exit landing
in the wrong layer, or a family quietly appearing in both
layers, is a visible decision instead of a silent trap.

Pinned, 2026-12-30:
- exactly 150 extern declarations, all names distinct,
  all sa_-prefixed;
- 32 sa_std_* (net 15, process 8, fs 7, fd 2), 118
  direct sa_*;
- direct-layer family distribution exactly as pinned;
- cross-layer families exactly fs, fd, net with the
  counts above; stripping std_ collides no full name;
- 18 bare two-token names, 12 digit-carrying names,
  both sets exact;
- token distribution 2:18 3:57 4:41 5:25 6:7 7:2,
  longest name 37 chars;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/extern_namespace_contract_audit.py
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

names = [m.group(1) for m in re.finditer(
    r"^@extern (sa_[a-z0-9_]+)\(", main_ml, re.M)]
check("150 extern declarations", len(names) == 150, str(len(names)))
check("all names distinct", len(set(names)) == 150)
check("all names sa_-prefixed",
      all(n.startswith("sa_") for n in names))

std = [n for n in names if n.startswith("sa_std_")]
direct = [n for n in names if not n.startswith("sa_std_")]
check("32 sa_std_* and 118 direct sa_*",
      len(std) == 32 and len(direct) == 118,
      "%d std %d direct" % (len(std), len(direct)))

std_fam = collections.Counter(n.split("_")[2] for n in std)
check("std subfamilies net15 process8 fs7 fd2",
      std_fam == collections.Counter(
          {"net": 15, "process": 8, "fs": 7, "fd": 2}),
      str(sorted(std_fam.items())))

direct_fam = collections.Counter(n.split("_")[1] for n in direct)
DIRECT = {"math": 20, "fs": 14, "pty": 11, "thr": 10,
          "term": 9, "unix": 9, "env": 6, "time": 4,
          "signal": 4, "fd": 3, "aes": 2, "ecdsa": 2,
          "modstate": 2, "io": 1, "md5": 1, "x25519": 1,
          "crypto": 1, "last": 1, "net": 1,
          "sigprocmask": 1, "sigpending": 1,
          "setitimer": 1, "getitimer": 1, "ioctl": 1,
          "alarm": 1, "pipe": 1, "dup2": 1, "fcntl": 1,
          "umask": 1, "stat": 1, "lstat": 1, "fstat": 1,
          "access": 1, "chmod": 1, "fchmod": 1}
check("direct-layer family distribution exactly pinned",
      dict(direct_fam) == DIRECT,
      str(sorted(set(direct_fam.items())
                 ^ set(DIRECT.items()))))

cross = sorted(set(std_fam) & set(direct_fam))
check("cross-layer families exactly fd fs net",
      cross == ["fd", "fs", "net"], str(cross))
check("cross-layer counts fs 14/7 fd 3/2 net 1/15",
      [(direct_fam[f], std_fam[f]) for f in ("fs", "fd", "net")]
      == [(14, 7), (3, 2), (1, 15)])
stripped = [n.replace("sa_std_", "sa_", 1)
            if n.startswith("sa_std_") else n for n in names]
check("stripping std_ collides no full name",
      len(set(stripped)) == 150)

BARE = {"sa_md5", "sa_x25519", "sa_sigprocmask",
        "sa_sigpending", "sa_setitimer", "sa_getitimer",
        "sa_ioctl", "sa_alarm", "sa_pipe", "sa_dup2",
        "sa_fcntl", "sa_umask", "sa_stat", "sa_lstat",
        "sa_fstat", "sa_access", "sa_chmod", "sa_fchmod"}
bare = {n for n in names if n.count("_") == 1}
check("18 bare two-token names exactly pinned",
      bare == BARE, str(sorted(bare ^ BARE)))

DIGITS = {"sa_md5", "sa_ecdsa_p256_verify",
          "sa_ecdsa_p384_verify", "sa_x25519",
          "sa_modstate_get_u64", "sa_modstate_set_u64",
          "sa_dup2", "sa_math_log10", "sa_math_log2",
          "sa_math_expm1", "sa_math_log1p",
          "sa_math_atan2"}
digits = {n for n in names if any(c.isdigit() for c in n)}
check("12 digit-carrying names exactly pinned",
      digits == DIGITS, str(sorted(digits ^ DIGITS)))

tokens = collections.Counter(n.count("_") + 1 for n in names)
check("token distribution 2:18 3:57 4:41 5:25 6:7 7:2",
      tokens == collections.Counter(
          {2: 18, 3: 57, 4: 41, 5: 25, 6: 7, 7: 2}),
      str(sorted(tokens.items())))
check("longest name 37 chars, the nonblocking exit",
      max(names, key=len)
      == "sa_std_net_tcp_stream_set_nonblocking"
      and len(max(names, key=len)) == 37)

check("README index lists extern namespace audit",
      "scripts/extern_namespace_contract_audit.py" in readme)
check("ci.yml runs extern namespace audit",
      "python3 scripts/extern_namespace_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
