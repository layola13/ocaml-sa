#!/usr/bin/env python3
"""Audit: the frontend's own Nativeint surface stays known.

The numeric audit pins the dotted Nativeint. total
(main 2), the of_string and zero singletons, and
the to_int/of_int spellings at zero.  The rest of
the Nativeint module surface was unpinned (found
2026-12-29).  Census: dce and spawn_plan never
name Nativeint; main's bare 12 is quoted unit
name 6 plus dotted 2 plus comment 4, and both
dotted spellings are quoted ("Nativeint.of_string"
the parse label, "Nativeint.zero" the name-table
row), so main never calls Nativeint in plain
code.  The quoted unit names are the sized-int
dispatch rows keyed by "Int32"/"Int64"/"Nativeint"
(kind 65, the whole word) and the
("Nativeint", "size") row; there is no
"Nativeint" -> "nativeint" name mapping.  The
mangled prefix, Stdlib.Nativeint, Nativeint.t and
the one/minus_one/max_int/min_int/size/add/sub/
mul/div/rem/logand/logor/logxor/lognot/
shift_left/shift_right/shift_right_logical/
compare/equal/hash/seed/to_float/of_float/
to_int32/of_int32/to_int64/of_int64/
of_string_opt/to_string/unsigned_div/
unsigned_rem/unsigned_compare/pred/succ dotted
spellings are zero in bin.  There is no vendored
stdlib/nativeint.ml: the unit exists only as
quoted dispatch rows and the stock module the
frontend itself links.  The lowercase nativeint
seam is dce 0, main 3, spawn_plan 0.  No tracked
path carries nativeint as a whole token (this
audit aside), and exactly 11 tracked non-bin .ml
files name Nativeint, 46 mentions in all
(46_sized_ints heaviest at 9, camlinternalFormat
and 97_sized_of_string 8 each).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Nativeint exactly as censused, per
  file, with the comment residual exact;
- dotted entry census exactly as censused, quoted
  dotted spellings exact;
- mangled/Stdlib.Nativeint/Nativeint.t and the
  unused dotted entries appear nowhere in bin;
- no vendored stdlib/nativeint.ml, dispatch rows
  as censused;
- lowercase nativeint seam exactly as censused;
- tracked nativeint-token paths exactly as
  censused (this audit aside);
- non-bin tracked .ml files naming Nativeint
  exactly as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_nativeint_surface_audit.py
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
NON_BIN_NATIVEINT = {'stdlib/camlinternalFormat.ml': 8,
 'stdlib/camlinternalFormatBasics.ml': 3,
 'stdlib/obj.ml': 1,
 'stdlib/random.ml': 5,
 'stdlib/scanf.ml': 3,
 'test/corpus/105_entry_invariants.ml': 1,
 'test/corpus/112_sized_unbox.ml': 2,
 'test/corpus/46_sized_ints.ml': 9,
 'test/corpus/77_random_digest.ml': 3,
 'test/corpus/95_scanf.ml': 3,
 'test/corpus/97_sized_of_string.ml': 8}
ZERO = [
    r"\bNativeint__", r"\bStdlib\.Nativeint\b",
    r"\bNativeint\.t\b", r"\bNativeint\.one\b",
    r"\bNativeint\.minus_one\b", r"\bNativeint\.max_int\b",
    r"\bNativeint\.min_int\b", r"\bNativeint\.size\b",
    r"\bNativeint\.add\b", r"\bNativeint\.sub\b",
    r"\bNativeint\.mul\b", r"\bNativeint\.div\b",
    r"\bNativeint\.rem\b", r"\bNativeint\.logand\b",
    r"\bNativeint\.logor\b", r"\bNativeint\.logxor\b",
    r"\bNativeint\.lognot\b", r"\bNativeint\.shift_left\b",
    r"\bNativeint\.shift_right\b",
    r"\bNativeint\.shift_right_logical\b",
    r"\bNativeint\.compare\b", r"\bNativeint\.equal\b",
    r"\bNativeint\.hash\b", r"\bNativeint\.seed\b",
    r"\bNativeint\.to_float\b", r"\bNativeint\.of_float\b",
    r"\bNativeint\.to_int32\b", r"\bNativeint\.of_int32\b",
    r"\bNativeint\.to_int64\b", r"\bNativeint\.of_int64\b",
    r"\bNativeint\.of_string_opt\b",
    r"\bNativeint\.to_string\b",
    r"\bNativeint\.unsigned_div\b",
    r"\bNativeint\.unsigned_rem\b",
    r"\bNativeint\.unsigned_compare\b",
    r"\bNativeint\.pred\b", r"\bNativeint\.succ\b",
]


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
bare = {p: len(re.findall(r"\bNativeint\b", texts[p]))
        for p in bin_ml}
check("bare Nativeint exactly dce 0, main 12, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 12,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Nativeint"') for p in bin_ml}
check("quoted Nativeint exactly main 6",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 6,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bNativeint\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 4",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 4,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Nativeint\b", texts[p]))
         for p in bin_ml}
check("open Nativeint exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bNativeint\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Nativeint entries exactly as censused",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"of_string": 1, "zero": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
check("quoted dotted spellings exactly of_string 1, zero 1 in main",
      texts["bin/main.ml"].count('"Nativeint.of_string"') == 1
      and texts["bin/main.ml"].count('"Nativeint.zero"') == 1
      and all('"Nativeint.' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Nativeint/Nativeint.t/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("no vendored stdlib/nativeint.ml",
      "stdlib/nativeint.ml" not in tracked)
check("dispatch rows exactly size pair, no name mapping",
      texts["bin/main.ml"].count('("Nativeint", "size")') == 1
      and '"Nativeint" -> "nativeint"' not in texts["bin/main.ml"])
lower = {p: len(re.findall(r"\bnativeint\b", texts[p]))
         for p in bin_ml}
check("lowercase nativeint exactly dce 0, main 3, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 3,
                "bin/spawn_plan.ml": 0}, str(lower))
nativeint_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])nativeint(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_nativeint_surface_audit.py")
check("tracked nativeint-token paths exactly none",
      nativeint_paths == [], str(nativeint_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bNativeint\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Nativeint mentions exactly as censused",
      non_bin == NON_BIN_NATIVEINT, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_nativeint_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_nativeint_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
