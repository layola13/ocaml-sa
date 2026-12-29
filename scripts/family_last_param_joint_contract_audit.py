#!/usr/bin/env python3
"""Audit: extern family by last-parameter type.

The family/first-parameter joint is pinned in the sibling
audit. A host registering exits family by family also
marshals the tail argument, which is where out-pointers,
mode/flags words and narrow widths collect: is the tail
marshaller one shape per family, or must it be read exit by
exit? Zero-parameter exits count as a "none" last type.

- 39 families by 8 last types (ptr, u64, i64, i32, u32,
  u16, f64, none) = 312 cells, only 61 occupied. The tail
  vocabulary is one wider than the head's 7: u16 appears
  exactly once, trailing sa_pty_resize, and never leads.
- Last-type spread across families: ptr 19, u64 12,
  i32/i64 9 each, none 7, u32 3, f64/u16 1 each. Totals:
  ptr 54, u64 29, f64 20, i32/none 14, i64 12, u32 6,
  u16 1. Against the head (ptr 48, u64 42) the tail is
  ptr-heavy and u64-light: handles lead, buffers trail.
- 27 families are mono-last covering 50 exits, 22 of them
  singletons; the multi-exit mono families are math f64
  (20), aes/ecdsa/std_fd ptr (2 each) and modstate u64
  (2). fd, mono-first (i32 3), is not mono-last (i32 1 /
  i64 2); std_fd flips the other way.
- Four families tie widest at 4 last types -- fs, pty,
  thr, unix -- where the head had term alone at 4. fs is
  the sharpest head/tail contrast: two first types cover
  it whole, but its tail splits u64 8 / u32 4 / ptr 1 /
  i64 1. std_net likewise goes from two first types to
  three last types, ptr 12 of 15.
- 20 families never end in ptr, so over half the registry
  needs no tail pointer path; u32 trails only in fs (4),
  net and pty (1 each).

This audit pins the joint table so a family gaining a new
last type, or u16/u32 trailing somewhere new, is a visible
host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 families, 8 last
  types, 61 of 312 joint cells occupied;
- last-type family spread ptr 19, u64 12, i32 9, i64 9,
  none 7, u32 3, f64 1 (math), u16 1 (pty);
- 27 mono-last families covering 50 exits, 22 singletons;
- fs/pty/thr/unix widest at 4 last types, none at 5+;
- 20 families never end in ptr;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/family_last_param_joint_contract_audit.py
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


def fam(n):
    parts = n.split("_")
    return "std_" + parts[2] if n.startswith("sa_std_") else parts[1]


def ptypes(params):
    if not params.strip():
        return []
    return [t.rsplit(":", 1)[-1].strip() for t in params.split(",")]


tab = {}
sizes = collections.Counter()
for name, params, _ret in decls:
    sizes[fam(name)] += 1
    ps = ptypes(params)
    tab.setdefault(fam(name), collections.Counter())[
        ps[-1] if ps else "none"] += 1
joint = {f: dict(c) for f, c in tab.items()}
types = sorted({t for v in joint.values() for t in v})

check("39 families, 8 last types, 61 of 312 cells occupied",
      len(joint) == 39
      and types == ["f64", "i32", "i64", "none", "ptr",
                    "u16", "u32", "u64"]
      and sum(len(v) for v in joint.values()) == 61,
      str((types, sorted(joint.items()))))
check("last-type family spread pinned exact",
      {t: sum(1 for v in joint.values() if t in v) for t in types}
      == {"ptr": 19, "u64": 12, "i32": 9, "i64": 9,
          "none": 7, "u32": 3, "f64": 1, "u16": 1})
check("f64 trails only math, u16 trails only pty resize",
      {f: v["f64"] for f, v in joint.items() if "f64" in v}
      == {"math": 20}
      and {f: v["u16"] for f, v in joint.items() if "u16" in v}
      == {"pty": 1}
      and [n for n, p, _r in decls if ptypes(p)[-1:] == ["u16"]]
      == ["sa_pty_resize"])
check("u32 trails only fs/net/pty, six exits named",
      {f: v["u32"] for f, v in joint.items() if "u32" in v}
      == {"fs": 4, "net": 1, "pty": 1}
      and sorted(n for n, p, _r in decls
                 if ptypes(p)[-1:] == ["u32"])
      == ["sa_fs_chown", "sa_fs_create_dir_mode",
          "sa_fs_fchown", "sa_fs_mkfifo",
          "sa_net_tcp_stream_shutdown", "sa_pty_kill"])
mono = [f for f, v in joint.items() if len(v) == 1]
check("27 mono-last families covering 50 exits, 22 singletons",
      len(mono) == 27
      and sum(sizes[f] for f in mono) == 50
      and sum(1 for f in mono if sizes[f] == 1) == 22)
check("multi-exit mono tables exact: math, aes, ecdsa, std_fd, modstate",
      sorted((f, sizes[f], next(iter(joint[f])))
             for f in mono if sizes[f] > 1)
      == [("aes", 2, "ptr"), ("ecdsa", 2, "ptr"),
          ("math", 20, "f64"), ("modstate", 2, "u64"),
          ("std_fd", 2, "ptr")])
check("fd not mono-last, table exact",
      joint["fd"] == {"i32": 1, "i64": 2})
check("four families widest at 4 last types, named; none at 5+",
      sorted(f for f, v in joint.items() if len(v) == 4)
      == ["fs", "pty", "thr", "unix"]
      and max(len(v) for v in joint.values()) == 4)
check("widest tables exact: fs, pty, thr, unix",
      joint["fs"] == {"i64": 1, "ptr": 1, "u32": 4, "u64": 8}
      and joint["pty"] == {"ptr": 8, "u16": 1, "u32": 1, "u64": 1}
      and joint["thr"] == {"i64": 1, "none": 1, "ptr": 5, "u64": 3}
      and joint["unix"] == {"i32": 5, "i64": 1, "none": 2, "u64": 1})
check("last-type-count distribution pinned exact",
      collections.Counter(len(v) for v in joint.values())
      == {1: 27, 2: 6, 3: 2, 4: 4})
check("std_net three last types ptr-heavy; term three",
      joint["std_net"] == {"i32": 2, "ptr": 12, "u64": 1}
      and joint["term"] == {"i64": 1, "ptr": 4, "u64": 4}
      and joint["env"] == {"none": 2, "u64": 4})
check("20 families never end in ptr, named",
      sorted(f for f, v in joint.items() if "ptr" not in v)
      == ["access", "alarm", "chmod", "crypto", "dup2", "env",
          "fchmod", "fcntl", "fd", "io", "ioctl", "last",
          "math", "modstate", "net", "pipe", "signal", "time",
          "umask", "unix"]
      and sum(v.get("ptr", 0) for v in joint.values()) == 54)
check("none in 7 families, table exact",
      {f: v["none"] for f, v in joint.items() if "none" in v}
      == {"env": 2, "last": 1, "signal": 1, "std_process": 4,
          "thr": 1, "time": 3, "unix": 2})
check("last totals: ptr 54, u64 29, f64 20, i32/none 14",
      {t: sum(v.get(t, 0) for v in joint.values()) for t in types}
      == {"f64": 20, "i32": 14, "i64": 12, "none": 14,
          "ptr": 54, "u16": 1, "u32": 6, "u64": 29})

check("README index lists family last param joint audit",
      "scripts/family_last_param_joint_contract_audit.py" in readme)
check("ci.yml runs family last param joint audit",
      "python3 scripts/family_last_param_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
