#!/usr/bin/env python3
"""Audit: every tracked script is runnable in the shape it claims.

README's quick start and CI execute scripts directly --
./compile.sh, patches/flatten-ococ194.sh, ./test/run_tests.sh --
and the gate shells out to dozens more.  Nothing pinned the
script surface itself, so a shell syntax error, a lost executable
bit, or a shebang that disagrees with the extension would only
surface when a reader (or CI, an hour in) reached that step.

Pinned, 2026-12-28:
- the tracked script census is at least 7 shell and 100 python
  files (git ls-files, so an untracked scratch file cannot pad
  it, and this audit counts itself once tracked);
- every .sh carries a bash shebang, the executable bit in the
  index, and passes bash -n;
- every .py passes an in-memory compile and carries a python3
  shebang, except test/unix_probes/common.py, the one shared
  module that is imported rather than run -- the allowlist is
  exactly that file, and it must still have no shebang and no
  executable bit, so the exception cannot quietly grow;
- an executable .py must have its shebang (direct execution
  without one falls back to the shell and fails obscurely);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/script_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
LIBRARY_MODULES = {"test/unix_probes/common.py"}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files", "-s", "*.sh", "*.py"],
                     cwd=ROOT, capture_output=True, text=True,
                     timeout=30)
entries = []
for line in out.stdout.splitlines():
    meta, path = line.split("\t", 1)
    entries.append((meta.split()[0], path))
shell = [(m, p) for m, p in entries if p.endswith(".sh")]
python = [(m, p) for m, p in entries if p.endswith(".py")]
check("tracked script census is at least 7 shell and 100 python",
      len(shell) >= 7 and len(python) >= 100,
      "shell %d python %d" % (len(shell), len(python)))


def first_line(path):
    with open(os.path.join(ROOT, path), encoding="utf-8",
              errors="ignore") as f:
        return f.readline().strip()


bad = [p for m, p in shell
       if first_line(p) not in ("#!/bin/bash", "#!/usr/bin/env bash")]
check("every .sh has a bash shebang", not bad, str(bad))
bad = [p for m, p in shell if m != "100755"]
check("every .sh is executable in the index", not bad, str(bad))
bad = []
for m, p in shell:
    r = subprocess.run(["bash", "-n", os.path.join(ROOT, p)],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        bad.append(p)
check("every .sh passes bash -n", not bad, str(bad))

bad = [p for m, p in python
       if p not in LIBRARY_MODULES
       and first_line(p) != "#!/usr/bin/env python3"]
check("every runnable .py has a python3 shebang", not bad, str(bad))
bad = [p for m, p in python
       if m == "100755" and not first_line(p).startswith("#!")]
check("every executable .py has a shebang", not bad, str(bad))
bad = []
for m, p in python:
    try:
        compile(read(p), p, "exec")
    except SyntaxError:
        bad.append(p)
check("every .py compiles", not bad, str(bad))

for p in sorted(LIBRARY_MODULES):
    mode = dict((path, m) for m, path in entries).get(p)
    check("library module %s is tracked, shebang-free, "
          "not executable" % p,
          mode == "100644" and not first_line(p).startswith("#!"),
          "mode %s first line %r" % (mode, first_line(p)
                                     if mode else None))
check("library-module allowlist is exactly one file",
      len(LIBRARY_MODULES) == 1)

readme = read("README.md")
check("README scripts index lists this audit",
      "scripts/script_surface_audit.py" in readme)
ci = read(".github/workflows/ci.yml")
check("ci.yml runs this audit",
      "python3 scripts/script_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
