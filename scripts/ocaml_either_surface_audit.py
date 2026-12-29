#!/usr/bin/env python3
"""Audit: the frontend's own Either surface stays known.

The lazy audit pins bare Either 2 in dce (found
2026-12-29), but the rest of the Either surface was
unpinned.  The census: both bare spellings are the
English word in dce comments, main and spawn_plan
are zero; there is no quoted "Either" unit name in
the stdlib dependency table, no dotted Either.<entry>
anywhere, no open Either and no Either__ mangled
prefix.  Tracked paths containing either are none
and stdlib has no either.ml, so user code naming
Either has no vendored implementation in this tree
-- a silent gap, like Complex.  The lowercase seam
is word-shape only: either/neither in comments, no
caml_either, ocaml_either or sa_either runtime name.
Drift here -- an either.ml vendored without wiring,
a dependency-table row appearing, a direct Either
entry slipped into bin -- would quietly change what
sum-type code user programs can name, surfacing only
at review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Either, quoted unit name and dotted
  Either.<entry> spellings exactly as censused, per
  file;
- lowercase either seam exactly as censused;
- open Either and Either__ spellings appear nowhere
  in bin;
- no tracked either paths (this audit aside), hence
  no vendored either unit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_either_surface_audit.py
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

BARE = {"bin/dce.ml": 2}
QUOTED = {}
DOTTED = {}
SEAM = {
    "bin/dce.ml": {"either": 17, "neither": 12},
    "bin/main.ml": {"either": 66, "neither": 17},
    "bin/spawn_plan.ml": {"either": 1},
}
ZERO = [
    r"\bopen Either\b",
    r"\bEither__",
]
EITHER_PATHS = []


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
    n = len(re.findall(r"\bEither\b", texts[p]))
    if n:
        bare[p] = n
check("bare Either exactly as censused", bare == BARE, str(bare))
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Either"')
    if n:
        quoted[p] = n
check("quoted Either unit name exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Either\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Either.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "either" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase either seam exactly as censused",
      seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Either/Either__ spellings",
      not zero_hits, str(dict(zero_hits)))
either_paths = sorted(p for p in tracked
                      if "either" in p.lower()
                      and p != "scripts/ocaml_either_surface_audit.py")
check("tracked either paths exactly as censused",
      either_paths == EITHER_PATHS, str(either_paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_either_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_either_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
