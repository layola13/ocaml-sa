#!/usr/bin/env python3
"""Audit: the frontend's own Filename surface stays known.

The OCaml frontend's path-handling surface was
unpinned (found 2026-12-28): bin holds exactly three
.ml files, and the spelling census (strings, comments
and emitted runtime names included, as in the sibling
surface audits) has Filename 81 (dce 10, main 71),
concat 47, remove_extension 8, basename 7, dirname 7,
temp_file 5, check_suffix 3, get_temp_dir_name 1.
quote, chop_extension and the relativity spellings are
zero. The file audit pins open/close and the source
audit pins the source surface, but the path-joining
and temp-file spellings themselves were unpinned: one
new Filename.quote or chop_extension slipped into bin
would quietly change artifact paths or shell-quoting
semantics, surfacing only at review.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 747, bin .ml set exactly the
  known three;
- Filename counts exactly as censused, per file;
- quote/chop_extension/is_relative/is_implicit/
  current_dir_name/parent_dir_name/dir_sep/
  temp_dir_name/open_temp_file/quote_command spellings
  appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_filename_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]

EXACT = {
    r"\bFilename\b": {'bin/dce.ml': 10, 'bin/main.ml': 71},
    r"\bFilename\.concat\b": {'bin/dce.ml': 10,
                              'bin/main.ml': 37},
    r"\bFilename\.remove_extension\b": {'bin/main.ml': 8},
    r"\bFilename\.basename\b": {'bin/main.ml': 7},
    r"\bFilename\.dirname\b": {'bin/main.ml': 7},
    r"\bFilename\.temp_file\b": {'bin/main.ml': 5},
    r"\bFilename\.check_suffix\b": {'bin/main.ml': 3},
    r"\bFilename\.get_temp_dir_name\b": {'bin/main.ml': 1},
}
ZERO = [r"\bFilename\.quote\b",
        r"\bFilename\.chop_extension\b",
        r"\bFilename\.is_relative\b",
        r"\bFilename\.is_implicit\b",
        r"\bFilename\.current_dir_name\b",
        r"\bFilename\.parent_dir_name\b",
        r"\bFilename\.dir_sep\b",
        r"\bFilename\.temp_dir_name\b",
        r"\bFilename\.open_temp_file\b",
        r"\bFilename\.quote_command\b"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 747", len(tracked) >= 747,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no Filename.quote/chop_extension/relativity/"
      "temp_dir_name/open_temp_file in bin", not zero_hits,
      str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_filename_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_filename_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
