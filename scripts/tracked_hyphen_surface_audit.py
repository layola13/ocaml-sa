#!/usr/bin/env python3
"""Audit: hyphens in tracked paths stay in their known homes.

The tracked tree's hyphen surface was unpinned (found
2026-12-28): of 707 tracked files exactly 26 paths carry a
hyphen -- seventeen uppercase-hyphen docs/*.md, five patches/
files, .github/workflows/ococ-release.yml, dune-project,
scripts/setup-toolchain.sh and test/last-run.txt. No directory
segment carries one, and no .ml/.mli/.json source or spec does
(OCaml module names cannot, and the script tree uses
underscores). tracked_path only pins the charset including the
hyphen and tracked_uppercase only the docs uppercase-hyphen
shape, so neither pins where hyphens may live: an .ml landing
with a hyphen in its name (illegal module name, explodes only
at build), a new hyphenated directory, or a hyphenated script
outside patches/ would surface only at review or a real run --
behind the memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 707 (index entries, so an
  untracked scratch file cannot pad or trip the counts);
- hyphen paths are exactly the current 26, by home: docs 17,
  patches 5, and the four singletons named above;
- no directory segment carries a hyphen;
- .ml, .mli and .json carry no hyphen at all; hyphen kinds are
  exactly md 17, sh 3, patch 2, yml 1, py 1, txt 1 and the
  extensionless dune-project;
- multi-hyphen basenames are exactly docs/NOTTY-PRINTEXC-RESULT.md
  and patches/catalog-raw-194.py;
- every docs hyphen file is uppercase-hyphen .md shape, and
  every patches hyphen file names its ococ baseline digits;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_hyphen_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
SINGLETONS = [".github/workflows/ococ-release.yml", "dune-project",
              "scripts/setup-toolchain.sh", "test/last-run.txt"]
MULTI = ["docs/NOTTY-PRINTEXC-RESULT.md", "patches/catalog-raw-194.py"]
KIND_COUNTS = {"md": 17, "sh": 3, "patch": 2, "yml": 1, "py": 1,
               "txt": 1, "(none)": 1}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
hyphen = [p for p in tracked if "-" in p]
homes = collections.Counter(os.path.dirname(p) or "." for p in hyphen)


def kind_of(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[1] if "." in base else "(none)"


check("tracked census at least 707", len(tracked) >= 707,
      "%d tracked" % len(tracked))
check("hyphen paths are exactly 26", len(hyphen) == 26,
      "%d: %s" % (len(hyphen), hyphen))
check("hyphen homes are docs 17, patches 5, four singletons",
      homes == collections.Counter({"docs": 17, "patches": 5,
                                    ".github/workflows": 1, ".": 1,
                                    "scripts": 1, "test": 1}),
      str(dict(homes)))
check("the four singleton hyphen paths are the known ones",
      sorted(p for p in hyphen
             if os.path.dirname(p) not in ("docs", "patches"))
      == sorted(SINGLETONS),
      str([p for p in hyphen
           if os.path.dirname(p) not in ("docs", "patches")]))
check("no directory segment carries a hyphen",
      not [p for p in tracked
           if any("-" in seg for seg in p.split("/")[:-1])],
      str([p for p in tracked
           if any("-" in seg for seg in p.split("/")[:-1])]))
check("no .ml/.mli/.json carries a hyphen",
      not [p for p in hyphen
           if p.endswith((".ml", ".mli", ".json"))],
      str([p for p in hyphen if p.endswith((".ml", ".mli", ".json"))]))
check("hyphen kinds are exactly the known counts",
      collections.Counter(kind_of(p) for p in hyphen)
      == collections.Counter(KIND_COUNTS),
      str(dict(collections.Counter(kind_of(p) for p in hyphen))))
check("multi-hyphen basenames are exactly the known two",
      sorted(p for p in hyphen if os.path.basename(p).count("-") > 1)
      == sorted(MULTI),
      str([p for p in hyphen if os.path.basename(p).count("-") > 1]))
check("docs hyphen files are uppercase-hyphen .md shape",
      all(re.fullmatch(r"docs/[A-Z]+(-[A-Z]+)+\.md", p)
          for p in hyphen if p.startswith("docs/")),
      str([p for p in hyphen if p.startswith("docs/")
           and not re.fullmatch(r"docs/[A-Z]+(-[A-Z]+)+\.md", p)]))
check("patches hyphen files name their ococ baseline digits",
      all(re.search(r"\d{3}", os.path.basename(p))
          for p in hyphen if p.startswith("patches/")),
      str([p for p in hyphen if p.startswith("patches/")
           and not re.search(r"\d{3}", os.path.basename(p))]))
check("this audit itself is tracked and hyphen-free",
      "scripts/tracked_hyphen_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_hyphen_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_hyphen_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
