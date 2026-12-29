#!/usr/bin/env python3
"""Audit: the frontend's own Obj surface stays known.

runtime_surface_audit pins only the Obj. total (19 in
main), Obj.repr/magic/set_field/Ephemeron and the zero
Obj.dup/Obj.with_tag spellings; it does not pin the rest
of the unsafe-representation face (found 2026-12-29).
Bare Obj is main 47 (dce and spawn_plan zero); the full
dotted entry census is Ephemeron 5, repr 4, magic 2,
set_field 2 and add_offset/field/obj/size/tag 1 each
(18 named entries, plus one Obj. at a comment line end
making the runtime total 19), and the quoted unit name
"Obj" is main 10.  The runtime seam is exactly ten
caml_obj_* names one spelling each in main, three
ocaml_obj_* names (tag 5, reachable 3, truncate 3) and
three GC-side predicates (ocaml_gc_is_obj 8,
ocaml_gc_is_nursery_obj 4, ocaml_gc_is_obj_any 3).
Obj is the representation contract every backend (asm,
C, WASM, JS) must agree on -- header/tag layout, field
access, truncation -- so one new Obj entry or seam name
silently widens that contract and would surface only at
integration.  open Obj and the sa_obj_* second namespace
are zero.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Obj and dotted entry counts exactly as censused,
  per file;
- quoted "Obj" unit-name counts exactly as censused;
- the obj seam names exactly as censused, per file;
- open Obj and sa_obj_* spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_obj_surface_audit.py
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

BARE_OBJ = {'bin/main.ml': 47}
ENTRY_OBJ = {'bin/main.ml': {
    'Ephemeron': 5, 'add_offset': 1, 'field': 1, 'magic': 2,
    'obj': 1, 'repr': 4, 'set_field': 2, 'size': 1, 'tag': 1}}
QUOTED = {'"Obj"': {'bin/main.ml': 10}}
SEAM = {'bin/main.ml': {
    'caml_obj_add_offset': 1, 'caml_obj_block': 1,
    'caml_obj_dup': 1, 'caml_obj_raw_field': 1,
    'caml_obj_reachable_words': 1, 'caml_obj_set_raw_field': 1,
    'caml_obj_set_tag': 1, 'caml_obj_tag': 1,
    'caml_obj_truncate': 1, 'caml_obj_with_tag': 1,
    'ocaml_gc_is_nursery_obj': 4, 'ocaml_gc_is_obj': 8,
    'ocaml_gc_is_obj_any': 3, 'ocaml_obj_reachable': 3,
    'ocaml_obj_tag': 5, 'ocaml_obj_truncate': 3}}
ZERO = [
    r"open Obj\b",
    r"\bsa_obj_\w*",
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
got = {p: len(re.findall(r"\bObj\b", texts[p])) for p in bin_ml}
got = {p: n for p, n in got.items() if n}
check("bare Obj counts exactly as censused", got == BARE_OBJ,
      str(got))
entry = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\bObj\.([A-Za-z_][A-Za-z0-9_]*)",
                   texts[p])).items()))
    if c:
        entry[p] = c
check("Obj.<entry> counts exactly as censused",
      entry == ENTRY_OBJ, str(entry))
quoted = {}
for name in QUOTED:
    got = {p: texts[p].count(name) for p in bin_ml}
    quoted[name] = {p: n for p, n in got.items() if n}
check("quoted Obj unit names exactly as censused",
      quoted == QUOTED, str(quoted))
seam = {}
for p in bin_ml:
    c = collections.Counter()
    for name in re.findall(r"\b((?:caml|ocaml|sa)_[a-z0-9_]+)\b",
                           texts[p]):
        if "obj" in name:
            c[name] += 1
    if c:
        seam[p] = dict(sorted(c.items()))
check("obj seam exactly as censused", seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/second-namespace spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_obj_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_obj_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
