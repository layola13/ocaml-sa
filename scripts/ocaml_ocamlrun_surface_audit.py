#!/usr/bin/env python3
"""Audit: the ocamlrun / bytecode-interpreter absence surface.

The toolchain audit pins only that bin never names the
ocamlrun, ocamlmktop or ocamlprof tools, but nothing
pinned the stock bytecode-interpreter surface itself
(found 2026-12-29).  Census: no tracked .byte or .exe
file exists; no tracked .ml names ocamlrun, ocamlmktop
or ocamlprof -- all zero, quoted or bare; and the word
bytecode appears only as censused (bin/main.ml 6,
stdlib/printexc.ml 4, five test files once each, plus
Bytecode in stdlib/list.ml and test/io/39_sys_constants.ml).
This frontend compiles OCaml source to SA itself and
ships no bytecode interpreter, no custom-toplevel maker
and no bytecode profiler, so a user program delivered
only as stock bytecode has no execution step here today.
That absence should change only deliberately, with an
interpreter story, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- no tracked .byte/.exe file;
- ocamlrun, ocamlmktop and ocamlprof appear nowhere
  in any tracked .ml, quoted names included;
- bytecode/Bytecode mentions exactly as censused;
- tracked ocamlrun-token paths exactly none (this
  audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_ocamlrun_surface_audit.py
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

ZERO_PATTERNS = [r"\bocamlrun\b", r"\bocamlmktop\b",
                 r"\bocamlprof\b"]
QUOTED_ZERO = ['"ocamlrun"', '"ocamlmktop"', '"ocamlprof"']
BYTECODE = {
    "bin/main.ml": 6, "stdlib/printexc.ml": 4,
    "test/corpus/122_literal_identity.ml": 1,
    "test/io/39_sys_constants.ml": 1,
    "test/threads/11_liveness.ml": 1,
    "test/threads/18_finaliser_weak.ml": 1,
    "test/threads/24_fork_threads.ml": 1,
}
BYTECODE_CAP = {
    "stdlib/list.ml": 1,
    "test/io/39_sys_constants.ml": 1,
}
SELF = "scripts/ocaml_ocamlrun_surface_audit.py"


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
byte_exe = sorted(p for p in tracked
                  if p.endswith((".byte", ".exe")))
check("no tracked .byte/.exe file", byte_exe == [],
      str(byte_exe))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for pattern in ZERO_PATTERNS:
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("ocamlrun tool names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted ocamlrun tool names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in (("bytecode", BYTECODE),
                       ("Bytecode", BYTECODE_CAP)):
    got = {}
    for p in all_ml:
        n = len(re.findall(r"\b" + word + r"\b", texts[p]))
        if n:
            got[p] = n
    check("%s mentions exactly as censused" % word,
          got == expected, str(got))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])ocamlrun([/_.-]|$)", p.lower())
    and p != SELF)
check("tracked ocamlrun-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
