#!/usr/bin/env python3
"""Audit: the frontend's own Semaphore surface stays known.

The thread audit pins bare Semaphore 5 in main and the
Counting/Binary spellings once each.  The rest of the
Semaphore module surface was unpinned (found
2026-12-29).  Census: bare Semaphore is main 5, dce
and spawn_plan zero; the 5 are exactly the quoted
unit name three times (the dependency table
"Semaphore" with no dependencies, the stdlib unit
list, and the thread-family module match) and the
dotted spellings twice (Semaphore.Counting.init once
inside a stock invalid_arg message string, and the
quoted "Semaphore.Binary.make" dispatch name once),
with a comment residual of zero and no plain code
call: the frontend never drives a semaphore itself,
it only names the unit and reproduces stock error
text.  open Semaphore, the mangled prefix and
Stdlib.Semaphore are zero, as are the
t/Counting.make/release/acquire/try_acquire/
get_value and Binary.release/acquire/try_acquire/
get_value entry spellings listed below: counting and
binary semaphores stay inside the vendored module
and the sa_thr_sem_* primitives the thread audit
already pins.  There is a vendored
stdlib/semaphore.ml (20 lines, Counting and Binary
faces over one runtime record).  The lowercase
semaphore seam is main 1 (a comment), dce and
spawn_plan zero.  Tracked paths carrying semaphore
as a whole token are exactly stdlib/semaphore.ml
and test/threads/15_semaphore.ml (this audit aside),
and exactly 2 tracked non-bin .ml files name
Semaphore, 24 mentions in all (15_semaphore 21,
threads_smoke/smoke2 3).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Semaphore exactly as censused, per
  file, with the comment residual exact;
- dotted entry census exactly Counting/Binary once
  each in main, the Binary.make quoted;
- open/mangled/Stdlib.Semaphore and the unused
  dotted entries appear nowhere in bin;
- vendored stdlib/semaphore.ml present;
- lowercase semaphore seam exactly as censused;
- tracked semaphore-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Semaphore exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_semaphore_surface_audit.py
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
NON_BIN_SEMAPHORE = {'test/threads/15_semaphore.ml': 21,
 'test/threads_smoke/smoke2.ml': 3}
ZERO = [
    r"\bSemaphore__", r"\bStdlib\.Semaphore\b",
    r"\bSemaphore\.t\b",
    r"\bSemaphore\.Counting\.make\b",
    r"\bSemaphore\.Counting\.release\b",
    r"\bSemaphore\.Counting\.acquire\b",
    r"\bSemaphore\.Counting\.try_acquire\b",
    r"\bSemaphore\.Counting\.get_value\b",
    r"\bSemaphore\.Binary\.release\b",
    r"\bSemaphore\.Binary\.acquire\b",
    r"\bSemaphore\.Binary\.try_acquire\b",
    r"\bSemaphore\.Binary\.get_value\b",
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
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bSemaphore\b", texts[p]))
        for p in bin_ml}
check("bare Semaphore exactly dce 0, main 5, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 5,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Semaphore"') for p in bin_ml}
check("quoted Semaphore exactly main 3",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 3,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bSemaphore\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly zero everywhere",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 0,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Semaphore\b", texts[p]))
         for p in bin_ml}
check("open Semaphore exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bSemaphore\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Semaphore entries exactly Counting/Binary 1 in main",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"Counting": 1, "Binary": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
dispatch = {p: texts[p].count('"Semaphore.Binary.make"')
            for p in bin_ml}
check("quoted Semaphore.Binary.make exactly main 1",
      dispatch == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(dispatch))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Semaphore/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/semaphore.ml present",
      "stdlib/semaphore.ml" in tracked)
lower = {p: len(re.findall(r"\bsemaphore\b", texts[p]))
         for p in bin_ml}
check("lowercase semaphore exactly dce 0, main 1, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 1,
                "bin/spawn_plan.ml": 0}, str(lower))
semaphore_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])semaphore(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_semaphore_surface_audit.py")
check("tracked semaphore-token paths exactly as censused",
      semaphore_paths == ["stdlib/semaphore.ml",
                          "test/threads/15_semaphore.ml"],
      str(semaphore_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bSemaphore\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Semaphore mentions exactly as censused",
      non_bin == NON_BIN_SEMAPHORE, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_semaphore_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_semaphore_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
