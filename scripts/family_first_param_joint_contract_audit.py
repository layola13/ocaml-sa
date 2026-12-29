#!/usr/bin/env python3
"""Audit: extern family by first-parameter type.

Family/return, family/arity and family/parameter-type
joints are pinned in the sibling audits. A host registering
exits family by family also dispatches on the first
argument: is the entry marshaller one shape per family, or
must it be read exit by exit? Zero-parameter exits count as
a "none" first type, since a family mixing none with real
first types still needs two entry paths.

- 39 families by 7 first types (ptr, u64, i64, i32, u32,
  f64, none) = 273 cells, only 57 occupied. u16 never
  leads (it only trails sa_pty_resize), and u32 leads
  exactly once, in term (sa_term_epoll_create).
- First-type spread across families: ptr 20, u64 12,
  i32 9, i64 7, none 7, f64 1 (math), u32 1 (term).
  Totals: ptr 48, u64 42, f64 20, i32 16, none 14,
  i64 9, u32 1. The signed word i64, dominant on the
  return side, almost never leads.
- 27 families are mono-first covering 51 exits, but 22 of
  them are singletons; the multi-exit mono families are
  math f64 (20), fd i32 (3), aes/ecdsa ptr (2 each) and
  modstate u64 (2). Contrast family/parameter-type, where
  11 mono families cover 37 exits: narrowing to the first
  slot makes more families look uniform than they are.
- term is the only family with 4 first types (u64 6,
  ptr/i64/u32 1 each); pty, std_process, thr and unix sit
  at 3. The big families split cleanly in two: fs ptr 9 /
  u64 5, std_net u64 9 / ptr 6 -- a host can register
  those two entry shapes and cover both families whole.
- 19 families never lead with ptr, so just under half the
  registry needs no pointer entry path; zero-parameter
  exits sit in only 7 families (std_process 4, time 3,
  env/unix 2, last/signal/thr 1).

This audit pins the joint table so a family gaining a new
first type, or u16/u32 leading somewhere new, is a visible
host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 families, 7 first
  types, 57 of 273 joint cells occupied;
- first-type family spread ptr 20, u64 12, i32 9, i64 7,
  none 7, f64 1 (math), u32 1 (term); u16 never first;
- 27 mono-first families covering 51 exits, 22 singletons;
- term widest at 4 first types, four families at 3;
- 19 families never lead with ptr;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/family_first_param_joint_contract_audit.py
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
        ps[0] if ps else "none"] += 1
joint = {f: dict(c) for f, c in tab.items()}
types = sorted({t for v in joint.values() for t in v})

check("39 families, 7 first types, 57 of 273 cells occupied",
      len(joint) == 39
      and types == ["f64", "i32", "i64", "none", "ptr", "u32", "u64"]
      and sum(len(v) for v in joint.values()) == 57,
      str((types, sorted(joint.items()))))
check("first-type family spread pinned exact",
      {t: sum(1 for v in joint.values() if t in v) for t in types}
      == {"ptr": 20, "u64": 12, "i32": 9, "i64": 7,
          "none": 7, "f64": 1, "u32": 1})
check("f64 leads only math, u32 leads only term epoll_create",
      {f: v["f64"] for f, v in joint.items() if "f64" in v}
      == {"math": 20}
      and {f: v["u32"] for f, v in joint.items() if "u32" in v}
      == {"term": 1}
      and [n for n, p, _r in decls if ptypes(p)[:1] == ["u32"]]
      == ["sa_term_epoll_create"]
      and all("u16" not in v for v in joint.values()))
mono = [f for f, v in joint.items() if len(v) == 1]
check("27 mono-first families covering 51 exits, 22 singletons",
      len(mono) == 27
      and sum(sizes[f] for f in mono) == 51
      and sum(1 for f in mono if sizes[f] == 1) == 22)
check("multi-exit mono tables exact: math, fd, aes, ecdsa, modstate",
      sorted((f, sizes[f], next(iter(joint[f])))
             for f in mono if sizes[f] > 1)
      == [("aes", 2, "ptr"), ("ecdsa", 2, "ptr"),
          ("fd", 3, "i32"), ("math", 20, "f64"),
          ("modstate", 2, "u64")])
check("term widest at 4 first types, table exact; none at 5+",
      joint["term"] == {"i64": 1, "ptr": 1, "u32": 1, "u64": 6}
      and max(len(v) for v in joint.values()) == 4)
check("four families at 3 first types, named; tables exact",
      sorted(f for f, v in joint.items() if len(v) == 3)
      == ["pty", "std_process", "thr", "unix"]
      and joint["pty"] == {"i64": 1, "ptr": 1, "u64": 9}
      and joint["thr"] == {"none": 1, "ptr": 5, "u64": 4}
      and joint["unix"] == {"i32": 6, "none": 2, "ptr": 1}
      and joint["std_process"] == {"none": 4, "ptr": 2, "u64": 2})
check("first-type-count distribution pinned exact",
      collections.Counter(len(v) for v in joint.values())
      == {1: 27, 2: 7, 3: 4, 4: 1})
check("big families split in two: fs ptr/u64, std_net u64/ptr",
      joint["fs"] == {"ptr": 9, "u64": 5}
      and joint["std_net"] == {"ptr": 6, "u64": 9}
      and joint["env"] == {"none": 2, "ptr": 4})
check("19 families never lead with ptr, named",
      sorted(f for f, v in joint.items() if "ptr" not in v)
      == ["alarm", "dup2", "fchmod", "fcntl", "fd", "fstat",
          "getitimer", "io", "ioctl", "last", "math", "modstate",
          "net", "setitimer", "signal", "sigprocmask", "std_fd",
          "time", "umask"]
      and sum(v.get("ptr", 0) for v in joint.values()) == 48)
check("none in 7 families, table exact",
      {f: v["none"] for f, v in joint.items() if "none" in v}
      == {"env": 2, "last": 1, "signal": 1, "std_process": 4,
          "thr": 1, "time": 3, "unix": 2})
check("first totals: ptr 48, u64 42, f64 20, i32 16, none 14",
      {t: sum(v.get(t, 0) for v in joint.values()) for t in types}
      == {"f64": 20, "i32": 16, "i64": 9, "none": 14,
          "ptr": 48, "u32": 1, "u64": 42})

check("README index lists family first param joint audit",
      "scripts/family_first_param_joint_contract_audit.py" in readme)
check("ci.yml runs family first param joint audit",
      "python3 scripts/family_first_param_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
