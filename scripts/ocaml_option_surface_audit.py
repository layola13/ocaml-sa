#!/usr/bin/env python3
"""Audit: the frontend's own Option surface stays known.

The collection audit pins the dotted Option. totals
and the iter/value/map/get/bind/to_list entries,
with is_none, the seq conversions and equal/compare
zero (found 2026-12-29); the rest of the Option
module surface was unpinned.  Census: bare Option
dce 54, main 143, spawn_plan 7 against dotted
totals 54/138/7 -- the main surplus of five is
exactly the three quoted unit names (the Option
dependency row, the stdlib member list and the
notty dependency row) plus two comment mentions
recording why Option is declared for notty.  The
single-occurrence dotted entries the collection
audit does not name are is_some 1 and join 1 in
main and fold 1 in spawn_plan.  Quoted Option is
main 3 only; open Option, the mangled prefix and
Stdlib.Option are all zero in bin, and the
vendored stdlib/option.ml is present.  The
lowercase option seam is dce 19, main 47,
spawn_plan 9.  Tracked option-bearing paths are
exactly the vendored unit and the seq/option/result
corpus probe, and exactly eleven tracked non-bin
.ml files name Option (that corpus heaviest).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Option exactly as censused, per file;
- the unnamed single dotted entries exactly as
  censused;
- open/mangled/Stdlib.Option appear nowhere in bin;
- vendored stdlib/option.ml present;
- lowercase option seam exactly as censused;
- tracked option-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Option exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_option_surface_audit.py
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
OPTION_PATHS = [
    "stdlib/option.ml",
    "test/corpus/69_seq_option_result.ml",
]
NON_BIN_OPTION = {
    "examples/cli_csv.ml": 2,
    "examples/labels.ml": 1,
    "examples/scanf.ml": 1,
    "libraries/notty/notty.ml": 5,
    "stdlib/unix.ml": 11,
    "test/cli/csv_sum.ml": 2,
    "test/cli/log_filter.ml": 2,
    "test/cli/top_words.ml": 1,
    "test/corpus/69_seq_option_result.ml": 13,
    "test/corpus/70_queue_stack.ml": 4,
    "test/corpus/94_letop.ml": 2,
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
bare = {p: len(re.findall(r"\bOption\b", texts[p])) for p in bin_ml}
check("bare Option exactly dce 54, main 143, spawn_plan 7",
      bare == {"bin/dce.ml": 54, "bin/main.ml": 143,
               "bin/spawn_plan.ml": 7}, str(bare))
quoted = {p: texts[p].count('"Option"') for p in bin_ml}
check("quoted Option exactly main 3",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 3,
                 "bin/spawn_plan.ml": 0}, str(quoted))
singles = {}
for entry in ("is_some", "join", "fold"):
    hits = {p: len(re.findall(r"\bOption\.%s\b" % entry, texts[p]))
            for p in bin_ml}
    singles[entry] = {p: n for p, n in hits.items() if n}
check("unnamed single dotted entries exactly as censused",
      singles == {"is_some": {"bin/main.ml": 1},
                  "join": {"bin/main.ml": 1},
                  "fold": {"bin/spawn_plan.ml": 1}},
      str(singles))
zero_hits = collections.Counter()
for pattern in (r"\bopen Option\b", r"\bOption__",
                r"\bStdlib\.Option\b"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Option spellings",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/option.ml present",
      "stdlib/option.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/option.ml")))
lower = {p: len(re.findall(r"\boption\b", texts[p])) for p in bin_ml}
check("lowercase option exactly dce 19, main 47, spawn_plan 9",
      lower == {"bin/dce.ml": 19, "bin/main.ml": 47,
                "bin/spawn_plan.ml": 9}, str(lower))
option_paths = sorted(
    p for p in tracked if "option" in p.lower()
    and p != "scripts/ocaml_option_surface_audit.py")
check("tracked option-bearing paths exactly as censused",
      option_paths == sorted(OPTION_PATHS), str(option_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bOption\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Option mentions exactly as censused",
      non_bin == NON_BIN_OPTION, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_option_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_option_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
