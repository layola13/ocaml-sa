#!/usr/bin/env python3
"""Audit: the frontend's own Sys surface stays known.

The OCaml frontend's Sys filesystem and command surface
was unpinned (found 2026-12-28): bin holds exactly three
.ml files, and the spelling census (strings, comments
and emitted runtime names included, as in the sibling
surface audits) has Sys 191 (dce 34, main 156,
spawn_plan 1). Beyond the environment reads the env
audit already pins, the members are file_exists
(dce 4, main 21), remove (dce 1, main 12), rename
(dce 3, main 5), time (dce 13, main 10), readdir
(dce 1, main 3), command 5, is_directory 2, getcwd 1,
catch_break 1 and sigkill 4, all in main unless noted.
chdir, opaque_identity, runtime_executable,
is_regular_file, get_signal, break and the remaining
signal constants are zero. The env audit pins
environment reads, the file audit pins open/close and
the filename audit pins path joining, but the Sys
filesystem and command spellings themselves were
unpinned: one new Sys.command or Sys.remove slipped
into bin would quietly give compilation a shell exit
or a deletion surface, surfacing only at review.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 748, bin .ml set exactly the
  known three;
- Sys counts exactly as censused, per file;
- chdir/opaque_identity/runtime_executable/
  is_regular_file/get_signal/break and the unused
  signal-constant spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_sys_surface_audit.py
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
    r"\bSys\b": {'bin/dce.ml': 34, 'bin/main.ml': 156,
                 'bin/spawn_plan.ml': 1},
    r"\bSys\.file_exists\b": {'bin/dce.ml': 4,
                              'bin/main.ml': 21},
    r"\bSys\.remove\b": {'bin/dce.ml': 1, 'bin/main.ml': 12},
    r"\bSys\.rename\b": {'bin/dce.ml': 3, 'bin/main.ml': 5},
    r"\bSys\.time\b": {'bin/dce.ml': 13, 'bin/main.ml': 10},
    r"\bSys\.readdir\b": {'bin/dce.ml': 1, 'bin/main.ml': 3},
    r"\bSys\.command\b": {'bin/main.ml': 5},
    r"\bSys\.is_directory\b": {'bin/main.ml': 2},
    r"\bSys\.getcwd\b": {'bin/main.ml': 1},
    r"\bSys\.catch_break\b": {'bin/main.ml': 1},
    r"\bSys\.sigkill\b": {'bin/main.ml': 4},
    r"\bSys\.sigalrm\b": {'bin/main.ml': 1},
}
ZERO = [r"\bSys\.chdir\b",
        r"\bSys\.opaque_identity\b",
        r"\bSys\.runtime_executable\b",
        r"\bSys\.is_regular_file\b",
        r"\bSys\.get_signal\b",
        r"\bSys\.break\b",
        r"\bSys\.sigterm\b",
        r"\bSys\.sigint\b",
        r"\bSys\.sigusr1\b",
        r"\bSys\.sigusr2\b",
        r"\bSys\.sigpipe\b",
        r"\bSys\.sigchld\b"]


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
check("tracked census at least 748", len(tracked) >= 748,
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
check("no Sys.chdir/opaque_identity/runtime_executable/"
      "is_regular_file/get_signal/break/sigterm in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_sys_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_sys_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
