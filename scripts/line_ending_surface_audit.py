#!/usr/bin/env python3
"""Audit: line-ending spellings stay pinned to the known files.

The tracked tree's line-ending surface was unpinned (found
2026-12-28): of 728 tracked files, 714 decode as UTF-8 (the
fourteen .cmi/.cmo fixtures do not), no file opens with a
byte-order mark, CRLF pairs sit in exactly one file
(test/unix_probes/pty.out, five of them -- a pty transcript
golden, where CR is part of the recorded terminal output),
and lone CR bytes sit only in thirteen of the binary
fixtures, 51 in total.  blank_surface pins blank runs and
tracked_final pins final-newline shape, but neither pins the
line-ending spelling itself: an editor or generator flipping
a source or golden to CRLF, or stamping a BOM on it, is a
whole-file diff-noise change (and breaks shell scripts
outright) that surfaces only at review, later still under
the memory gate.

Pinned, 2026-12-28 (counts include this audit itself, which
is LF-only and BOM-free):
- tracked census at least 729, UTF-8-decodable at least 715
  (index paths, so an untracked scratch file cannot pad or
  trip the counts);
- no tracked file starts with a byte-order mark;
- CRLF pairs appear in exactly the one known file, at the
  known count;
- lone CR bytes appear in exactly the thirteen known binary
  fixtures, at the known counts, and in no decodable file;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/line_ending_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BOM = bytes([0xEF, 0xBB, 0xBF])
CRLF = {"test/unix_probes/pty.out": 5}
LONE_CR = {
    "test/cli/csv_sum.cmi": 1,
    "test/cli/csv_sum.cmo": 8,
    "test/cli/log_filter.cmi": 2,
    "test/cli/log_filter.cmo": 3,
    "test/cli/replace.cmi": 1,
    "test/cli/replace.cmo": 5,
    "test/cli/top_words.cmi": 12,
    "test/cli/top_words.cmo": 5,
    "test/cli/tree.cmo": 4,
    "test/cli/wc.cmi": 1,
    "test/cli/wc.cmo": 5,
    "test/unix/26_lockf.cmi": 2,
    "test/unix/26_lockf.cmo": 2,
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

check("tracked census at least 729", len(tracked) >= 729,
      "%d tracked" % len(tracked))
check("this audit itself is tracked",
      "scripts/line_ending_surface_audit.py" in tracked)

bom, crlf, lone_cr, lone_cr_text = [], {}, {}, []
decodable = 0
for path in tracked:
    data = read_bytes(path)
    if data.startswith(BOM):
        bom.append(path)
    pairs = data.count(b"\r\n")
    if pairs:
        crlf[path] = pairs
    lone = data.replace(b"\r\n", b"").count(b"\r")
    if lone:
        lone_cr[path] = lone
    try:
        data.decode("utf-8")
        decodable += 1
        if lone:
            lone_cr_text.append(path)
    except UnicodeDecodeError:
        pass

check("UTF-8-decodable census at least 715", decodable >= 715,
      "%d decodable" % decodable)
check("no tracked file starts with a byte-order mark",
      bom == [], str(bom))
check("CRLF pairs in exactly the one known file",
      crlf == CRLF, str(crlf))
check("lone CR in exactly the thirteen known binary fixtures",
      lone_cr == LONE_CR, str(lone_cr))
check("no decodable file carries a lone CR",
      lone_cr_text == [], str(lone_cr_text))

readme = read_bytes("README.md").decode("utf-8", "ignore")
ci = read_bytes(".github/workflows/ci.yml").decode("utf-8", "ignore")
check("README scripts index lists this audit",
      "scripts/line_ending_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/line_ending_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
