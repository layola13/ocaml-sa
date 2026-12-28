#!/usr/bin/env python3
"""Audit: DESIGN and SA-NOTES labelled, early claims dated.

README's docs index groups docs/DESIGN.md and docs/SA-NOTES.md
under contracts and design (current caliber), but neither
opened with a status banner (found 2026-12-28). DESIGN's
roadmap section was already repaired and pinned by
design_roadmap_claim_audit.py, yet its early sections still
speak in the present tense of their day: structural types
such as strings refused loudly, the heap model still waiting
on a muse ruling (relay 59753). SA-NOTES is the day-one
(2026-12-17) first-section notebook: first version takes
literals only, closures are not first-version work, sa_std
cannot be referenced yet. README's feature section claims a
real GC, closures, strings and the sa_std mapping, so a
reader following the two heads would take the heap and
closures for undecided. The notes stay as the record; what
changes is the label.

Pinned, 2026-12-28:
- both notes open with a status banner saying the early
  present-tense / first-version claims are a dated record,
  not the current surface, and pointing at README's feature
  section;
- each note still carries its early claim, so the banner's
  claim stays checkable against the text;
- README's feature section still claims the real collector
  and closures, so the banners cannot drift ahead of the
  shipped surface;
- README's docs index marks both notes' early claims as
  history; README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/design_notes_claim_audit.py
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
    ("docs/DESIGN.md", "堆模型还在等 muse 裁决",
     "前段现在时声称为逐节历史记录"),
    ("docs/SA-NOTES.md", "不是第一版的事",
     "第一版声称为历史记录"),
)
for rel, early_claim, index_mark in NOTES:
    text = read(rel)
    head = text[:700]
    check("%s banner: early claims a dated record" % rel,
          "状态横幅" in head and "不是当前面" in head)
    check("%s banner: points at README feature section" % rel,
          "README" in head and "现在支持什么" in head)
    check("%s still carries its early claim" % rel,
          early_claim in text)

readme = read("README.md")
check("README still claims the real collector",
      "堆有真收集器" in readme)
check("README still claims closures on the surface",
      "闭包" in readme)
lines = readme.splitlines()
for rel, _claim, index_mark in NOTES:
    idx = [i for i, ln in enumerate(lines)
           if ln.startswith("- " + rel)]
    window = "\n".join(lines[idx[0]:idx[0] + 2]) if idx else ""
    check("README index marks %s early claims history" % rel,
          index_mark in window,
          window or "no index line")
check("README scripts index lists this audit",
      "scripts/design_notes_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/design_notes_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
