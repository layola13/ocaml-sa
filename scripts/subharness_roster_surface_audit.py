#!/usr/bin/env python3
"""Audit: the three sub-harness rosters keep their pins.

test/run_tests.sh runs three subdirectory harnesses by path --
test/threads/run.py, test/signals/run.py and
test/printexc_notty/run.py -- and unlike test/*.py and the main
gate they carried no EXPECTED roster pin (found 2026-12-31).
Red probes that day: a mistyped only selector ran zero cases in
all three and exited 0, printexc_notty pty alone silently skipped
the winsize case, a deleted threads case shrank its dynamic
listdir gate, and a new .ml in signals/ or printexc_notty/ was
silently never run.

Pinned, 2026-12-31:
- threads: EXPECTED_CASES 25 and EXPECTED_SMOKE 5, live case and
  smoke directories equal to the pins, KNOWN keys a subset of the
  cases, unknown only selectors refused, all before the work
  directory is wiped;
- signals: EXPECTED_PROGRAMS the five known programs with count
  5, live directory equal to the pin, only selector restricted
  to the four known blocks, refused before any build;
- printexc_notty: EXPECTED_CASES the four known cases with count
  4, live directory equal to the pin, only selectors restricted
  to the cases plus pty, and pty builds unix_io itself instead
  of silently skipping when asked for alone;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/subharness_roster_surface_audit.py
"""
import os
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
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


def ml_stems(rel):
    return sorted(f[:-3] for f in os.listdir(os.path.join(ROOT, rel))
                  if f.endswith(".ml"))


threads = read("test/threads/run.py")
check("threads roster pins exact",
      "EXPECTED_CASES=25" in threads
      and "EXPECTED_SMOKE=5" in threads
      and 'SMOKE=("smoke1","smoke2","smoke3","plain","exit1")'
          in threads)
check("threads roster gate before work wipe exact",
      "FAIL roster cases" in threads
      and "unknown-only" in threads
      and "not set(KNOWN)<=set(cases)" in threads
      and threads.index("FAIL roster cases")
          < threads.index("shutil.rmtree(WORK"))
check("threads live roster equals pins",
      len(ml_stems("test/threads")) == 25
      and ml_stems("test/threads_smoke")
          == ["exit1", "plain", "smoke1", "smoke2", "smoke3"])

signals = read("test/signals/run.py")
check("signals roster pins exact",
      'EXPECTED_PROGRAMS = {"signals", "termios", "real", "pty", '
      '"refusals"}' in signals
      and "EXPECTED_PROGRAM_COUNT = 5" in signals
      and 'SELECTORS = {"", "signals", "termios", "real", '
      '"refusals"}' in signals)
check("signals roster gate before builds exact",
      "FAIL roster programs" in signals
      and "only not in SELECTORS" in signals
      and signals.index("FAIL roster programs")
          < signals.index('if only in ("", "signals"):'))
check("signals live roster equals pin",
      ml_stems("test/signals")
          == ["pty", "real", "refusals", "signals", "termios"])

printexc = read("test/printexc_notty/run.py")
check("printexc roster pins exact",
      'EXPECTED_CASES = {"core", "unix_io", "deviations", '
      '"tcattr"}' in printexc
      and "EXPECTED_CASE_COUNT = 4" in printexc
      and 'SELECTORS = EXPECTED_CASES | {"pty"}' in printexc)
check("printexc roster gate before builds exact",
      "FAIL roster cases" in printexc
      and "unknown-only" in printexc
      and printexc.index("FAIL roster cases")
          < printexc.index('for name in ("core", "unix_io"):'))
check("printexc pty builds unix_io itself exact",
      'prog = ours.get("unix_io") or build_ours("unix_io")'
          in printexc)
check("printexc live roster equals pin",
      ml_stems("test/printexc_notty")
          == ["core", "deviations", "tcattr", "unix_io"])

check("README scripts index lists this audit",
      "scripts/subharness_roster_surface_audit.py"
      in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/subharness_roster_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
