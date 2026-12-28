#!/usr/bin/env python3
"""Audit: the three BEAR request notes labelled history.

README's docs index already groups docs/UNIX-BEAR.md,
docs/SIGNALS-BEAR.md and docs/NOTTY-BEAR.md as the exit lists
asked of bear at the time, and UNIX-BEAR opens with a superseded
banner. The other two open with no status banner at all (found
2026-12-28): SIGNALS-BEAR section 3 still says the kernel mask
and itimers have not landed, NOTTY-BEAR asks in the present
tense for the signal exits. On disk bin/main.ml really calls
sa_sigprocmask, sa_sigpending and sa_signal_pending, and
test/signals plus test/printexc_notty run in the gate
(test/run_tests.sh). The asks stay as the record; what changes
is the label, so nobody reads them as exits still owed.

Pinned, 2026-12-28:
- SIGNALS-BEAR and NOTTY-BEAR open with a status banner naming
  a dated request list, not the current surface, saying the
  exits asked for have landed and pointing at README's feature
  section;
- bin/main.ml really calls the three signal exits, and the
  gate really runs test/signals and test/printexc_notty;
- README's docs index marks all three BEAR notes historical;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/bear_request_ledger_claim_audit.py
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


for rel, label in (("docs/SIGNALS-BEAR.md", "SIGNALS-BEAR"),
                   ("docs/NOTTY-BEAR.md", "NOTTY-BEAR")):
    head = read(rel)[:1400]
    check("%s banner: dated request list, not current surface" % label,
          "dated request list" in head
          and "not the current surface" in head)
    check("%s banner: exits asked for have landed" % label,
          "have landed" in head)
    check("%s banner: points at README feature section" % label,
          "README" in head and "feature section" in head)

main_ml = read("bin/main.ml")
for exit_name in ("sa_sigprocmask", "sa_sigpending",
                  "sa_signal_pending"):
    check("bin/main.ml calls %s" % exit_name,
          ("call @%s" % exit_name) in main_ml
          or ("call f \"%s\"" % exit_name) in main_ml
          or ("@%s(" % exit_name) in main_ml)
gate = read("test/run_tests.sh")
check("gate runs test/signals", "test/signals/run.py" in gate)
check("gate runs test/printexc_notty",
      "test/printexc_notty/run.py" in gate)

readme = read("README.md")
for rel in ("docs/UNIX-BEAR.md", "docs/SIGNALS-BEAR.md",
            "docs/NOTTY-BEAR.md"):
    line = [ln for ln in readme.splitlines()
            if ln.startswith("- " + rel)]
    check("README index marks %s historical" % rel,
          bool(line) and "历史" in line[0],
          line[0] if line else "no index line")
check("README still carries the feature section",
      "现在支持什么" in readme)
check("README scripts index lists this audit",
      "scripts/bear_request_ledger_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/bear_request_ledger_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
