#!/usr/bin/env python3
"""Audit: the Threads/Signals ledgers are labelled history.

docs/THREADS-RESULT.md's head still says edge semantics and
byte-for-byte differential testing were left to merge time and its
readings are smoke readings, not gate readings; docs/SIGNALS-RESULT.md
is still titled "the pty stubs" and says the signals/pty_fd/ioctl
capabilities are off by default until the merger flips them on
(found 2026-12-28). Both were true when written. Since then
test/threads carries 25 corpus files and test/signals runs in the
gate, bin/main.ml's default exits include signals/sigmask/ioctl/
pty_fd/term_restore, and README's feature section claims real
threads, signal handlers and pty differential-tested against stock.
Neither ledger carried a status banner, so a reader arriving from
the README docs index met the smoke/stub claims as the current
surface. The ledgers keep their readings; what changes is the label.

Pinned, 2026-12-28:
- both ledgers open with a status banner naming them dated
  readings, not the current surface, pointing at README's feature
  section and the gate corpus, and stating threads/signals/pty
  are in the differential gate now;
- the threads corpus and signals harness exist and
  test/run_tests.sh runs both;
- bin/main.ml default exits include signals/ioctl/pty_fd;
- README claims real threads and signal handlers, its docs index
  marks both ledgers historical, and its scripts index lists this
  audit; ci.yml runs it.

Run: python3 scripts/threads_signals_ledger_claim_audit.py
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


for rel in ("docs/THREADS-RESULT.md", "docs/SIGNALS-RESULT.md"):
    head = read(rel)[:1400]
    check("%s banner: dated readings, not current surface" % rel,
          "dated readings" in head and "not the current surface" in head)
    check("%s banner: points at README feature section" % rel,
          "README" in head and "feature section" in head)
    check("%s banner: gate corpus is current surface" % rel,
          "differential gate" in head)

threads = [n for n in os.listdir(os.path.join(ROOT, "test/threads"))
           if n.endswith(".ml")]
check("test/threads corpus has at least 25 files", len(threads) >= 25,
      "%d files" % len(threads))
check("test/signals/run.py exists",
      os.path.exists(os.path.join(ROOT, "test/signals/run.py")))

gate = read("test/run_tests.sh")
check("gate runs the threads harness", "test/threads/run.py" in gate)
check("gate runs the signals harness", "test/signals/run.py" in gate)

main = read("bin/main.ml")
check("default exits include signals/ioctl/pty_fd",
      '[ "signals"; "sigmask"; "ioctl"; "pty_fd"; "term_restore" ]'
      in main)

readme = read("README.md")
check("README claims real threads differential-tested",
      "真线程" in readme and "差分对拍" in readme)
check("README claims signal handlers", "信号 handler" in readme)
for rel in ("docs/THREADS-RESULT.md", "docs/SIGNALS-RESULT.md"):
    line = [ln for ln in readme.splitlines()
            if ln.startswith("- " + rel)]
    check("README index marks %s historical" % rel,
          bool(line) and "历史" in line[0],
          line[0] if line else "no index line")
check("README scripts index lists this audit",
      "scripts/threads_signals_ledger_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/threads_signals_ledger_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
