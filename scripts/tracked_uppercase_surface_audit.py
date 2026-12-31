#!/usr/bin/env python3
"""Audit: uppercase letters live only on the known tracked names.

The tracked tree's uppercase surface was unpinned (found
2026-12-28): 1084 tracked files, exactly 33 carrying an uppercase
letter -- twenty docs/*.md in uppercase-hyphen shape, six
README.md, two vendored LICENSE.md, root CHANGELOG.md and
VERSION, and the three vendored camlinternal camelCase units in
stdlib. Every tracked .md is uppercase and no directory segment
is. tracked_path pins the path charset and case-fold collisions,
the ocaml/python source audits pin snake_case stems inside their
own extensions, and the markdown/docs audits pin headings and
the README index, but none pins the uppercase set as a whole: an
uppercase .py/.sh/.json landing quietly, an uppercase directory
segment, a new docs file breaking the uppercase-hyphen naming, or
a fourth camelCase exception would surface only at review or on
a case-sensitive checkout -- behind the memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 1084 (index entries, so an
  untracked scratch file cannot pad or trip the counts);
- the uppercase set is exactly the current 33, member for member;
- uppercase splits exactly .md 29, .ml 3, extensionless 1, and
  every tracked .md is uppercase;
- no directory segment carries uppercase;
- docs uppercase files are exactly twenty, each in
  uppercase-hyphen shape;
- README.md sits exactly at root, libraries, stdlib,
  scripts/wasm-browser, test/cyclic_probes and test/io; LICENSE.md exactly in the two
  vendored library trees;
- the only uppercase non-markdown files are VERSION and the
  three stdlib camlinternal units;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_uppercase_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
UPPERCASE = [
    "CHANGELOG.md",
    "README.md",
    "VERSION",
    "docs/CMI-REPRO.md",
    "docs/COMPILE-PERF.md",
    "docs/DCE-INCREMENTAL.md",
    "docs/DESIGN.md",
    "docs/NOTTY-BEAR.md",
    "docs/NOTTY-PRINTEXC-RESULT.md",
    "docs/RESULT.md",
    "docs/SA-NOTES.md",
    "docs/SEPARATE-SUPPLY.md",
    "docs/SEPLINK.md",
    "docs/SIGNALS-BEAR.md",
    "docs/SIGNALS-RESULT.md",
    "docs/SINGLE-TYPING.md",
    "docs/SPAWN-TRANSFORM.md",
    "docs/THREADS-RESULT.md",
    "docs/UNIT-CACHE.md",
    "docs/UNIX-BEAR.md",
    "docs/UNIX-GAPS.md",
    "docs/UNIX-RESULT.md",
    "docs/WORKER-POOL.md",
    "libraries/README.md",
    "libraries/notty/LICENSE.md",
    "libraries/uutf/LICENSE.md",
    "stdlib/README.md",
    "stdlib/camlinternalAtomic.ml",
    "stdlib/camlinternalFormat.ml",
    "scripts/wasm-browser/README.md",
    "stdlib/camlinternalFormatBasics.ml",
    "test/cyclic_probes/README.md",
    "test/io/README.md",
]
READMES = ["README.md", "libraries/README.md", "stdlib/README.md",
           "scripts/wasm-browser/README.md",
           "test/cyclic_probes/README.md", "test/io/README.md"]
LICENSES = ["libraries/notty/LICENSE.md",
            "libraries/uutf/LICENSE.md"]
NON_MD = ["VERSION", "stdlib/camlinternalAtomic.ml",
          "stdlib/camlinternalFormat.ml",
          "stdlib/camlinternalFormatBasics.ml"]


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
upper = sorted(p for p in tracked if any(c.isupper() for c in p))

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("uppercase set is exactly the known 33, member for member",
      upper == sorted(UPPERCASE),
      "extra %s missing %s" % (sorted(set(upper) - set(UPPERCASE)),
                               sorted(set(UPPERCASE) - set(upper))))
by_ext = collections.Counter(os.path.splitext(p)[1] or "(none)"
                             for p in upper)
check("uppercase splits exactly .md 29 / .ml 3 / extensionless 1",
      dict(by_ext) == {".md": 29, ".ml": 3, "(none)": 1},
      str(dict(by_ext)))
md = [p for p in tracked if p.endswith(".md")]
check("every tracked .md is uppercase, at least 29 of them",
      len(md) >= 29 and all(p in upper for p in md),
      str([p for p in md if p not in upper]))
upper_dirs = [p for p in tracked
              if any(c.isupper() for c in os.path.dirname(p))]
check("no directory segment carries uppercase",
      upper_dirs == [], str(upper_dirs))
docs = [p for p in upper if p.startswith("docs/")]
check("docs uppercase files are exactly twenty, hyphen shape",
      len(docs) == 20 and all(
          re.fullmatch(r"docs/[A-Z0-9]+(-[A-Z0-9]+)*\.md", p)
          for p in docs),
      str(docs))
check("README.md sits exactly at the known six places",
      sorted(p for p in tracked
             if os.path.basename(p) == "README.md") == sorted(READMES))
check("LICENSE.md sits exactly in the two vendored trees",
      sorted(p for p in tracked
             if os.path.basename(p) == "LICENSE.md") == sorted(LICENSES))
check("uppercase non-markdown is exactly VERSION plus camlinternal",
      sorted(p for p in upper if not p.endswith(".md"))
      == sorted(NON_MD),
      str([p for p in upper if not p.endswith(".md")]))
check("this audit itself is tracked and lowercase",
      "scripts/tracked_uppercase_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_uppercase_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_uppercase_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
