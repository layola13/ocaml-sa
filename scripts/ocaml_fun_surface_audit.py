#!/usr/bin/env python3
"""Audit: the frontend's own Fun surface stays known.

Only the lazy audit (bare Fun 47 in total) and
passing mentions in the channel, printexc and
stdlib audits (Fun dependency rows, Stdlib.Fun 2)
name Fun at all (found 2026-12-29); the unit
surface itself was unpinned.  Census: bare Fun
dce 8, main 39, spawn_plan 0.  In dce every one
is a Fun.protect call guarding emission.  In main
the quoted unit name is 13 (the dependency row
Fun pulls Printexc, nine quoted entry pairs --
protect/id/flip 2 each, const/negate/wildcard 1
each -- the const/negate alternation row, the
vendored-membership probe and the Stdlib.Fun
path row) and the dotted entries are exactly
Fun.Finally_raised 12, Fun.id 3 and Fun.protect
2; Fun.const/flip/negate are never called dotted
from the frontend, they exist only as quoted
primitive-table rows for user programs.  open Fun
and the mangled prefix are zero in bin.  Outside
bin, exactly fifteen tracked .ml files name Fun
(the printexc corpus and the protect corpus
heaviest), and the tracked fun-bearing paths are
exactly the vendored unit plus the functor/protect
tests and examples as censused.  Drift -- a new
dotted Fun entry in the frontend, a Finally_raised
spelling change, a dependency row change -- would
quietly change exception-cleanup semantics
surfacing only at review, later still behind the
memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/dotted/quoted-pair Fun exactly as
  censused, per file;
- open Fun and the mangled prefix appear nowhere
  in bin;
- tracked fun-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Fun exactly as
  censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_fun_surface_audit.py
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
FUN_PATHS = [
    "stdlib/fun.ml",
    "test/corpus/25_string_func.ml",
    "test/corpus/53_fun_protect.ml",
    "test/corpus/63_functor_map.ml",
    "test/corpus/64_functor_state.ml",
    "test/corpus/65_functor_shapes.ml",
    "test/corpus/71_int_char_bool_fun.ml",
    "test/neg/n12_global_in_func.ml",
    "test/projects/functors/main.ml",
    "test/projects/functors/ordered.ml",
    "test/projects/functors/table.ml",
    "test/projects/functors/table.mli",
    "test/uncaught/u13_func_compare.ml",
    "test/uncaught/u20_functor_exn.ml",
]
NON_BIN_FUN = {
    "examples/exceptions.ml": 2,
    "stdlib/fun.ml": 1,
    "stdlib/in_channel.ml": 1,
    "stdlib/out_channel.ml": 1,
    "test/corpus/35_exn_patterns.ml": 2,
    "test/corpus/53_fun_protect.ml": 11,
    "test/corpus/60_lazy_exceptions.ml": 2,
    "test/corpus/71_int_char_bool_fun.ml": 5,
    "test/corpus/99_printexc.ml": 12,
    "test/gc/exceptions.ml": 1,
    "test/projects/labels/main.ml": 1,
    "test/threads/10_exceptions.ml": 3,
    "test/threads/25_deep_thread_exit.ml": 3,
    "test/threads_smoke/smoke2.ml": 2,
    "test/uncaught/u15_finally.ml": 1,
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
bare = {p: len(re.findall(r"\bFun\b", texts[p])) for p in bin_ml}
check("bare Fun exactly dce 8, main 39, spawn_plan 0",
      bare == {"bin/dce.ml": 8, "bin/main.ml": 39,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Fun"') for p in bin_ml}
check("quoted Fun exactly main 13",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 13,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(re.findall(
        r"\b(Fun\.[A-Za-z_][A-Za-z0-9_']*)",
        texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted entries exactly protect/Finally_raised/id",
      dotted == {"bin/dce.ml": {"Fun.protect": 8},
                 "bin/main.ml": {"Fun.Finally_raised": 12,
                                 "Fun.id": 3,
                                 "Fun.protect": 2}},
      str(dotted))
pairs = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(re.findall(
        r'\(\s*"Fun"\s*,\s*"(\w+)"', texts[p])).items()))
    w = len(re.findall(r'\(\s*"Fun"\s*,\s*_', texts[p]))
    if w:
        c["_"] = w
    if c:
        pairs[p] = dict(sorted(c.items()))
check("quoted entry pairs exactly as censused",
      pairs == {"bin/main.ml": {"_": 1, "const": 1, "flip": 2,
                                "id": 2, "negate": 1,
                                "protect": 2}},
      str(pairs))
zero_hits = collections.Counter()
for pattern in (r"\bopen Fun\b", r"\bFun__"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled Fun spellings",
      not zero_hits, str(dict(zero_hits)))
fun_paths = sorted(
    p for p in tracked if "fun" in p.lower()
    and p != "scripts/ocaml_fun_surface_audit.py")
check("tracked fun-bearing paths exactly as censused",
      fun_paths == sorted(FUN_PATHS), str(fun_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bFun\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Fun mentions exactly as censused",
      non_bin == NON_BIN_FUN, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_fun_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_fun_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
