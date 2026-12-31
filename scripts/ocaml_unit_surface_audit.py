#!/usr/bin/env python3
"""Audit: the frontend's own Unit surface stays known.

Only the arg audit (the Arg.Unit constructor) names
Unit at all among the surface audits (found
2026-12-29); the Unit module surface itself was
unpinned.  Census: bare Unit main 4, dce 0,
spawn_plan 0 -- one Types.Unit pattern and three
bare Unit constructor patterns (bound, the
(None, None, None) arm and Mty_functor), never a
module reference.  Quoted unit name, dotted
entries, open Unit, the mangled prefix and
Stdlib.Unit are all zero in bin, and there is no
vendored stdlib/unit.ml: user code naming
Unit.equal/compare/to_string has no vendored
implementation behind it, a silent gap that would
only surface when a probe first uses the module.
The lowercase unit seam is dce 51, main 383,
spawn_plan 13 (the type spelling and prose).
Outside bin, exactly three tracked .ml files name
Unit (vendored arg.ml's Arg.Unit constructor
heaviest), and the tracked unit-bearing paths are
exactly the unit-cache doc, the split script and
its test, and the unit exception corpus.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/dotted Unit exactly as censused,
  per file;
- open Unit, the mangled prefix and Stdlib.Unit
  appear nowhere in bin;
- no vendored stdlib/unit.ml;
- lowercase unit seam exactly as censused;
- tracked unit-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Unit exactly as
  censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_unit_surface_audit.py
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
UNIT_PATHS = [
    "docs/UNIT-CACHE.md",
    "scripts/ocaml_backend_units_surface_audit.py",
    "scripts/split_units.py",
    "scripts/split_units_surface_audit.py",
    "scripts/unit_cache_surface_audit.py",
    "test/uncaught/u21_unit_exn.ml",
    "test/unit_cache.py",
]
NON_BIN_UNIT = {
    "stdlib/arg.ml": 4,
    "test/cli/top_words.ml": 1,
    "test/corpus/64_functor_state.ml": 1,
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
bare = {p: len(re.findall(r"\bUnit\b", texts[p])) for p in bin_ml}
check("bare Unit exactly main 4",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 4,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Unit"') for p in bin_ml}
check("quoted Unit zero in bin",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 0,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(re.findall(
        r"\b(Unit\.[A-Za-z_][A-Za-z0-9_']*)",
        texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Unit entries zero in bin", dotted == {}, str(dotted))
zero_hits = collections.Counter()
for pattern in (r"\bopen Unit\b", r"\bUnit__", r"\bStdlib\.Unit\b"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Unit spellings",
      not zero_hits, str(dict(zero_hits)))
check("no vendored stdlib/unit.ml",
      "stdlib/unit.ml" not in tracked
      and not os.path.exists(os.path.join(ROOT, "stdlib/unit.ml")))
lower = {p: len(re.findall(r"\bunit\b", texts[p])) for p in bin_ml}
check("lowercase unit exactly dce 51, main 383, spawn_plan 13",
      lower == {"bin/dce.ml": 51, "bin/main.ml": 383,
                "bin/spawn_plan.ml": 13}, str(lower))
unit_paths = sorted(
    p for p in tracked if "unit" in p.lower()
    and p != "scripts/ocaml_unit_surface_audit.py")
check("tracked unit-bearing paths exactly as censused",
      unit_paths == sorted(UNIT_PATHS), str(unit_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bUnit\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Unit mentions exactly as censused",
      non_bin == NON_BIN_UNIT, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_unit_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_unit_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
