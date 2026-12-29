#!/usr/bin/env python3
"""Audit: the frontend's own Camlinternal surface stays known.

Only a fragment was pinned before (found 2026-12-29):
ocaml_format mentions the CamlinternalFormat spelling
twice.  The rest of the family -- which internal units
the frontend knows, how their names are spelled in the
dependency table, and which of their entries it names --
was unpinned.  The census is main-only: bare
Camlinternal 2 (the prefix guard that keeps internal
units top-level, and its comment), CamlinternalAtomic
8, CamlinternalFormat 17, CamlinternalFormatBasics 11
and CamlinternalLazy 6, dce and spawn_plan zero.  The
quoted unit names are Camlinternal 1 (the prefix
string itself), Atomic 6, Format 7, FormatBasics 7 and
Lazy 2.  The only dotted entry spellings are
CamlinternalFormat.Type_mismatch and .output_acc,
CamlinternalFormatBasics.concat_fmt and
CamlinternalLazy.Undefined (4, the stored exception
name and its slot), once each except Undefined.  No
other internal unit is named: CamlinternalOO,
CamlinternalMod and friends are absent, open
Camlinternal* is zero, and no lowercase
camlinternal/caml_internal seam exists.  That census
is the whole internal-unit story: if a new internal
unit crept into the dependency table, or the
Undefined slot spelling drifted, Lazy.Undefined would
silently stop matching stock, surfacing only at
review -- later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Camlinternal* names exactly as censused,
  per file;
- quoted Camlinternal* unit names exactly as
  censused, per file;
- dotted Camlinternal*.<entry> spellings exactly as
  censused;
- open Camlinternal*, absent internal units and the
  lowercase seam appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_camlinternal_surface_audit.py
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

BARE = {"bin/main.ml": {
    "Camlinternal": 2, "CamlinternalAtomic": 8,
    "CamlinternalFormat": 17, "CamlinternalFormatBasics": 11,
    "CamlinternalLazy": 6}}
QUOTED = {"bin/main.ml": {
    "Camlinternal": 1, "CamlinternalAtomic": 6,
    "CamlinternalFormat": 7, "CamlinternalFormatBasics": 7,
    "CamlinternalLazy": 2}}
DOTTED = {"bin/main.ml": {
    "CamlinternalFormat.Type_mismatch": 1,
    "CamlinternalFormat.output_acc": 1,
    "CamlinternalFormatBasics.concat_fmt": 1,
    "CamlinternalLazy.Undefined": 4}}
ZERO = [
    r"\bopen Camlinternal",
    r"\bCamlinternalOO\b",
    r"\bCamlinternalMod\b",
    r"\bcamlinternal\b",
    r"\bcaml_internal",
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
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Camlinternal[A-Za-z]*)\b",
                   texts[p])).items()))
    if c:
        bare[p] = c
check("bare Camlinternal* exactly as censused",
      bare == BARE, str(bare))
quoted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r'"(Camlinternal[A-Za-z]*)"',
                   texts[p])).items()))
    if c:
        quoted[p] = c
check("quoted Camlinternal* unit names exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Camlinternal[A-Za-z]*\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Camlinternal*.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/absent-unit/lowercase Camlinternal spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_camlinternal_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_camlinternal_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
