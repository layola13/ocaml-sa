#!/usr/bin/env python3
"""Audit: the frontend's Parsing/Genlex surface stays known.

The lexing audit pins the Lexing face, but nothing pinned
the two stock parser units Parsing and Genlex (found
2026-12-29).  Census: the vendored stdlib carries no
parsing.ml or genlex.ml among its 39 .ml units, and bin
names neither unit nor their machinery -- Parsing,
Genlex, Parse_error, parser_tables, caml_parse, yyparse,
make_lexer and make_parser are all zero in bin, quoted
or bare.  The lowercase seam is the plain English word
parsing (dce 2, main 3, spawn_plan 0) and genlex zero.
Non-bin tracked .ml mentions are exactly Parsing once in
a camlinternalFormat comment (Parsing tools) and a
home-grown Parse_error exception four times in
examples/exceptions.ml; no tracked path carries a
parsing/genlex token (this audit aside).  A user program
opening Parsing or Genlex therefore has no vendored unit
to resolve against today; that absence should change
only deliberately, with a vendored unit and primitive
table entries, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- vendored stdlib .ml set exactly as censused (39 units,
  no parsing.ml/genlex.ml);
- the eight parser-unit tokens appear nowhere in bin;
- lowercase parsing/genlex seam exactly as censused;
- non-bin tracked .ml mentions exactly as censused;
- tracked parsing/genlex-token paths exactly none
  (this audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_parsing_genlex_surface_audit.py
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
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml",
    "stdlib/camlinternalFormat.ml",
    "stdlib/camlinternalFormatBasics.ml", "stdlib/char.ml",
    "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml",
    "stdlib/format.ml", "stdlib/fun.ml",
    "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml",
    "stdlib/obj.ml", "stdlib/option.ml",
    "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml",
    "stdlib/random.ml", "stdlib/result.ml",
    "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml",
    "stdlib/uchar.ml", "stdlib/unix.ml",
    "stdlib/weak.ml",
]
ZERO = [
    "Parsing", "Genlex", "Parse_error", "parser_tables",
    "caml_parse", "yyparse", "make_lexer", "make_parser",
]
LOWER = {
    "parsing": {"bin/dce.ml": 2, "bin/main.ml": 3,
                "bin/spawn_plan.ml": 0},
    "genlex": {"bin/dce.ml": 0, "bin/main.ml": 0,
               "bin/spawn_plan.ml": 0},
}
NON_BIN = {
    "Parsing": {"stdlib/camlinternalFormat.ml": 1},
    "Genlex": {},
    "Parse_error": {"examples/exceptions.ml": 4},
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
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
texts = {p: read_text(p) for p in bin_ml}
zero_hits = collections.Counter()
for token in ZERO:
    for p in bin_ml:
        n = len(re.findall(r"\b" + token + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + token] += n
check("eight parser-unit tokens appear nowhere in bin",
      not zero_hits, str(dict(zero_hits)))
for token, expected in sorted(LOWER.items()):
    got = {p: len(re.findall(r"\b" + token + r"\b", texts[p]))
           for p in bin_ml}
    check("lowercase %s exactly as censused" % token,
          got == expected, str(got))
for token, expected in sorted(NON_BIN.items()):
    hits = {}
    for p in tracked:
        if p.endswith(".ml") and not p.startswith("bin/"):
            n = len(re.findall(r"\b" + token + r"\b",
                               read_text(p)))
            if n:
                hits[p] = n
    check("non-bin .ml %s mentions exactly as censused" % token,
          hits == expected, str(hits))
for token in ["parsing", "genlex"]:
    paths = sorted(
        p for p in tracked
        if re.search(r"(?<![a-z])" + token + r"(?![a-z0-9])",
                     p.lower())
        and p != "scripts/ocaml_parsing_genlex_surface_audit.py")
    check("tracked %s-token paths exactly none" % token,
          paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_parsing_genlex_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_parsing_genlex_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
