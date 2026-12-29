#!/usr/bin/env python3
"""Audit: the frontend's own Seq surface stays known.

The lazy audit pins bare Seq 15 in main, Seq.map 1 and
Seq.of_list nowhere (found 2026-12-29), but the rest
of the Seq surface was unpinned.  The census: all 15
bare spellings are in main -- 14 quoted unit names in
the stdlib dependency table (Seq depends on
CamlinternalAtomic; List, Option, Result, Queue,
Stack, Bytes, String, Array, Buffer, Map, Set,
Hashtbl and Ephemeron depend on Seq) plus the one
dotted entry Seq.map in a probe-name list; dce and
spawn_plan are zero.  The full dotted set is just
Seq.map: no Seq.empty, Seq.cons, Seq.unfold or any
other entry is named by the frontend's own source,
so vendored stdlib/seq.ml is the only implementation
and the frontend never calls it directly.  There is
no open Seq and no Seq__ mangled prefix.  The
lowercase seam is word-shape only: seq/seq_len in
the terminal-restore extern, %sequand/%sequor
primitive spellings, and sequence/sequential/
consequences/sequences in comments -- no caml_seq,
ocaml_seq or sa_seq runtime name.  Tracked paths
containing seq are exactly the vendored unit and
corpus probe 69.  Drift here -- a dependency-table
row dropped, a direct Seq entry slipped into bin, a
second seq runtime seam -- would quietly change what
lazy sequences user code can name, surfacing only at
review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Seq, quoted unit name and dotted Seq.<entry>
  spellings exactly as censused, per file;
- lowercase seq seam exactly as censused;
- open Seq and Seq__ spellings appear nowhere in
  bin;
- tracked seq paths exactly the vendored unit and
  the corpus probe (this audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_seq_surface_audit.py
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

BARE = {"bin/main.ml": 15}
QUOTED = {"bin/main.ml": 14}
DOTTED = {"bin/main.ml": {"Seq.map": 1}}
SEAM = {
    "bin/dce.ml": {"sequences": 1},
    "bin/main.ml": {
        "consequences": 1,
        "seq": 4,
        "seq_len": 1,
        "sequand": 1,
        "sequence": 11,
        "sequential": 4,
        "sequor": 1,
    },
}
ZERO = [
    r"\bopen Seq\b",
    r"\bSeq__",
]
SEQ_PATHS = ["stdlib/seq.ml",
             "test/corpus/69_seq_option_result.ml"]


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
bare = {}
for p in bin_ml:
    n = len(re.findall(r"\bSeq\b", texts[p]))
    if n:
        bare[p] = n
check("bare Seq exactly as censused", bare == BARE, str(bare))
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Seq"')
    if n:
        quoted[p] = n
check("quoted Seq unit name exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Seq\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Seq.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "seq" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase seq seam exactly as censused",
      seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Seq/Seq__ spellings",
      not zero_hits, str(dict(zero_hits)))
seq_paths = sorted(p for p in tracked
                   if "seq" in p.lower()
                   and p != "scripts/ocaml_seq_surface_audit.py")
check("tracked seq paths exactly as censused",
      seq_paths == SEQ_PATHS, str(seq_paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_seq_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_seq_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
