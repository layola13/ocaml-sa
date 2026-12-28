#!/usr/bin/env python3
"""Audit: every docs/*.md is named in the README docs index.

docs/ holds the design, the compile-time ledger, the separate
supply contract other backends consume, and per-section readings.
README's layout section described the directory in one generic
line and named only a few of the files, so most of docs/ was
undiscoverable from the README -- including
docs/SEPARATE-SUPPLY.md, the chunk contract written for ruili's
emit_c, which a reader arriving from the README could not find
at all (2026-12-28). A new doc could land, be the only place a
contract is written down, and stay invisible; a deleted doc
could stay promised by the index.

Pinned, 2026-12-28:
- README has a docs index section, and the docs/NAME.md entries
  in it are exactly the docs/*.md files on disk, each once;
- every index entry carries a one-line description after the
  path, so the index says what each doc is for;
- every doc on disk opens with an H1 title, so the index entry
  and the document itself both say what it is;
- every docs/NAME.md pointer in production sources (bin/,
  compile.sh, non-audit scripts/, libraries/) names a file that
  exists -- bin/spawn_plan.ml pointed at docs/SPAWN-DISABLED.md
  for why the plan pgid stays 0, a file that never existed; the
  explanation lives in docs/SPAWN-TRANSFORM.md, and nothing
  caught the dead pointer (2026-12-28). Audit scripts are out
  of the scan: their docstrings use docs/NAME.md as a placeholder
  shape, not a pointer;
- the same scan covers every repo path pointer in production
  sources (test/, examples/, docs/, scripts/, bin/, libraries/,
  underscores and lowercase included): the first cut of the docs
  scan only matched uppercase-and-hyphen names, so
  scripts/split_units.py pointing at docs/OBJECT_MODE.md escaped
  it entirely, and test/scripts/bin pointers were never checked
  at all -- a rename or deletion would leave comments pointing
  at nothing (2026-12-28). The one external pointer,
  docs/OBJECT_MODE.md, lives in ocaml-sci and must say so on the
  same line; no other missing path is allowed.

Run: python3 scripts/docs_catalog_audit.py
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
              for p in glob.glob(os.path.join(ROOT, "docs", "*.md")))
readme = read("README.md")

m = re.search(r"^### docs/ 索引\s*$(.*?)(?=^## |\Z)", readme,
              re.M | re.S)
check("README has a docs index section", m is not None)
section = m.group(1) if m else ""

entries = re.findall(r"^- (docs/([A-Za-z0-9_.-]+\.md))\s*(.*)$",
                     section, re.M)
indexed = [name for _, name, _ in entries]
check("index entries are exactly the docs on disk",
      sorted(indexed) == disk,
      "indexed-only=%s disk-only=%s"
      % (sorted(set(indexed) - set(disk)),
         sorted(set(disk) - set(indexed))))
check("no doc is indexed twice",
      len(indexed) == len(set(indexed)),
      "dupes=%s" % sorted({n for n in indexed
                            if indexed.count(n) > 1}))
for path, name, desc in entries:
    check("index describes %s" % name, len(desc.strip()) >= 4,
          "description too short: %r" % desc)
    check("indexed path exists: %s" % path,
          os.path.isfile(os.path.join(ROOT, path)))
for name in disk:
    first = ""
    for line in read(os.path.join("docs", name)).splitlines():
        if line.strip():
            first = line.strip()
            break
    check("%s opens with an H1 title" % name,
          first.startswith("# "), "first line: %r" % first[:60])

prod = sorted(glob.glob(os.path.join(ROOT, "bin", "*.ml")))
prod.append(os.path.join(ROOT, "compile.sh"))
prod += sorted(p for p in glob.glob(os.path.join(ROOT, "scripts", "*.py"))
               if not os.path.basename(p).endswith("_audit.py"))
prod += sorted(glob.glob(os.path.join(ROOT, "libraries", "*", "*.ml")))
pointers = {}
external = []
path_re = re.compile(
    r"\b((?:test|examples|docs|scripts|bin|libraries)"
    r"/[A-Za-z0-9_./-]+\.(?:py|ml|mli|md|sh|txt|sa))\b")
for path in prod:
    with open(path, errors="ignore") as f:
        for line in f:
            for ref in path_re.findall(line):
                if ref == "docs/OBJECT_MODE.md":
                    external.append((os.path.relpath(path, ROOT), line))
                else:
                    pointers.setdefault(ref, []).append(
                        os.path.relpath(path, ROOT))
for ref in sorted(pointers):
    check("production pointer %s exists" % ref,
          os.path.isfile(os.path.join(ROOT, ref)),
          "pointed at by %s" % ", ".join(sorted(set(pointers[ref]))))
check("external pointer docs/OBJECT_MODE.md is the only one",
      len(external) == 1
      and external[0][0] == "scripts/split_units.py",
      "found %s" % [(p, l.strip()[:60]) for p, l in external])
check("external pointer says it lives in ocaml-sci",
      bool(external) and "in ocaml-sci" in external[0][1],
      "line: %r" % (external[0][1].strip()[:80] if external else ""))

print("%d checks, %d failed"
      % (3 + 2 * len(entries) + len(disk) + len(pointers) + 2,
         len(FAILS)))
sys.exit(1 if FAILS else 0)
