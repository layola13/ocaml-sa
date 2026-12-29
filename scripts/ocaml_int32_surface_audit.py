#!/usr/bin/env python3
"""Audit: the frontend's own Int32 surface stays known.

The numeric audit pins the dotted Int32. total
(dce 9, main 8), to_int/of_int/of_string and the
of_string_opt/to_string/logand spellings at zero.
The rest of the Int32 module surface was unpinned
(found 2026-12-29).  Census: spawn_plan never
names Int32; dce's bare 10 is dotted 9 (of_int 3,
to_int 6, all real calls around Bytes/Buffer
int32_le accessors) plus one comment; main's bare
26 is quoted unit name 10 plus dotted 8 plus
comment 8, and of the dotted 8 only of_int 1 and
to_int 1 are plain calls (the payload header
int32_be pair) -- of_string 4 is three comments
plus the quoted "Int32.of_string" parse label,
add 1 is a comment, zero 1 is the quoted
"Int32.zero" name-table row.  The quoted unit
names are the sized-int dispatch rows keyed by
"Int32"/"Int64"/"Nativeint" (kind 32), the
("Int32", "size") row and the "Int32" -> "int32"
name mapping.  open Int32, the mangled prefix,
Stdlib.Int32, Int32.t and the
max_int/min_int/one/minus_one/succ/pred/abs/neg/
sub/mul/div/rem/logor/logxor/lognot/shift_left/
shift_right/shift_right_logical/compare/equal/
max/min/hash/seed/to_float/of_float/of_int64/
to_int64/of_nativeint/to_nativeint/bits_of_float/
float_of_bits/unsigned_compare/unsigned_div/
unsigned_rem/size dotted spellings are zero in
bin.  There is no vendored stdlib/int32.ml: the
unit exists only as quoted dispatch rows.  The
lowercase int32 seam is dce 6, main 2,
spawn_plan 0.  No tracked path carries int32 as
a whole token (this audit aside), and exactly 13
tracked non-bin .ml files name Int32, 120
mentions in all (46_sized_ints heaviest at 55,
112_sized_unbox 16).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Int32 exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly as censused, quoted
  dotted spellings exact;
- open/mangled/Stdlib.Int32/Int32.t and the unused
  dotted entries appear nowhere in bin;
- no vendored stdlib/int32.ml, dispatch rows as
  censused;
- lowercase int32 seam exactly as censused;
- tracked int32-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Int32 exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_int32_surface_audit.py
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
NON_BIN_INT32 = {'stdlib/camlinternalFormat.ml': 8,
 'stdlib/camlinternalFormatBasics.ml': 3,
 'stdlib/obj.ml': 1,
 'stdlib/random.ml': 12,
 'stdlib/scanf.ml': 3,
 'test/corpus/105_entry_invariants.ml': 1,
 'test/corpus/112_sized_unbox.ml': 16,
 'test/corpus/46_sized_ints.ml': 55,
 'test/corpus/77_random_digest.ml': 4,
 'test/corpus/95_scanf.ml': 5,
 'test/corpus/97_sized_of_string.ml': 8,
 'test/corpus/98_scale_edges.ml': 1,
 'test/gc_pressure/fake_pointers.ml': 3}
ZERO = [
    r"\bopen Int32\b", r"\bInt32__", r"\bStdlib\.Int32\b",
    r"\bInt32\.t\b", r"\bInt32\.max_int\b",
    r"\bInt32\.min_int\b", r"\bInt32\.one\b",
    r"\bInt32\.minus_one\b", r"\bInt32\.succ\b",
    r"\bInt32\.pred\b", r"\bInt32\.abs\b",
    r"\bInt32\.neg\b", r"\bInt32\.sub\b",
    r"\bInt32\.mul\b", r"\bInt32\.div\b",
    r"\bInt32\.rem\b", r"\bInt32\.logor\b",
    r"\bInt32\.logxor\b", r"\bInt32\.lognot\b",
    r"\bInt32\.shift_left\b", r"\bInt32\.shift_right\b",
    r"\bInt32\.shift_right_logical\b",
    r"\bInt32\.compare\b", r"\bInt32\.equal\b",
    r"\bInt32\.max\b", r"\bInt32\.min\b",
    r"\bInt32\.hash\b", r"\bInt32\.seed\b",
    r"\bInt32\.to_float\b", r"\bInt32\.of_float\b",
    r"\bInt32\.of_int64\b", r"\bInt32\.to_int64\b",
    r"\bInt32\.of_nativeint\b", r"\bInt32\.to_nativeint\b",
    r"\bInt32\.bits_of_float\b", r"\bInt32\.float_of_bits\b",
    r"\bInt32\.unsigned_compare\b", r"\bInt32\.unsigned_div\b",
    r"\bInt32\.unsigned_rem\b", r"\bInt32\.size\b",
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
bare = {p: len(re.findall(r"\bInt32\b", texts[p]))
        for p in bin_ml}
check("bare Int32 exactly dce 10, main 26, spawn_plan 0",
      bare == {"bin/dce.ml": 10, "bin/main.ml": 26,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Int32"') for p in bin_ml}
check("quoted Int32 exactly main 10",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 10,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bInt32\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly dce 1, main 8",
      residual == {"bin/dce.ml": 1, "bin/main.ml": 8,
                   "bin/spawn_plan.ml": 0}, str(residual))
entries = {p: dict(collections.Counter(
    re.findall(r"\bInt32\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Int32 entries exactly as censused",
      entries == {"bin/dce.ml": {"of_int": 3, "to_int": 6},
                  "bin/main.ml": {"of_string": 4, "add": 1,
                                  "zero": 1, "of_int": 1,
                                  "to_int": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
check("quoted dotted spellings exactly of_string/zero in main",
      texts["bin/main.ml"].count('"Int32.of_string"') == 1
      and texts["bin/main.ml"].count('"Int32.zero"') == 1
      and all('"Int32.' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Int32/Int32.t/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("no vendored stdlib/int32.ml",
      "stdlib/int32.ml" not in tracked)
check("dispatch rows exactly size pair and name mapping",
      texts["bin/main.ml"].count('("Int32", "size")') == 1
      and texts["bin/main.ml"].count('"Int32" -> "int32"') == 1)
lower = {p: len(re.findall(r"\bint32\b", texts[p]))
         for p in bin_ml}
check("lowercase int32 exactly dce 6, main 2, spawn_plan 0",
      lower == {"bin/dce.ml": 6, "bin/main.ml": 2,
                "bin/spawn_plan.ml": 0}, str(lower))
int32_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])int32(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_int32_surface_audit.py")
check("tracked int32-token paths exactly none",
      int32_paths == [], str(int32_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bInt32\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Int32 mentions exactly as censused",
      non_bin == NON_BIN_INT32, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_int32_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_int32_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
