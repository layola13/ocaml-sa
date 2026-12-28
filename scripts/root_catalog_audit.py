#!/usr/bin/env python3
"""Audit: README's layout section names every top-level entry.

The layout section is the repository map a new reader (or a peer
backend author) starts from. On 2026-12-28 it claimed bin/ was a
single main.ml while bin/ actually held main.ml, dce.ml and
spawn_plan.ml, and it never named the tracked top-level files
CHANGELOG.md, VERSION, dune-project or .gitignore at all. A new
top-level directory could land invisible, and a stale claim about
the frontend's shape could stay green.

Pinned, 2026-12-28:
- README has a layout section, and its entries are exactly the
  tracked top-level entries (git ls-files first components), each
  once, each with a description;
- the bin/ entry names every bin/*.ml module on disk, so the
  frontend's shape claim cannot drift from the modules present.

Run: python3 scripts/root_catalog_audit.py
"""
import glob
import os
import re
import subprocess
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


try:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                         capture_output=True, text=True, timeout=30)
    tracked = sorted({p.split("/")[0] for p in out.stdout.splitlines()
                      if p.strip()})
except Exception:
    tracked = []
if not tracked:
    tracked = sorted(n for n in os.listdir(ROOT)
                     if n not in (".git", "_build"))

readme = read("README.md")
m = re.search(r"^## 仓库里有什么\s*$(.*?)(?=^### |^## |\Z)",
              readme, re.M | re.S)
check("README has a layout section", m is not None)
section = m.group(1) if m else ""

# Entries: "- NAME description" plus indented continuation lines.
entries = []
for line in section.splitlines():
    em = re.match(r"^- (\S+)\s*(.*)$", line)
    if em:
        entries.append([em.group(1).rstrip("/"), em.group(2)])
    elif entries and line.startswith("  ") and line.strip():
        entries[-1][1] += " " + line.strip()
names = [n for n, _ in entries]
check("layout entries are exactly the tracked top level",
      sorted(names) == tracked,
      "layout-only=%s disk-only=%s"
      % (sorted(set(names) - set(tracked)),
         sorted(set(tracked) - set(names))))
check("no top-level entry is listed twice",
      len(names) == len(set(names)),
      "dupes=%s" % sorted({n for n in names if names.count(n) > 1}))
for name, desc in entries:
    check("layout describes %s" % name, len(desc.strip()) >= 4,
          "description too short: %r" % desc)
    check("layout path exists: %s" % name,
          os.path.exists(os.path.join(ROOT, name)))

bin_desc = dict(entries).get("bin", "")
for mod in sorted(glob.glob(os.path.join(ROOT, "bin", "*.ml"))):
    base = os.path.basename(mod)
    check("bin/ entry names %s" % base, base in bin_desc,
          "bin description: %r" % bin_desc[:80])

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
