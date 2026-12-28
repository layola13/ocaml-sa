#!/usr/bin/env python3
"""Audit: the frontend's own lexing/character surface stays known.

The OCaml frontend's lexing and character surface was
unpinned (found 2026-12-28): bin holds exactly three
.ml files, and the spelling census (strings, comments
and emitted runtime names included, as in the sibling
surface audits) has Lexing 37, Char 143, Uchar 13,
Stream 3. Parsing and Genlex are zero. The string
audit pins String/Bytes/Buffer and the source audit
pins the source surface, but the Lexing position and
Char/Uchar conversion spellings themselves were
unpinned: one new Lexing.from_channel or
Char.unsafe_chr slipped into bin would quietly change
position accounting or out-of-range character
semantics, surfacing only at review.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 746, bin .ml set exactly the
  known three;
- lexing/character counts exactly as censused, per
  file;
- Parsing/Genlex/Lexing.from_function/Char.lowercase_ascii
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_lexing_surface_audit.py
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

EXACT = {
    r"\bLexing\b": {'bin/main.ml': 29, 'bin/spawn_plan.ml': 8},
    r"\bLexing\.pos_fname\b": {'bin/main.ml': 8,
                               'bin/spawn_plan.ml': 2},
    r"\bLexing\.pos_lnum\b": {'bin/main.ml': 5,
                              'bin/spawn_plan.ml': 2},
    r"\bLexing\.pos_cnum\b": {'bin/main.ml': 7,
                              'bin/spawn_plan.ml': 2},
    r"\bLexing\.pos_bol\b": {'bin/main.ml': 5,
                             'bin/spawn_plan.ml': 2},
    r"\bLexing\.from_string\b": {'bin/main.ml': 2},
    r"\bLexing\.from_channel\b": {'bin/main.ml': 2},
    r"\bChar\b": {'bin/dce.ml': 106, 'bin/main.ml': 35,
                  'bin/spawn_plan.ml': 2},
    r"\bChar\.code\b": {'bin/dce.ml': 85, 'bin/main.ml': 8,
                        'bin/spawn_plan.ml': 2},
    r"\bChar\.chr\b": {'bin/dce.ml': 7, 'bin/main.ml': 8},
    r"\bChar\.unsafe_chr\b": {'bin/dce.ml': 14, 'bin/main.ml': 1},
    r"\bChar\.uppercase_ascii\b": {'bin/main.ml': 1},
    r"\bUchar\b": {'bin/main.ml': 13},
    r"\bUchar\.of_int\b": {'bin/main.ml': 1},
    r"\bStream\b": {'bin/main.ml': 3},
}
ZERO = [r"\bParsing\b", r"\bGenlex\b",
        r"\bLexing\.from_function\b",
        r"\bChar\.lowercase_ascii\b"]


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
check("tracked census at least 746", len(tracked) >= 746,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no Parsing/Genlex/Lexing.from_function/"
      "Char.lowercase_ascii in bin", not zero_hits,
      str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_lexing_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_lexing_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
