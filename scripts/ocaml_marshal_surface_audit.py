#!/usr/bin/env python3
"""Audit: the frontend's own Marshal surface stays known.

runtime_surface_audit pins the Marshal. total plus
to_string/from_string/to_channel/from_channel/
from_bytes/header_size and the zero digest-checked
unmarshal spellings, and io_surface_audit pins the
input_value/output_value channel seam; neither pinned
the rest of the Marshal face (found 2026-12-29).  Bare
Marshal is dce 21, main 48, spawn_plan 0: the cache and
catalog serialization paths, the vendored-unit rows and
the primitive table.  The full entry set adds data_size
(dce 1, main 1) and to_buffer/to_bytes (main 1 each) to
the runtime-pinned entries.  The only extern flag
spelling is Closures (dce 1, main 4); No_sharing and
Compat_32 are zero, so sharing is never disabled and no
32-bit compat layout is requested.  The runtime seam is
exactly seven marshal names, all in main:
ocaml_marshal_out 5, ocaml_marshal_in 3,
ocaml_sa_marshal_out/in 2 each, caml_marshal_data_size
1, plus the GC-side ocaml_gc_minor_marshal 3 and
ocaml_gc_mark_marshal 2; the value-channel primitives
are exactly caml_output_value, caml_input_value,
caml_output_value_to_bytes, caml_output_value_to_string,
caml_output_value_to_buffer and
caml_input_value_from_bytes, one spelling each
(caml_register_named_value is the callback seam, pinned
by callback_surface_audit).
One new marshal seam name, or a flag the frontend starts
passing, widens what every backend (asm, C, WASM, JS)
must supply and would surface only at integration.
open Marshal is zero and there is no sa_marshal_*
second namespace.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Marshal and Marshal.<entry> counts exactly as
  censused, per file;
- quoted "Marshal" unit-name spelling exactly one, in
  main;
- Closures flag counts exactly as censused;
- the seven-name marshal seam and six caml value
  primitives exactly as censused;
- open Marshal, No_sharing, Compat_32 and sa_marshal_*
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_marshal_surface_audit.py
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

BARE = {'bin/dce.ml': 21, 'bin/main.ml': 48}
ENTRY = {'bin/dce.ml': {'data_size': 1, 'from_bytes': 1,
                        'from_channel': 1, 'from_string': 1,
                        'header_size': 2, 'to_channel': 1,
                        'to_string': 1},
         'bin/main.ml': {'data_size': 1, 'from_bytes': 1,
                         'from_channel': 6, 'from_string': 3,
                         'to_buffer': 1, 'to_bytes': 1,
                         'to_channel': 6, 'to_string': 5}}
CLOSURES = {'bin/dce.ml': 1, 'bin/main.ml': 4}
SEAM = {'caml_marshal_data_size': 1,
        'ocaml_gc_mark_marshal': 2,
        'ocaml_gc_minor_marshal': 3,
        'ocaml_marshal_in': 3,
        'ocaml_marshal_out': 5,
        'ocaml_sa_marshal_in': 2,
        'ocaml_sa_marshal_out': 2}
VALUE_PRIMS = {'caml_input_value': 1,
               'caml_input_value_from_bytes': 1,
               'caml_output_value': 1,
               'caml_output_value_to_buffer': 1,
               'caml_output_value_to_bytes': 1,
               'caml_output_value_to_string': 1}
ZERO = [
    r"open Marshal\b", r"\bNo_sharing\b", r"\bCompat_32\b",
    r"\bsa_marshal_\w*",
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
bare = {p: len(re.findall(r"\bMarshal\b", texts[p])) for p in bin_ml}
bare = {p: n for p, n in bare.items() if n}
check("bare Marshal counts exactly as censused",
      bare == BARE, str(bare))
entry = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\bMarshal\.([a-z_][a-zA-Z0-9_]*)",
                   texts[p])).items()))
    if c:
        entry[p] = c
check("Marshal.<entry> counts exactly as censused",
      entry == ENTRY, str(entry))
quoted = {p: texts[p].count('"Marshal"') for p in bin_ml}
quoted = {p: n for p, n in quoted.items() if n}
check("quoted Marshal unit name exactly one in main",
      quoted == {'bin/main.ml': 1}, str(quoted))
closures = {p: len(re.findall(r"\bClosures\b", texts[p]))
            for p in bin_ml}
closures = {p: n for p, n in closures.items() if n}
check("Closures flag counts exactly as censused",
      closures == CLOSURES, str(closures))
seam = collections.Counter()
for p in bin_ml:
    for name in re.findall(r"\b((?:caml|ocaml|sa)_[a-z0-9_]+)\b",
                           texts[p]):
        if "marshal" in name:
            seam[name] += 1
check("marshal seam exactly the known seven",
      dict(sorted(seam.items())) == SEAM, str(dict(seam)))
prims = collections.Counter()
for p in bin_ml:
    for name in re.findall(r"\b(caml_[a-z0-9_]+)\b", texts[p]):
        if "_value" in name and "named" not in name:
            prims[name] += 1
check("caml value primitives exactly the known six",
      dict(sorted(prims.items())) == VALUE_PRIMS, str(dict(prims)))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/No_sharing/Compat_32/second-namespace spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_marshal_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_marshal_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
