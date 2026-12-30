#!/usr/bin/env python3
"""Audit: the tracked Python source surface keeps its shape.

115 tracked .py files (found 2026-12-28) spread over three
top-level trees -- scripts 74, test 40, patches 1 -- at most three
path segments deep, no __init__.py and no .pyc/.pyo/.pyi, every
file name lowercase snake_case except the two hyphenated CLI
helpers patches/catalog-raw-194.py and
scripts/wasm-ci/readings-account.py, and the only repeated stem is
run, three times in separate test subdirectories.
script_surface pins shebangs, executable bits and compilability,
but the Python source surface itself was unpinned: a .py landing
in a fourth top-level tree, an __init__.py quietly turning a
directory into an importable package, bytecode entering the
tracked set, or a camelCase file name would each surface only at
run or clone time -- later still under the memory gate.

Pinned, 2026-12-28:
- the tracked .py census is at least 115;
- sources live in exactly the three known trees, scripts and
  test at least their current census, patches exactly the one
  catalog helper;
- no __init__.py, no .pyc/.pyo/.pyi anywhere in the tracked set;
- every stem is lowercase snake_case except exactly the two
  hyphenated CLI helpers;
- depth at most three segments, and the only repeated stem is
  run in its three known test subdirectories;
- README's scripts index lists this audit; ci.yml runs it.

The readings-account exemption landed 2026-12-31: the audit
was found red at HEAD because the probe judge's hyphenated
name had never been registered here.

Run: python3 scripts/python_source_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
TREES = {"scripts": 74, "test": 40, "patches": 1}
HYPHEN = {"patches/catalog-raw-194.py",
          "scripts/wasm-ci/readings-account.py"}
PATCH_HELPER = {"patches/catalog-raw-194.py"}
RUNS = ["test/printexc_notty/run.py", "test/signals/run.py",
        "test/threads/run.py"]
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
py = [p for p in tracked if p.endswith(".py")]
check("tracked .py census at least 115", len(py) >= 115, str(len(py)))

trees = {}
for rel in py:
    trees.setdefault(rel.split("/")[0], []).append(rel)
check("sources live in exactly the three known trees",
      set(trees) == set(TREES), "found %s" % sorted(trees))
for tree, floor in sorted(TREES.items()):
    check("%s source census at least %d" % (tree, floor),
          len(trees.get(tree, [])) >= floor,
          str(len(trees.get(tree, []))))
check("patches holds exactly the catalog helper",
      sorted(trees.get("patches", [])) == sorted(PATCH_HELPER),
      str(sorted(trees.get("patches", []))))

check("no __init__.py in the tracked set",
      not [p for p in tracked
           if os.path.basename(p) == "__init__.py"])
check("no bytecode or stub files in the tracked set",
      not [p for p in tracked
           if p.endswith((".pyc", ".pyo", ".pyi"))])

bad = []
for rel in py:
    stem = os.path.splitext(os.path.basename(rel))[0]
    if not STEM.match(stem) and rel not in HYPHEN:
        bad.append(rel)
check("every stem is lowercase snake_case outside the hyphen helpers",
      not bad, str(bad))
check("the hyphen helpers are still tracked",
      HYPHEN <= set(tracked), str(sorted(HYPHEN - set(tracked))))

check("depth at most three segments",
      all(p.count("/") <= 2 for p in py),
      str([p for p in py if p.count("/") > 2]))
stems = collections.Counter(
    os.path.splitext(os.path.basename(p))[0] for p in py)
dups = {s: n for s, n in stems.items() if n > 1}
check("the only repeated stem is run, three times",
      dups == {"run": 3}, str(dups))
check("the three run.py live in their known subdirectories",
      sorted(p for p in py
             if os.path.basename(p) == "run.py") == RUNS)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/python_source_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/python_source_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
