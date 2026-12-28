#!/usr/bin/env python3
"""Audit: README tier size readings carry their baseline.

The cold/hot compile section compares the density and
regalloc tiers with ococ 192 size readings (density strip
about 103.7MB, regalloc about 69.4MB, whole-stack combo
about 56.1MB, separate cold compile about 221.6s) without
saying they are dated. The quickstart step 5 already carries
the ococ 194 readings (density about 84.8MB, regalloc
whole-stack v0.1.87 strip 34,940,888 B), so a reader of the
tier section alone takes the 192 gap as the current one.

Pinned, 2026-12-28:
- both tier bullets mark their size readings as ococ 192
  dated readings and point at step 5 for the 194 numbers;
- the 194 current numbers stay in step 5, so the pointer
  cannot dangle;
- the old 192 numbers never appear without the dated mark
  in the same bullet;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tier_size_claim_audit.py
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


readme = read("README.md")
flat = " ".join(readme.split())

# The tier bullets live between this heading and the defcache
# paragraph; scope the dated-mark checks to that slice.
start = flat.find("两档后端开关的区别")
end = flat.find("defcache", start)
tier = flat[start:end] if start != -1 and end != -1 else ""
check("tier section found", bool(tier))
check("density bullet marks 103.7MB as ococ 192 dated reading",
      tier.count("192 年代读数") >= 2 and "103.7MB" in tier)
check("regalloc bullet marks 69.4MB/56.1MB as ococ 192 dated",
      tier.count("192 年代读数") >= 2
      and "69.4MB" in tier and "56.1MB" in tier)
check("tier section points at step 5 for 194 current readings",
      "194 当前读数见上面第 5 步" in tier)

check("step 5 keeps 194 density current reading",
      "strip 后约 84.8 MB" in flat)
check("step 5 keeps 194 regalloc whole-stack current reading",
      "strip 34,940,888 B" in flat)
check("old 192 numbers appear nowhere outside the tier section",
      flat.count("103.7MB") == tier.count("103.7MB")
      and flat.count("56.1MB") == tier.count("56.1MB"))

check("README scripts index lists this audit",
      "scripts/tier_size_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/tier_size_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
