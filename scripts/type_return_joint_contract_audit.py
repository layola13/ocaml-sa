#!/usr/bin/env python3
"""Audit: the extern parameter-type-presence by return-type
joint census.

Earlier censuses pinned the parameter types and the return
types separately. A host (sunny's JS host, xiaohuoche's
WASM host) deciding its return conversion from the inputs
it just marshalled needs the joint: given a declaration
contains a parameter of a given type, what can come back?

- Containing ptr narrows the return to signed words only:
  81 declarations carry ptr and return i64 56 / i32 25,
  never f64, never u64. All four return types appear only
  among the 69 declarations with no ptr.
- f64 is closed under return: all 20 declarations taking
  f64 return f64, and no other declaration returns f64.
- u32 almost forces i64: 17 declarations take u32, 16
  return i64 and only sa_fs_mkfifo returns i32.
- u64 in does not mean u64 out: 83 declarations take u64
  but only sa_modstate_get_u64 returns u64 (the other u64
  return, sa_thr_tls_get, takes nothing).
- i64 in splits i64 12 / i32 4; i32 in splits i32 15 /
  i64 11; u16 in is the pty pair, one i32 one i64.

This audit pins the joint distributions and the lone
exceptions so a new declaration returning f64 from a ptr
input, or a second u32-to-i32, is a visible host decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations;
- per-parameter-type return distributions pinned exact;
- ptr-carrying returns subset of {i64, i32}, ptr-free
  declarations show all four return types;
- f64-in iff f64-out, 20 declarations;
- u32-to-i32 is sa_fs_mkfifo alone, u64-in-to-u64-out
  is sa_modstate_get_u64 alone;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/type_return_joint_contract_audit.py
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


typed = [(name, param_types(params), ret)
         for name, params, ret in decls]

joint = {ty: dict(collections.Counter(
    ret for _, ts, ret in typed if ty in ts))
    for ty in ["ptr", "u64", "i32", "i64", "f64", "u32", "u16"]}
check("per-parameter-type return distributions pinned exact",
      joint == {
          "ptr": {"i64": 56, "i32": 25},
          "u64": {"i64": 62, "i32": 20, "u64": 1},
          "i32": {"i32": 15, "i64": 11},
          "i64": {"i64": 12, "i32": 4},
          "f64": {"f64": 20},
          "u32": {"i64": 16, "i32": 1},
          "u16": {"i32": 1, "i64": 1}},
      str(joint))

check("ptr-carrying returns only i64/i32, ptr-free all four",
      set(joint["ptr"]) == {"i64", "i32"}
      and dict(collections.Counter(
          ret for _, ts, ret in typed if "ptr" not in ts))
      == {"i64": 31, "i32": 16, "f64": 20, "u64": 2})
check("f64-in iff f64-out, 20 declarations",
      [n for n, ts, _ in typed if "f64" in ts]
      == [n for n, _, ret in typed if ret == "f64"]
      and len(joint["f64"]) == 1)
check("u32-to-i32 is sa_fs_mkfifo alone",
      [n for n, ts, ret in typed
       if "u32" in ts and ret == "i32"] == ["sa_fs_mkfifo"])
check("u64-in to u64-out is sa_modstate_get_u64 alone",
      [n for n, ts, ret in typed
       if "u64" in ts and ret == "u64"]
      == ["sa_modstate_get_u64"])
check("u16 pair returns i32/i64 (pty_spawn_cwd/pty_resize)",
      sorted((n, ret) for n, ts, ret in typed if "u16" in ts)
      == [("sa_pty_resize", "i64"),
          ("sa_pty_spawn_cwd", "i32")])
check("i64-in to i32-out set pinned",
      sorted(n for n, ts, ret in typed
             if "i64" in ts and ret == "i32")
      == ["sa_fcntl", "sa_term_restore_set_active",
          "sa_thr_cond_wait", "sa_unix_lockf"])

check("README index lists type return joint audit",
      "scripts/type_return_joint_contract_audit.py" in readme)
check("ci.yml runs type return joint audit",
      "python3 scripts/type_return_joint_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
