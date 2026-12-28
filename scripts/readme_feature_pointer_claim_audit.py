#!/usr/bin/env python3
"""Audit: README feature section pointers match ledger labels.

The section ledgers (RESULT, UNIX-RESULT, THREADS-RESULT,
NOTTY-PRINTEXC-RESULT) each open with a status banner saying
dated readings, not the current surface, and README's docs
index marks them history (2026-12-28). But README's feature
section body still pointed at them as the current record:
stdlib coverage and pass rate "see docs/RESULT.md", and the
detail and deviation list "see" the Unix/Threads/notty
ledgers. A reader following the feature section would take
dated section readings for the current coverage and the
current deviation list. The current surface and the current
not-done list live in the feature section itself; the
ledgers are where the dated readings came from.

Pinned, 2026-12-28:
- the feature section no longer sends coverage/pass-rate or
  the deviation list to a ledger as the current record, and
  says the ledgers are dated readings;
- the feature section still carries its own current
  not-done list, so the pointer fix cannot hollow it out;
- each of the four ledgers still opens with its banner, so
  the feature section's wording stays true;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/readme_feature_pointer_claim_audit.py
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


readme = read("README.md")
check("feature section: no coverage pointer to RESULT as current",
      "覆盖和通过率见 docs/RESULT.md" not in readme)
check("feature section: no deviation list pointer to ledgers",
      "细节和偏差清单见" not in readme)
check("feature section: ledgers called dated readings",
      "账本里是各节落地时的带日期读数" in readme)
check("feature section: still carries current not-done list",
      "还没做的如实说" in readme and "Bigarray" in readme)

for rel in ("docs/RESULT.md", "docs/UNIX-RESULT.md",
            "docs/THREADS-RESULT.md",
            "docs/NOTTY-PRINTEXC-RESULT.md"):
    head = read(rel)[:700]
    check("%s banner: dated, not the current surface" % rel,
          "dated readings" in head
          and "not the current surface" in head)

check("README scripts index lists this audit",
      "scripts/readme_feature_pointer_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/readme_feature_pointer_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
