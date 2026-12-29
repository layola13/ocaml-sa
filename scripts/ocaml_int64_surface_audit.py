#!/usr/bin/env python3
"""Audit: the frontend's own Int64 surface stays known.

The numeric audit pins the dotted Int64. total
(dce 5, main 148), the of_int/shift_left/to_int/
logand/bits_of_float/logor/min_int/add/
unsigned_compare/of_int32/of_nativeint/neg/
shift_right_logical/of_string/of_string_opt/
float_of_bits/unsigned_div/unsigned_rem entries,
and the logxor/lognot/to_string/max/min spellings
at zero.  The rest of the Int64 module surface was
unpinned (found 2026-12-29).  Census: spawn_plan
never names Int64; dce's bare 8 is dotted 5
(to_int 4, of_int 1, the ELF/Bytes int64_le
seam) plus two let-open Int64 lines plus one
comment; main's bare 169 is quoted unit name 10
plus dotted 148 plus comment 11.  The dotted
entries beyond the numeric set are exactly rem 2,
max_int 1, div 1, sub 2, mul 2, shift_right 1,
to_int32 1, to_nativeint 1, compare 3, pred 3,
succ 1 and zero 1, and the quoted dotted
spellings are "Int64.of_string" 2 plus
"Int64.zero" 1 (the name-table row).  The quoted
unit names are the sized-int dispatch rows keyed
by "Int32"/"Int64"/"Nativeint" (kind 64), the
("Int64", "size") row and the "Int64" -> "int64"
name mapping.  The mangled prefix, Stdlib.Int64,
Int64.t and the one/minus_one/abs/equal/hash/
seed/to_float/of_float/size dotted spellings are
zero in bin.  There is no vendored
stdlib/int64.ml: the unit exists only as quoted
dispatch rows and the stock module the frontend
itself links.  The lowercase int64 seam is dce 0,
main 12, spawn_plan 0.  Exactly one tracked path
carries int64 as a whole token (this audit aside),
and exactly 25 tracked non-bin .ml files name
Int64, 255 mentions in all (112_sized_unbox
heaviest at 70, 46_sized_ints 43).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Int64 exactly as censused, per file,
  with the open/comment residual exact;
- dotted entry census exactly as censused, quoted
  dotted spellings exact;
- mangled/Stdlib.Int64/Int64.t and the unused
  dotted entries appear nowhere in bin;
- no vendored stdlib/int64.ml, dispatch rows as
  censused;
- lowercase int64 seam exactly as censused;
- tracked int64-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Int64 exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_int64_surface_audit.py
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
NON_BIN_INT64 = {'examples/floats.ml': 5,
 'examples/printf.ml': 1,
 'stdlib/camlinternalFormat.ml': 8,
 'stdlib/camlinternalFormatBasics.ml': 3,
 'stdlib/random.ml': 19,
 'stdlib/scanf.ml': 3,
 'stdlib/unix.ml': 5,
 'test/cli/tree.ml': 1,
 'test/corpus/100_perf_paths.ml': 11,
 'test/corpus/105_entry_invariants.ml': 1,
 'test/corpus/106_fast_float_printf.ml': 2,
 'test/corpus/112_sized_unbox.ml': 70,
 'test/corpus/121_float_unbox.ml': 8,
 'test/corpus/46_sized_ints.ml': 43,
 'test/corpus/77_random_digest.ml': 4,
 'test/corpus/82_float_parse.ml': 4,
 'test/corpus/95_scanf.ml': 13,
 'test/corpus/97_sized_of_string.ml': 14,
 'test/gc/tables.ml': 4,
 'test/gc_pressure/fake_pointers.ml': 16,
 'test/io/11_seek_pos_length.ml': 4,
 'test/io/21_largefile.ml': 5,
 'test/io/44_in_out_channel.ml': 5,
 'test/marshal/prog.ml': 4,
 'test/neg/n18_int64_of_string.ml': 2}
ZERO = [
    r"\bInt64__", r"\bStdlib\.Int64\b",
    r"\bInt64\.t\b", r"\bInt64\.one\b",
    r"\bInt64\.minus_one\b", r"\bInt64\.abs\b",
    r"\bInt64\.equal\b", r"\bInt64\.hash\b",
    r"\bInt64\.seed\b", r"\bInt64\.to_float\b",
    r"\bInt64\.of_float\b", r"\bInt64\.size\b",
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
bare = {p: len(re.findall(r"\bInt64\b", texts[p]))
        for p in bin_ml}
check("bare Int64 exactly dce 8, main 169, spawn_plan 0",
      bare == {"bin/dce.ml": 8, "bin/main.ml": 169,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Int64"') for p in bin_ml}
check("quoted Int64 exactly main 10",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 10,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bInt64\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("open/comment residual exactly dce 3, main 11",
      residual == {"bin/dce.ml": 3, "bin/main.ml": 11,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Int64\b", texts[p]))
         for p in bin_ml}
check("open Int64 exactly dce 2",
      opens == {"bin/dce.ml": 2, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bInt64\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Int64 entries exactly as censused",
      entries == {"bin/dce.ml": {"to_int": 4, "of_int": 1},
                  "bin/main.ml": {
                      "rem": 2, "of_string_opt": 1, "add": 5,
                      "shift_left": 18, "bits_of_float": 8,
                      "of_int": 33, "of_int32": 4,
                      "of_nativeint": 4, "max_int": 1,
                      "min_int": 6, "of_string": 3, "div": 1,
                      "sub": 2, "mul": 2, "neg": 4,
                      "to_int": 8, "shift_right": 1,
                      "unsigned_div": 3, "unsigned_compare": 5,
                      "to_int32": 1, "to_nativeint": 1,
                      "logand": 11, "compare": 3,
                      "unsigned_rem": 2,
                      "shift_right_logical": 4, "logor": 7,
                      "pred": 3, "float_of_bits": 3,
                      "succ": 1, "zero": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
check("quoted dotted spellings exactly of_string 2, zero 1 in main",
      texts["bin/main.ml"].count('"Int64.of_string"') == 2
      and texts["bin/main.ml"].count('"Int64.zero"') == 1
      and all('"Int64.' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Int64/Int64.t/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("no vendored stdlib/int64.ml",
      "stdlib/int64.ml" not in tracked)
check("dispatch rows exactly size pair and name mapping",
      texts["bin/main.ml"].count('("Int64", "size")') == 1
      and texts["bin/main.ml"].count('"Int64" -> "int64"') == 1)
lower = {p: len(re.findall(r"\bint64\b", texts[p]))
         for p in bin_ml}
check("lowercase int64 exactly dce 0, main 12, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 12,
                "bin/spawn_plan.ml": 0}, str(lower))
int64_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])int64(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_int64_surface_audit.py")
check("tracked int64-token paths exactly the neg case",
      int64_paths == ["test/neg/n18_int64_of_string.ml"],
      str(int64_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bInt64\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Int64 mentions exactly as censused",
      non_bin == NON_BIN_INT64, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_int64_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_int64_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
