#!/usr/bin/env python3
"""Audit: the frontend's own Int surface stays known.

The numeric audit pins the dotted Int. total
(main 1), Int.max_int 1 and the
of_string/of_string_opt/to_string spellings at
zero.  The rest of the Int module surface was
unpinned (found 2026-12-29).  Census: dce and
spawn_plan never name Int at all; main's bare 12
is exactly quoted unit name 10 plus the quoted
"Int.max_int" name-table row plus one comment
(the Array unit-dependency note), so main never
plain-calls Int -- nine of the ten quoted unit
names are vendored dependency rows (Int itself,
and Int as a dependency of Bytes, Random,
CamlinternalFormat, Format, Arg, Scanf, Weak and
Ephemeron) and the tenth is the "Int"
format-literal pattern.  open Int, the mangled
prefix, Stdlib.Int, Int.t and the
min_int/max/min/compare/equal/hash/seed/to_float/
of_float/logand/logor/logxor/lognot/shift_left/
shift_right/shift_right_logical/add/sub/mul/div/
rem/neg/abs/succ/pred/zero/one/minus_one dotted
spellings are zero in bin.  Vendored
stdlib/int.ml is present (type t = int, the
arithmetic externals); its of_string is inside a
comment (the int_of_string external with it), so
the unit exports no of_string, while to_string
goes through the format_int external.  The
lowercase int seam is dce 132, main 206,
spawn_plan 8.  Tracked paths carrying int as a
whole token are exactly 8, and exactly 19
tracked non-bin .ml files name Int, 93 mentions
in all (71_int_char_bool_fun heaviest at 31,
camlinternalFormat 14).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Int exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly as censused;
- open/mangled/Stdlib.Int/Int.t and the unused
  dotted entries appear nowhere in bin;
- vendored stdlib/int.ml present, of_string
  commented out, to_string via format_int;
- lowercase int seam exactly as censused;
- tracked int-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Int exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_int_surface_audit.py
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
INT_PATHS = ['stdlib/int.ml',
 'test/corpus/71_int_char_bool_fun.ml',
 'test/io/06_read_line_int.json',
 'test/io/06_read_line_int.ml',
 'test/io/07_int_of_string.ml',
 'test/io/15_binary_int.ml',
 'test/io/22_binary_int_boundary.json',
 'test/io/22_binary_int_boundary.ml']
NON_BIN_INT = {'examples/maps_sets.ml': 1,
 'stdlib/arg.ml': 6,
 'stdlib/bytes.ml': 2,
 'stdlib/camlinternalFormat.ml': 14,
 'stdlib/camlinternalFormatBasics.ml': 3,
 'stdlib/ephemeron.ml': 2,
 'stdlib/format.ml': 4,
 'stdlib/hashtbl.ml': 1,
 'stdlib/random.ml': 2,
 'stdlib/scanf.ml': 6,
 'stdlib/weak.ml': 2,
 'test/corpus/58_polyvariant_modules.ml': 8,
 'test/corpus/71_int_char_bool_fun.ml': 31,
 'test/corpus/75_map_set.ml': 2,
 'test/projects/functors/main.ml': 2,
 'test/projects/functors/ordered.ml': 1,
 'test/projects/variants/eval.ml': 1,
 'test/projects/variants/main.ml': 1,
 'test/projects/variants/tok.ml': 4}
ZERO = [
    r"\bopen Int\b", r"\bInt__", r"\bStdlib\.Int\b",
    r"\bInt\.t\b", r"\bInt\.min_int\b",
    r"\bInt\.max\b", r"\bInt\.min\b",
    r"\bInt\.compare\b", r"\bInt\.equal\b",
    r"\bInt\.hash\b", r"\bInt\.seed\b",
    r"\bInt\.to_float\b", r"\bInt\.of_float\b",
    r"\bInt\.logand\b", r"\bInt\.logor\b",
    r"\bInt\.logxor\b", r"\bInt\.lognot\b",
    r"\bInt\.shift_left\b", r"\bInt\.shift_right\b",
    r"\bInt\.shift_right_logical\b",
    r"\bInt\.add\b", r"\bInt\.sub\b",
    r"\bInt\.mul\b", r"\bInt\.div\b",
    r"\bInt\.rem\b", r"\bInt\.neg\b",
    r"\bInt\.abs\b", r"\bInt\.succ\b",
    r"\bInt\.pred\b", r"\bInt\.zero\b",
    r"\bInt\.one\b", r"\bInt\.minus_one\b",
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
bare = {p: len(re.findall(r"\bInt\b", texts[p]))
        for p in bin_ml}
check("bare Int exactly dce 0, main 12, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 12,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Int"') for p in bin_ml}
check("quoted Int exactly main 10",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 10,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bInt\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 1",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(residual))
entries = {p: dict(collections.Counter(
    re.findall(r"\bInt\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Int entries exactly max_int 1 in main",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"max_int": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
check("the one dotted spelling is the quoted name-table row",
      texts["bin/main.ml"].count('"Int.max_int"') == 1
      and all('"Int.max_int"' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Int/Int.t/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
int_ml = read_text("stdlib/int.ml") \
    if "stdlib/int.ml" in tracked else ""
check("vendored stdlib/int.ml present, type t = int",
      "stdlib/int.ml" in tracked
      and re.search(r"^type t = int$", int_ml, re.M)
      is not None)
check("vendored of_string commented out, to_string via format_int",
      "(*\nexternal int_of_string : string -> int"
      " = \"caml_int_of_string\"\n"
      "let of_string s = try Some (int_of_string s)"
      " with Failure _ -> None\n*)\n" in int_ml
      and 'external format_int : string -> int -> string'
      ' = "caml_format_int"' in int_ml)
lower = {p: len(re.findall(r"\bint\b", texts[p]))
         for p in bin_ml}
check("lowercase int exactly dce 132, main 206, spawn_plan 8",
      lower == {"bin/dce.ml": 132, "bin/main.ml": 206,
                "bin/spawn_plan.ml": 8}, str(lower))
int_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])int(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_int_surface_audit.py")
check("tracked int-token paths exactly as censused",
      int_paths == sorted(INT_PATHS), str(int_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bInt\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Int mentions exactly as censused",
      non_bin == NON_BIN_INT, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_int_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_int_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
