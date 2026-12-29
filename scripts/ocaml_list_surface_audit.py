#!/usr/bin/env python3
"""Audit: the frontend's own List surface stays known.

The collection audit pins the dotted List. totals
and the iter/length/map/rev/exists/fold_left/
filter/mem/concat_map/sort/filter_map/assoc_opt/
hd/tl/find_opt/sort_uniq entries, with fold_right,
nth, flatten, stable_sort, fast_sort, merge, split,
the seq conversions and take/drop zero; the rest
of the List module surface was unpinned.  Census:
bare List dce 260, main 753, spawn_plan 44 against
dotted totals 257/714/42 -- the surplus is the
quoted unit names (main 20, spawn_plan 2: the
dependency rows, the stdlib member lists and the
ListLabels arrows) plus comment mentions.  The
in-use dotted entries the collection audit does
not name are iteri, for_all, mapi, init, find_map,
assoc, find, iter2, map2, mem_assoc, concat,
combine, fold_left2, filteri, partition, rev_map
and rev_append, exactly as censused per file.
open List is main 1 and Stdlib.List main 5 (the
vendored-unit resolution path); the mangled prefix
is zero in bin, and the vendored stdlib/list.ml
is present.  The lowercase list seam is dce 43,
main 151, spawn_plan 6.  Tracked list-bearing
paths are exactly the vendored unit and the three
corpus probes (16/68/89), and exactly 178 tracked
non-bin .ml files name List, 970 mentions in all
(stdlib/unix.ml heaviest at 111, then the
68_list_stdlib corpus at 47).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted List exactly as censused, per file;
- the unnamed in-use dotted entries exactly as
  censused;
- open/Stdlib.List exactly as censused, mangled
  prefix nowhere in bin;
- vendored stdlib/list.ml present;
- lowercase list seam exactly as censused;
- tracked list-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml List mentions exactly 178
  files / 970 mentions, heaviest as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_list_surface_audit.py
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
LIST_PATHS = [
    "stdlib/list.ml",
    "test/corpus/16_lists.ml",
    "test/corpus/68_list_stdlib.ml",
    "test/corpus/89_cyclic_lists.ml",
]
UNNAMED = {
    "iteri": {"bin/dce.ml": 9, "bin/main.ml": 8},
    "for_all": {"bin/dce.ml": 3, "bin/main.ml": 9,
                "bin/spawn_plan.ml": 2},
    "mapi": {"bin/main.ml": 9, "bin/spawn_plan.ml": 1},
    "init": {"bin/dce.ml": 5, "bin/main.ml": 3},
    "find_map": {"bin/main.ml": 7, "bin/spawn_plan.ml": 1},
    "assoc": {"bin/main.ml": 8},
    "find": {"bin/main.ml": 7},
    "iter2": {"bin/main.ml": 6},
    "map2": {"bin/dce.ml": 1, "bin/main.ml": 4},
    "mem_assoc": {"bin/dce.ml": 1, "bin/main.ml": 3},
    "concat": {"bin/main.ml": 4},
    "combine": {"bin/main.ml": 3},
    "fold_left2": {"bin/main.ml": 3},
    "filteri": {"bin/dce.ml": 1, "bin/main.ml": 1},
    "partition": {"bin/main.ml": 2},
    "rev_map": {"bin/dce.ml": 1},
    "rev_append": {"bin/dce.ml": 1},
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
bare = {p: len(re.findall(r"\bList\b", texts[p])) for p in bin_ml}
check("bare List exactly dce 260, main 753, spawn_plan 44",
      bare == {"bin/dce.ml": 260, "bin/main.ml": 753,
               "bin/spawn_plan.ml": 44}, str(bare))
quoted = {p: texts[p].count('"List"') for p in bin_ml}
check("quoted List exactly main 20, spawn_plan 2",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 20,
                 "bin/spawn_plan.ml": 2}, str(quoted))
unnamed = {}
for entry in UNNAMED:
    hits = {p: len(re.findall(r"\bList\.%s\b" % entry, texts[p]))
            for p in bin_ml}
    unnamed[entry] = {p: n for p, n in hits.items() if n}
check("unnamed in-use dotted entries exactly as censused",
      unnamed == UNNAMED, str(unnamed))
open_hits = {p: len(re.findall(r"\bopen List\b", texts[p]))
             for p in bin_ml}
check("open List exactly main 1",
      open_hits == {"bin/dce.ml": 0, "bin/main.ml": 1,
                    "bin/spawn_plan.ml": 0}, str(open_hits))
stdlib_hits = {p: len(re.findall(r"\bStdlib\.List\b", texts[p]))
               for p in bin_ml}
check("Stdlib.List exactly main 5",
      stdlib_hits == {"bin/dce.ml": 0, "bin/main.ml": 5,
                      "bin/spawn_plan.ml": 0}, str(stdlib_hits))
mangled = {p: len(re.findall(r"\bList__", texts[p])) for p in bin_ml}
check("no mangled List__ spellings",
      not any(mangled.values()), str(mangled))
check("vendored stdlib/list.ml present",
      "stdlib/list.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/list.ml")))
lower = {p: len(re.findall(r"\blist\b", texts[p])) for p in bin_ml}
check("lowercase list exactly dce 43, main 151, spawn_plan 6",
      lower == {"bin/dce.ml": 43, "bin/main.ml": 151,
                "bin/spawn_plan.ml": 6}, str(lower))
list_paths = sorted(
    p for p in tracked if "list" in p.lower()
    and p != "scripts/ocaml_list_surface_audit.py")
check("tracked list-bearing paths exactly as censused",
      list_paths == sorted(LIST_PATHS), str(list_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bList\b", read_text(p)))
        if n:
            non_bin[p] = n
heaviest = sorted(non_bin.items(), key=lambda kv: -kv[1])[:2]
check("non-bin .ml List mentions exactly 178 files / 970",
      len(non_bin) == 178 and sum(non_bin.values()) == 970,
      "%d files / %d" % (len(non_bin), sum(non_bin.values())))
check("heaviest non-bin List mentions as censused",
      heaviest == [("stdlib/unix.ml", 111),
                   ("test/corpus/68_list_stdlib.ml", 47)],
      str(heaviest))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_list_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_list_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
