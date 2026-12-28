#!/usr/bin/env python3
"""Audit: .gitignore covers every test work directory scripts make.

Test harnesses write their scratch under test/_work*/ directories
named in each script's WORK constant. .gitignore lists those
directories one by one, and nothing checked the list against the
scripts (found 2026-12-28): seven harnesses (aes_gcm,
bundle_overlap, cmi_repro, content_digest, prefix_scope, shape_dce,
shape_projection) wrote into directories .gitignore never named, so
running them dirtied the tree with scratch that a careless add
could commit. The same file also carries *.cmi/*.cmo patterns that
fourteen tracked fixture files deliberately override; that
exception set was likewise unpinned, so a fifteenth tracked binary
could land unnoticed.

Pinned, 2026-12-28:
- .gitignore has no duplicate entries;
- every test/_work* directory named by a WORK constant in test/*.py
  or scripts/*.py has its own test/<dir>/ entry in .gitignore
  (subdirectories of test/_work/ ride on that one entry);
- every test/_work*/ entry in .gitignore is named by some script,
  so a deleted harness cannot leave a stale entry behind;
- the core entries _build/, __pycache__/, *.cmi and *.cmo stay;
- tracked files matching the ignore patterns (git ls-files -ci)
  are exactly the fourteen pinned .cmi/.cmo fixtures, each with a
  sibling .ml source beside it.

Run: python3 scripts/gitignore_audit.py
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


entries = [l.strip() for l in read(".gitignore").splitlines()
           if l.strip() and not l.strip().startswith("#")]
check(".gitignore has entries", bool(entries))
check(".gitignore has no duplicate entries",
      len(entries) == len(set(entries)),
      "dupes: %s" % sorted({e for e in entries
                             if entries.count(e) > 1}))
for core in ("_build/", "__pycache__/", "*.cmi", "*.cmo"):
    check(".gitignore keeps core entry %s" % core, core in entries)

# Work directories named by WORK constants: both the
# os.path.join(HERE, "test", "_work_x") shape and the
# HERE / "test/_work/sub" shape. Only the first _work* component
# matters; anything below test/_work/ rides on its entry.
used = {}
for path in sorted(glob.glob(os.path.join(ROOT, "test", "*.py")) +
                   glob.glob(os.path.join(ROOT, "scripts", "*.py"))):
    if os.path.basename(path) == "gitignore_audit.py":
        continue  # this file's own docstring names the shape
    with open(path, errors="ignore") as f:
        text = f.read()
    for m in re.finditer(r'"test",\s*"(_work[a-z_]*)"', text):
        used.setdefault(m.group(1), []).append(
            os.path.relpath(path, ROOT))
    for m in re.finditer(r'"test/(_work[a-z_]*)(?:/[^"]*)?"', text):
        used.setdefault(m.group(1), []).append(
            os.path.relpath(path, ROOT))
check("scripts name test work directories", bool(used))
for work in sorted(used):
    check("test/%s/ is in .gitignore (used by %s)"
          % (work, ", ".join(sorted(set(used[work])))),
          "test/%s/" % work in entries)

listed = sorted(e[len("test/"):-1] for e in entries
                if re.fullmatch(r"test/_work[a-z_]*/", e))
for work in listed:
    check(".gitignore test/%s/ is used by a script" % work,
          work in used)

# Tracked files that the ignore patterns would hide: the pinned
# fixture set, nothing more, each beside its .ml source.
pinned = sorted(
    "test/cli/%s.%s" % (name, ext)
    for name in ("csv_sum", "log_filter", "replace", "top_words",
                 "tree", "wc")
    for ext in ("cmi", "cmo")) + [
    "test/unix/26_lockf.cmi", "test/unix/26_lockf.cmo"]
out = subprocess.run(["git", "ls-files", "-ci", "--exclude-standard"],
                     cwd=ROOT, capture_output=True, text=True)
check("git ls-files -ci runs", out.returncode == 0,
      out.stderr.strip()[:200])
tracked_ignored = sorted(out.stdout.split())
check("tracked-but-ignored files are exactly the pinned fixtures",
      tracked_ignored == sorted(pinned),
      "extra=%s missing=%s"
      % (sorted(set(tracked_ignored) - set(pinned)),
         sorted(set(pinned) - set(tracked_ignored))))
for rel in pinned:
    check("%s exists with sibling .ml" % rel,
          os.path.exists(os.path.join(ROOT, rel)) and
          os.path.exists(os.path.join(
              ROOT, rel.rsplit(".", 1)[0] + ".ml")))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
