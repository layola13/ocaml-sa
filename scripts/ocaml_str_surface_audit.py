#!/usr/bin/env python3
"""Audit: the frontend's own Str surface stays known.

ocaml_string pins String/Bytes/Buffer/Char, but the
Str (regexp) surface and the emitted ocaml_str_*
runtime names were unpinned (found 2026-12-29): the
frontend deliberately does not link Str -- bin/dce.ml
says so in a comment, the only bare Str spelling in
bin (dce 1, main/spawn_plan 0), and regex appears
only in three dce comments about the splitter.  Every
Str entry (regexp/quote/string_match/search_forward/
matched_string/replace_all/global_replace/split and
the rest of the 4.14 surface), open Str, the regexp
type and the caml_re_*/sa_str_* spellings are all
zero.  The runtime seam is exactly eight ocaml_str_*
names, 101 spellings (dce 3, main 98, spawn_plan 0):
ocaml_str_len 74, ocaml_str_of_const 9,
ocaml_str_compare 7, ocaml_str_cat 4,
ocaml_str_eq_const 4, and ocaml_str_copy/get/sub 1
each, each defined exactly once in main's runtime
template.  One new Str entry slipped into bin would
quietly link a regexp engine into the compiler, and
one new ocaml_str_* name would widen the seam every
backend must supply, surfacing only at integration.

Pinned, 2026-12-29 (counts include this audit itself):
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Str/regex spellings and every ocaml_str_*
  count exactly as censused, per file, the name set
  exactly the known eight, each defined once;
- Str entries, open Str, regexp and caml_re_*/sa_str_*
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_str_surface_audit.py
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
STR_NAMES = ["ocaml_str_cat", "ocaml_str_compare", "ocaml_str_copy",
             "ocaml_str_eq_const", "ocaml_str_get", "ocaml_str_len",
             "ocaml_str_of_const", "ocaml_str_sub"]
EXACT = {
    r"\bStr\b": {"bin/dce.ml": 1},
    r"\bregex\b": {"bin/dce.ml": 3},
    r"ocaml_str_cat\b": {"bin/main.ml": 4},
    r"ocaml_str_compare\b": {"bin/main.ml": 7},
    r"ocaml_str_copy\b": {"bin/main.ml": 1},
    r"ocaml_str_eq_const\b": {"bin/main.ml": 4},
    r"ocaml_str_get\b": {"bin/main.ml": 1},
    r"ocaml_str_len\b": {"bin/main.ml": 74},
    r"ocaml_str_of_const\b": {"bin/dce.ml": 3, "bin/main.ml": 6},
    r"ocaml_str_sub\b": {"bin/main.ml": 1},
    r"^@ocaml_str_\w+\(": {"bin/main.ml": 8},
}
for _name in STR_NAMES:
    EXACT[r"^@" + _name + r"\("] = {"bin/main.ml": 1}
ZERO = [
    r"\bStr\.", r"open Str\b", r"\bregexp\b",
    r"Str\.regexp\b", r"Str\.regexp_case_fold\b", r"Str\.quote\b",
    r"Str\.string_match\b", r"Str\.string_partial_match\b",
    r"Str\.search_forward\b", r"Str\.search_backward\b",
    r"Str\.matched_string\b", r"Str\.matched_group\b",
    r"Str\.group_beginning\b", r"Str\.group_end\b",
    r"Str\.replace_first\b", r"Str\.replace_all\b",
    r"Str\.global_replace\b", r"Str\.global_substitute\b",
    r"Str\.substitute_first\b", r"Str\.split\b",
    r"Str\.split_delim\b", r"Str\.bounded_split\b",
    r"Str\.bounded_split_delim\b", r"Str\.full_split\b",
    r"Str\.first_chars\b", r"Str\.last_chars\b",
    r"Str\.string_before\b", r"Str\.string_after\b",
    r"caml_re_\w+", r"sa_str_\w+", r"\bre_search\b", r"\bre_match\b",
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
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p], re.M))
            for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
names = sorted({m for p in bin_ml
                for m in re.findall(r"ocaml_str_\w+", texts[p])})
check("ocaml_str_* name set is exactly the known eight",
      names == STR_NAMES, str(names))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no Str/regexp/caml_re/sa_str spellings in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_str_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_str_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
