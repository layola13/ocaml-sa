#!/usr/bin/env python3
"""Audit: the frontend's own Weak/Ephemeron surface stays known.

runtime_surface_audit pins only Obj.Ephemeron 5,
Weak.create 1 and the zero Weak.set/Weak.get spellings,
and wasm_mem_v2_audit pins the ephemeron bound at any
heap cap; neither pinned the rest of the weak-reference
face (found 2026-12-29).  The frontend itself never calls
Weak or Ephemeron: bare Weak is main 7 and bare
Ephemeron is main 11 (dce and spawn_plan zero), all in
comments, the vendored-unit dependency rows and the
primitive-table probe row; the only dotted entries are
Weak.Make 1 and Weak.create 1, both in comments/probe
strings, and the quoted unit names are "Weak" 1 and
"Ephemeron" 2.  The runtime seam is exactly five
caml_weak_* names and fourteen caml_ephe_* names, one
spelling each in main, six ocaml_ephe_* names
(get 8, set 7, create 4, blit 4, copy 2, some 2) plus
ocaml_ephe_set once in dce, and four GC-side names
(ocaml_gc_ephe_dirty 4, ocaml_gc_ephe_fixpoint 3,
ocaml_gc_ephe_clean 2, ocaml_gc_minor_ephe 2).
One new weak/ephemeron seam name widens what every
backend (asm, C, WASM, JS) must supply and would surface
only at integration, and the ephemeron table is exactly
the reservation the WASM memory work is shrinking, so a
silent new entry point would re-widen it.
open Weak, open Ephemeron and the sa_weak_*/sa_ephe_*
second namespace are zero.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Weak/Ephemeron and dotted entry counts exactly
  as censused, per file;
- quoted "Weak"/"Ephemeron" unit-name counts exactly
  as censused;
- the weak/ephemeron seam names exactly as censused,
  per file;
- open Weak, open Ephemeron and sa_weak_*/sa_ephe_*
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_weak_ephemeron_surface_audit.py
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

BARE_WEAK = {'bin/main.ml': 7}
BARE_EPHEMERON = {'bin/main.ml': 11}
ENTRY_WEAK = {'bin/main.ml': {'Make': 1, 'create': 1}}
ENTRY_EPHEMERON = {}
QUOTED = {'"Weak"': {'bin/main.ml': 1},
          '"Ephemeron"': {'bin/main.ml': 2}}
SEAM = {'bin/dce.ml': {'ocaml_ephe_set': 1},
        'bin/main.ml': {
            'caml_ephe_blit_data': 1, 'caml_ephe_blit_key': 1,
            'caml_ephe_check_data': 1, 'caml_ephe_check_key': 1,
            'caml_ephe_create': 1, 'caml_ephe_get_data': 1,
            'caml_ephe_get_data_copy': 1, 'caml_ephe_get_key': 1,
            'caml_ephe_get_key_copy': 1, 'caml_ephe_none': 1,
            'caml_ephe_set_data': 1, 'caml_ephe_set_key': 1,
            'caml_ephe_unset_data': 1, 'caml_ephe_unset_key': 1,
            'caml_weak_blit': 1, 'caml_weak_check': 1,
            'caml_weak_create': 1, 'caml_weak_get': 1,
            'caml_weak_get_copy': 1,
            'ocaml_ephe_blit': 4, 'ocaml_ephe_copy': 2,
            'ocaml_ephe_create': 4, 'ocaml_ephe_get': 8,
            'ocaml_ephe_set': 7, 'ocaml_ephe_some': 2,
            'ocaml_gc_ephe_clean': 2, 'ocaml_gc_ephe_dirty': 4,
            'ocaml_gc_ephe_fixpoint': 3, 'ocaml_gc_minor_ephe': 2}}
ZERO = [
    r"open Weak\b", r"open Ephemeron\b",
    r"\bsa_weak_\w*", r"\bsa_ephe_\w*",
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
for label, pattern, want in (
        ("bare Weak counts exactly as censused",
         r"\bWeak\b", BARE_WEAK),
        ("bare Ephemeron counts exactly as censused",
         r"\bEphemeron\b", BARE_EPHEMERON)):
    got = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    got = {p: n for p, n in got.items() if n}
    check(label, got == want, str(got))
for label, mod, want in (
        ("Weak.<entry> counts exactly as censused",
         "Weak", ENTRY_WEAK),
        ("Ephemeron.<entry> counts exactly as censused",
         "Ephemeron", ENTRY_EPHEMERON)):
    entry = {}
    for p in bin_ml:
        c = dict(sorted(collections.Counter(
            re.findall(r"\b" + mod + r"\.([A-Za-z_][A-Za-z0-9_]*)",
                       texts[p])).items()))
        if c:
            entry[p] = c
    check(label, entry == want, str(entry))
quoted = {}
for name in QUOTED:
    got = {p: texts[p].count(name) for p in bin_ml}
    quoted[name] = {p: n for p, n in got.items() if n}
check("quoted Weak/Ephemeron unit names exactly as censused",
      quoted == QUOTED, str(quoted))
seam = {}
for p in bin_ml:
    c = collections.Counter()
    for name in re.findall(r"\b((?:caml|ocaml|sa)_[a-z0-9_]+)\b",
                           texts[p]):
        if "weak" in name or "ephe" in name:
            c[name] += 1
    if c:
        seam[p] = dict(sorted(c.items()))
check("weak/ephemeron seam exactly as censused",
      seam == SEAM, str(seam))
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
      "scripts/ocaml_weak_ephemeron_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_weak_ephemeron_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
