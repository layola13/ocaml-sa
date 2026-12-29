#!/usr/bin/env python3
"""Audit: the frontend's Runtime_events absence surface stays known.

The runtime audit pins the GC/runtime knob face and the
thread family is pinned unit by unit, but nothing pinned
the stock 4.14 Runtime_events unit (found 2026-12-29).
Census: the vendored stdlib carries no runtime_events.ml
among its 41 .ml units, and no tracked .ml file names
the unit under any spelling -- Runtime_events,
runtime_events and RuntimeEvents are all zero in bin
and in every non-bin tracked .ml, quoted or bare.  Its
C-side entry names caml_runtime_events_start/pause/
resume/write and the user_event / ring_buffer vocabulary
are likewise zero in every tracked .ml, and no tracked
path carries a runtime_event token (this audit aside).
A user program opening Runtime_events therefore has no
vendored unit to resolve against today; that absence
should change only deliberately, with a vendored unit
and primitive table entries, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- vendored stdlib .ml set exactly as censused (41 units,
  no runtime_events.ml);
- Runtime_events under every spelling, its
  caml_runtime_events_* entries and user_event /
  ring_buffer appear nowhere in any tracked .ml;
- tracked runtime_event-token paths exactly none
  (this audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_runtime_events_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]
ZERO = [
    "Runtime_events", "runtime_events", "RuntimeEvents",
    "caml_runtime_events_start", "caml_runtime_events_pause",
    "caml_runtime_events_resume", "caml_runtime_events_write",
    "user_event", "ring_buffer",
]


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


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
zero_hits = collections.Counter()
for token in ZERO:
    for p in all_ml:
        n = len(re.findall(r"\b" + token + r"\b", read_text(p)))
        if n:
            zero_hits[p + " " + token] += n
check("Runtime_events spellings, caml entries and "
      "user_event/ring_buffer nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
paths = sorted(
    p for p in tracked
    if ("runtime_event" in p.lower()
        or "runtimeevent" in p.lower())
    and p != "scripts/ocaml_runtime_events_surface_audit.py")
check("tracked runtime_event-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_runtime_events_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_runtime_events_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
