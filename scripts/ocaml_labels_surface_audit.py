#!/usr/bin/env python3
"""Audit: the frontend's own Labels surface stays known.

No audit mentions the Labels face at all (found
2026-12-29): the frontend never links a Labels unit,
it aliases them back to the plain units through
several hand-kept mapping tables in bin/main.ml, and
that aliasing was unpinned.  The capitalized
*Labels census is main-only except UnixLabels:
StdLabels 3, ArrayLabels 9, ListLabels 9,
StringLabels 12, BytesLabels 8 and UnixLabels 8 in
main, UnixLabels 3 in spawn_plan, dce zero; almost
all of them are quoted unit names (StdLabels 2,
ArrayLabels 9, ListLabels 7, StringLabels 10,
BytesLabels 8, UnixLabels 6 in main, UnixLabels 1
in spawn_plan), the only dotted entry spelling is
StringLabels.map once in a comment, and the alias
arrows read "ListLabels" -> "List" 7,
"StringLabels" -> "String" 8, "BytesLabels" ->
"Bytes" 8, "ArrayLabels" -> "Array" 8 and
"UnixLabels" -> "Unix" 2.  The StdLabels path is
spelled two ways once each (the list pattern and
the cons pattern), the suffix is built with
^ "Labels" twice, the bare word Labels appears 6
times in main (comments plus those two suffix
strings), open StdLabels appears once in a comment,
and the lowercase labels seam is the bare word
labels (dce 8, main 18) plus interval_labels 7
in main.  MoreLabels, a Labels__ mangled
prefix and sa_*/caml_*/ocaml_* labels second
namespaces are zero.  One mapping table drifting
from the others would silently change how a user
program that opens StdLabels or UnixLabels
resolves, surfacing only at review -- later still
behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- capitalized *Labels census exactly as censused,
  per file (a new *Labels word trips this);
- quoted Labels unit names exactly as censused;
- dotted *Labels.<entry> spellings exactly as
  censused;
- alias-arrow mapping counts exactly as censused;
- StdLabels path spellings, suffix construction,
  bare Labels and open StdLabels counts exactly as
  censused;
- lowercase labels seam exactly as censused;
- MoreLabels, Labels__ and second-namespace
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_labels_surface_audit.py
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

BARE = {
    'bin/main.ml': {
        'ArrayLabels': 9, 'BytesLabels': 8, 'ListLabels': 9,
        'StdLabels': 3, 'StringLabels': 12, 'UnixLabels': 8},
    'bin/spawn_plan.ml': {'UnixLabels': 3}}
QUOTED = {
    '"StdLabels"': {'bin/main.ml': 2},
    '"ArrayLabels"': {'bin/main.ml': 9},
    '"ListLabels"': {'bin/main.ml': 7},
    '"StringLabels"': {'bin/main.ml': 10},
    '"BytesLabels"': {'bin/main.ml': 8},
    '"UnixLabels"': {'bin/main.ml': 6, 'bin/spawn_plan.ml': 1},
    '"Labels"': {'bin/main.ml': 2}}
DOTTED = {'bin/main.ml': {'StringLabels.map': 1}}
ARROWS = {
    '"ListLabels" -> "List"': {'bin/main.ml': 7},
    '"StringLabels" -> "String"': {'bin/main.ml': 8},
    '"BytesLabels" -> "Bytes"': {'bin/main.ml': 8},
    '"ArrayLabels" -> "Array"': {'bin/main.ml': 8},
    '"UnixLabels" -> "Unix"': {'bin/main.ml': 2}}
SPELLINGS = {
    r'Stdlib"; "StdLabels"': {'bin/main.ml': 1},
    r'"Stdlib" :: "StdLabels"': {'bin/main.ml': 1},
    r'\^ "Labels"': {'bin/main.ml': 2},
    r'\bLabels\b': {'bin/main.ml': 6},
    r'\bopen StdLabels\b': {'bin/main.ml': 1}}
SEAM = {'bin/dce.ml': {'labels': 8},
        'bin/main.ml': {'interval_labels': 7, 'labels': 18}}
ZERO = [
    r"\bMoreLabels\b",
    r"\bLabels__",
    r"\b(?:sa|caml|ocaml)_\w*labels\w*",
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
bare = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b[A-Z][A-Za-z0-9_]*Labels\b",
                   texts[p])).items()))
    if c:
        bare[p] = c
check("capitalized *Labels census exactly as censused",
      bare == BARE, str(bare))
quoted = {}
for name in QUOTED:
    got = {p: texts[p].count(name) for p in bin_ml}
    quoted[name] = {p: n for p, n in got.items() if n}
check("quoted Labels unit names exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b([A-Z][A-Za-z0-9_]*Labels\."
                   r"[A-Za-z_][A-Za-z0-9_]*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted *Labels.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
arrows = {}
for name in ARROWS:
    got = {p: texts[p].count(name) for p in bin_ml}
    arrows[name] = {p: n for p, n in got.items() if n}
check("alias-arrow mapping counts exactly as censused",
      arrows == ARROWS, str(arrows))
spellings = {}
for pattern in SPELLINGS:
    got = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    spellings[pattern] = {p: n for p, n in got.items() if n}
check("StdLabels path/suffix/bare/open spellings exact",
      spellings == SPELLINGS, str(spellings))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "labels" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase labels seam exactly as censused",
      seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no MoreLabels/Labels__/second-namespace spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_labels_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_labels_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
