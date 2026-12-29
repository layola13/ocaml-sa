#!/usr/bin/env python3
"""Audit: the OCaml coverage-tooling absence surface.

The test-framework audit pins the unit/property/fuzz
framework surface, but nothing pinned the coverage
surface itself (found 2026-12-29).  Census: no tracked
.ml names bisect_ppx, Bisect, Coverage, coveralls or
codecov -- all zero, quoted or bare; the words bisect
and coverage appear once each in bin/main.ml in prose
(bisection of a backend problem, standard-library stage
coverage), and instrument* appears only in bin/main.ml
(2) and test/printexc_notty/deviations.ml (1).  This
frontend compiles OCaml source to SA itself and carries
no coverage instrumentation or reporting step, so a
user project expecting bisect_ppx-style coverage here
has no step today.  That absence should change only
deliberately, with a coverage story, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- coverage-tool names appear nowhere in any tracked
  .ml, quoted names included;
- bisect/coverage/instrument word counts exactly as
  censused;
- tracked coverage-token paths exactly the two known
  own audits (env-knob and gate coverage) plus this
  audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_coverage_tooling_surface_audit.py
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

ZERO_PATTERNS = [r"bisect_ppx", r"\bBisect\b",
                 r"\bCoverage\b", r"coveralls",
                 r"codecov"]
QUOTED_ZERO = ['"bisect_ppx"', '"bisect"', '"coverage"']
WORD_COUNTS = {
    r"\bbisect\b": {"bin/main.ml": 1},
    r"\bcoverage\b": {"bin/main.ml": 1},
    r"\binstrument\w*\b": {
        "bin/main.ml": 2,
        "test/printexc_notty/deviations.ml": 1,
    },
}
SELF = "scripts/ocaml_coverage_tooling_surface_audit.py"
KNOWN_COVERAGE_PATHS = [
    "scripts/env_knob_coverage_audit.py",
    "scripts/gate_coverage_audit.py",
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
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for pattern in ZERO_PATTERNS:
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("coverage-tool names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted coverage names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for pattern, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % pattern,
          counts == expected, str(counts))
paths = sorted(
    p for p in tracked
    if re.search(r"bisect|coverage|coveralls|codecov",
                 p.lower())
    and p != SELF)
check("tracked coverage-token paths exactly the known own audits",
      paths == KNOWN_COVERAGE_PATHS, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
