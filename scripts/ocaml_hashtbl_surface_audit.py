#!/usr/bin/env python3
"""Audit: the frontend's own Hashtbl surface stays known.

The hash audit pins the dotted Hashtbl. totals
(dce 128, main 400, spawn_plan 3) and a few entry
singletons, and the Digest deep pin left Hashtbl
itself unnamed.  The rest of the Hashtbl module
surface was unpinned (found 2026-12-29).  Census:
bare Hashtbl is dce 128 (all dotted, no quoted
unit name, no comment), main 408 (quoted unit
name 5 in the dependency tables, dotted 400,
comment 3), spawn_plan 3 (all dotted).  The
dotted entry census is exactly add/create/find/
find_opt/fold/iter/mem/replace in dce; Make 2
(Ident_tbl and Expr_tbl), add/clear/create/find/
find_opt/fold/hash 1/iter/length/mem/remove/
replace and the type Hashtbl.t 20 in main;
add/create/mem one each in spawn_plan.  Exactly
one dotted spelling is quoted ("Hashtbl.create"
in a probe-name list); the rest are plain calls.
open Hashtbl, the mangled prefix and
Stdlib.Hashtbl are zero, as are the reset/copy/
find_all/filter_map_inplace/stats/randomize/
is_randomized/seeded_hash/hash_param/
seeded_hash_param/to_seq/to_seq_keys/
to_seq_values/of_seq/MakeSeeded/HashedType/
SeededHashedType/S/SeededS dotted spellings:
the frontend never reseeds, copies or iterates
a table as a seq, so iteration order stays the
vendored table's own.  Unlike the sized ints
there is a vendored stdlib/hashtbl.ml (630
lines, stock header).  The lowercase hashtbl
seam is main 1 (a comment naming the vendored
file), dce and spawn_plan zero.  Tracked paths
carrying hashtbl as a whole token are exactly
stdlib/hashtbl.ml and test/corpus/76_hashtbl.ml
(this audit aside), and exactly 24 tracked
non-bin .ml files name Hashtbl, 189 mentions in
all (76_hashtbl heaviest at 86, ephemeron 15,
92_cyclic_compare_hash 14).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Hashtbl exactly as censused, per
  file, with the comment residual exact;
- dotted entry census exactly as censused, quoted
  dotted spelling exact;
- open/mangled/Stdlib.Hashtbl and the unused
  dotted entries appear nowhere in bin;
- vendored stdlib/hashtbl.ml present;
- lowercase hashtbl seam exactly as censused;
- tracked hashtbl-token paths exactly as
  censused (this audit aside);
- non-bin tracked .ml files naming Hashtbl
  exactly as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_hashtbl_surface_audit.py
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
NON_BIN_HASHTBL = {'examples/cyclic.ml': 1,
 'examples/scanf.ml': 5, 'examples/weak_cache.ml': 1,
 'examples/word_count.ml': 13,
 'libraries/notty/notty.ml': 1,
 'libraries/notty/notty_unix.ml': 4,
 'stdlib/ephemeron.ml': 15, 'stdlib/hashtbl.ml': 1,
 'stdlib/weak.ml': 1,
 'test/corpus/107_mirror_liveness.ml': 4,
 'test/corpus/112_sized_unbox.ml': 2,
 'test/corpus/76_hashtbl.ml': 86,
 'test/corpus/85_weak.ml': 2,
 'test/corpus/92_cyclic_compare_hash.ml': 14,
 'test/gc/scanf_gc.ml': 4, 'test/gc/tables.ml': 8,
 'test/gc/weak_cache.ml': 1,
 'test/gc_pressure/incremental.ml': 1,
 'test/gc_pressure/old_young.ml': 4,
 'test/io/47_copy_transform.ml': 5,
 'test/projects/direct_calls/main.ml': 1,
 'test/threads/04_mutex_structure.ml': 8,
 'test/threads/20_init_threads.ml': 3,
 'test/threads/22_ococ_shape.ml': 4}
ZERO = [
    r"\bHashtbl__", r"\bStdlib\.Hashtbl\b",
    r"\bHashtbl\.reset\b", r"\bHashtbl\.copy\b",
    r"\bHashtbl\.find_all\b",
    r"\bHashtbl\.filter_map_inplace\b",
    r"\bHashtbl\.stats\b", r"\bHashtbl\.randomize\b",
    r"\bHashtbl\.is_randomized\b",
    r"\bHashtbl\.seeded_hash\b",
    r"\bHashtbl\.hash_param\b",
    r"\bHashtbl\.seeded_hash_param\b",
    r"\bHashtbl\.to_seq\b", r"\bHashtbl\.to_seq_keys\b",
    r"\bHashtbl\.to_seq_values\b",
    r"\bHashtbl\.of_seq\b", r"\bHashtbl\.MakeSeeded\b",
    r"\bHashtbl\.HashedType\b",
    r"\bHashtbl\.SeededHashedType\b",
    r"\bHashtbl\.S\b", r"\bHashtbl\.SeededS\b",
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
bare = {p: len(re.findall(r"\bHashtbl\b", texts[p]))
        for p in bin_ml}
check("bare Hashtbl exactly dce 128, main 408, spawn_plan 3",
      bare == {"bin/dce.ml": 128, "bin/main.ml": 408,
               "bin/spawn_plan.ml": 3}, str(bare))
quoted = {p: texts[p].count('"Hashtbl"') for p in bin_ml}
check("quoted Hashtbl exactly main 5",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 5,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bHashtbl\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 3",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 3,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Hashtbl\b", texts[p]))
         for p in bin_ml}
check("open Hashtbl exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bHashtbl\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Hashtbl entries exactly as censused",
      entries == {
          "bin/dce.ml": {"add": 9, "create": 30, "find": 8,
                         "find_opt": 43, "fold": 2, "iter": 2,
                         "mem": 6, "replace": 28},
          "bin/main.ml": {"Make": 2, "add": 27, "clear": 6,
                          "create": 75, "find": 23,
                          "find_opt": 81, "fold": 9, "hash": 1,
                          "iter": 9, "length": 8, "mem": 59,
                          "remove": 7, "replace": 73, "t": 20},
          "bin/spawn_plan.ml": {"add": 1, "create": 1,
                                "mem": 1}}, str(entries))
check("quoted dotted spelling exactly Hashtbl.create 1 in main",
      texts["bin/main.ml"].count('"Hashtbl.create"') == 1
      and all('"Hashtbl.' not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Hashtbl/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/hashtbl.ml present",
      "stdlib/hashtbl.ml" in tracked)
lower = {p: len(re.findall(r"\bhashtbl\b", texts[p]))
         for p in bin_ml}
check("lowercase hashtbl exactly dce 0, main 1, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 1,
                "bin/spawn_plan.ml": 0}, str(lower))
hashtbl_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])hashtbl(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_hashtbl_surface_audit.py")
check("tracked hashtbl-token paths exactly as censused",
      hashtbl_paths == ["stdlib/hashtbl.ml",
                        "test/corpus/76_hashtbl.ml"],
      str(hashtbl_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bHashtbl\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Hashtbl mentions exactly as censused",
      non_bin == NON_BIN_HASHTBL, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_hashtbl_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_hashtbl_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
