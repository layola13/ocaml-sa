#!/usr/bin/env python3
"""Audit: tracked paths avoid Windows-reserved and case-variant names.

tracked_path_surface_audit pins ASCII, charset, space-free paths
and no full-path case-fold collisions, but three checkout hazards
pass it (found 2026-12-28): a component named CON, AUX, NUL,
COM1 or LPT1 (with any extension) is a reserved device name on
Windows and cannot be checked out at all; directory components
differing only by case (Test/ beside test/) merge into one
directory on a case-insensitive filesystem even when no full
path collides; and basename case variants in different
directories (Foo.ml beside foo.ml) confuse case-insensitive
tooling and search. The tracked tree currently has none of
these: 717 paths, charset exactly -./0-9, uppercase minus J/Q/Z,
underscore and a-z, no reserved component, no case variant at
any component level. Each hazard would surface only on someone
else's Windows or macOS checkout -- behind the memory gate,
later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 718 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- no path component's stem is a Windows reserved device name
  (CON/PRN/AUX/NUL/COM1-9/LPT1-9, any case, any extension);
- directory components have no case-only variants, and neither
  do basenames across directories;
- the path charset is exactly the current set (no J/Q/Z
  uppercase, no other punctuation ever appears);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_portable_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
RESERVED = ({"con", "prn", "aux", "nul"}
            | {"com%d" % i for i in range(1, 10)}
            | {"lpt%d" % i for i in range(1, 10)})
CHARSET = set("-./0123456789ABCDEFGHIKLMNOPRSTUVWXY_"
              "abcdefghijklmnopqrstuvwxyz")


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

check("tracked census at least 718", len(tracked) >= 718,
      "%d tracked" % len(tracked))

reserved = [p for p in tracked for seg in p.split("/")
            if seg.split(".")[0].lower() in RESERVED]
check("no Windows reserved device-name component",
      reserved == [], str(reserved[:5]))

dir_variants = {}
for p in tracked:
    for seg in p.split("/")[:-1]:
        dir_variants.setdefault(seg.lower(), set()).add(seg)
bad_dirs = {k: sorted(v) for k, v in dir_variants.items()
            if len(v) > 1}
check("directory components have no case-only variants",
      bad_dirs == {}, str(bad_dirs))

base_variants = {}
for p in tracked:
    base = os.path.basename(p)
    base_variants.setdefault(base.lower(), set()).add(base)
bad_bases = {k: sorted(v) for k, v in base_variants.items()
             if len(v) > 1}
check("basenames have no case-only variants across directories",
      bad_bases == {}, str(bad_bases))

charset = set("".join(tracked))
check("path charset is exactly the current set",
      charset == CHARSET,
      "extra %s missing %s" % (sorted(charset - CHARSET),
                                sorted(CHARSET - charset)))
check("this audit itself is tracked",
      "scripts/tracked_portable_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_portable_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_portable_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
