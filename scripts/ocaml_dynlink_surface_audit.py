#!/usr/bin/env python3
"""Audit: the frontend's own Dynlink surface stays absent.

The runtime audit pins dotted Dynlink. spellings at
zero in bin (found 2026-12-29), but the rest of the
Dynlink surface was unpinned.  The census is total
absence: bare Dynlink, the quoted "Dynlink" unit
name, dotted entries, open Dynlink and the
Dynlink__ mangled prefix are all zero across dce,
main and spawn_plan; the lowercase seam is zero too
(no dynlink local name, no caml_dynlink or
sa_dynlink runtime name); no tracked path carries
dynlink, so there is no vendored stdlib/dynlink.ml
among the 42 stdlib files, and no .ml file in the
tree mentions Dynlink at all.  That matches the
README's own claim that Bigarray, Str, Dynlink and
Graphics are not done.  Drift here -- a dependency
row or preload probe quietly naming Dynlink, a
vendored unit landing without the README claim
moving, a runtime seam appearing -- would change
what dynamic-loading code user programs can name
without any gate noticing, surfacing only at
review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Dynlink, quoted unit name, dotted
  Dynlink.<entry> and lowercase dynlink seam all
  zero in bin;
- open Dynlink and Dynlink__ spellings appear
  nowhere in bin;
- tracked dynlink paths exactly none (this audit
  aside), hence no vendored dynlink unit;
- README still claims Dynlink not done, lists
  this audit in the scripts index; ci.yml runs it.

Run: python3 scripts/ocaml_dynlink_surface_audit.py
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
    r"\bopen Dynlink\b",
    r"\bDynlink__",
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
bare = {}
for p in bin_ml:
    n = len(re.findall(r"\bDynlink\b", texts[p]))
    if n:
        bare[p] = n
check("bare Dynlink zero in bin", not bare, str(bare))
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Dynlink"')
    if n:
        quoted[p] = n
check("quoted Dynlink unit name zero in bin",
      not quoted, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Dynlink\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Dynlink.<entry> zero in bin",
      not dotted, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "dynlink" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase dynlink seam zero in bin",
      not seam, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Dynlink/Dynlink__ spellings",
      not zero_hits, str(dict(zero_hits)))
dynlink_paths = sorted(p for p in tracked
                       if "dynlink" in p.lower()
                       and p != "scripts/ocaml_dynlink_surface_audit.py")
check("tracked dynlink paths exactly none",
      not dynlink_paths, str(dynlink_paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README still claims Dynlink not done",
      "Dynlink、Graphics 没做" in readme)
check("README scripts index lists this audit",
      "scripts/ocaml_dynlink_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_dynlink_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
