#!/usr/bin/env python3
"""Audit: the frontend's own string/bytes surface stays known.

The OCaml frontend's String/Bytes/Buffer/Char surface
was unpinned (found 2026-12-28): bin holds exactly
three .ml files, and String appears dce 234, main
382, spawn_plan 14 (length/sub/concat/split_on_char
in the main, unsafe_get dce 62); Bytes appears dce
323, main 25, spawn_plan 0 (unsafe_get/get/
unsafe_set/create in the main, unsafe_to_string and
unsafe_of_string one each in dce and main); Buffer
appears dce 209, main 116, spawn_plan 9
(add_string/add_char/create/contents in the main);
Char appears dce 106, main 19, spawn_plan 2
(code/unsafe_chr/chr). The seq conversions, escaped
forms, String.init/equal, Bytes.to_string (the safe
copy), Buffer.truncate/reset and Char.escaped are
all zero. ocaml_hash pins Hashtbl/Digest, but the
string and bytes surface itself was unpinned: one
casual new unsafe aliasing, seq conversion or
Buffer truncation slipped into bin would quietly
change compile-output determinism and the memory
safety surface, surfacing only at review -- later
still behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 740, bin .ml set exactly the
  known three (index paths, so an untracked scratch
  file cannot pad or trip the counts);
- String/Bytes/Buffer/Char counts exactly as
  censused, per file;
- seq-conversion, escaped, safe-copy and truncation
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_string_surface_audit.py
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
    r"String\.": {"bin/dce.ml": 234, "bin/main.ml": 382,
                  "bin/spawn_plan.ml": 14},
    r"String\.length\b": {"bin/dce.ml": 102, "bin/main.ml": 172,
                          "bin/spawn_plan.ml": 3},
    r"String\.unsafe_get\b": {"bin/dce.ml": 62},
    r"String\.sub\b": {"bin/dce.ml": 35, "bin/main.ml": 94},
    r"String\.concat\b": {"bin/dce.ml": 6, "bin/main.ml": 39,
                          "bin/spawn_plan.ml": 4},
    r"String\.split_on_char\b": {"bin/dce.ml": 5, "bin/main.ml": 15},
    r"String\.contains\b": {"bin/dce.ml": 2, "bin/main.ml": 6,
                            "bin/spawn_plan.ml": 4},
    r"Bytes\.": {"bin/dce.ml": 323, "bin/main.ml": 25},
    r"Bytes\.unsafe_get\b": {"bin/dce.ml": 89},
    r"Bytes\.get\b": {"bin/dce.ml": 45, "bin/main.ml": 1},
    r"Bytes\.length\b": {"bin/dce.ml": 37, "bin/main.ml": 3},
    r"Bytes\.unsafe_set\b": {"bin/dce.ml": 36},
    r"Bytes\.create\b": {"bin/dce.ml": 29, "bin/main.ml": 10},
    r"Bytes\.set\b": {"bin/dce.ml": 22, "bin/main.ml": 2},
    r"Bytes\.unsafe_to_string\b": {"bin/dce.ml": 1, "bin/main.ml": 1},
    r"Bytes\.unsafe_of_string\b": {"bin/dce.ml": 1, "bin/main.ml": 1},
    r"Buffer\.": {"bin/dce.ml": 209, "bin/main.ml": 116,
                  "bin/spawn_plan.ml": 9},
    r"Buffer\.add_string\b": {"bin/dce.ml": 48, "bin/main.ml": 45,
                              "bin/spawn_plan.ml": 4},
    r"Buffer\.add_char\b": {"bin/dce.ml": 48, "bin/main.ml": 17,
                            "bin/spawn_plan.ml": 3},
    r"Buffer\.create\b": {"bin/dce.ml": 24, "bin/main.ml": 21,
                          "bin/spawn_plan.ml": 1},
    r"Buffer\.contents\b": {"bin/dce.ml": 21, "bin/main.ml": 19,
                            "bin/spawn_plan.ml": 1},
    r"Char\.": {"bin/dce.ml": 106, "bin/main.ml": 19,
                "bin/spawn_plan.ml": 2},
    r"Char\.code\b": {"bin/dce.ml": 85, "bin/main.ml": 8,
                      "bin/spawn_plan.ml": 2},
    r"Char\.unsafe_chr\b": {"bin/dce.ml": 14, "bin/main.ml": 1},
    r"Char\.chr\b": {"bin/dce.ml": 7, "bin/main.ml": 8},
}
ZERO = [
    r"String\.init\b", r"String\.of_seq\b", r"String\.to_seq\b",
    r"String\.escaped\b", r"String\.uppercase_ascii\b",
    r"String\.lowercase_ascii\b", r"String\.equal\b",
    r"Bytes\.to_string\b", r"Bytes\.of_seq\b", r"Bytes\.to_seq\b",
    r"Bytes\.escaped\b", r"Bytes\.unsafe_blit\b",
    r"Buffer\.truncate\b", r"Buffer\.reset\b",
    r"Buffer\.add_seq\b", r"Buffer\.add_utf_8_uchar\b",
    r"Char\.escaped\b", r"Char\.lowercase_ascii\b",
    r"Char\.compare\b", r"Char\.equal\b",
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
check("tracked census at least 740", len(tracked) >= 740,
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
check("no seq, escaped, safe-copy or truncation in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_string_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_string_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
