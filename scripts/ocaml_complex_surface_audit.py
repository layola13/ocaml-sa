#!/usr/bin/env python3
"""Audit: the frontend's own Complex surface stays known.

No audit mentioned Complex before (found 2026-12-29):
the numeric audit pins Int/Int64/Int32/Float/
Nativeint/Bool, but Complex -- the one stdlib module
whose values are float pairs -- was unpinned.  The
census is a single spelling: bare Complex once in
main, inside the quoted preload probe string
Complex.zero in the cmi preload list (a lookup that
fails soft by design when the install has no such
module); dce and spawn_plan are zero.  There is no
quoted unit name, no other dotted entry (add, mul,
exp, sqrt and friends are absent from the frontend's
own source), no open Complex, no Complex__ mangled
prefix and no lowercase complex seam at all -- no
caml_complex, ocaml_complex or sa_complex runtime
name.  Nor is there a vendored unit: no tracked path
but this audit contains complex, and stdlib/ holds
no complex.ml,
so a user program naming Complex gets no vendored
implementation from this tree.  That is exactly the
kind of quiet gap that drifts: one casual Complex
entry slipped into bin, or a half-vendored complex.ml
without its float-pair representation pinned, would
change what user code can name, surfacing only at
review -- later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Complex and dotted Complex.<entry> spellings
  exactly as censused, per file (the one preload
  probe string);
- quoted unit name and lowercase complex seam
  exactly as censused (both empty);
- open Complex and Complex__ spellings appear
  nowhere in bin;
- no tracked path but this audit contains complex
  (no vendored unit);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_complex_surface_audit.py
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

BARE = {"bin/main.ml": 1}
QUOTED = {}
DOTTED = {"bin/main.ml": {"Complex.zero": 1}}
SEAM = {}
ZERO = [
    r"\bopen Complex\b",
    r"\bComplex__",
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
    n = len(re.findall(r"\bComplex\b", texts[p]))
    if n:
        bare[p] = n
check("bare Complex exactly as censused", bare == BARE, str(bare))
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Complex"')
    if n:
        quoted[p] = n
check("quoted Complex unit name exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Complex\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Complex.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "complex" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase complex seam exactly as censused",
      seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Complex/Complex__ spellings",
      not zero_hits, str(dict(zero_hits)))
complex_paths = [p for p in tracked
                 if "complex" in p.lower()
                 and p != "scripts/ocaml_complex_surface_audit.py"]
check("no tracked path but this audit contains complex",
      not complex_paths, str(complex_paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_complex_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_complex_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
