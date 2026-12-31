#!/usr/bin/env python3
"""Audit: tracked paths stay portable (names, modes, no links).

The tracked tree's path surface was unpinned (found 2026-12-28):
1084 tracked paths, all ASCII, no spaces, no case-fold
collisions, charset limited to alphanumerics plus -._/, longest
path 66 chars, exactly five dotfiles (.gitignore x2, the three
workflows), index modes only 100644/100755, no symlinks, no
submodules, and the 51 executable entries are all .sh/.py. tracked_text_surface_audit
pins file contents and script_surface_audit pins script shebangs,
but neither pins the paths themselves: a case-colliding pair
overwrites itself on a case-insensitive checkout, a symlink or
submodule changes what a clone even is, a non-script executable
or a space/non-ASCII path breaks the shell and patch tooling
that walks this tree -- each surfacing only on someone else's
checkout or a real run.

Pinned, 2026-12-28:
- tracked census at least the current 1084, no duplicate paths;
- every path is ASCII, space-free, charset [A-Za-z0-9._/-], no
  empty/dot/dotdot segment, no trailing dot or space segment;
- no two paths collide under case folding;
- dotfile segments are exactly the current five paths;
- longest path stays within 66 chars, depth within 4 segments;
- index modes are only 100644/100755 (no symlink 120000, no
  submodule 160000), and executable entries are only .sh/.py;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_path_surface_audit.py
"""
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
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


entries = []
for line in subprocess.check_output(
        ["git", "ls-files", "-s"], cwd=ROOT, text=True).splitlines():
    meta, path = line.split("\t", 1)
    entries.append((meta.split()[0], path))
tracked = [p for _, p in entries]

check("tracked census at least 1084 (%d)" % len(tracked),
      len(tracked) >= 1084)
check("no duplicate tracked paths", len(set(tracked)) == len(tracked))

bad_charset = [p for p in tracked
               if not re.fullmatch(r"[A-Za-z0-9._/-]+", p)]
check("every path ASCII, space-free, charset [A-Za-z0-9._/-]",
      bad_charset == [], "bad %s" % bad_charset)

bad_segment = [p for p in tracked
               if any(seg in ("", ".", "..") or seg.endswith((".", " "))
                      for seg in p.split("/"))]
check("no empty/dot/dotdot/trailing-dot segment",
      bad_segment == [], "bad %s" % bad_segment)

folded = {}
collisions = []
for p in tracked:
    key = p.casefold()
    if key in folded:
        collisions.append((folded[key], p))
    folded[key] = p
check("no case-fold path collisions", collisions == [],
      "collide %s" % collisions)

dotfiles = sorted(p for p in tracked
                  if any(seg.startswith(".") for seg in p.split("/")))
check("dotfile paths are exactly the current five",
      dotfiles == [".github/workflows/ci.yml",
                   ".github/workflows/ococ-release.yml",
                   ".github/workflows/ococ-wasm-v2-probe.yml",
                   ".gitignore",
                   "test/signals/.gitignore"],
      "found %s" % dotfiles)

longest = max(len(p) for p in tracked)
check("longest path within 66 chars (%d)" % longest, longest <= 66)
deepest = max(p.count("/") + 1 for p in tracked)
check("deepest path within 4 segments (%d)" % deepest, deepest <= 4)

modes = sorted(set(m for m, _ in entries))
check("index modes only 100644/100755 (no symlink/submodule)",
      modes == ["100644", "100755"], "modes %s" % modes)

execs = [p for m, p in entries if m == "100755"]
bad_exec = [p for p in execs if not p.endswith((".sh", ".py"))]
check("executable entries (%d) are only .sh/.py" % len(execs),
      bad_exec == [] and len(execs) >= 19,
      "bad %s" % bad_exec)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_path_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_path_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
