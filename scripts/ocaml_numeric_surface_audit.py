#!/usr/bin/env python3
"""Audit: the frontend's own numeric surface stays known.

The OCaml frontend's Int/Int64/Int32/Float/Nativeint/
Bool surface was unpinned (found 2026-12-28): bin
holds exactly three .ml files, and Int64 appears dce
5, main 148 (of_int/shift_left/to_int/logand/
bits_of_float in the main, of_string 3 and
of_string_opt 1 for literal parsing); Int32 appears
dce 9, main 8; Float appears main 14 only (constant
spellings, pi twice, min twice, round once, one
format-string spelling); Int.max_int, Bool.not and
Nativeint.of_string/zero are singletons. Float
parsing/formatting and transcendental spellings,
Int64.logxor/lognot and Int.of_string are all zero.
The collection/string/hash audits pin their own
surfaces, but the numeric conversion surface itself
was unpinned: one casual new Float.of_string, loose
integer parse or unsigned-semantics switch slipped
into bin would quietly change literal and bit-pattern
determinism, surfacing only at review -- later still
behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 740, bin .ml set exactly the
  known three (index paths, so an untracked scratch
  file cannot pad or trip the counts);
- Int/Int64/Int32/Float/Bool/Nativeint counts exactly
  as censused, per file;
- float parse/format/transcendental, logxor/lognot
  and loose-parse spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_numeric_surface_audit.py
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
    r"\bInt\.": {"bin/main.ml": 1},
    r"\bInt\.max_int\b": {"bin/main.ml": 1},
    r"\bInt64\.": {"bin/dce.ml": 5, "bin/main.ml": 148},
    r"\bInt64\.of_int\b": {"bin/dce.ml": 1, "bin/main.ml": 33},
    r"\bInt64\.shift_left\b": {"bin/main.ml": 18},
    r"\bInt64\.to_int\b": {"bin/dce.ml": 4, "bin/main.ml": 8},
    r"\bInt64\.logand\b": {"bin/main.ml": 11},
    r"\bInt64\.bits_of_float\b": {"bin/main.ml": 8},
    r"\bInt64\.logor\b": {"bin/main.ml": 7},
    r"\bInt64\.min_int\b": {"bin/main.ml": 6},
    r"\bInt64\.add\b": {"bin/main.ml": 5},
    r"\bInt64\.unsigned_compare\b": {"bin/main.ml": 5},
    r"\bInt64\.of_int32\b": {"bin/main.ml": 4},
    r"\bInt64\.of_nativeint\b": {"bin/main.ml": 4},
    r"\bInt64\.neg\b": {"bin/main.ml": 4},
    r"\bInt64\.shift_right_logical\b": {"bin/main.ml": 4},
    r"\bInt64\.of_string\b": {"bin/main.ml": 3},
    r"\bInt64\.of_string_opt\b": {"bin/main.ml": 1},
    r"\bInt64\.float_of_bits\b": {"bin/main.ml": 3},
    r"\bInt64\.unsigned_div\b": {"bin/main.ml": 3},
    r"\bInt64\.unsigned_rem\b": {"bin/main.ml": 2},
    r"\bInt32\.": {"bin/dce.ml": 9, "bin/main.ml": 8},
    r"\bInt32\.to_int\b": {"bin/dce.ml": 6, "bin/main.ml": 1},
    r"\bInt32\.of_int\b": {"bin/dce.ml": 3, "bin/main.ml": 1},
    r"\bInt32\.of_string\b": {"bin/main.ml": 4},
    r"\bFloat\.": {"bin/main.ml": 14},
    r"\bFloat\.pi\b": {"bin/main.ml": 2},
    r"\bFloat\.min\b": {"bin/main.ml": 2},
    r"\bFloat\.round\b": {"bin/main.ml": 1},
    r"\bFloat\.nan\b": {"bin/main.ml": 1},
    r"\bBool\.": {"bin/main.ml": 1},
    r"\bBool\.not\b": {"bin/main.ml": 1},
    r"\bNativeint\.": {"bin/main.ml": 2},
    r"\bNativeint\.of_string\b": {"bin/main.ml": 1},
}
ZERO = [
    r"\bFloat\.of_string\b", r"\bFloat\.of_string_opt\b",
    r"\bFloat\.to_string\b", r"\bFloat\.sqrt\b",
    r"\bFloat\.exp\b", r"\bFloat\.log\b",
    r"\bFloat\.sin\b", r"\bFloat\.cos\b",
    r"\bFloat\.classify_float\b", r"\bFloat\.is_nan\b",
    r"\bFloat\.is_infinite\b", r"\bFloat\.is_integer\b",
    r"\bInt64\.logxor\b", r"\bInt64\.lognot\b",
    r"\bInt64\.to_string\b", r"\bInt64\.max\b",
    r"\bInt64\.min\b", r"\bInt32\.of_string_opt\b",
    r"\bInt32\.to_string\b", r"\bInt32\.logand\b",
    r"\bInt\.of_string\b", r"\bInt\.of_string_opt\b",
    r"\bInt\.to_string\b", r"\bNativeint\.to_int\b",
    r"\bNativeint\.of_int\b", r"\bBool\.to_string\b",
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
check("no float parse/transcendental or loose parse in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_numeric_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_numeric_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
