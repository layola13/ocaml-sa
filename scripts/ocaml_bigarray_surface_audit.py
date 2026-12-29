#!/usr/bin/env python3
"""Audit: the frontend's own Bigarray surface stays absent.

The lazy audit pins bare Bigarray at one in main
(found 2026-12-29), but the rest of the Bigarray
surface was unpinned.  The census is near-total
absence: the single bare Bigarray is the Gc
custom_* comment admitting there is no Bigarray
pressure behind those knobs yet; the quoted
"Bigarray" unit name, dotted entries, open
Bigarray and the Bigarray__ mangled prefix are
all zero across dce, main and spawn_plan; the
lowercase seam is zero too (no bigarray local
name, no caml_bigarray or sa_bigarray runtime
name); no tracked path carries bigarray, so
there is no vendored stdlib/bigarray.ml among
the 42 stdlib files, and no non-bin .ml file in
the tree mentions Bigarray at all.  That matches
the README's own claim that Bigarray, Str,
Dynlink and Graphics are not done.  Drift here
-- a dependency row or preload probe quietly
naming Bigarray, a vendored unit landing without
the README claim moving, a runtime seam
appearing -- would change what bigarray code
user programs can name without any gate
noticing, surfacing only at review, later still
behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Bigarray exactly one in main (the Gc
  custom_* comment), zero in dce/spawn_plan;
- quoted unit name, dotted Bigarray.<entry> and
  lowercase bigarray seam all zero in bin;
- open Bigarray and Bigarray__ spellings appear
  nowhere in bin;
- tracked bigarray paths exactly none (this audit
  aside), hence no vendored bigarray unit;
- non-bin .ml Bigarray mentions exactly none;
- README still claims Bigarray not done, lists
  this audit in the scripts index; ci.yml runs it.

Run: python3 scripts/ocaml_bigarray_surface_audit.py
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

ZERO = [
    r"\bopen Bigarray\b",
    r"\bBigarray__",
]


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
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bBigarray\b", texts[p]))
        for p in bin_ml}
check("bare Bigarray exactly one in main, zero elsewhere",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 1,
               "bin/spawn_plan.ml": 0}, str(bare))
check("the one bare Bigarray is the Gc custom_* comment",
      "there is no\n// Bigarray pressure" in texts["bin/main.ml"])
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Bigarray"')
    if n:
        quoted[p] = n
check("quoted Bigarray unit name zero in bin",
      not quoted, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Bigarray\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Bigarray.<entry> zero in bin",
      not dotted, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "bigarray" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase bigarray seam zero in bin",
      not seam, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Bigarray/Bigarray__ spellings",
      not zero_hits, str(dict(zero_hits)))
bigarray_paths = sorted(p for p in tracked
                        if "bigarray" in p.lower()
                        and p != "scripts/ocaml_bigarray_surface_audit.py")
check("tracked bigarray paths exactly none",
      not bigarray_paths, str(bigarray_paths))
non_bin_ml = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bBigarray\b",
                           read_text(p)))
        if n:
            non_bin_ml[p] = n
check("non-bin .ml Bigarray mentions exactly none",
      not non_bin_ml, str(non_bin_ml))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README still claims Bigarray not done",
      "Bigarray、Str、Dynlink、Graphics 没做" in readme)
check("README scripts index lists this audit",
      "scripts/ocaml_bigarray_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_bigarray_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
