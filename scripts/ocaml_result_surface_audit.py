#!/usr/bin/env python3
"""Audit: the frontend's own Result surface stays known.

The lazy audit pins bare Result 4 with Result.bind 2
and Result.map 1 in main (found 2026-12-29), but the
rest of the Result surface was unpinned.  The census:
all four bare spellings sit in main -- the quoted
"Result" unit name once in the stdlib dependency
table (Result depends on Seq), Result.bind twice in
comments about local aliases, Result.map once as a
cmi preload probe name; dce and spawn_plan are zero.
There is no open Result and no Result__ mangled
prefix.  Tracked result paths are exactly the
vendored stdlib/result.ml, the corpus 69 probe, the
result-ledger audit and five RESULT documents, so
the vendored unit is the sole implementation and the
frontend never calls it directly.  The lowercase
seam is word-shape only: result/results and local
names like result_file, no caml_result, ocaml_result
or sa_result runtime name.  Drift here -- a
dependency-table row changed, a direct Result entry
slipped into bin, the vendored unit moved -- would
quietly change what sum-type code user programs can
name, surfacing only at review, later still behind
the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Result, quoted unit name and dotted
  Result.<entry> spellings exactly as censused, per
  file;
- lowercase result seam exactly as censused;
- open Result and Result__ spellings appear nowhere
  in bin;
- tracked result paths exactly as censused (this
  audit aside), hence the vendored result unit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_result_surface_audit.py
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

BARE = {"bin/main.ml": 4}
QUOTED = {"bin/main.ml": 1}
DOTTED = {"bin/main.ml": {"Result.bind": 2, "Result.map": 1}}
SEAM = {
    "bin/dce.ml": {"by_result": 3, "result": 10, "results": 1},
    "bin/main.ml": {
        "bj_result": 3,
        "fn_result": 8,
        "raw_result": 5,
        "result": 110,
        "result_file": 23,
        "result_lay": 3,
        "results": 5,
    },
}
ZERO = [
    r"\bopen Result\b",
    r"\bResult__",
]
RESULT_PATHS = [
    "docs/NOTTY-PRINTEXC-RESULT.md",
    "docs/RESULT.md",
    "docs/SIGNALS-RESULT.md",
    "docs/THREADS-RESULT.md",
    "docs/UNIX-RESULT.md",
    "scripts/result_ledger_claim_audit.py",
    "stdlib/result.ml",
    "test/corpus/69_seq_option_result.ml",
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
    n = len(re.findall(r"\bResult\b", texts[p]))
    if n:
        bare[p] = n
check("bare Result exactly as censused", bare == BARE, str(bare))
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Result"')
    if n:
        quoted[p] = n
check("quoted Result unit name exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Result\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Result.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "result" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase result seam exactly as censused",
      seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Result/Result__ spellings",
      not zero_hits, str(dict(zero_hits)))
result_paths = sorted(p for p in tracked
                      if "result" in p.lower()
                      and p != "scripts/ocaml_result_surface_audit.py")
check("tracked result paths exactly as censused",
      result_paths == RESULT_PATHS, str(result_paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_result_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_result_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
