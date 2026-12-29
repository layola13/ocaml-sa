#!/usr/bin/env python3
"""Audit: the frontend's own Bool surface stays known.

The numeric audit pins the dotted Bool. total
(main 1), Bool.not 1 and Bool.to_string zero;
the arg audit pins the Arg.Bool constructor.  The
rest of the Bool module surface was unpinned
(found 2026-12-29).  Census: dce and spawn_plan
never name Bool at all; main's bare 3 is all
quoted spellings -- the vendored-unit dependency
row ("Bool", []), the Arg spec-name pattern
"Bool" and the quoted dotted "Bool.not" in a
name list -- so main never calls Bool in plain
code.  Bool rides the vendored stdlib/bool.ml
(type t = bool, not as the %boolnot external),
whose of_string sits inside a comment, so the
unit exports no of_string.  open Bool, the
mangled prefix, Stdlib.Bool, Bool.t and the
equal/compare/to_int/to_float/to_string/
of_string/of_string_opt/seed dotted spellings
are zero in bin.  The lowercase bool seam is
dce 10, main 32, spawn_plan 8 (the plain type
and comment mentions).  Tracked bool-bearing
paths are exactly 2 (the vendored source and
the int/char/bool/fun corpus probe), and exactly
5 tracked non-bin .ml files name Bool, 25
mentions in all (camlinternalFormat heaviest at
10, the corpus probe 8).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Bool exactly as censused, per file;
- the dependency row, Arg spec-name pattern and
  quoted dotted spelling exactly as censused;
- open/mangled/Stdlib.Bool/Bool.t and the unused
  dotted entries appear nowhere in bin;
- vendored stdlib/bool.ml present, of_string
  commented out;
- lowercase bool seam exactly as censused;
- tracked bool-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Bool exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_bool_surface_audit.py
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
BOOL_PATHS = ['stdlib/bool.ml',
 'test/corpus/71_int_char_bool_fun.ml']
NON_BIN_BOOL = {'stdlib/arg.ml': 2,
 'stdlib/camlinternalFormat.ml': 10,
 'stdlib/camlinternalFormatBasics.ml': 3,
 'stdlib/scanf.ml': 2,
 'test/corpus/71_int_char_bool_fun.ml': 8}
ZERO = [
    r"\bopen Bool\b", r"\bBool__", r"\bStdlib\.Bool\b",
    r"\bBool\.t\b", r"\bBool\.equal\b", r"\bBool\.compare\b",
    r"\bBool\.to_int\b", r"\bBool\.to_float\b",
    r"\bBool\.to_string\b", r"\bBool\.of_string\b",
    r"\bBool\.of_string_opt\b", r"\bBool\.seed\b",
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
bare = {p: len(re.findall(r"\bBool\b", texts[p]))
        for p in bin_ml}
check("bare Bool exactly dce 0, main 3, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 3,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Bool"') for p in bin_ml}
check("quoted Bool exactly main 2",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 2,
                 "bin/spawn_plan.ml": 0}, str(quoted))
check("Bool dependency row exactly as censused",
      texts["bin/main.ml"].count('("Bool", []);') == 1
      and all('("Bool", []);' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
check("Arg spec-name Bool pattern exactly as censused",
      texts["bin/main.ml"].count(
          '| "Bool", [ pad; rest ] -> (') == 1
      and all('"Bool", [ pad; rest ]' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
quoted_dotted = {p: texts[p].count('"Bool.not"')
                 for p in bin_ml}
check("quoted Bool.not exactly main 1",
      quoted_dotted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                        "bin/spawn_plan.ml": 0},
      str(quoted_dotted))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Bool/Bool.t/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
bool_ml = read_text("stdlib/bool.ml") \
    if "stdlib/bool.ml" in tracked else ""
check("vendored stdlib/bool.ml present, of_string commented out",
      "stdlib/bool.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/bool.ml"))
      and bool_ml.count("type t = bool = false | true") == 1
      and bool_ml.count(
          'external not : bool -> bool = "%boolnot"') == 1
      and bool_ml.count("(*\nlet of_string") == 1)
lower = {p: len(re.findall(r"\bbool\b", texts[p]))
         for p in bin_ml}
check("lowercase bool exactly dce 10, main 32, spawn_plan 8",
      lower == {"bin/dce.ml": 10, "bin/main.ml": 32,
                "bin/spawn_plan.ml": 8}, str(lower))
bool_paths = sorted(
    p for p in tracked if "bool" in p.lower()
    and p != "scripts/ocaml_bool_surface_audit.py")
check("tracked bool-bearing paths exactly as censused",
      bool_paths == sorted(BOOL_PATHS), str(bool_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bBool\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Bool mentions exactly as censused",
      non_bin == NON_BIN_BOOL, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_bool_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_bool_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
