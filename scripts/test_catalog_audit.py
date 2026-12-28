#!/usr/bin/env python3
"""Audit: every test/ top-level entry is named in the README index.

test/ holds 53 top-level entries -- the gate script, differential
corpora,specialised gate scripts, manual probes and data files -- but
README's layout section described the directory in one generic
line and named only seven of them, so from the repository
entrance there was no way to tell what is in test/, which pieces
are corpora, which are gate scripts, and which are manual probes
or data (2026-12-28). gate_coverage_audit already pins that
every test is in the gate or manual on purpose; this audit pins
the entrance index, so a new test directory or data file cannot
land invisible and a deleted one cannot stay promised.

Pinned, 2026-12-28:
- README has a test index section, and the test/NAME entries in
  it are exactly the test/ top-level entries on disk (build
  residue __pycache__/_work and dotfiles excluded), each once;
- every index entry carries a one-line description after the
  path, so the index says what each entry is for;
- every top-level test/*.py and test/*.sh opens with a shebang,
  so each runnable test says its interpreter.

Run: python3 scripts/test_catalog_audit.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


disk = sorted(e for e in os.listdir(os.path.join(ROOT, "test"))
              if e not in ("__pycache__", "_work")
              and not e.startswith("."))
readme = read("README.md")

m = re.search(r"^### test/ 索引\s*$(.*?)(?=^## |\Z)", readme,
              re.M | re.S)
check("README has a test index section", m is not None)
section = m.group(1) if m else ""

entries = re.findall(r"^- (test/([A-Za-z0-9_.-]+)/?)\s*(.*)$",
                     section, re.M)
indexed = [name for _, name, _ in entries]
check("index entries are exactly the test entries on disk",
      sorted(indexed) == disk,
      "indexed-only=%s disk-only=%s"
      % (sorted(set(indexed) - set(disk)),
         sorted(set(disk) - set(indexed))))
check("no test entry is indexed twice",
      len(indexed) == len(set(indexed)),
      "dupes=%s" % sorted({n for n in indexed
                            if indexed.count(n) > 1}))
for path, name, desc in entries:
    check("index describes %s" % name, len(desc.strip()) >= 4,
          "description too short: %r" % desc)
    check("indexed path exists: %s" % path,
          os.path.exists(os.path.join(ROOT, path)))
runnable = sorted(os.path.basename(p)
                  for pat in ("*.py", "*.sh")
                  for p in glob.glob(os.path.join(ROOT, "test", pat)))
for name in runnable:
    first = read(os.path.join("test", name)).splitlines()
    check("%s opens with a shebang" % name,
          bool(first) and first[0].startswith("#!"),
          "first line: %r" % (first[0][:60] if first else ""))

print("%d checks, %d failed" % (3 + 2 * len(entries) + len(runnable),
                                len(FAILS)))
sys.exit(1 if FAILS else 0)
