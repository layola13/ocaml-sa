#!/usr/bin/env python3
"""Audit: extern family by parameter type presence.

Family/return and family/arity joints are pinned in the
sibling audits. A host registering exits family by family
also needs the input side: which parameter types does a
family ever take, so its marshaller can be written once
per family or must be read exit by exit?

- 39 families by 7 parameter types (ptr, u64, i64, i32,
  u32, u16, f64) = 273 cells, only 88 occupied. No family
  uses all 7 types; pty is widest at 6 (everything but
  f64), term next at 5, five families at 4.
- Type spread across families: ptr 27, u64 23, i32 16,
  i64 13, u32 7, and f64 / u16 in exactly one family
  each (math, pty). A host that handles ptr+u64+i32
  covers the input vocabulary of all but the u32 seven
  families, math and pty's resize pair.
- 11 families are mono-type covering 37 exits, plus last
  with no parameters at all: math f64-only (20), signal
  i64-only (3), modstate u64-only (2), and eight
  singletons plus signal/time. Contrast family/arity, where 25 mono
  families cover only 28 exits: on the input-type side
  the mono set is smaller but carries the biggest family.
- 12 families never take ptr (alarm, dup2, fchmod,
  fcntl, ioctl, last, math, modstate, net, signal, time,
  umask), so a third of the registry needs no pointer
  marshalling at all; the other 27 families hold all 81
  ptr-taking exits.
- u32 is the narrow-vocabulary type with real spread:
  7 families, std_net widest at 6 exits, fs 4, std_fs
  and term 2 each, net/pty/std_process 1 each. i64
  (13 families) is narrower than i32 (16) despite being
  the default signed word on the return side.

This audit pins the joint table so a family gaining a
new parameter type, or f64/u16 escaping math/pty, is a
visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 39 families, 7
  parameter types, 88 of 273 joint cells occupied;
- type family spread ptr 27, u64 23, i32 16, i64 13,
  u32 7, f64 1 (math), u16 1 (pty);
- 11 mono-type families covering 37 exits, last empty;
- pty widest at 6 types, term 5, five families at 4;
- 12 families never take ptr;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/family_param_type_joint_contract_audit.py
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
    tab.setdefault(fam(name), collections.Counter()).update(
        set(ptypes(params)))
joint = {f: dict(c) for f, c in tab.items()}
types = sorted({t for v in joint.values() for t in v})

check("39 families, 7 parameter types, 88 of 273 cells occupied",
      len(joint) == 39
      and types == ["f64", "i32", "i64", "ptr", "u16", "u32", "u64"]
      and sum(len(v) for v in joint.values()) == 88,
      str((types, sorted(joint.items()))))
check("type family spread pinned exact",
      {t: sum(1 for v in joint.values() if t in v) for t in types}
      == {"ptr": 27, "u64": 23, "i32": 16, "i64": 13,
          "u32": 7, "f64": 1, "u16": 1})
check("f64 only in math, u16 only in pty",
      {f: v["f64"] for f, v in joint.items() if "f64" in v}
      == {"math": 20}
      and {f: v["u16"] for f, v in joint.items() if "u16" in v}
      == {"pty": 2})
mono = [f for f, v in joint.items() if len(v) == 1]
check("11 mono-type families covering 37 exits; last empty",
      len(mono) == 11
      and sum(sizes[f] for f in mono) == 37
      and joint["last"] == {}
      and sorted(f for f, v in joint.items() if not v) == ["last"])
check("mono tables exact: math f64, signal i64, modstate u64",
      joint["math"] == {"f64": 20}
      and joint["signal"] == {"i64": 3}
      and joint["modstate"] == {"u64": 2}
      and sorted(f for f in mono if sizes[f] == 1)
      == ["alarm", "dup2", "fchmod", "ioctl", "sigpending",
          "umask", "x25519"]
      and sizes["signal"] == 4 and sizes["time"] == 4
      and joint["time"] == {"u64": 1})
check("pty widest at 6 types, table exact; no family at 7",
      joint["pty"] == {"i32": 1, "i64": 1, "ptr": 8,
                       "u16": 2, "u32": 1, "u64": 10}
      and max(len(v) for v in joint.values()) == 6)
check("term at 5 types; five families at 4, named",
      joint["term"] == {"i32": 1, "i64": 1, "ptr": 5,
                        "u32": 2, "u64": 7}
      and sorted(f for f, v in joint.items() if len(v) == 4)
      == ["fs", "std_fs", "std_net", "std_process", "unix"])
check("type-count distribution pinned exact",
      collections.Counter(len(v) for v in joint.values())
      == {0: 1, 1: 11, 2: 14, 3: 6, 4: 5, 5: 1, 6: 1})
check("12 families never take ptr, named",
      sorted(f for f, v in joint.items() if "ptr" not in v)
      == ["alarm", "dup2", "fchmod", "fcntl", "ioctl", "last",
          "math", "modstate", "net", "signal", "time", "umask"]
      and sum(v.get("ptr", 0) for v in joint.values()) == 81)
check("u32 in 7 families, std_net widest, table exact",
      {f: v["u32"] for f, v in joint.items() if "u32" in v}
      == {"fs": 4, "net": 1, "pty": 1, "std_fs": 2,
          "std_net": 6, "std_process": 1, "term": 2})
check("presence totals: u64 83, ptr 81, i32 26, f64 20, u32 17",
      {t: sum(v.get(t, 0) for v in joint.values()) for t in types}
      == {"f64": 20, "i32": 26, "i64": 16, "ptr": 81,
          "u16": 2, "u32": 17, "u64": 83})

check("README index lists family param type joint audit",
      "scripts/family_param_type_joint_contract_audit.py" in readme)
check("ci.yml runs family param type joint audit",
      "python3 scripts/family_param_type_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
