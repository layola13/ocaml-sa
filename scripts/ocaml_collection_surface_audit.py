#!/usr/bin/env python3
"""Audit: the frontend's own collection surface stays known.

The OCaml frontend's List/Array/Option surface was
unpinned (found 2026-12-28): bin holds exactly three
.ml files, and List appears dce 257, main 714,
spawn_plan 42 (iter/length/map/rev in the main, sort
dce 6, main 14, spawn_plan 3, hd/tl partial access
in use); Array appears dce 320, main 77, spawn_plan
9 (make/length in the main, unsafe_get/unsafe_set
zero); Option appears dce 54, main 138, spawn_plan
7 (iter/value/map/get/bind in the main, is_none and
the seq conversions zero). List.fold_right, nth,
flatten, stable_sort/fast_sort, merge, split and the
seq conversions are all zero, as are Array.concat,
stable_sort, make_matrix and Option.equal/compare.
The string/hash audits pin their own surfaces, but
the collection surface itself was unpinned: one
casual new non-tail fold_right, Array.unsafe_set or
sort-stability switch slipped into bin would quietly
change frontend stack depth and compile-output
determinism, surfacing only at review -- later still
behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 740, bin .ml set exactly the
  known three (index paths, so an untracked scratch
  file cannot pad or trip the counts);
- List/Array/Option counts exactly as censused, per
  file;
- non-tail-fold, unsafe-array, seq-conversion and
  sort-stability spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_collection_surface_audit.py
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
    r"\bList\.": {"bin/dce.ml": 257, "bin/main.ml": 714,
                  "bin/spawn_plan.ml": 42},
    r"\bList\.iter\b": {"bin/dce.ml": 90, "bin/main.ml": 137,
                        "bin/spawn_plan.ml": 9},
    r"\bList\.length\b": {"bin/dce.ml": 53, "bin/main.ml": 84,
                          "bin/spawn_plan.ml": 1},
    r"\bList\.map\b": {"bin/dce.ml": 19, "bin/main.ml": 101,
                       "bin/spawn_plan.ml": 4},
    r"\bList\.rev\b": {"bin/dce.ml": 45, "bin/main.ml": 39,
                       "bin/spawn_plan.ml": 3},
    r"\bList\.exists\b": {"bin/dce.ml": 1, "bin/main.ml": 44,
                          "bin/spawn_plan.ml": 8},
    r"\bList\.fold_left\b": {"bin/dce.ml": 6, "bin/main.ml": 44},
    r"\bList\.filter\b": {"bin/dce.ml": 5, "bin/main.ml": 43,
                          "bin/spawn_plan.ml": 1},
    r"\bList\.mem\b": {"bin/dce.ml": 3, "bin/main.ml": 34,
                       "bin/spawn_plan.ml": 3},
    r"\bList\.concat_map\b": {"bin/main.ml": 30},
    r"\bList\.sort\b": {"bin/dce.ml": 6, "bin/main.ml": 14,
                        "bin/spawn_plan.ml": 3},
    r"\bList\.filter_map\b": {"bin/dce.ml": 3, "bin/main.ml": 16,
                              "bin/spawn_plan.ml": 3},
    r"\bList\.assoc_opt\b": {"bin/dce.ml": 1, "bin/main.ml": 21},
    r"\bList\.hd\b": {"bin/dce.ml": 2, "bin/main.ml": 14,
                      "bin/spawn_plan.ml": 2},
    r"\bList\.tl\b": {"bin/dce.ml": 1, "bin/main.ml": 4},
    r"\bList\.find_opt\b": {"bin/main.ml": 10,
                            "bin/spawn_plan.ml": 1},
    r"\bList\.sort_uniq\b": {"bin/main.ml": 2},
    r"\bArray\.": {"bin/dce.ml": 320, "bin/main.ml": 77,
                   "bin/spawn_plan.ml": 9},
    r"\bArray\.make\b": {"bin/dce.ml": 84, "bin/main.ml": 27,
                         "bin/spawn_plan.ml": 2},
    r"\bArray\.length\b": {"bin/dce.ml": 95, "bin/main.ml": 18},
    r"\bArray\.iteri\b": {"bin/dce.ml": 28},
    r"\bArray\.of_list\b": {"bin/dce.ml": 21, "bin/main.ml": 3,
                            "bin/spawn_plan.ml": 1},
    r"\bArray\.iter\b": {"bin/dce.ml": 19, "bin/main.ml": 3},
    r"\bArray\.map\b": {"bin/dce.ml": 18, "bin/spawn_plan.ml": 2},
    r"\bArray\.blit\b": {"bin/dce.ml": 9, "bin/main.ml": 5},
    r"\bArray\.to_list\b": {"bin/dce.ml": 4, "bin/main.ml": 8,
                            "bin/spawn_plan.ml": 2},
    r"\bArray\.fill\b": {"bin/dce.ml": 8, "bin/main.ml": 4},
    r"\bArray\.fold_left\b": {"bin/dce.ml": 12},
    r"\bArray\.init\b": {"bin/dce.ml": 6, "bin/main.ml": 2},
    r"\bArray\.sort\b": {"bin/dce.ml": 3},
    r"\bOption\.": {"bin/dce.ml": 54, "bin/main.ml": 138,
                    "bin/spawn_plan.ml": 7},
    r"\bOption\.iter\b": {"bin/dce.ml": 10, "bin/main.ml": 37,
                          "bin/spawn_plan.ml": 2},
    r"\bOption\.value\b": {"bin/dce.ml": 10, "bin/main.ml": 37},
    r"\bOption\.map\b": {"bin/dce.ml": 11, "bin/main.ml": 23,
                         "bin/spawn_plan.ml": 3},
    r"\bOption\.get\b": {"bin/dce.ml": 17, "bin/main.ml": 14},
    r"\bOption\.bind\b": {"bin/dce.ml": 6, "bin/main.ml": 16},
    r"\bOption\.to_list\b": {"bin/main.ml": 9,
                             "bin/spawn_plan.ml": 1},
}
ZERO = [
    r"\bList\.fold_right\b", r"\bList\.nth\b",
    r"\bList\.flatten\b", r"\bList\.stable_sort\b",
    r"\bList\.fast_sort\b", r"\bList\.merge\b",
    r"\bList\.split\b", r"\bList\.to_seq\b",
    r"\bList\.of_seq\b", r"\bList\.take\b",
    r"\bList\.drop\b", r"\bArray\.unsafe_get\b",
    r"\bArray\.unsafe_set\b", r"\bArray\.set\b",
    r"\bArray\.concat\b", r"\bArray\.stable_sort\b",
    r"\bArray\.to_seq\b", r"\bArray\.of_seq\b",
    r"\bArray\.make_matrix\b", r"\bOption\.is_none\b",
    r"\bOption\.to_seq\b", r"\bOption\.of_seq\b",
    r"\bOption\.equal\b", r"\bOption\.compare\b",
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
check("no non-tail fold, unsafe array or seq in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_collection_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_collection_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
