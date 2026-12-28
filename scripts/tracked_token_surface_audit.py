#!/usr/bin/env python3
"""Audit: tracked stems keep their known word-count shape.

The tracked tree's stem word-count surface was unpinned (found
2026-12-28): 715 tracked files split by underscore-separated
words in the basename stem (basename minus final extension) into
1 word 214, 2 words 156, 3 words 231, 4 words 106, exactly 6
five-word stems and exactly 2 six-word stems
(compile_perf_notty_ledger_claim_audit and
fn_limit_linker_knob_claim_audit) -- five words or more is
exactly eight files, seven of them scripts audits.
tracked_underscore pins underscore totals and directories and
tracked_stem pins stem character length, but neither pins how
many words a stem carries: audit names quietly growing a fifth
or sixth word, or a long-word fixture landing unreviewed, would
surface only in review -- behind the memory gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 716 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- word-count floors: 1 word at least 214, 2 words at least 156,
  3 words at least 231, 4 words at least 107;
- five-word stems are exactly the known six and six-word stems
  exactly the known two, no stem over six words, and no stem
  carries an empty word;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_token_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
FIVE = ["scripts/bear_request_ledger_claim_audit.py",
        "scripts/compile_default_output_claim_audit.py",
        "scripts/gc_runtime_knob_claim_audit.py",
        "scripts/readme_feature_pointer_claim_audit.py",
        "scripts/threads_signals_ledger_claim_audit.py",
        "test/corpus/71_int_char_bool_fun.ml"]
SIX = ["scripts/compile_perf_notty_ledger_claim_audit.py",
       "scripts/fn_limit_linker_knob_claim_audit.py"]
FLOORS = {1: 214, 2: 156, 3: 231, 4: 107}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def stem(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[0] if "." in base[1:] else base


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
words = {p: stem(p).split("_") for p in tracked}
bands = collections.Counter(len(w) for w in words.values())

check("tracked census at least 716", len(tracked) >= 716,
      "%d tracked" % len(tracked))
for n in sorted(FLOORS):
    check("%d-word stems at least %d" % (n, FLOORS[n]),
          bands[n] >= FLOORS[n], "%d" % bands[n])
check("five-word stems are exactly the known six",
      sorted(p for p in tracked if len(words[p]) == 5) == sorted(FIVE),
      str(sorted(p for p in tracked if len(words[p]) == 5)))
check("six-word stems are exactly the known two",
      sorted(p for p in tracked if len(words[p]) == 6) == sorted(SIX),
      str(sorted(p for p in tracked if len(words[p]) == 6)))
check("no stem over six words", max(bands) <= 6, "%d" % max(bands))
check("no stem carries an empty word",
      all(all(w) for w in words.values()))
check("this audit itself is tracked",
      "scripts/tracked_token_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_token_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_token_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
