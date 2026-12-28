#!/usr/bin/env python3
"""Audit: the Unix ledgers are labelled history, not current surface.

docs/UNIX-RESULT.md's headline still says fork, exec in place and
signal handlers are defined so programs compile, then fail loudly
at the call because the backend has no exit to build them on, and
docs/UNIX-GAPS.md still says lockf has no exit yet and refuses by
name (found 2026-12-28). Both were true when written. Since then
the process surface landed: test/unix carries 21_exec,
22_fork_wait, 23_fork_groups, 24_fork_sqlite, 25_execve_env and
26_lockf in the differential gate, and README's feature section
claims spawn/fork and signal handlers differential-tested against
stock. Neither ledger carried a date or status banner, so a
reader arriving from the README docs index met the old refusal
claims as if they were the current surface. The ledgers keep
their readings; what changes is the label, the same treatment
test/last-run.txt and the notty docs got.

Pinned, 2026-12-28:
- both ledgers open with a status banner naming them dated
  readings, pointing at README's feature section and the
  test/unix corpus as the current surface, and stating that
  fork/exec/signal handlers/lockf are real now;
- the gate corpus files for exec/fork/lockf exist and
  test/run_tests.sh runs test/run_unix.py;
- README claims spawn/fork and signal handlers, and its docs
  index marks both ledgers as historical readings.

Run: python3 scripts/unix_ledger_claim_audit.py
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
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


for rel in ("docs/UNIX-RESULT.md", "docs/UNIX-GAPS.md"):
    head = read(rel)[:1200]
    check("%s banner: dated readings, not current surface" % rel,
          "dated readings" in head and "not the current surface" in head)
    check("%s banner: points at README feature section" % rel,
          "README" in head and "feature section" in head)
    check("%s banner: fork/exec/signal/lockf real now" % rel,
          all(w in head for w in
              ("fork", "exec", "signal handlers", "lockf", "real")))

for name in ("21_exec.ml", "22_fork_wait.ml", "23_fork_groups.ml",
             "24_fork_sqlite.ml", "25_execve_env.ml", "26_lockf.ml"):
    check("test/unix/%s exists" % name,
          os.path.exists(os.path.join(ROOT, "test/unix", name)))

gate = read("test/run_tests.sh")
check("gate runs the unix harness", "test/run_unix.py" in gate)

readme = read("README.md")
check("README claims spawn/fork differential-tested",
      "spawn/fork" in readme and "差分对拍" in readme)
check("README claims signal handlers", "信号 handler" in readme)
for rel in ("docs/UNIX-RESULT.md", "docs/UNIX-GAPS.md"):
    line = [ln for ln in readme.splitlines()
            if ln.startswith("- " + rel)]
    check("README index marks %s historical" % rel,
          bool(line) and "历史" in line[0],
          line[0] if line else "no index line")
check("README scripts index lists this audit",
      "scripts/unix_ledger_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/unix_ledger_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
