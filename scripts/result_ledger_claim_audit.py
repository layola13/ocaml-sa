#!/usr/bin/env python3
"""Audit: the RESULT ledger is labelled history, not current readings.

README's head said the current readings live in docs/RESULT.md
(found 2026-12-28), but RESULT's head is from day one: a local
project with no remote and no pushes, section two still in
progress, and early entries listing Typedtree, heap values,
closures, exceptions, floats and the standard library as not yet
done. All true when written. README's own docs index already
files RESULT under dated historical ledgers, so the head sentence
pointed readers at the ledger as the current surface. The ledger
keeps its readings; what changes is the label.

Pinned, 2026-12-28:
- RESULT opens with a status banner naming it dated readings,
  not the current surface, pointing at README's feature section;
- README's head no longer calls RESULT the current readings and
  names the feature section as the current surface instead;
- README's docs index marks RESULT historical;
- README still carries a feature section for the banner to
  point at, and its scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/result_ledger_claim_audit.py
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


head = read("docs/RESULT.md")[:1400]
check("RESULT banner: dated readings, not current surface",
      "dated readings" in head and "not the current surface" in head)
check("RESULT banner: points at README feature section",
      "README" in head and "feature section" in head)
check("RESULT banner: early not-yet-done claims are ledger entries",
      "ledger" in head)

readme = read("README.md")
readme_head = readme[:1200]
check("README head does not call RESULT the current readings",
      "当前读数见 docs/RESULT.md" not in readme_head)
check("README head names RESULT a historical ledger",
      "RESULT.md" in readme_head and "历史" in readme_head)
check("README head names the feature section the current surface",
      "现在支持什么" in readme_head)

line = [ln for ln in readme.splitlines()
        if ln.startswith("- docs/RESULT.md")]
check("README index marks RESULT historical",
      bool(line) and "历史" in line[0],
      line[0] if line else "no index line")
check("README still carries the feature section",
      "现在支持什么" in readme)
check("README scripts index lists this audit",
      "scripts/result_ledger_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/result_ledger_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
