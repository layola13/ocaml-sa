#!/usr/bin/env python3
"""Audit: the frontend's own file surface stays exactly known.

The OCaml frontend's file-reading and file-writing surface was
unpinned (found 2026-12-28): bin holds exactly three .ml
files, and their channel opens are open_in 8, open_in_bin 19
(dce 5, main 14) and open_in_gen 5 in main, open_out 6 in
main, open_out_bin 17 (dce 3, main 14) and open_out_gen 8
(dce 1, main 7); closes are close_in 19 in main,
close_in_noerr 3 (dce 1, main 2), close_out 25 (dce 4,
main 21) and close_out_noerr 2 in main.  Descriptor IO is
Unix.openfile 9 (dce 7, main 1, spawn_plan 1), Unix.close
18 (dce 7, main 10, spawn_plan 1), Unix.read 9 (dce 7,
main 2), Unix.write 2 (dce 1, main 1), Unix.lseek 7 in
dce, Unix.stat 7 (dce 2, main 5) and Unix.fstat 1 in dce;
directory surface is Sys.file_exists 25 (dce 4, main 21),
Sys.is_directory 2 and Sys.getcwd 1 in main,
Sys.readdir 4 (dce 1, main 3), Unix.mkdir 4 and
Unix.rmdir 1 in main.  Sys.mkdir, Sys.rmdir, Sys.chdir,
Unix.unlink, chmod/fchmod, access, link, symlink,
readlink, chown/fchown, utimes, lockf, mmap, realpath,
mkfifo, mknod, opendir/readdir/closedir, chdir, getcwd,
truncate/ftruncate, fsync, dup/dup2 and lstat appear zero
times in bin.  ocaml_process_surface pins the process
calls and ocaml_env_surface pins environment reads, but
the surface that touches the disk was unpinned: one casual
open, write or unlink slipped into bin would quietly widen
what the compiler can do to the filesystem and surface
only at review -- later still behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 735, bin .ml set exactly the
  known three (index paths, so an untracked scratch file
  cannot pad or trip the counts);
- channel open/close, descriptor IO, stat and directory
  counts exactly as censused, per file;
- destructive and metadata-mutating spellings appear
  nowhere in bin;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ocaml_file_surface_audit.py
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
    r"\bopen_in\b": {"bin/main.ml": 8},
    r"\bopen_in_bin\b": {"bin/dce.ml": 5, "bin/main.ml": 14},
    r"\bopen_in_gen\b": {"bin/main.ml": 5},
    r"\bopen_out\b": {"bin/main.ml": 6},
    r"\bopen_out_bin\b": {"bin/dce.ml": 3, "bin/main.ml": 14},
    r"\bopen_out_gen\b": {"bin/dce.ml": 1, "bin/main.ml": 7},
    r"\bclose_in\b": {"bin/main.ml": 19},
    r"\bclose_in_noerr\b": {"bin/dce.ml": 1, "bin/main.ml": 2},
    r"\bclose_out\b": {"bin/dce.ml": 4, "bin/main.ml": 21},
    r"\bclose_out_noerr\b": {"bin/main.ml": 2},
    r"Sys\.file_exists\b": {"bin/dce.ml": 4, "bin/main.ml": 21},
    r"Sys\.is_directory\b": {"bin/main.ml": 2},
    r"Sys\.readdir\b": {"bin/dce.ml": 1, "bin/main.ml": 3},
    r"Sys\.getcwd\b": {"bin/main.ml": 1},
    r"Unix\.openfile\b": {
        "bin/dce.ml": 7, "bin/main.ml": 1, "bin/spawn_plan.ml": 1},
    r"Unix\.close\b": {
        "bin/dce.ml": 7, "bin/main.ml": 10, "bin/spawn_plan.ml": 1},
    r"Unix\.read\b": {"bin/dce.ml": 7, "bin/main.ml": 2},
    r"Unix\.write\b": {"bin/dce.ml": 1, "bin/main.ml": 1},
    r"Unix\.lseek\b": {"bin/dce.ml": 7},
    r"Unix\.stat\b": {"bin/dce.ml": 2, "bin/main.ml": 5},
    r"Unix\.fstat\b": {"bin/dce.ml": 1},
    r"Unix\.mkdir\b": {"bin/main.ml": 4},
    r"Unix\.rmdir\b": {"bin/main.ml": 1},
    r"Unix\.in_channel_of_descr\b": {"bin/main.ml": 1},
    r"Unix\.descr_of_out_channel\b": {"bin/dce.ml": 2},
}
ZERO = [
    r"Sys\.mkdir\b", r"Sys\.rmdir\b", r"Sys\.chdir\b",
    r"Unix\.unlink\b", r"Unix\.chmod\b", r"Unix\.fchmod\b",
    r"Unix\.access\b", r"Unix\.link\b", r"Unix\.symlink\b",
    r"Unix\.readlink\b", r"Unix\.chown\b", r"Unix\.fchown\b",
    r"Unix\.utimes\b", r"Unix\.lockf\b", r"Unix\.mmap\b",
    r"Unix\.realpath\b", r"Unix\.mkfifo\b", r"Unix\.mknod\b",
    r"Unix\.opendir\b", r"Unix\.readdir\b", r"Unix\.closedir\b",
    r"Unix\.chdir\b", r"Unix\.getcwd\b", r"Unix\.truncate\b",
    r"Unix\.ftruncate\b", r"Unix\.fsync\b", r"Unix\.dup\b",
    r"Unix\.dup2\b", r"Unix\.lstat\b",
    r"Unix\.out_channel_of_descr\b",
    r"Unix\.descr_of_in_channel\b",
]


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
check("tracked census at least 735", len(tracked) >= 735,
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
check("no destructive or metadata-mutating spellings in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_file_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_file_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
