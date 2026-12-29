#!/usr/bin/env python3
"""Audit: the frontend's own Atomic surface stays known.

Only the camlinternal audit (its quoted-name census
names Atomic 6, meaning CamlinternalAtomic) and the
lazy audit (bare Atomic 5) mention Atomic at all
(found 2026-12-29); the unit surface itself was
unpinned.  Census: bare Atomic 5, all in main
(dce/spawn_plan zero) -- two quoted dependency rows
(Atomic depends on CamlinternalAtomic, Printexc
depends on Atomic), two comments (the stock
include CamlinternalAtomic note and the
rides-along note), and the cmi preload probe
Atomic.make, the only dotted entry.  The frontend
never calls the vendored stdlib/atomic.ml directly;
atomicity in the emitted runtime comes from the
runtime lock, not from frontend Atomic operations.
open and the mangled prefix are zero in bin, and
the lowercase atomic seam is exactly five prose
words in main comments (the lock makes it atomic,
and kin).  Outside bin, exactly five tracked .ml
files name Atomic (the printexc corpus heaviest),
and the tracked atomic paths are exactly the two
vendored units plus the lazy/atomic thread test.
Drift -- a direct Atomic call in the frontend, a
dependency row change, a new atomic seam -- would
quietly change shared-state semantics surfacing
only at review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/dotted Atomic exactly as censused,
  per file;
- open Atomic and the mangled prefix appear
  nowhere in bin; the lowercase atomic seam is
  exactly main 5;
- tracked atomic paths exactly the known three
  (this audit aside);
- non-bin tracked .ml files naming Atomic exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_atomic_surface_audit.py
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
NON_BIN_ATOMIC = {
    "stdlib/atomic.ml": 1,
    "stdlib/printexc.ml": 4,
    "test/corpus/99_printexc.ml": 14,
    "test/threads/17_lazy_atomic.ml": 11,
    "test/threads_smoke/smoke2.ml": 3,
}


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
bare = {p: len(re.findall(r"\bAtomic\b", texts[p])) for p in bin_ml}
check("bare Atomic exactly main 5",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 5,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Atomic"') for p in bin_ml}
check("quoted Atomic exactly main 2",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 2,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(re.findall(
        r"\b(Atomic\.[A-Za-z_][A-Za-z0-9_']*)",
        texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted entries exactly the make probe",
      dotted == {"bin/main.ml": {"Atomic.make": 1}},
      str(dotted))
zero_hits = collections.Counter()
for pattern in (r"\bopen Atomic\b", r"\bAtomic__"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled Atomic spellings",
      not zero_hits, str(dict(zero_hits)))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "atomic" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase atomic seam exactly main prose 5",
      seam == {"bin/main.ml": {"atomic": 5}}, str(seam))
atomic_paths = sorted(
    p for p in tracked if "atomic" in p.lower()
    and p != "scripts/ocaml_atomic_surface_audit.py")
check("tracked atomic paths exactly the known three",
      atomic_paths == ["stdlib/atomic.ml",
                       "stdlib/camlinternalAtomic.ml",
                       "test/threads/17_lazy_atomic.ml"],
      str(atomic_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bAtomic\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Atomic mentions exactly as censused",
      non_bin == NON_BIN_ATOMIC, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_atomic_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_atomic_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
