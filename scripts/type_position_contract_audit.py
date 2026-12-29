#!/usr/bin/env python3
"""Audit: the extern parameter type by absolute position census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) marshals slot by slot, so
which types can appear at which absolute position is
the shape its per-slot conversion table must cover.
Arity tops out at 12 (sa_std_process_spawn_command_ext
alone), giving positions 0..11:

- Reach shrinks fast: 136 declarations reach position
  0, 95 position 1, 62 position 2, 32 position 3, 16
  position 4, 7 position 5, then 4/4/4/3/1/1.
- Position 0 is ptr 48 / u64 42 / f64 20 led; position
  1 flips to u64 42 over ptr 31 (the length-after-
  pointer slot); from position 2 on ptr leads every
  position it reaches (26/62, 18/32, 7/16, 4/7).
- f64 lives only at positions 0 and 1 (20 + 2) and
  never deeper; i64 thins to 9/2/9/1 and is gone from
  position 4 on; u16 appears exactly once each at
  positions 1, 2, 4, 5 and nowhere else.
- From position 6 on only ptr, u64, u32 and one i32
  (position 8) survive; position 10 is a lone u32 and
  position 11 a lone ptr, both spawn_command_ext.

This audit pins the per-position distributions and the
deep-position extinctions so a new declaration putting
f64 at position 2, i64 at position 4, or u16 anywhere
new is a visible host-marshalling decision, not a
silent one.

Pinned, 2026-12-30:
- exactly 150 extern declarations, max arity 12 held
  by sa_std_process_spawn_command_ext alone;
- per-position reach 136/95/62/32/16/7/4/4/4/3/1/1;
- per-position type distributions pinned exact;
- f64 only at positions 0-1, i64 gone from position
  4, u16 exactly at positions 1/2/4/5 once each;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/type_position_contract_audit.py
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
check("max arity 12, spawn_command_ext alone",
      max(len(t) for _, t in typed) == 12
      and [n for n, t in typed if len(t) == 12]
      == ["sa_std_process_spawn_command_ext"])

by_pos = [collections.Counter(t[i] for _, t in typed if len(t) > i)
          for i in range(12)]
check("per-position reach pinned",
      [sum(c.values()) for c in by_pos]
      == [136, 95, 62, 32, 16, 7, 4, 4, 4, 3, 1, 1],
      str([sum(c.values()) for c in by_pos]))
check("per-position distributions pinned exact",
      [dict(c) for c in by_pos] == [
          {"ptr": 48, "u64": 42, "f64": 20, "i32": 16,
           "i64": 9, "u32": 1},
          {"u64": 42, "ptr": 31, "i32": 12, "u32": 5,
           "i64": 2, "f64": 2, "u16": 1},
          {"ptr": 26, "u64": 11, "u32": 11, "i64": 9,
           "i32": 4, "u16": 1},
          {"ptr": 18, "u64": 7, "u32": 4, "i32": 2,
           "i64": 1},
          {"ptr": 7, "u64": 4, "u32": 4, "u16": 1},
          {"ptr": 4, "u32": 1, "u16": 1, "u64": 1},
          {"u64": 3, "ptr": 1},
          {"ptr": 2, "u32": 1, "u64": 1},
          {"u64": 2, "i32": 1, "ptr": 1},
          {"ptr": 2, "u32": 1},
          {"u32": 1},
          {"ptr": 1}],
      str([dict(c) for c in by_pos]))

check("position 1 flips to u64 over ptr, ptr leads 2-5",
      by_pos[1]["u64"] > by_pos[1]["ptr"]
      and all(by_pos[i].most_common(1)[0][0] == "ptr"
              for i in range(2, 6)))
check("f64 only at positions 0-1 (20+2)",
      [by_pos[i]["f64"] for i in range(12)]
      == [20, 2] + [0] * 10)
check("i64 gone from position 4 on",
      [by_pos[i]["i64"] for i in range(12)]
      == [9, 2, 9, 1] + [0] * 8)
check("u16 exactly once each at positions 1/2/4/5",
      [by_pos[i]["u16"] for i in range(12)]
      == [0, 1, 1, 0, 1, 1] + [0] * 6)
check("from position 6 only ptr/u64/u32 plus one i32",
      set().union(*[set(c) for c in by_pos[6:]])
      == {"ptr", "u64", "u32", "i32"}
      and sum(by_pos[i]["i32"] for i in range(6, 12)) == 1
      and by_pos[8]["i32"] == 1)
check("positions 10/11 are spawn_command_ext u32/ptr",
      dict(by_pos[10]) == {"u32": 1}
      and dict(by_pos[11]) == {"ptr": 1})

check("README index lists type position audit",
      "scripts/type_position_contract_audit.py" in readme)
check("ci.yml runs type position audit",
      "python3 scripts/type_position_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
