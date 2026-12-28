#!/usr/bin/env python3
"""Audit: CHANGELOG.md is a complete, ordered version ledger.

CHANGELOG.md is the version ledger: one section per 0.1.x release,
newest first, each with its readings. version_pin_audit pins the
VERSION file against README's current-version lines, but nothing
looked at the ledger itself (checked 2026-12-28): bumping VERSION
without adding a changelog section, skipping or duplicating a
section number, inverting the order, or landing an empty section
would all stay green, and the ledger would rot silently.

Pinned, 2026-12-28:
- the file opens with an H1 and a preamble naming the 0.1.x
  scheme before the first section;
- section headings are exactly 0.1.<VERSION x> down to 0.1.0,
  strictly descending by one: no skipped, duplicated or extra
  numbers, and the top section is the current VERSION;
- every section has a title after the version and a non-empty
  body;
- README's layout section names CHANGELOG.md, so the ledger
  stays discoverable from the repository map.

Run: python3 scripts/changelog_audit.py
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
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


version = read("VERSION").strip()
vm = re.fullmatch(r"0\.1\.(\d+)", version)
check("VERSION is 0.1.x", vm is not None, "VERSION=%r" % version)
top_x = int(vm.group(1)) if vm else -1

changelog = read("CHANGELOG.md")
lines = changelog.splitlines()
check("CHANGELOG opens with an H1",
      bool(lines) and lines[0].startswith("# "),
      "first line: %r" % (lines[0] if lines else ""))

# Sections: "## 0.1.N — title" headings and the body up to the
# next heading.
sections = []
preamble = []
current = None
for line in lines[1:]:
    hm = re.match(r"^## (\S+)\s*(?:—|-)?\s*(.*)$", line)
    if hm:
        current = [hm.group(1), hm.group(2).strip(), []]
        sections.append(current)
    elif current is None:
        preamble.append(line)
    else:
        current[2].append(line)

check("preamble names the 0.1.x scheme",
      "0.1.x" in "\n".join(preamble))
check("CHANGELOG has sections", bool(sections))

numbers = []
for ver, title, body in sections:
    sm = re.fullmatch(r"0\.1\.(\d+)", ver)
    check("section heading is 0.1.x: %s" % ver, sm is not None)
    numbers.append(int(sm.group(1)) if sm else -1)
    check("section %s has a title" % ver, len(title) >= 4,
          "title=%r" % title)
    check("section %s body is non-empty" % ver,
          any(l.strip() for l in body))

expected = list(range(top_x, -1, -1))
check("sections run VERSION down to 0.1.0, no skip or dupe",
      numbers == expected,
      "got head=%s tail=%s count=%d, want %d sections %s..0"
      % (numbers[:3], numbers[-3:], len(numbers),
         len(expected), top_x))

readme = read("README.md")
m = re.search(r"^- CHANGELOG\.md\s+(.+)$", readme, re.M)
check("README layout names CHANGELOG.md with a description",
      m is not None and len(m.group(1).strip()) >= 4)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
