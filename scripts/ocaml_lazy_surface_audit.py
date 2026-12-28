#!/usr/bin/env python3
"""Audit: the frontend's own lazy/small-module surface stays known.

The OCaml frontend's lazy evaluation and small-module
surface was unpinned (found 2026-12-28): bin holds
exactly three .ml files, and the spelling census
(strings, comments and emitted runtime names included,
as in the sibling surface audits) has Lazy 34, the
lazy keyword 44, force 21, Seq 15, Result 4, Queue 13,
Stack 3, Fun 47, Atomic 5, Either 2, Bigarray 1.
Domain, Effect and Graphics are zero. The collection
audit pins List/Array/Option and the runtime audit pins
Marshal/Obj/Gc/Thread, but the Lazy evaluation surface
and the Seq/Result/Queue/Stack/Fun/Atomic spellings
themselves were unpinned: one new lazy/force slipped
into bin would quietly change evaluation timing or
blackhole semantics, surfacing only at review.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 740, bin .ml set exactly the
  known three;
- lazy/small-module counts exactly as censused, per
  file;
- Domain/Effect/Graphics/Lazy.is_val/Seq.of_list/
  Queue.transfer spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_lazy_surface_audit.py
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

EXACT = {
    r"\bLazy\b": {'bin/dce.ml': 5, 'bin/main.ml': 29},
    r"\blazy\b": {'bin/dce.ml': 7, 'bin/main.ml': 37},
    r"\bforce\b": {'bin/dce.ml': 12, 'bin/main.ml': 9},
    r"\bLazy\.force\b": {'bin/dce.ml': 5, 'bin/main.ml': 5},
    r"\bLazy\.from_val\b": {'bin/main.ml': 2},
    r"\bLazy\.from_exception\b": {'bin/main.ml': 1},
    r"\bLazy\.map\b": {'bin/main.ml': 2},
    r"\bLazy\.Undefined\b": {'bin/main.ml': 7},
    r"\bSeq\b": {'bin/main.ml': 15},
    r"\bSeq\.map\b": {'bin/main.ml': 1},
    r"\bResult\b": {'bin/main.ml': 4},
    r"\bResult\.bind\b": {'bin/main.ml': 2},
    r"\bResult\.map\b": {'bin/main.ml': 1},
    r"\bQueue\b": {'bin/main.ml': 13},
    r"\bQueue\.create\b": {'bin/main.ml': 2},
    r"\bQueue\.add\b": {'bin/main.ml': 1},
    r"\bQueue\.pop\b": {'bin/main.ml': 1},
    r"\bQueue\.is_empty\b": {'bin/main.ml': 1},
    r"\bQueue\.Empty\b": {'bin/main.ml': 3},
    r"\bStack\b": {'bin/main.ml': 3},
    r"\bStack\.create\b": {'bin/main.ml': 1},
    r"\bFun\b": {'bin/dce.ml': 8, 'bin/main.ml': 39},
    r"\bFun\.protect\b": {'bin/dce.ml': 8, 'bin/main.ml': 2},
    r"\bFun\.id\b": {'bin/main.ml': 3},
    r"\bFun\.Finally_raised\b": {'bin/main.ml': 12},
    r"\bAtomic\b": {'bin/main.ml': 5},
    r"\bAtomic\.make\b": {'bin/main.ml': 1},
    r"\bEither\b": {'bin/dce.ml': 2},
    r"\bBigarray\b": {'bin/main.ml': 1},
}
ZERO = [r"\bDomain\b", r"\bEffect\b", r"\bGraphics\b",
        r"\bLazy\.is_val\b", r"\bSeq\.of_list\b",
        r"\bQueue\.transfer\b"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 740", len(tracked) >= 740,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no Domain/Effect/Graphics/Lazy.is_val/Seq.of_list/"
      "Queue.transfer in bin", not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_lazy_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_lazy_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
