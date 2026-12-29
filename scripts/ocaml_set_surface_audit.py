#!/usr/bin/env python3
"""Audit: the frontend's own Set surface stays known.

The container audit pins the frontend Set dotted
entries (String.Set mem/elements/cardinal and one
Set.of_list comment) and bare Set 8 in main.  The
rest of the Set module surface was unpinned
(found 2026-12-29).  Census: bare Set is main 8,
dce and spawn_plan zero; the 8 are exactly
Misc.Stdlib.String.Set 5 (elements 2, cardinal 2,
mem 1, all on Env.used_persistent), quoted unit
name 1 in the dependency table ("Set" depends on
Seq and List), and comment 2 (the Set.of_list
dependency note).  The frontend never calls Set
directly: the only dotted spelling not reached
through String.Set is the commented Set.of_list.
open Set, the mangled prefix and Stdlib.Set are
zero, as are the Make/OrderedType/S/empty/
singleton/add/remove/union/inter/diff/subset/
equal/compare/iter/fold/for_all/exists/filter/
partition/find/find_opt/find_first/to_seq/of_seq
dotted spellings: set algebra stays inside the
vendored module and the compiler's own String.Set,
never a frontend data structure.  There is a
vendored stdlib/set.ml (620 lines).  The
lowercase set seam is main 143, dce 47,
spawn_plan 2 (ordinary verb and field names, no
module seam).  Tracked paths carrying set as a
whole token are exactly stdlib/set.ml and
test/corpus/75_map_set.ml (this audit aside), and
exactly 5 tracked non-bin .ml files name Set, 20
mentions in all (stdlib/arg.ml 7, set.ml and
75_map_set 5 each).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Set exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly as censused, the
  String.Set reach exact;
- open/mangled/Stdlib.Set and the unused dotted
  entries appear nowhere in bin;
- vendored stdlib/set.ml present;
- lowercase set seam exactly as censused;
- tracked set-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Set exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_set_surface_audit.py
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
NON_BIN_SET = {'examples/maps_sets.ml': 2,
 'stdlib/arg.ml': 7, 'stdlib/set.ml': 5,
 'test/corpus/63_functor_map.ml': 1,
 'test/corpus/75_map_set.ml': 5}
ZERO = [
    r"\bSet__", r"\bStdlib\.Set\b",
    r"\bSet\.Make\b", r"\bSet\.OrderedType\b",
    r"\bSet\.S\b", r"\bSet\.empty\b",
    r"\bSet\.singleton\b", r"\bSet\.add\b",
    r"\bSet\.remove\b", r"\bSet\.union\b",
    r"\bSet\.inter\b", r"\bSet\.diff\b",
    r"\bSet\.subset\b", r"\bSet\.equal\b",
    r"\bSet\.compare\b", r"\bSet\.iter\b",
    r"\bSet\.fold\b", r"\bSet\.for_all\b",
    r"\bSet\.exists\b", r"\bSet\.filter\b",
    r"\bSet\.partition\b", r"\bSet\.find\b",
    r"\bSet\.find_opt\b", r"\bSet\.find_first\b",
    r"\bSet\.to_seq\b", r"\bSet\.of_seq\b",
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
bare = {p: len(re.findall(r"\bSet\b", texts[p]))
        for p in bin_ml}
check("bare Set exactly dce 0, main 8, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 8,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Set"') for p in bin_ml}
check("quoted Set exactly main 1",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                 "bin/spawn_plan.ml": 0}, str(quoted))
string_set = {p: len(re.findall(r"\bString\.Set\b", texts[p]))
              for p in bin_ml}
check("String.Set reach exactly main 5",
      string_set == {"bin/dce.ml": 0, "bin/main.ml": 5,
                     "bin/spawn_plan.ml": 0}, str(string_set))
dotted_total = {p: len(re.findall(r"\bSet\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 1",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Set\b", texts[p]))
         for p in bin_ml}
check("open Set exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bSet\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Set entries exactly as censused",
      entries == {
          "bin/dce.ml": {},
          "bin/main.ml": {"cardinal": 2, "elements": 2,
                          "mem": 1, "of_list": 1},
          "bin/spawn_plan.ml": {}}, str(entries))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Set/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/set.ml present",
      "stdlib/set.ml" in tracked)
lower = {p: len(re.findall(r"\bset\b", texts[p]))
         for p in bin_ml}
check("lowercase set exactly dce 47, main 143, spawn_plan 2",
      lower == {"bin/dce.ml": 47, "bin/main.ml": 143,
                "bin/spawn_plan.ml": 2}, str(lower))
set_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])set(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_set_surface_audit.py")
check("tracked set-token paths exactly as censused",
      set_paths == ["stdlib/set.ml",
                    "test/corpus/75_map_set.ml"],
      str(set_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bSet\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Set mentions exactly as censused",
      non_bin == NON_BIN_SET, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_set_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_set_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
