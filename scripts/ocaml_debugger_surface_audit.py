#!/usr/bin/env python3
"""Audit: the ocamldebug debugger absence surface.

The debug audit pins interactive-debug residue in the
tracked tree, but nothing pinned the stock debugger
units (found 2026-12-29).  Census: the vendored
stdlib carries no debugger unit among its 41 .ml
units, and no tracked .ml names Debugger, Debugcom,
ocamldebug or caml_debug -- all zero, quoted or
bare; the word debugger appears exactly once, in an
upstream comment in stdlib/marshal.ml naming the C
runtime file; and no tracked path carries a debugger
or ocamldebug token.  This frontend is an
ahead-of-time compiler with no bytecode interpreter
for ocamldebug to attach to; a user program opening
Debugger therefore has no vendored unit to resolve
against today.  That absence should change only
deliberately, with a vendored unit and a debugging
story, not drift in unnoticed -- and a user's own
Debugger module must keep shadowing the absent stock
name.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units, no debugger unit);
- Debugger, Debugcom, ocamldebug and caml_debug
  appear nowhere in any tracked .ml, and the quoted
  names appear nowhere either;
- debugger appears exactly once, in
  stdlib/marshal.ml;
- open Debugger appears nowhere in any tracked .ml;
- tracked debugger/ocamldebug-token paths exactly
  none (this audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_debugger_surface_audit.py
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
ZERO = ["Debugger", "Debugcom", "ocamldebug", "caml_debug"]
QUOTED_ZERO = ['"Debugger"', '"ocamldebug"']
SELF = "scripts/ocaml_debugger_surface_audit.py"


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
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for token in ZERO:
    for p in all_ml:
        n = len(re.findall(r"\b" + token + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + token] += n
check("debugger unit names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted debugger names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
word_hits = {}
for p in all_ml:
    n = len(re.findall(r"\bdebugger\b", texts[p]))
    if n:
        word_hits[p] = n
check("debugger word exactly once in stdlib/marshal.ml",
      word_hits == {"stdlib/marshal.ml": 1}, str(word_hits))
opens = [p for p in all_ml
         if re.search(r"\bopen\s+Debugger\b", texts[p])]
check("open Debugger nowhere in tracked .ml",
      opens == [], str(opens))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])(debugger|ocamldebug)([/_.-]|$)",
                 p.lower())
    and p != SELF)
check("tracked debugger/ocamldebug-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
