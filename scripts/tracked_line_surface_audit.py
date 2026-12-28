#!/usr/bin/env python3
"""Audit: tracked lines stay clean (tabs, trailing space, length).

The tracked tree's line surface was unpinned (found 2026-12-28):
689 tracked files, tabs in exactly two of them (one ococ patch,
one recorded probe output), trailing whitespace in exactly
fifteen (vendored data, both patches, recorded outputs, a ledger
and three sources), and lines over 240 bytes in exactly 29 files,
only three of them over 1000 (a copy-transform case spec and two
scale corpus cases), the longest 5,630 bytes.
tracked_text_surface_audit pins encodings and final newlines and
tracked_size_surface_audit pins bulk, but neither pins lines: an
editor inserting tabs into OCaml/Python sources, trailing-space
noise across a diff, or a minified blob pasted as one huge line
would surface only as review noise or a broken patch apply.

Pinned, 2026-12-28:
- tracked census at least the current 689;
- tab bytes appear in exactly the current two files, so no
  .ml/.mli/.py/.sh/.yml/.c source carries a tab;
- trailing whitespace appears in exactly the current 15 files;
- lines over 240 bytes appear in exactly the current 29 files,
  lines over 1000 bytes in exactly the current three, and no
  line exceeds 8192 bytes;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_line_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BINARY = (".cmi", ".cmo")
TAB_FILES = {
    "patches/komodo194-v75.patch",
    "test/unix_probes/misc.out",
}
TRAILING_FILES = {
    "bin/main.ml",
    "libraries/notty/notty_uucp_data.ml",
    "patches/komodo192-v74.patch",
    "patches/komodo194-v75.patch",
    "test/corpus/43_float_basic.ml",
    "test/last-run.txt",
    "test/stdlib_sweep.py",
    "test/unix_probes/exec3.out",
    "test/unix_probes/fs.out",
    "test/unix_probes/gen.py",
    "test/unix_probes/misc.out",
    "test/unix_probes/net.out",
    "test/unix_probes/pgrp.out",
    "test/unix_probes/pipeproc.out",
    "test/unix_probes/pty.out",
}
LONG_FILES = {
    ".github/workflows/ococ-release.yml",
    "README.md",
    "bin/dce.ml",
    "bin/main.ml",
    "docs/SPAWN-TRANSFORM.md",
    "examples/hello_printf.ml",
    "examples/pipeline_cli.ml",
    "libraries/notty/notty_uucp_data.ml",
    "patches/komodo192-v74.patch",
    "patches/komodo194-v75.patch",
    "test/corpus/102_wide_record_cases.ml",
    "test/corpus/57_polyvariant_patterns.ml",
    "test/corpus/78_fn_size.ml",
    "test/corpus/98_scale_edges.ml",
    "test/io/38_sys_argv_env.json",
    "test/io/47_copy_transform.json",
    "test/last-run.txt",
    "test/stdlib_sweep.py",
    "test/unix_probes/exec1.sa",
    "test/unix_probes/exec2.sa",
    "test/unix_probes/exec3.sa",
    "test/unix_probes/fs.out",
    "test/unix_probes/gen_gaps.py",
    "test/unix_probes/misc.out",
    "test/unix_probes/net.out",
    "test/unix_probes/pipeproc.out",
    "test/unix_probes/pty.sa",
    "test/unix_probes/sigpipe.out",
    "test/unix_probes/spawn2.out",
}
VERY_LONG_FILES = {
    "test/corpus/102_wide_record_cases.ml",
    "test/corpus/98_scale_edges.ml",
    "test/io/47_copy_transform.json",
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
check("tracked census at least 689 (%d)" % len(tracked),
      len(tracked) >= 689)

tab_files = set()
trailing_files = set()
long_files = set()
very_long_files = set()
longest = 0
for rel in tracked:
    if rel.endswith(BINARY):
        continue
    with open(os.path.join(ROOT, rel), "rb") as fh:
        data = fh.read()
    if b"\t" in data:
        tab_files.add(rel)
    lines = data.split(b"\n")
    if any(line != line.rstrip(b" \t\r") for line in lines):
        trailing_files.add(rel)
    width = max((len(line) for line in lines), default=0)
    longest = max(longest, width)
    if width > 240:
        long_files.add(rel)
    if width > 1000:
        very_long_files.add(rel)

check("tab bytes in exactly the current two files",
      tab_files == TAB_FILES, "found %s" % sorted(tab_files))
check("trailing whitespace in exactly the current 15 files",
      trailing_files == TRAILING_FILES,
      "found %s" % sorted(trailing_files))
check("lines over 240 bytes in exactly the current 29 files",
      long_files == LONG_FILES, "found %s" % sorted(long_files))
check("lines over 1000 bytes in exactly the current three",
      very_long_files == VERY_LONG_FILES,
      "found %s" % sorted(very_long_files))
check("no tracked line over 8192 bytes (longest %d)" % longest,
      longest <= 8192)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_line_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_line_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
