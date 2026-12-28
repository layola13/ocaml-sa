#!/usr/bin/env python3
"""Audit: the GC runtime knobs are documented, all thirteen.

README's language section named six abbreviated switches
(HEAP_KB / MAX_KB / OFF / POISON / VERBOSE / EVERY), but the
runtime's ocaml_gc_init reads thirteen OCAML_SA_GC_* variables
once at startup. The other seven -- NO_RETURN, OLD_GROW,
RETURN_KB, MINOR_EVERY, NURSERY_KB, REMEMBERED_MAX,
SLICE_WORDS -- appeared nowhere a reader would look, and no
defaults were stated for any of them. A reader squeezing memory
or chasing GC behaviour had no way to find the knobs, and no
warning that one of them (OLD_GROW) is retired: still parsed,
so a bad value still dies loudly, but the flag it sets has no
consumer left.

Pinned, 2026-12-28:
- bin/main.ml declares exactly the thirteen OCAML_SA_GC_* const
  names and ocaml_gc_init reads each one through ocaml_gc_env;
- ocaml_gc_env answers -1 when missing and dies loudly (exit 2,
  naming the variable) on anything but a plain non-negative
  decimal, empty included;
- native defaults: HEAP_KB 1024, MAX_KB 2097152 (2 GiB), heap
  clamped down to the cap, RETURN_KB 64;
- OFF / POISON / VERBOSE / EVERY / NO_RETURN / OLD_GROW are
  boolean by >0, and OLD_GROW's flag 32 has no consumer and
  the grow comment says retired;
- MINOR_EVERY / NURSERY_KB / REMEMBERED_MAX / SLICE_WORDS only
  take effect when >0, per the pressure-knob comment;
- README's GC paragraph names all thirteen in full with those
  defaults, the boolean spelling, the loud failure, and the
  OLD_GROW retirement;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/gc_runtime_knob_claim_audit.py
"""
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


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


readme = read("README.md")
flat = " ".join(readme.split())
main_ml = read("bin/main.ml")

KNOBS = ["HEAP_KB", "MAX_KB", "OFF", "POISON", "VERBOSE", "EVERY",
         "NO_RETURN", "OLD_GROW", "RETURN_KB", "MINOR_EVERY",
         "NURSERY_KB", "REMEMBERED_MAX", "SLICE_WORDS"]

consts = re.findall(r'@const (OCAML_GC_\w+) = utf8:"(OCAML_SA_GC_\w+)"',
                    main_ml)
check("runtime declares exactly the thirteen GC knob consts",
      sorted(v for _, v in consts)
      == sorted("OCAML_SA_GC_" + k for k in KNOBS),
      "found %r" % (sorted(v for _, v in consts),))

start = main_ml.find("@ocaml_gc_init()")
end = main_ml.find("\n@", start + 10)
init = main_ml[start:end] if start != -1 and end != -1 else ""
check("ocaml_gc_init block found", bool(init))
check("ocaml_gc_init reads every knob const once",
      all(init.count("call @ocaml_gc_env(&%s," % name) == 1
          for name, _ in consts))

start = main_ml.find("@ocaml_gc_env(name: ptr")
end = main_ml.find("\n@", start + 10)
env = main_ml[start:end] if start != -1 and end != -1 else ""
check("missing knob answers -1", "return -1" in env)
check("bad knob value dies loudly naming the variable",
      "OCAML_GC_BADENV" in env and "call @sys_exit(2)" in env
      and "bad GC environment value" in main_ml)
check("empty knob value is bad, not missing",
      "empty = eq len, 0" in env and "br empty -> L_BAD" in env)

check("native heap defaults 1024 KiB, cap 2097152 KiB",
      "heap_kb = 1024" in init and "max_kb = 2097152" in init)
check("initial heap clamped down to the cap",
      "small = slt max_kb, heap_kb" in init
      and "heap_kb = add max_kb, 0" in init)
check("return-page threshold defaults to 64 KiB",
      "retkb = 64" in init)
check("boolean knobs are on only when >0",
      all(("sgt %s, 0" % var) in init
          for var in ["off", "poi", "ver", "ev", "noret", "oldg"]))
check("pressure knobs only take effect when >0",
      all(("sgt %s, 0" % var) in init
          for var in ["mev", "nkb", "remm", "slw"]))
check("OLD_GROW is retired: flag set, no consumer, comment says so",
      "flags = or flags, 32" in init
      and "and flags, 32" not in main_ml
      and "OCAML_SA_GC_OLD_GROW is retired" in main_ml)

start = flat.find("堆有真收集器")
end = flat.find("Gc 模块给真读数", start)
para = flat[start:end] if start != -1 and end != -1 else ""
check("README GC paragraph found", bool(para))
check("README names all thirteen knobs in full",
      all("OCAML_SA_GC_" + k in para for k in KNOBS),
      "missing %r" % ([k for k in KNOBS
                        if "OCAML_SA_GC_" + k not in para],))
check("README gives heap and cap defaults",
      "默认 1024KiB" in para and "默认 2097152KiB（2GiB）" in para
      and "超过 cap 时压到 cap" in para)
check("README gives return threshold default",
      "默认 64KiB" in para)
check("README states boolean spelling and startup-only read",
      "大于 0 为开" in para and "启动时读一次" in para)
check("README states loud failure on bad values",
      "写错了响亮报错" in para and "exit 2" in para)
check("README warns OLD_GROW is retired and inert",
      "已退役" in para and "设了也不生效" in para)
check("README separates the pressure-test knobs",
      "压力测试开关" in para)

check("README scripts index lists this audit",
      "scripts/gc_runtime_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/gc_runtime_knob_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
