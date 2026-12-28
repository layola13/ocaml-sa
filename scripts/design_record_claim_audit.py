#!/usr/bin/env python3
"""Audit: design notes labelled design-current, readings-dated.

README's docs index groups docs/SEPLINK.md, docs/UNIT-CACHE.md,
docs/DCE-INCREMENTAL.md, docs/SINGLE-TYPING.md,
docs/WORKER-POOL.md and docs/CMI-REPRO.md under contracts and
design (current caliber), but none of the six opened with a
status banner (found 2026-12-28) and their readings sit on old
baselines: UNIT-CACHE, DCE-INCREMENTAL, SINGLE-TYPING and
WORKER-POOL name ococ 0.1.24 with 262 units, CMI-REPRO names
ococ 0.1.42, SEPLINK headlines an 87-module probe. The design
rationale is still the current caliber; the readings are not,
and a reader following the index would take old-baseline
numbers for the current compile surface. The notes stay as the
record; what changes is the label.

Pinned, 2026-12-28:
- all six notes open with a status banner saying the design
  rationale is current, the readings are a dated section
  record on the baseline named below, not the current
  surface, and pointing at README's feature section;
- each note still names its old baseline, so the banner's
  claim stays checkable against the text;
- README's docs index marks all six readings as section
  history;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/design_record_claim_audit.py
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


NOTES = (
    ("docs/SEPLINK.md", "87"),
    ("docs/UNIT-CACHE.md", "0.1.24"),
    ("docs/DCE-INCREMENTAL.md", "0.1.24"),
    ("docs/SINGLE-TYPING.md", "0.1.24"),
    ("docs/WORKER-POOL.md", "0.1.24"),
    ("docs/CMI-REPRO.md", "0.1.42"),
)
for rel, baseline in NOTES:
    text = read(rel)
    head = text[:900]
    check("%s banner: design rationale current" % rel,
          "design rationale" in head and "current" in head)
    check("%s banner: readings a dated section record" % rel,
          "dated section record" in head
          and "not the current surface" in head)
    check("%s banner: points at README feature section" % rel,
          "README" in head and "feature section" in head)
    check("%s still names its baseline %s" % (rel, baseline),
          baseline in text)

readme = read("README.md")
lines = readme.splitlines()
for rel, _baseline in NOTES:
    idx = [i for i, ln in enumerate(lines)
           if ln.startswith("- " + rel)]
    window = "\n".join(lines[idx[0]:idx[0] + 2]) if idx else ""
    check("README index marks %s readings history" % rel,
          "读数为分节历史记录" in window,
          window or "no index line")
check("README still carries the feature section",
      "现在支持什么" in readme)
check("README scripts index lists this audit",
      "scripts/design_record_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/design_record_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
