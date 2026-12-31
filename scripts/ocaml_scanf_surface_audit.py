#!/usr/bin/env python3
"""Audit: the frontend's own Scanf surface stays known.

The format audit pins the dotted Scanf. total
(main 2), Scanf.sscanf 1 and scanf/bscanf/fscanf/
kscanf zero; the stdlib audit counts one Scanf in
a name list.  The rest of the Scanf module surface
was unpinned (found 2026-12-29).  Census: dce and
spawn_plan never name Scanf at all; main's bare 10
is 8 comment mentions, 1 quoted unit name and 1
quoted dotted spelling.  The quoted unit name is
the vendored-unit dependency row -- Scanf rides
the official stdlib/scanf.ml whole (Scanning
submodule and all, named once in main, in that
row's comment), depending on CamlinternalFormat,
Printf, Buffer, Bytes, String, Int and List.  The
quoted dotted spelling is "Scanf.sscanf" in a
name list, and main's other dotted spelling is
Stdlib.Scanf.Scan_failure in a comment about
vendored-unit exception prefixes, so main never
calls Scanf in plain code.  open Scanf, the
mangled prefix and the Scanf.t type spelling are
zero in bin.  The lowercase scanf seam is main 5,
all of them scanf.ml file mentions, dce and
spawn_plan 0.  Tracked scanf-bearing paths are
exactly 12 (the vendored source, an example, two
corpus probes, a gc probe, two io probes with one
expected-output json, a three-file config project
and the matrix test), and exactly 18 tracked
non-bin .ml files name Scanf, 140 mentions in all
(the buffers corpus probe heaviest at 57, the
file io probe 16, the stdin io probe 14).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Scanf exactly as censused, per file;
- the dependency row, quoted dotted spelling and
  Stdlib.Scanf comment exactly as censused;
- open/mangled/Scanf.t appear nowhere in bin;
- vendored stdlib/scanf.ml present;
- lowercase scanf seam exactly as censused;
- tracked scanf-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Scanf exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_scanf_surface_audit.py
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
SCANF_PATHS = ['examples/scanf.ml',
 'scripts/scanf_matrix_surface_audit.py',
 'stdlib/scanf.ml',
 'test/corpus/95_scanf.ml',
 'test/corpus/96_scanf_buffers.ml',
 'test/gc/scanf_gc.ml',
 'test/io/53_scanf_stdin.json',
 'test/io/53_scanf_stdin.ml',
 'test/io/54_scanf_file.ml',
 'test/projects/scanf_config/main.ml',
 'test/projects/scanf_config/parser.ml',
 'test/projects/scanf_config/parser.mli',
 'test/scanf_matrix.py']
NON_BIN_SCANF = {'examples/scanf.ml': 11,
 'stdlib/camlinternalFormat.ml': 3,
 'stdlib/camlinternalFormatBasics.ml': 4,
 'stdlib/scanf.ml': 10,
 'test/corpus/95_scanf.ml': 5,
 'test/corpus/96_scanf_buffers.ml': 57,
 'test/corpus/97_sized_of_string.ml': 1,
 'test/gc/scanf_gc.ml': 4,
 'test/io/53_scanf_stdin.ml': 14,
 'test/io/54_scanf_file.ml': 16,
 'test/neg/n18_int64_of_string.ml': 1,
 'test/neg/n3_stdlib_string.ml': 2,
 'test/projects/scanf_config/main.ml': 2,
 'test/projects/scanf_config/parser.ml': 5,
 'test/uncaught/u22_scan_failure.ml': 2,
 'test/uncaught/u23_scan_eof.ml': 1,
 'test/uncaught/u24_type_mismatch.ml': 1,
 'test/uncaught/u32_unix_error.ml': 1}
DEP_ROW = ('    ("Scanf",\n'
           '     [ "CamlinternalFormat"; "Printf"; "Buffer"; '
           '"Bytes"; "String"; "Int";\n'
           '       "List" ]);')
ZERO = [
    r"\bopen Scanf\b", r"\bScanf__", r"\bScanf\.t\b",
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
bare = {p: len(re.findall(r"\bScanf\b", texts[p]))
        for p in bin_ml}
check("bare Scanf exactly dce 0, main 10, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 10,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Scanf"') for p in bin_ml}
check("quoted Scanf exactly main 1",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                 "bin/spawn_plan.ml": 0}, str(quoted))
check("Scanf dependency row exactly as censused",
      texts["bin/main.ml"].count(DEP_ROW) == 1
      and all(DEP_ROW not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
quoted_dotted = {p: texts[p].count('"Scanf.sscanf"')
                 for p in bin_ml}
check("quoted Scanf.sscanf exactly main 1",
      quoted_dotted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                        "bin/spawn_plan.ml": 0},
      str(quoted_dotted))
stdlib_prefixed = {p: len(re.findall(r"\bStdlib\.Scanf\b",
                                     texts[p]))
                   for p in bin_ml}
check("Stdlib.Scanf exactly main 1",
      stdlib_prefixed == {"bin/dce.ml": 0, "bin/main.ml": 1,
                          "bin/spawn_plan.ml": 0},
      str(stdlib_prefixed))
scanning = {p: len(re.findall(r"\bScanning\b", texts[p]))
            for p in bin_ml}
check("Scanning exactly main 1",
      scanning == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(scanning))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Scanf.t in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/scanf.ml present",
      "stdlib/scanf.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/scanf.ml")))
lower = {p: len(re.findall(r"\bscanf\b", texts[p]))
         for p in bin_ml}
check("lowercase scanf exactly dce 0, main 5, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 5,
                "bin/spawn_plan.ml": 0}, str(lower))
scanf_paths = sorted(
    p for p in tracked if "scanf" in p.lower()
    and p != "scripts/ocaml_scanf_surface_audit.py")
check("tracked scanf-bearing paths exactly as censused",
      scanf_paths == sorted(SCANF_PATHS), str(scanf_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bScanf\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Scanf mentions exactly as censused",
      non_bin == NON_BIN_SCANF, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_scanf_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_scanf_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
