#!/usr/bin/env python3
"""Audit: the frontend's own process surface stays exactly known.

The OCaml frontend's process surface was unpinned (found
2026-12-28): bin holds exactly three .ml files, and their
process calls are fork-based worker parallelism only --
Unix.fork () seven times (main 6, dce 1), Unix.waitpid eight
(main 7, dce 1), Unix.wait () twice (main), Unix.kill four
times (main, all sigkill cleanup of its own workers),
Unix.pipe twice (main, the worker request/response pair),
Unix.rename once (main, atomic publish), Sys.remove thirteen
(main 12, dce 1, temp cleanup) and Filename.temp_file five
(main).  There is no shell-out and no exec anywhere in the
frontend: Unix.system, the Unix.exec family, open_process,
Unix.unlink/putenv/chdir, Sys.chdir, setsid/setpgid, dup and
the socket family all appear zero times in bin, and the
Sys.command spelling occurs exactly five times in main, all
in comments and one error string, never as a call;
create_process occurs exactly twice, both in comments.
python_call_surface pins the Python side of this and
unsafe_surface pins type-unsafe casts, but the frontend's
own process surface was unpinned: one casual shell string
or exec slipped into bin would quietly widen what compiling
a program can do to the machine and surface only at review
-- later still behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 733, bin .ml set exactly the
  known three (index paths, so an untracked scratch file
  cannot pad or trip the counts);
- fork/waitpid/wait/kill/pipe/rename call counts exactly as
  censused, per file;
- Sys.remove and Filename.temp_file counts exactly as
  censused, per file;
- shell-out, exec, process-open, unlink/putenv/chdir,
  session, dup and socket spellings appear nowhere in bin;
- Sys.command spelling exactly five in main and
  create_process exactly two in main, neither as a call
  shape;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ocaml_process_surface_audit.py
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
    r"Unix\.fork \(\)": {"bin/main.ml": 6, "bin/dce.ml": 1},
    r"Unix\.waitpid\b": {"bin/main.ml": 7, "bin/dce.ml": 1},
    r"Unix\.wait \(\)": {"bin/main.ml": 2},
    r"Unix\.kill\b": {"bin/main.ml": 4},
    r"Unix\.pipe \(\)": {"bin/main.ml": 2},
    r"Unix\.rename\b": {"bin/main.ml": 1},
    r"Sys\.remove\b": {"bin/main.ml": 12, "bin/dce.ml": 1},
    r"Filename\.temp_file\b": {"bin/main.ml": 5},
    r"Sys\.command\b": {"bin/main.ml": 5},
    r"create_process\w*": {"bin/main.ml": 2},
}
ZERO = [
    r"Unix\.system\b", r"Unix\.exec\w*\b", r"open_process\w*",
    r"Unix\.unlink\b", r"Unix\.putenv\b", r"Unix\.chdir\b",
    r"Sys\.chdir\b", r"Unix\.setsid\b", r"Unix\.setpgid\b",
    r"Unix\.dup2?\b", r"Unix\.socket\w*\b", r"Unix\.connect\b",
    r"Sys\.command\s*[(\"]", r"create_process\w*\s*[(\"]",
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
check("tracked census at least 733", len(tracked) >= 733,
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
check("no shell-out/exec/session/socket spellings in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_process_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_process_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
