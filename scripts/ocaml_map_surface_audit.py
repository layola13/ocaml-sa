#!/usr/bin/env python3
"""Audit: the frontend's own Map surface stays known.

The container audit pins bare Map 1 in main and the
Map.empty/add/remove/find/find_opt/mem/iter/fold/
map/mapi/filter/partition/split/merge/union/
bindings/cardinal/choose/min_binding/max_binding/
to_seq/of_seq/Make dotted spellings at zero.  The
rest of the Map module surface was unpinned
(found 2026-12-29).  Census: bare Map is main 1,
dce and spawn_plan zero; the one is exactly the
quoted unit name in the dependency table ("Map"
depends on Seq), with no dotted spelling, no
comment residual and no plain code call: the
frontend never drives a Map itself, unlike the
Queue worklist.  open Map, the mangled prefix and
Stdlib.Map are zero, as are the Make/OrderedType/
S/t/is_empty/singleton/update/find_first/
find_last/mem-adjacent and remaining entry
spellings listed below: ordered-map algebra stays
inside the vendored module.  There is a vendored
stdlib/map.ml (536 lines).  The lowercase map
seam is dce 48, main 139, spawn_plan 9 (the
ordinary List.map verb and field names, no module
seam).  Tracked paths carrying map as a whole
token are exactly stdlib/map.ml,
test/corpus/63_functor_map.ml,
test/corpus/75_map_set.ml, test/neg/n15_array_map.ml
and test/neg/n5_map.ml (this audit aside), and
exactly 7 tracked non-bin .ml files name Map, 18
mentions in all (stdlib/map.ml 5, 75_map_set 4).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Map exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly empty;
- open/mangled/Stdlib.Map and the unused dotted
  entries appear nowhere in bin;
- vendored stdlib/map.ml present;
- lowercase map seam exactly as censused;
- tracked map-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Map exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_map_surface_audit.py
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
NON_BIN_MAP = {'examples/maps_sets.ml': 3,
 'stdlib/map.ml': 5, 'test/cli/top_words.ml': 1,
 'test/corpus/63_functor_map.ml': 2,
 'test/corpus/75_map_set.ml': 4,
 'test/gc/tables.ml': 2, 'test/marshal/prog.ml': 1}
ZERO = [
    r"\bMap__", r"\bStdlib\.Map\b",
    r"\bMap\.Make\b", r"\bMap\.OrderedType\b",
    r"\bMap\.S\b", r"\bMap\.t\b",
    r"\bMap\.empty\b", r"\bMap\.is_empty\b",
    r"\bMap\.singleton\b", r"\bMap\.add\b",
    r"\bMap\.update\b", r"\bMap\.remove\b",
    r"\bMap\.find\b", r"\bMap\.find_opt\b",
    r"\bMap\.find_first\b", r"\bMap\.find_first_opt\b",
    r"\bMap\.find_last\b", r"\bMap\.find_last_opt\b",
    r"\bMap\.mem\b", r"\bMap\.iter\b",
    r"\bMap\.map\b", r"\bMap\.mapi\b",
    r"\bMap\.filter\b", r"\bMap\.filter_map\b",
    r"\bMap\.partition\b", r"\bMap\.split\b",
    r"\bMap\.merge\b", r"\bMap\.union\b",
    r"\bMap\.cardinal\b", r"\bMap\.bindings\b",
    r"\bMap\.min_binding\b", r"\bMap\.min_binding_opt\b",
    r"\bMap\.max_binding\b", r"\bMap\.max_binding_opt\b",
    r"\bMap\.choose\b", r"\bMap\.choose_opt\b",
    r"\bMap\.to_seq\b", r"\bMap\.to_rev_seq\b",
    r"\bMap\.to_seq_from\b", r"\bMap\.of_seq\b",
    r"\bMap\.add_seq\b", r"\bMap\.of_list\b",
    r"\bMap\.to_list\b", r"\bMap\.equal\b",
    r"\bMap\.compare\b", r"\bMap\.for_all\b",
    r"\bMap\.exists\b", r"\bMap\.fold\b",
]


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
bare = {p: len(re.findall(r"\bMap\b", texts[p]))
        for p in bin_ml}
check("bare Map exactly dce 0, main 1, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 1,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Map"') for p in bin_ml}
check("quoted Map exactly main 1",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bMap\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly nowhere",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 0,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Map\b", texts[p]))
         for p in bin_ml}
check("open Map exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bMap\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Map entries exactly empty",
      entries == {"bin/dce.ml": {}, "bin/main.ml": {},
                  "bin/spawn_plan.ml": {}}, str(entries))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Map/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/map.ml present",
      "stdlib/map.ml" in tracked)
lower = {p: len(re.findall(r"\bmap\b", texts[p]))
         for p in bin_ml}
check("lowercase map exactly dce 48, main 139, spawn_plan 9",
      lower == {"bin/dce.ml": 48, "bin/main.ml": 139,
                "bin/spawn_plan.ml": 9}, str(lower))
map_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])map(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_map_surface_audit.py")
check("tracked map-token paths exactly as censused",
      map_paths == ["stdlib/map.ml",
                    "test/corpus/63_functor_map.ml",
                    "test/corpus/75_map_set.ml",
                    "test/neg/n15_array_map.ml",
                    "test/neg/n5_map.ml"],
      str(map_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bMap\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Map mentions exactly as censused",
      non_bin == NON_BIN_MAP, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_map_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_map_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
