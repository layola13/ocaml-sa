#!/usr/bin/env python3
"""Audit: the current surfaces agree that Notty_unix.Term.create works.

Term.create installs a SIGWINCH handler, so it waited on the
backend signal exit. That exit landed and the signals capability
has been default-on since 0.1.10 (2ffdc84): the printexc_notty
harness expects "Term.create ok" and its tcattr case compares
termios byte-for-byte against stock on a pty. But libraries/README
kept saying "Term.create does not work yet" and three test-file
comments kept saying it waits on a signal exit (found 2026-12-28):
a reader entering through libraries/ was told the TUI terminal
layer does not work while the gate pinned that it does. The dated
docs/ request and result notes keep their era's wording; the
current surfaces do not get to.

Pinned, 2026-12-28:
- bin/main.ml's default exit capabilities include signals, so the
  handler install Term.create performs is on without a flag;
- the harness expects Term.create ok, never the old refusal, and
  still pins the backtrace half of deviations.ml as a deviation,
  so fixing the Term claim cannot quietly claim that one too;
- libraries/README states Term.create works and names the gate
  evidence, and neither it nor the three test comments carry the
  stale phrases.

Run: python3 scripts/notty_term_claim_audit.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


main_ml = read("bin/main.ml")
m = re.search(r'\[\s*("signals"(?:\s*;\s*"[a-z_]+")*)\s*\]', main_ml)
check("bin/main.ml has a default exit capability list", m is not None)
if m:
    check("signals is default-on", '"signals"' in m.group(1), m.group(1))

run_py = read("test/printexc_notty/run.py")
check("harness expects Term.create ok",
      "Term.create ok" in run_py)
check("harness does not expect the old refusal",
      "Term.create refused: true" not in run_py)
check("harness still pins the backtrace deviation",
      "status=false len=0" in run_py)

STALE = [
    "does not work yet",
    "no signal exit",
    "waits on a\n   signal exit",
    "waits on a signal",
    "pinned deviation until the backend has a signal",
    "the day a signal exit",
]
SURFACES = [
    "libraries/README.md",
    "test/printexc_notty/core.ml",
    "test/printexc_notty/unix_io.ml",
    "test/printexc_notty/deviations.ml",
]
for rel in SURFACES:
    text = read(rel)
    for phrase in STALE:
        check("%s has no stale claim %r" % (rel, phrase.splitlines()[0]),
              phrase not in text)

lib_readme = read("libraries/README.md")
check("libraries/README states Term.create works",
      "Term.create" in lib_readme and "works" in lib_readme)
check("libraries/README names the gate evidence",
      "printexc_notty" in lib_readme)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
