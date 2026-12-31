#!/usr/bin/env python3
"""Audit: blank-line runs and file-edge blanks stay bounded.

The tracked tree's blank surface was unpinned (found
2026-12-28): of 727 tracked files, 713 decode as UTF-8 (the
fourteen .cmi/.cmo fixtures do not), the longest run of blank
lines anywhere is exactly three, in exactly four files
(bin/main.ml, stdlib/format.ml, stdlib/seq.ml and
test/snapshot/prog.sa.expected), no file starts with a blank
line, and trailing blank lines sit in exactly six files (the
three notty_uucp files and the two komodo patch files at one
each -- the patch tail line is a lone space -- and
test/signals/exits_shim.c at two).  tracked_line pins tabs, trailing space and line
length, tracked_final pins final-newline shape, but neither
pins blank runs or edge blanks: a paste or a generator change
that pads a source or golden with a long blank run, or opens a
file on a blank line, is pure diff noise and golden bloat that
surfaces only at review, later still under the memory gate.

Pinned, 2026-12-28 (counts include this audit itself, whose
own longest blank run is two):
- tracked census at least 728, UTF-8-decodable at least 714
  (index paths, so an untracked scratch file cannot pad or
  trip the counts);
- no decodable file has a blank run longer than three, and
  the three-run set is exactly the five known files;
- longest-run distribution floors: run 0 at least 296, run 1
  at least 253, run 2 at least 161;
- no decodable file starts with a blank line;
- trailing blank lines appear in exactly the six known
  files, at the known counts;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/blank_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
THREE_RUN = {
    "bin/main.ml",
    "scripts/workflow_surface_audit.py",
    "stdlib/format.ml",
    "stdlib/seq.ml",
    "test/snapshot/prog.sa.expected",
}
TRAILING = {
    "libraries/notty/notty_uucp.ml": 1,
    "libraries/notty/notty_uucp.mli": 1,
    "libraries/notty/notty_uucp_data.mli": 1,
    "patches/komodo192-v74.patch": 1,
    "patches/komodo194-v75.patch": 1,
    "test/signals/exits_shim.c": 2,
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_bytes(rel):
    with open(os.path.join(ROOT, rel), "rb") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 728", len(tracked) >= 728,
      "%d tracked" % len(tracked))
check("this audit itself is tracked",
      "scripts/blank_surface_audit.py" in tracked)

dist = collections.Counter()
three_run, over, lead_blank, trailing = set(), [], [], {}
decodable = 0
for path in tracked:
    try:
        text = read_bytes(path).decode("utf-8")
    except UnicodeDecodeError:
        continue
    decodable += 1
    lines = text.splitlines()
    if lines and lines[0].strip() == "" and text.strip():
        lead_blank.append(path)
    run = best = 0
    for line in lines:
        run = run + 1 if line.strip() == "" else 0
        best = max(best, run)
    if text.endswith("\n"):
        tail = 0
        for line in reversed(lines):
            if line.strip() != "":
                break
            tail += 1
        if tail:
            trailing[path] = tail
    dist[best] += 1
    if best == 3:
        three_run.add(path)
    elif best > 3:
        over.append((path, best))

check("UTF-8-decodable census at least 714", decodable >= 714,
      "%d decodable" % decodable)
check("no blank run longer than three", over == [], str(over))
check("three-run set is exactly the five known files",
      three_run == THREE_RUN, str(sorted(three_run)))
check("longest-run floors 0/1/2 at least 296/253/161",
      dist[0] >= 296 and dist[1] >= 253 and dist[2] >= 161,
      str(sorted(dist.items())))
check("no file starts with a blank line", lead_blank == [],
      str(lead_blank))
check("trailing blank lines in exactly the six known files",
      trailing == TRAILING, str(trailing))

readme = read_bytes("README.md").decode("utf-8", "ignore")
ci = read_bytes(".github/workflows/ci.yml").decode("utf-8", "ignore")
check("README scripts index lists this audit",
      "scripts/blank_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/blank_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
