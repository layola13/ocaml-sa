#!/usr/bin/env python3
"""Audit: COMPILE-PERF and NOTTY-PRINTEXC ledgers labelled history.

The banner pass reached RESULT, UNIX, THREADS and SIGNALS, but
docs/COMPILE-PERF.md and docs/NOTTY-PRINTEXC-RESULT.md still open
with no status banner, and README's docs index marks neither
historical while its neighbours are marked (found 2026-12-28).
COMPILE-PERF's headline is an ococ 0.1.24 full compile at about
five minutes; NOTTY-PRINTEXC opens "smoked rather than gated,
waiting its turn in the merge queue". On disk test/printexc_notty
runs in the gate (test/run_tests.sh) and README's head already
calls COMPILE-PERF a historical ledger. The readings stay; what
changes is the label.

Pinned, 2026-12-28:
- both ledgers open with a status banner naming dated readings,
  not the current surface, pointing at README's feature section;
- the NOTTY banner says the surface is in the differential gate
  now, and the gate really runs test/printexc_notty;
- README's docs index marks both ledgers historical;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/compile_perf_notty_ledger_claim_audit.py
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


for rel, label in (("docs/COMPILE-PERF.md", "COMPILE-PERF"),
                   ("docs/NOTTY-PRINTEXC-RESULT.md", "NOTTY-PRINTEXC")):
    head = read(rel)[:1400]
    check("%s banner: dated readings, not current surface" % label,
          "dated readings" in head and "not the current surface" in head)
    check("%s banner: points at README feature section" % label,
          "README" in head and "feature section" in head)

notty_head = read("docs/NOTTY-PRINTEXC-RESULT.md")[:1400]
check("NOTTY banner: in the differential gate now",
      "differential gate" in notty_head)
check("gate runs test/printexc_notty",
      "test/printexc_notty/run.py" in read("test/run_tests.sh"))

readme = read("README.md")
for rel in ("docs/COMPILE-PERF.md", "docs/NOTTY-PRINTEXC-RESULT.md"):
    line = [ln for ln in readme.splitlines()
            if ln.startswith("- " + rel)]
    check("README index marks %s historical" % rel,
          bool(line) and "历史" in line[0],
          line[0] if line else "no index line")
check("README still carries the feature section",
      "现在支持什么" in readme)
check("README scripts index lists this audit",
      "scripts/compile_perf_notty_ledger_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/compile_perf_notty_ledger_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
