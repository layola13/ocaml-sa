#!/usr/bin/env python3
"""Audit: the frontend's own Float surface stays known.

The numeric audit pins the dotted Float. total
(main 14), pi 2, min 2, round 1, nan 1 and the
of_string/to_string/transcendental spellings at
zero.  The rest of the Float module surface was
unpinned (found 2026-12-29).  Census: dce and
spawn_plan never name Float at all; main's bare
74 is exactly quoted unit name 34 plus dotted
spellings 14 plus the `Float literal tag 12 plus
comments 14.  The dotted 14 is pi 2, min 2,
Float.Array 2 (both the quoted
"Float.Array.create" OOM label), the constants
nan/infinity/neg_infinity/max_float/min_float/
epsilon and round 1 each, the quoted "Float.pi"
name-table row and one Stdlib.Float. error-string
prefix; plain-code dotted calls are only the
seven constant reads at the literal table, the
rest is comments and quoted spellings.  The
entry points the frontend does lower (to_bits,
of_bits, ldexp, trunc, round, succ, pred and
min/max/min_num/max_num) arrive as quoted
dispatch pairs keyed by the unit name, never as
dotted calls.  There is no vendored
stdlib/float.ml: Float exists only as rows keyed
by name, like Int32 and Sys.  open Float, the
mangled prefix, Float.t and the
compare/equal/max/succ/pred/trunc/to_int/of_int/
is_finite/hash/seed/copysign/signbit/next_after/
ceil/floor/atan2 dotted spellings are zero in
bin.  The lowercase float seam is dce 1, main
126, spawn_plan 0.  Tracked float-bearing paths
are exactly 9, and exactly 12 tracked non-bin
.ml files name Float, 66 mentions in all
(43_float_basic heaviest at 16, 97_sized_of_string
10).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/tag Float exactly as censused, per
  file, with the comment residual exact;
- dotted entry census exactly as censused;
- quoted dotted spellings and dispatch pairs
  exactly as censused;
- open/mangled/Float.t and the unused dotted
  entries appear nowhere in bin;
- no vendored stdlib/float.ml;
- lowercase float seam exactly as censused;
- tracked float-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Float exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_float_surface_audit.py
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
FLOAT_PATHS = ['examples/floats.ml',
 'test/corpus/106_fast_float_printf.ml',
 'test/corpus/121_float_unbox.ml',
 'test/corpus/43_float_basic.ml',
 'test/corpus/44_float_format.ml',
 'test/corpus/45_float_arrays.ml',
 'test/corpus/47_float_math.ml',
 'test/corpus/82_float_parse.ml',
 'test/neg/n17_float_of_string.ml']
NON_BIN_FLOAT = {'examples/floats.ml': 3,
 'stdlib/arg.ml': 2,
 'stdlib/camlinternalFormat.ml': 9,
 'stdlib/camlinternalFormatBasics.ml': 4,
 'stdlib/scanf.ml': 4,
 'test/corpus/109_alloc_cuts.ml': 1,
 'test/corpus/121_float_unbox.ml': 9,
 'test/corpus/43_float_basic.ml': 16,
 'test/corpus/47_float_math.ml': 2,
 'test/corpus/97_sized_of_string.ml': 10,
 'test/corpus/98_scale_edges.ml': 3,
 'test/marshal/prog.ml': 3}
DOTTED = {'pi': 2, 'Array': 2, 'min': 2, 'nan': 1,
          'infinity': 1, 'neg_infinity': 1,
          'max_float': 1, 'min_float': 1,
          'epsilon': 1, 'round': 1}
PAIRS = {'"Float", "to_bits"': 1,
         '"Float", "of_bits"': 2,
         '"Float", "ldexp"': 1,
         'Some "Float", "trunc"': 1,
         'Some "Float", "round"': 1,
         'Some "Float", "succ"': 1,
         'Some "Float", "pred"': 1,
         'Some "Float", ("min" | "max" | '
         '"min_num" | "max_num")': 1}
ZERO = [
    r"\bopen Float\b", r"\bFloat__", r"\bFloat\.t\b",
    r"\bFloat\.compare\b", r"\bFloat\.equal\b",
    r"\bFloat\.max\b", r"\bFloat\.succ\b",
    r"\bFloat\.pred\b", r"\bFloat\.trunc\b",
    r"\bFloat\.to_int\b", r"\bFloat\.of_int\b",
    r"\bFloat\.is_finite\b", r"\bFloat\.hash\b",
    r"\bFloat\.seed\b", r"\bFloat\.copysign\b",
    r"\bFloat\.signbit\b", r"\bFloat\.next_after\b",
    r"\bFloat\.ceil\b", r"\bFloat\.floor\b",
    r"\bFloat\.atan2\b",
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
bare = {p: len(re.findall(r"\bFloat\b", texts[p]))
        for p in bin_ml}
check("bare Float exactly dce 0, main 74, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 74,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Float"') for p in bin_ml}
check("quoted Float exactly main 34",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 34,
                 "bin/spawn_plan.ml": 0}, str(quoted))
tag = {p: len(re.findall(r"`Float\b", texts[p]))
       for p in bin_ml}
check("`Float tag exactly main 12",
      tag == {"bin/dce.ml": 0, "bin/main.ml": 12,
              "bin/spawn_plan.ml": 0}, str(tag))
dotted_total = {p: len(re.findall(r"\bFloat\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p] - tag[p]
            for p in bin_ml}
check("comment residual exactly main 14",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 14,
                   "bin/spawn_plan.ml": 0}, str(residual))
entries = {p: dict(collections.Counter(
    re.findall(r"\bFloat\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Float entries exactly as censused",
      entries == {"bin/dce.ml": {}, "bin/main.ml": DOTTED,
                  "bin/spawn_plan.ml": {}}, str(entries))
check("quoted dotted spellings exactly as censused",
      texts["bin/main.ml"].count('"Float.Array.create"') == 2
      and texts["bin/main.ml"].count('"Float.pi"') == 1
      and len(re.findall(r"\bStdlib\.Float\.",
                         texts["bin/main.ml"])) == 1
      and all('"Float.Array.create"' not in texts[p]
              and '"Float.pi"' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
pairs = {s: texts["bin/main.ml"].count(s) for s in PAIRS}
check("quoted dispatch pairs exactly as censused",
      pairs == PAIRS
      and all(s not in texts[p] for s in PAIRS
              for p in bin_ml if p != "bin/main.ml"),
      str(pairs))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Float.t/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("no vendored stdlib/float.ml",
      "stdlib/float.ml" not in tracked
      and not os.path.exists(
          os.path.join(ROOT, "stdlib/float.ml")))
lower = {p: len(re.findall(r"\bfloat\b", texts[p]))
         for p in bin_ml}
check("lowercase float exactly dce 1, main 126, spawn_plan 0",
      lower == {"bin/dce.ml": 1, "bin/main.ml": 126,
                "bin/spawn_plan.ml": 0}, str(lower))
float_paths = sorted(
    p for p in tracked if "float" in p.lower()
    and p != "scripts/ocaml_float_surface_audit.py")
check("tracked float-bearing paths exactly as censused",
      float_paths == sorted(FLOAT_PATHS), str(float_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bFloat\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Float mentions exactly as censused",
      non_bin == NON_BIN_FLOAT, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_float_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_float_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
