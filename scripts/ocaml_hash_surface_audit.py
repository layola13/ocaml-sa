#!/usr/bin/env python3
"""Audit: the frontend's own hash/digest surface stays known.

The OCaml frontend's Hashtbl/Digest surface was
unpinned (found 2026-12-28): bin holds exactly three
.ml files, and Hashtbl appears dce 128, main 400,
spawn_plan 3 (find_opt/create/replace/mem/add/find
in the main, iter/fold dce 4 and main 18, hash main
1, Make main 2); Digest appears dce 35, main 19
(to_hex/string/substring/bytes/file/from_hex).
Hashtbl.randomize, the seeded hash family,
filter_map_inplace, the seq conversions, find_all,
copy/reset/stats and Digest.channel/output/input
are all zero. ocaml_runtime pins Random.int's table
row and the self_init/init zero set, but Hashtbl
and Digest themselves were unpinned: one casual
Hashtbl.randomize, seeded hash or new dependence
on hash-table iteration order slipped into bin
would quietly change compile-output
reproducibility, surfacing only at review -- later
still behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 739, bin .ml set exactly the
  known three (index paths, so an untracked scratch
  file cannot pad or trip the counts);
- Hashtbl/Digest counts exactly as censused, per file;
- randomize, seeded-hash, seq-conversion, copy/reset
  and Digest channel spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_hash_surface_audit.py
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
    r"Hashtbl\.": {"bin/dce.ml": 128, "bin/main.ml": 400,
                   "bin/spawn_plan.ml": 3},
    r"Hashtbl\.find_opt\b": {"bin/dce.ml": 43, "bin/main.ml": 81},
    r"Hashtbl\.create\b": {"bin/dce.ml": 30, "bin/main.ml": 75,
                           "bin/spawn_plan.ml": 1},
    r"Hashtbl\.replace\b": {"bin/dce.ml": 28, "bin/main.ml": 73},
    r"Hashtbl\.mem\b": {"bin/dce.ml": 6, "bin/main.ml": 59,
                        "bin/spawn_plan.ml": 1},
    r"Hashtbl\.add\b": {"bin/dce.ml": 9, "bin/main.ml": 27,
                        "bin/spawn_plan.ml": 1},
    r"Hashtbl\.find\b": {"bin/dce.ml": 8, "bin/main.ml": 23},
    r"Hashtbl\.iter\b": {"bin/dce.ml": 2, "bin/main.ml": 9},
    r"Hashtbl\.fold\b": {"bin/dce.ml": 2, "bin/main.ml": 9},
    r"Hashtbl\.length\b": {"bin/main.ml": 8},
    r"Hashtbl\.remove\b": {"bin/main.ml": 7},
    r"Hashtbl\.clear\b": {"bin/main.ml": 6},
    r"Hashtbl\.hash\b": {"bin/main.ml": 1},
    r"Hashtbl\.Make\b": {"bin/main.ml": 2},
    r"Digest\.": {"bin/dce.ml": 35, "bin/main.ml": 19},
    r"Digest\.to_hex\b": {"bin/dce.ml": 13, "bin/main.ml": 7},
    r"Digest\.string\b": {"bin/dce.ml": 11, "bin/main.ml": 6},
    r"Digest\.substring\b": {"bin/dce.ml": 4, "bin/main.ml": 2},
    r"Digest\.bytes\b": {"bin/dce.ml": 3},
    r"Digest\.file\b": {"bin/dce.ml": 2, "bin/main.ml": 3},
    r"Digest\.from_hex\b": {"bin/dce.ml": 2, "bin/main.ml": 1},
}
ZERO = [
    r"Hashtbl\.randomize\b", r"Hashtbl\.seeded_hash\b",
    r"Hashtbl\.seeded_hash_param\b", r"Hashtbl\.hash_param\b",
    r"Hashtbl\.filter_map_inplace\b", r"Hashtbl\.find_all\b",
    r"Hashtbl\.to_seq\b", r"Hashtbl\.of_seq\b",
    r"Hashtbl\.add_seq\b", r"Hashtbl\.replace_seq\b",
    r"Hashtbl\.copy\b", r"Hashtbl\.reset\b",
    r"Hashtbl\.stats\b", r"Hashtbl\.rebuild\b",
    r"Digest\.channel\b", r"Digest\.output\b",
    r"Digest\.input\b", r"Digest\.compare\b",
    r"Digest\.equal\b",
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
check("tracked census at least 739", len(tracked) >= 739,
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
check("no randomize, seeded-hash, seq or Digest-channel in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_hash_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_hash_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
