#!/usr/bin/env python3
"""Audit: the frontend's own Uchar surface stays known.

Only the lexing audit mentions Uchar (found
2026-12-29, pinning bare Uchar 13 in main and
Uchar.of_int once); the unit surface itself was
unpinned.  Census: bare Uchar 13, all in main
(dce/spawn_plan zero) -- eight quoted dependency
rows (Uchar depends on Char; Bytes, String and
Buffer depend on Uchar; three notty rows name it),
four comments (the %04X formatting notes and the
initialization-order warning that Uchar reads
Char.unsafe_chr), and the cmi preload probe
Uchar.of_int, the only dotted entry.  The frontend
never calls the vendored stdlib/uchar.ml directly.
open, the mangled prefix and the lowercase uchar
seam are all zero in bin.  Outside bin, exactly
seven tracked .ml files name Uchar (uutf and the
notty libraries heaviest), and the only tracked
uchar path is the vendored unit itself.  Drift --
a direct Uchar call in the frontend, a dependency
row change, a new uchar seam -- would quietly
change Unicode scalar handling surfacing only at
review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/dotted Uchar exactly as censused,
  per file;
- open Uchar, the mangled prefix and the lowercase
  uchar seam appear nowhere in bin;
- tracked uchar paths exactly the vendored unit
  (this audit aside);
- non-bin tracked .ml files naming Uchar exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_uchar_surface_audit.py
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
NON_BIN_UCHAR = {
    "libraries/notty/notty.ml": 22,
    "libraries/notty/notty_grapheme_cluster.ml": 7,
    "libraries/notty/notty_uucp.ml": 6,
    "libraries/uutf/uutf.ml": 62,
    "stdlib/bytes.ml": 7,
    "test/corpus/73_string_bytes.ml": 3,
    "test/printexc_notty/core.ml": 3,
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
bare = {p: len(re.findall(r"\bUchar\b", texts[p])) for p in bin_ml}
check("bare Uchar exactly main 13",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 13,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Uchar"') for p in bin_ml}
check("quoted Uchar exactly main 8",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 8,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(re.findall(
        r"\b(Uchar\.[A-Za-z_][A-Za-z0-9_']*)",
        texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted entries exactly the of_int probe",
      dotted == {"bin/main.ml": {"Uchar.of_int": 1}},
      str(dotted))
zero_hits = collections.Counter()
for pattern in (r"\bopen Uchar\b", r"\bUchar__"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled Uchar spellings",
      not zero_hits, str(dict(zero_hits)))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "uchar" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase uchar seam nowhere in bin",
      seam == {}, str(seam))
uchar_paths = sorted(
    p for p in tracked if "uchar" in p.lower()
    and p != "scripts/ocaml_uchar_surface_audit.py")
check("tracked uchar paths exactly the vendored unit",
      uchar_paths == ["stdlib/uchar.ml"], str(uchar_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bUchar\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Uchar mentions exactly as censused",
      non_bin == NON_BIN_UCHAR, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_uchar_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_uchar_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
