#!/usr/bin/env python3
"""Audit: no tracked file is empty, and the tiny ones are known.

The tracked tree's small end was unpinned (found 2026-12-28):
tracked_size_surface_audit pins the bulk end (total, files over
256 KiB / 1 MiB) and tracked_path_surface_audit pins modes, but
neither looks at the bottom. Of 710 tracked files none is empty,
the smallest are three 3-byte io case specs (an empty-object
json plus newline), then VERSION at 7 bytes; exactly four files
are under 16 bytes and exactly thirteen under 32. An empty
tracked file is the classic accident shape here -- a truncated
write, a placeholder committed by mistake, a fixture whose
content silently vanished -- and several loaders in this tree
treat empty input as a valid empty case, so it would pass
quietly instead of failing loud.

Pinned, 2026-12-28 (counts include this audit itself; sizes are
index blob sizes, so an untracked or unstaged edit cannot pad
or trip them):
- tracked census at least 711, no empty tracked file;
- files under 8 bytes are exactly the three 3-byte io specs
  plus VERSION, and no other file is under 16 bytes;
- files under 32 bytes are exactly the known thirteen;
- small-file bucket floors: under 64 bytes at least 29, under
  256 at least 91, under 1024 at least 205;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_small_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
UNDER_8 = {"test/io/22_binary_int_boundary.json": 3,
           "test/io/33_command_shell_stderr.json": 3,
           "test/io/48_sprintf_zero.json": 3,
           "VERSION": 7}
UNDER_32 = dict(UNDER_8, **{
    "test/signals/.gitignore": 20,
    "test/neg/n21_let_module.ml": 21,
    "test/uncaught/u5_assert.ml": 22,
    "test/uncaught/u8_failure.ml": 25,
    "test/uncaught/u2_const.ml": 29,
    "test/uncaught/u7_invalid.ml": 29,
    "test/neg/n24_sys.ml": 30,
    "test/neg/n6_type_error.ml": 30,
    "test/neg/n7_unbound.ml": 31})


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


entries = []
for line in subprocess.check_output(
        ["git", "ls-files", "-s"], cwd=ROOT, text=True).splitlines():
    meta, path = line.split("\t", 1)
    entries.append((meta.split()[1], path))
oids = "\n".join(oid for oid, _ in entries) + "\n"
batch = subprocess.check_output(
    ["git", "cat-file", "--batch-check=%(objectsize)"],
    cwd=ROOT, text=True, input=oids).splitlines()
sizes = {path: int(size)
         for (_, path), size in zip(entries, batch)}

check("tracked census at least 711", len(sizes) >= 711,
      "%d tracked" % len(sizes))
check("no empty tracked file",
      not [p for p, s in sizes.items() if s == 0],
      str([p for p, s in sizes.items() if s == 0]))
check("files under 8 bytes are exactly the known four",
      {p: s for p, s in sizes.items() if s < 8} == UNDER_8,
      str({p: s for p, s in sizes.items() if s < 8}))
check("no other file is under 16 bytes",
      {p: s for p, s in sizes.items() if s < 16} == UNDER_8,
      str({p: s for p, s in sizes.items() if s < 16}))
check("files under 32 bytes are exactly the known thirteen",
      {p: s for p, s in sizes.items() if s < 32} == UNDER_32,
      str({p: s for p, s in sizes.items() if s < 32}))
for limit, floor in ((64, 29), (256, 91), (1024, 205)):
    count = sum(1 for s in sizes.values() if s < limit)
    check("files under %d bytes at least %d" % (limit, floor),
          count >= floor, "%d under %d" % (count, limit))
check("this audit itself is tracked",
      "scripts/tracked_small_surface_audit.py" in sizes)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_small_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_small_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
