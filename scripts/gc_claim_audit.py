#!/usr/bin/env python3
"""Audit: the README's GC claims match the collector that ships.

The generational plus incremental collector landed 2026-12-21/22:
a nursery with promotion, an incremental major paced by
space_overhead, and a real Gc.get/Gc.set control record
(bin/main.ml's primitive rows read and write the control words,
resize the nursery through ocaml_gc_set_minor, and apply through
ocaml_gc_apply_control). test/gc_policy.py probes that numeric
contract in the gate. But README's feature section kept the
pre-generational sentence (found 2026-12-28): a non-moving
mark-sweep heap whose generational control, Gc.get/set named,
is loudly refused. A reader tuning space_overhead -- exactly
what ococ's gc_policy does -- was told the surface does not
exist. What is still refused is narrower: the stock smoothing
internals (get_minor_free, get_bucket, get_credit and friends)
that this collector does not have, and the fix must not claim
those either.

Pinned, 2026-12-28:
- bin/main.ml implements the Gc.get and Gc.set rows over the
  control words, with the nursery resize and apply calls;
- the stock-internal Gc names stay loudly unsupported;
- test/run_tests.sh runs test/gc_policy.py, and that probe
  names space_overhead pacing;
- README claims the generational plus incremental shape and
  a usable Gc.get/set, never the old refusal, and still names
  the refused stock internals.

Run: python3 scripts/gc_claim_audit.py
"""
import os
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


main_ml = read("bin/main.ml")
for row in ('("Gc", "get")', '("Gc", "set")'):
    check("bin/main.ml implements %s" % row, row in main_ml)
for call in ("ocaml_gc_control_word", "ocaml_gc_set_minor",
             "ocaml_gc_apply_control"):
    check("bin/main.ml wires %s" % call, call in main_ml)
for name in ("get_minor_free", "get_bucket", "get_credit"):
    check("bin/main.ml still refuses Gc.%s" % name, name in main_ml)
check("the refusal names the real surface",
      "the control" in main_ml and "record and the OCAML_SA_GC_"
      in main_ml)

gate = read("test/run_tests.sh")
check("gate runs the gc_policy probe", "test/gc_policy.py" in gate)
probe = read("test/gc_policy.py")
check("gc_policy probes space_overhead pacing",
      "space_overhead changes the pacing" in probe)
check("gc_policy probes the incremental collector",
      "incremental collector" in probe)

readme = read("README.md")
check("README does not refuse Gc.get/set",
      "generational 控制（Gc.get/set 一类）响亮拒绝" not in readme)
check("README claims the generational shape",
      "nursery 分代" in readme)
check("README claims the incremental major",
      "major 增量" in readme)
check("README claims Gc.get/set usable with space_overhead pacing",
      "Gc.get/set" in readme and "space_overhead" in readme)
check("README still names the refused stock internals",
      "get_minor_free" in readme and "响亮拒绝" in readme)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
