#!/usr/bin/env python3
"""Audit: the tracked OCaml source surface keeps its shape.

443 tracked .ml and 16 .mli files (found 2026-12-28) spread over
five top-level trees -- bin 3, examples 34, libraries 12, stdlib
41, test 369 -- every file name lowercase snake_case except the
three vendored stdlib units that keep their official OCaml 4.14.1
names (camlinternalAtomic, camlinternalFormat,
camlinternalFormatBasics). fixture_pair pins .mli/.ml pairing and
tracked_size pins volume, but the source surface itself was
unpinned: a .ml landing in a sixth top-level tree, a camelCase
file name slipping in (the module name follows the file name, so
case drift changes module identity), or a non-official unit
quietly joining stdlib would each surface only at build or link
time -- later still under the memory gate.

Pinned, 2026-12-28:
- the tracked .ml census is at least 443 and .mli at least 16;
- sources live in exactly the five known top-level trees, each at
  least its current census;
- every file stem is lowercase snake_case (digits allowed, for the
  numbered test cases) except exactly the three vendored
  camlinternal units in stdlib;
- bin holds exactly the three frontend sources dce, main and
  spawn_plan;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ocaml_source_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
TREES = {"bin": 3, "examples": 34, "libraries": 12,
         "stdlib": 41, "test": 369}
VENDORED = {"stdlib/camlinternalAtomic.ml",
            "stdlib/camlinternalFormat.ml",
            "stdlib/camlinternalFormatBasics.ml"}
STEM = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
ml = [p for p in tracked if p.endswith(".ml")]
mli = [p for p in tracked if p.endswith(".mli")]
check("tracked .ml census at least 443", len(ml) >= 443, str(len(ml)))
check("tracked .mli census at least 16", len(mli) >= 16, str(len(mli)))

sources = ml + mli
trees = {}
for rel in sources:
    trees.setdefault(rel.split("/")[0], []).append(rel)
check("sources live in exactly the five known trees",
      set(trees) == set(TREES), "found %s" % sorted(trees))
for tree, floor in sorted(TREES.items()):
    check("%s source census at least %d" % (tree, floor),
          len(trees.get(tree, [])) >= floor,
          str(len(trees.get(tree, []))))

bad = []
for rel in sources:
    stem = os.path.splitext(os.path.basename(rel))[0]
    if not STEM.match(stem) and rel not in VENDORED:
        bad.append(rel)
check("every stem is lowercase snake_case outside the vendored three",
      not bad, str(bad))
check("the three vendored camlinternal units are still tracked",
      VENDORED <= set(tracked), str(sorted(VENDORED - set(tracked))))

check("bin holds exactly the three frontend sources",
      sorted(trees.get("bin", [])) ==
      ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"],
      str(sorted(trees.get("bin", []))))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_source_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_source_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
