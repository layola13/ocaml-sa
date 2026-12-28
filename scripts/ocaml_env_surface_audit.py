#!/usr/bin/env python3
"""Audit: the frontend's own environment surface stays exactly known.

The OCaml frontend's environment-reading surface was unpinned
(found 2026-12-28): bin holds exactly three .ml files, and
their environment reads are Sys.getenv_opt 33 times (main 25,
dce 7, spawn_plan 1; 29 with a string literal, 4 through a
name variable), Sys.argv three times in main (one comment,
one string-table row, one real read), Sys.executable_name
eight times (main 6, dce 2, stdlib lookup and cache key) and
Sys.set_signal twice (main and dce, both sigprof profiling).
The raising Sys.getenv spelling occurs exactly three times
in main, all in comments, never as a call; Sys.signal
exactly five times in main, in comments and error strings;
Unix.environment exactly once, in a spawn_plan comment.
Platform-shape spellings (os_type, word_size, backend_type,
big_endian, int_size, unix/win32/cygwin, interactive,
ocaml_version, runtime_variant/parameters) and Unix.getenv/
putenv appear zero times in bin; Sys.max_array_length
exactly once in main.  env_knob and env_knob_coverage pin
that every OCAML_SA_* name is registered, and
ocaml_process_surface pins the process calls, but the call
surface that reads the environment, argv and signals was
unpinned: one casual getenv or signal handler slipped into
bin would quietly give compilation a new invisible input
and surface only at review -- later still behind the
memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 734, bin .ml set exactly the
  known three (index paths, so an untracked scratch file
  cannot pad or trip the counts);
- getenv_opt, argv, executable_name, set_signal and
  max_array_length counts exactly as censused, per file;
- getenv_opt literal/name split and the sigprof and
  argv-read call shapes exactly as censused;
- Sys.getenv, Sys.signal and Unix.environment spellings
  exactly as censused, none as a call shape;
- platform-shape and Unix getenv/putenv spellings appear
  nowhere in bin;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ocaml_env_surface_audit.py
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
    r"Sys\.getenv_opt\b": {
        "bin/main.ml": 25, "bin/dce.ml": 7, "bin/spawn_plan.ml": 1},
    r'Sys\.getenv_opt "': {
        "bin/main.ml": 22, "bin/dce.ml": 6, "bin/spawn_plan.ml": 1},
    r"Sys\.getenv_opt name\b": {"bin/main.ml": 3, "bin/dce.ml": 1},
    r"Sys\.argv\b": {"bin/main.ml": 3},
    r"Array\.to_list Sys\.argv\b": {"bin/main.ml": 1},
    r"Sys\.executable_name\b": {"bin/main.ml": 6, "bin/dce.ml": 2},
    r"Sys\.set_signal\b": {"bin/main.ml": 1, "bin/dce.ml": 1},
    r"Sys\.set_signal Sys\.sigprof\b": {
        "bin/main.ml": 1, "bin/dce.ml": 1},
    r"Sys\.max_array_length\b": {"bin/main.ml": 1},
    r"Sys\.getenv\b": {"bin/main.ml": 3},
    r"Sys\.signal\b": {"bin/main.ml": 5},
    r"Unix\.environment\b": {"bin/spawn_plan.ml": 1},
}
ZERO = [
    r"Sys\.getenv\s*[(\"]", r"Sys\.signal\s*[(\"]",
    r"Unix\.environment\s*\(\)",
    r"Sys\.os_type\b", r"Sys\.word_size\b",
    r"Sys\.backend_type\b", r"Sys\.big_endian\b",
    r"Sys\.int_size\b", r"Sys\.max_string_length\b",
    r"Sys\.unix\b", r"Sys\.win32\b", r"Sys\.cygwin\b",
    r"Sys\.interactive\b", r"Sys\.ocaml_version\b",
    r"Sys\.runtime_variant\b", r"Sys\.runtime_parameters\b",
    r"Sys\.extra_help\b",
    r"Unix\.getenv\b", r"Unix\.putenv\b",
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
check("tracked census at least 734", len(tracked) >= 734,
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
check("no platform-shape or raising-env call spellings in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_env_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_env_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
