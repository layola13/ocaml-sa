#!/usr/bin/env python3
"""Audit: the frontend's own network and time surface stays known.

The OCaml frontend's network and clock surface was unpinned
(found 2026-12-28): bin holds exactly three .ml files, and
no network spelling appears in any of them -- Unix.socket,
connect, bind, listen, accept, send, recv, sendto,
recvfrom, gethostbyname, gethostbyaddr, inet_addr,
sockaddr, shutdown, getsockname, getpeername, setsockopt
and getsockopt are all zero, so the compiler never touches
the network.  The time surface is Unix.gettimeofday 13
(dce 2, main 11), Sys.time 23 (dce 13, main 10),
Unix.sleepf 3 and Unix.select 1 in main (worker waiting),
Unix.setitimer 4 (dce 2, main 2, sigprof profiling) and
Unix.getpid 9 (dce 3, main 6).  Unix.time, localtime,
gmtime, mktime, strftime, times, alarm, pause, getitimer,
getppid, getuid, geteuid, getgid, getegid, gethostname,
uname, getlogin and isatty are all zero.
ocaml_process_surface pins the process calls,
ocaml_env_surface pins environment reads and
ocaml_file_surface pins the disk surface, but the network
and clock surface was unpinned: one casual socket or
wall-clock dependency slipped into bin would quietly give
the compiler an external input and erode output
reproducibility, surfacing only at review -- later still
behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 736, bin .ml set exactly the
  known three (index paths, so an untracked scratch file
  cannot pad or trip the counts);
- time and identity counts exactly as censused, per file;
- network and calendar spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ocaml_net_time_surface_audit.py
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
    r"Unix\.gettimeofday\b": {"bin/dce.ml": 2, "bin/main.ml": 11},
    r"Sys\.time\b": {"bin/dce.ml": 13, "bin/main.ml": 10},
    r"Unix\.sleepf\b": {"bin/main.ml": 3},
    r"Unix\.select\b": {"bin/main.ml": 1},
    r"Unix\.setitimer\b": {"bin/dce.ml": 2, "bin/main.ml": 2},
    r"Unix\.getpid\b": {"bin/dce.ml": 3, "bin/main.ml": 6},
}
ZERO = [
    r"Unix\.socket\b", r"Unix\.connect\b", r"Unix\.bind\b",
    r"Unix\.listen\b", r"Unix\.accept\b", r"Unix\.send\b",
    r"Unix\.recv\b", r"Unix\.sendto\b", r"Unix\.recvfrom\b",
    r"Unix\.gethostbyname\b", r"Unix\.gethostbyaddr\b",
    r"Unix\.inet_addr\b", r"Unix\.sockaddr\b",
    r"Unix\.shutdown\b", r"Unix\.getsockname\b",
    r"Unix\.getpeername\b", r"Unix\.setsockopt\b",
    r"Unix\.getsockopt\b",
    r"Unix\.time\b", r"Unix\.localtime\b", r"Unix\.gmtime\b",
    r"Unix\.mktime\b", r"Unix\.strftime\b", r"Unix\.times\b",
    r"Unix\.alarm\b", r"Unix\.pause\b", r"Unix\.getitimer\b",
    r"Unix\.sleep\b",
    r"Unix\.getppid\b", r"Unix\.getuid\b", r"Unix\.geteuid\b",
    r"Unix\.getgid\b", r"Unix\.getegid\b",
    r"Unix\.gethostname\b", r"Unix\.uname\b",
    r"Unix\.getlogin\b", r"Unix\.isatty\b",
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
check("tracked census at least 736", len(tracked) >= 736,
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
check("no network or calendar spellings in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_net_time_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_net_time_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
