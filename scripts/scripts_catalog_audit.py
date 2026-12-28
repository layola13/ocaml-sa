#!/usr/bin/env python3
"""Audit: every scripts/* file is named in the README scripts index.

scripts/ mixes three kinds of thing -- build-path pieces compile.sh
calls on every build, the static audits ci.yml runs, and manual
tools run by hand (release, push, spawn census). README's layout
section described the directory in one generic line and named only
three of the files, so the rest were discoverable only sideways,
through compile.sh, ci.yml or docs; github_release.py, push_inc.py
and the two spawn_census scripts were named in none of those, so
from the repository entrance they did not exist, and nothing said
which scripts a build depends on and which are hand tools
(2026-12-28). A new script could land on the build path, or a
manual tool could rot, with no index entry to notice either.

Pinned, 2026-12-28:
- README has a scripts index section, and the scripts/NAME
  entries in it are exactly the scripts/*.py and scripts/*.sh
  files on disk, each once;
- every index entry carries a one-line description after the
  path, so the index says what each script is for;
- every script on disk opens with a shebang, so each one is
  runnable as named and says its interpreter.

Run: python3 scripts/scripts_catalog_audit.py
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


disk = sorted(os.path.basename(p)
              for pat in ("*.py", "*.sh")
              for p in glob.glob(os.path.join(ROOT, "scripts", pat)))
readme = read("README.md")

m = re.search(r"^### scripts/ 索引\s*$(.*?)(?=^## |\Z)", readme,
              re.M | re.S)
check("README has a scripts index section", m is not None)
section = m.group(1) if m else ""

entries = re.findall(r"^- (scripts/([A-Za-z0-9_.-]+\.(?:py|sh)))\s*(.*)$",
                     section, re.M)
indexed = [name for _, name, _ in entries]
check("index entries are exactly the scripts on disk",
      sorted(indexed) == disk,
      "indexed-only=%s disk-only=%s"
      % (sorted(set(indexed) - set(disk)),
         sorted(set(disk) - set(indexed))))
check("no script is indexed twice",
      len(indexed) == len(set(indexed)),
      "dupes=%s" % sorted({n for n in indexed
                            if indexed.count(n) > 1}))
for path, name, desc in entries:
    check("index describes %s" % name, len(desc.strip()) >= 4,
          "description too short: %r" % desc)
    check("indexed path exists: %s" % path,
          os.path.isfile(os.path.join(ROOT, path)))
for name in disk:
    first = read(os.path.join("scripts", name)).splitlines()
    check("%s opens with a shebang" % name,
          bool(first) and first[0].startswith("#!"),
          "first line: %r" % (first[0][:60] if first else ""))

print("%d checks, %d failed" % (3 + 2 * len(entries) + len(disk),
                                len(FAILS)))
sys.exit(1 if FAILS else 0)
