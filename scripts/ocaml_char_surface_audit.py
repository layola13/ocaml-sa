#!/usr/bin/env python3
"""Audit: the frontend's own Char surface stays known.

The string audit pins the dotted Char. totals
(dce 106, main 19, spawn_plan 2) and the
code/unsafe_chr/chr entries, with
escaped/lowercase_ascii/compare/equal zero; the
lexing audit pins bare Char (dce 106, main 35,
spawn_plan 2) and uppercase_ascii main 1.  The
rest of the Char module surface was unpinned
(found 2026-12-29).  Census: dce 106 and
spawn_plan 2 are all dotted code/unsafe_chr/chr;
main's bare 35 is exactly 14 quoted unit names,
19 dotted spellings and 2 non-dotted comment
mentions.  The dotted 19 is 9 plain code entries
(code 7, chr 1, uppercase_ascii 1), 6 quoted
dotted spellings ("Char.chr" 3, "ocaml-sa:Char.chr"
2, "Char.code" 1 -- the chr range-check raise and
its primitive-table name) and 4 comment mentions
(one sentence-final Char. included).  open Char,
the mangled prefix, Stdlib.Char and the Char.t
type spelling are zero in bin, and the vendored
stdlib/char.ml is present.  The lowercase char
seam is dce 1, main 9, spawn_plan 0.  Tracked
char-bearing paths are exactly the vendored char
and uchar units, the uchar audit and two corpus
probes, and exactly 49 tracked non-bin .ml files
name Char, 215 mentions in all (stdlib/unix.ml
heaviest at 27, the char-prims corpus probe 26).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Char exactly as censused, per file;
- the quoted dotted spellings exactly as censused;
- open/mangled/Stdlib.Char/Char.t appear nowhere
  in bin;
- vendored stdlib/char.ml present;
- lowercase char seam exactly as censused;
- tracked char-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Char exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_char_surface_audit.py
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
CHAR_PATHS = ['scripts/ocaml_nonprofit_charity_library_surface_audit.py',
 'scripts/ocaml_uchar_surface_audit.py',
 'stdlib/char.ml',
 'stdlib/uchar.ml',
 'test/corpus/111_char_prims.ml',
 'test/corpus/71_int_char_bool_fun.ml']
NON_BIN_CHAR = {'examples/exceptions.ml': 2,
 'examples/weak_cache.ml': 1,
 'libraries/notty/notty.ml': 11,
 'libraries/notty/notty_uucp.ml': 1,
 'libraries/uutf/uutf.ml': 5,
 'stdlib/bytes.ml': 10,
 'stdlib/camlinternalFormat.ml': 10,
 'stdlib/camlinternalFormatBasics.ml': 5,
 'stdlib/char.ml': 1,
 'stdlib/random.ml': 4,
 'stdlib/scanf.ml': 3,
 'stdlib/uchar.ml': 3,
 'stdlib/unix.ml': 27,
 'test/corpus/100_perf_paths.ml': 2,
 'test/corpus/109_alloc_cuts.ml': 1,
 'test/corpus/111_char_prims.ml': 26,
 'test/corpus/113_shadow_frames.ml': 1,
 'test/corpus/114_json_print_chain.ml': 9,
 'test/corpus/115_shadow_reuse.ml': 1,
 'test/corpus/116_shadow_entry.ml': 1,
 'test/corpus/121_float_unbox.ml': 1,
 'test/corpus/22_string_basic.ml': 4,
 'test/corpus/23_string_long.ml': 1,
 'test/corpus/24_bytes.ml': 2,
 'test/corpus/25_string_func.ml': 3,
 'test/corpus/34_exn_builtin.ml': 4,
 'test/corpus/57_polyvariant_patterns.ml': 1,
 'test/corpus/71_int_char_bool_fun.ml': 13,
 'test/corpus/73_string_bytes.ml': 2,
 'test/corpus/77_random_digest.ml': 3,
 'test/corpus/84_marshal.ml': 1,
 'test/corpus/95_scanf.ml': 1,
 'test/gc/finalisers.ml': 1,
 'test/gc/growth.ml': 2,
 'test/gc/pages.ml': 9,
 'test/gc_pressure/half_built.ml': 1,
 'test/gc_pressure/handlers_closures.ml': 1,
 'test/gc_pressure/io_bounce.ml': 3,
 'test/gc_pressure/marshal_pressure.ml': 2,
 'test/gc_pressure/old_young.ml': 1,
 'test/gc_pressure/runtime_helpers.ml': 2,
 'test/io/54_scanf_file.ml': 4,
 'test/printexc_notty/core.ml': 1,
 'test/printexc_notty/tcattr.ml': 1,
 'test/printexc_notty/unix_io.ml': 1,
 'test/projects/functors/ordered.ml': 1,
 'test/signals/termios.ml': 8,
 'test/threads/16_channels_concurrent.ml': 16,
 'test/unix/33_nonblock_write.ml': 1}

QUOTED_DOTTED = {
    '"Char.chr"': {"bin/main.ml": 3},
    '"ocaml-sa:Char.chr"': {"bin/main.ml": 2},
    '"Char.code"': {"bin/main.ml": 1},
}
ZERO = [
    r"\bopen Char\b", r"\bChar__", r"\bStdlib\.Char\b",
    r"\bChar\.t\b",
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
bare = {p: len(re.findall(r"\bChar\b", texts[p])) for p in bin_ml}
check("bare Char exactly dce 106, main 35, spawn_plan 2",
      bare == {"bin/dce.ml": 106, "bin/main.ml": 35,
               "bin/spawn_plan.ml": 2}, str(bare))
quoted = {p: texts[p].count('"Char"') for p in bin_ml}
check("quoted Char exactly main 14",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 14,
                 "bin/spawn_plan.ml": 0}, str(quoted))
quoted_dotted = {}
for spelling in QUOTED_DOTTED:
    hits = {p: texts[p].count(spelling) for p in bin_ml}
    quoted_dotted[spelling] = {p: n for p, n in hits.items() if n}
check("quoted dotted spellings exactly as censused",
      quoted_dotted == QUOTED_DOTTED, str(quoted_dotted))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Char/Char.t spellings",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/char.ml present",
      "stdlib/char.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/char.ml")))
lower = {p: len(re.findall(r"\bchar\b", texts[p]))
         for p in bin_ml}
check("lowercase char exactly dce 1, main 9, spawn_plan 0",
      lower == {"bin/dce.ml": 1, "bin/main.ml": 9,
                "bin/spawn_plan.ml": 0}, str(lower))
char_paths = sorted(
    p for p in tracked if "char" in p.lower()
    and p != "scripts/ocaml_char_surface_audit.py")
check("tracked char-bearing paths exactly as censused",
      char_paths == sorted(CHAR_PATHS), str(char_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bChar\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Char mentions exactly as censused",
      non_bin == NON_BIN_CHAR, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_char_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_char_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
