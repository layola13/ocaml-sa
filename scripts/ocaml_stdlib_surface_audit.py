#!/usr/bin/env python3
"""Audit: the frontend's own Stdlib surface stays known.

design_roadmap_claim_audit pins only the README roadmap
line for the Stdlib body; no audit pins the frontend's
own Stdlib face (found 2026-12-29).  Bare Stdlib is
main 75 and spawn_plan 15 (dce zero), the quoted unit
name "Stdlib" is main 18 and spawn_plan 14, and the
dotted Stdlib. total is main 33 and spawn_plan 1, of
which the identifier-entry census is Array/Exit/Float/
Gc/Queue/Scanf/Sys/cmi/valid_float_lexem 1 each, Fun 2,
List 5 and String 6 in main, plus exit 1 in spawn_plan
(the rest are format placeholders and operator spellings
inside generated-name strings).  The generator seam is
exactly fourteen lowercase stdlib-bearing names in main
(gen_inline_stdlib 2, gen_stdlib 4, gen_stdlib_module 4,
inline_stdlib_call 3, is_exact_stdlib 4,
stdlib 27, stdlib_alias_idents 8,
stdlib_alias_of_module 6, stdlib_arity 6,
stdlib_call_name 2, stdlib_closure 4, stdlib_const 5,
stdlib_module 16, stdlib_name 14, stdlib_units 4 --
fifteen counting the bare stdlib word) and the bare
stdlib word 16 in spawn_plan; the mangled-unit prefix
"Stdlib__" appears once in main.  Stdlib is the unit
every user program implicitly opens, so one new Stdlib
entry or generator seam name silently widens what the
frontend special-cases ahead of the four backends.
open Stdlib, Pervasives and the sa_stdlib_*/caml_stdlib_*/
ocaml_stdlib_* second namespaces are zero.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Stdlib, dotted total and dotted entry counts
  exactly as censused, per file;
- quoted "Stdlib" unit-name counts exactly as censused;
- the lowercase stdlib seam names exactly as censused,
  per file;
- open Stdlib, Pervasives and second-namespace
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_stdlib_surface_audit.py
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

BARE_STDLIB = {'bin/main.ml': 75, 'bin/spawn_plan.ml': 15}
DOTTED_TOTAL = {'bin/main.ml': 33, 'bin/spawn_plan.ml': 1}
ENTRY_STDLIB = {
    'bin/main.ml': {
        'Array': 1, 'Exit': 1, 'Float': 1, 'Fun': 2, 'Gc': 1,
        'List': 5, 'Queue': 1, 'Scanf': 1, 'String': 6, 'Sys': 1,
        'cmi': 1, 'valid_float_lexem': 1},
    'bin/spawn_plan.ml': {'exit': 1}}
QUOTED = {'"Stdlib"': {'bin/main.ml': 18, 'bin/spawn_plan.ml': 14},
          '"Stdlib__"': {'bin/main.ml': 1}}
SEAM = {
    'bin/main.ml': {
        'gen_inline_stdlib': 2, 'gen_stdlib': 4,
        'gen_stdlib_module': 4, 'inline_stdlib_call': 3,
        'is_exact_stdlib': 4, 'stdlib': 27,
        'stdlib_alias_idents': 8, 'stdlib_alias_of_module': 6,
        'stdlib_arity': 6, 'stdlib_call_name': 2,
        'stdlib_closure': 4, 'stdlib_const': 5,
        'stdlib_module': 16, 'stdlib_name': 14,
        'stdlib_units': 4},
    'bin/spawn_plan.ml': {'stdlib': 16}}
ZERO = [
    r"open Stdlib\b",
    r"\bPervasives\b",
    r"\b(?:sa|caml|ocaml)_stdlib_\w*",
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
got = {p: len(re.findall(r"\bStdlib\b", texts[p])) for p in bin_ml}
got = {p: n for p, n in got.items() if n}
check("bare Stdlib counts exactly as censused", got == BARE_STDLIB,
      str(got))
got = {p: len(re.findall(r"\bStdlib\.", texts[p])) for p in bin_ml}
got = {p: n for p, n in got.items() if n}
check("dotted Stdlib. totals exactly as censused",
      got == DOTTED_TOTAL, str(got))
entry = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\bStdlib\.([A-Za-z_][A-Za-z0-9_]*)",
                   texts[p])).items()))
    if c:
        entry[p] = c
check("Stdlib.<entry> counts exactly as censused",
      entry == ENTRY_STDLIB, str(entry))
quoted = {}
for name in QUOTED:
    got = {p: texts[p].count(name) for p in bin_ml}
    quoted[name] = {p: n for p, n in got.items() if n}
check("quoted Stdlib unit names exactly as censused",
      quoted == QUOTED, str(quoted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "stdlib" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("stdlib seam exactly as censused", seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/Pervasives/second-namespace spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_stdlib_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_stdlib_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
