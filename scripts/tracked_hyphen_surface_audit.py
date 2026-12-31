#!/usr/bin/env python3
"""Audit: hyphens in tracked paths stay in their known homes.

The tracked tree's hyphen surface was unpinned (found
2026-12-28): of 1084 tracked files exactly 61 paths carry a
hyphen -- the two wasm harness trees scripts/wasm-browser (26)
and scripts/wasm-ci (8), seventeen uppercase-hyphen docs/*.md,
five patches/ files, two workflow files, dune-project,
scripts/setup-toolchain.sh and test/last-run.txt. Only the two
wasm harness directory segments carry one, and no .ml/.mli/.json
source or spec does
(OCaml module names cannot, and the script tree uses
underscores). tracked_path only pins the charset including the
hyphen and tracked_uppercase only the docs uppercase-hyphen
shape, so neither pins where hyphens may live: an .ml landing
with a hyphen in its name (illegal module name, explodes only
at build), a new hyphenated directory, or a hyphenated script
outside patches/ would surface only at review or a real run --
behind the memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 1084 (index entries, so an
  untracked scratch file cannot pad or trip the counts);
- hyphen paths are exactly the current 61, by home:
  scripts/wasm-browser 26, docs 17, scripts/wasm-ci 8,
  patches 5, workflows 2, and root/scripts/test one each;
- hyphen directory segments are exactly the two wasm harness
  trees;
- .ml, .mli and .json carry no hyphen at all; hyphen kinds are
  exactly mjs 31, md 18, sh 3, yml 2, py 2, patch 2, html 1,
  txt 1 and the extensionless dune-project;
- multi-hyphen basenames are exactly the known five;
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
SINGLETONS = [".github/workflows/ococ-release.yml",
              ".github/workflows/ococ-wasm-v2-probe.yml",
              "dune-project", "scripts/setup-toolchain.sh",
              "test/last-run.txt"]
MULTI = [".github/workflows/ococ-wasm-v2-probe.yml",
         "docs/NOTTY-PRINTEXC-RESULT.md",
         "patches/catalog-raw-194.py",
         "scripts/wasm-ci/run-mem-lib.mjs",
         "scripts/wasm-ci/run-mem-lib.test.mjs"]
KIND_COUNTS = {"mjs": 31, "md": 18, "sh": 3, "yml": 2, "py": 2,
               "patch": 2, "html": 1, "txt": 1, "(none)": 1}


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


check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("hyphen paths are exactly 61", len(hyphen) == 61,
      "%d: %s" % (len(hyphen), hyphen))
check("hyphen homes are the known split",
      homes == collections.Counter({"scripts/wasm-browser": 26,
                                    "docs": 17,
                                    "scripts/wasm-ci": 8,
                                    "patches": 5,
                                    ".github/workflows": 2, ".": 1,
                                    "scripts": 1, "test": 1}),
      str(dict(homes)))
check("the singleton hyphen paths are the known ones",
      sorted(p for p in hyphen
             if os.path.dirname(p) not in (
                 "docs", "patches", "scripts/wasm-browser",
                 "scripts/wasm-ci"))
      == sorted(SINGLETONS),
      str([p for p in hyphen
           if os.path.dirname(p) not in (
               "docs", "patches", "scripts/wasm-browser",
               "scripts/wasm-ci")]))
check("hyphen directory segments are exactly the wasm trees",
      sorted(set(seg for p in tracked
                 for seg in p.split("/")[:-1] if "-" in seg))
      == ["wasm-browser", "wasm-ci"],
      str(sorted(set(seg for p in tracked
                     for seg in p.split("/")[:-1]
                     if "-" in seg))))
check("no .ml/.mli/.json carries a hyphen",
      not [p for p in hyphen
           if p.endswith((".ml", ".mli", ".json"))],
      str([p for p in hyphen if p.endswith((".ml", ".mli", ".json"))]))
check("hyphen kinds are exactly the known counts",
      collections.Counter(kind_of(p) for p in hyphen)
      == collections.Counter(KIND_COUNTS),
      str(dict(collections.Counter(kind_of(p) for p in hyphen))))
check("multi-hyphen basenames are exactly the known five",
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
