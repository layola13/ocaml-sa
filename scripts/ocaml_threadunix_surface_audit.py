#!/usr/bin/env python3
"""Audit: the frontend's ThreadUnix absence surface stays known.

The thread audit pins the Thread face and the
Mutex/Condition/Semaphore/Event family is pinned unit by
unit, but nothing pinned the stock threads library's
remaining unit ThreadUnix (found 2026-12-29).  Census:
the vendored stdlib carries no threadUnix.ml among its
41 .ml units, and bin names the unit under no spelling --
ThreadUnix, Thread_unix, thread_unix, threadunix and
its timed_wait entry are all zero in bin, quoted or
bare.  Its other entry name wait_pid appears exactly
once in bin/main.ml, in a comment about Thread depending
on Unix for select and wait_pid, never as a dotted
ThreadUnix call.  Non-bin tracked .ml mentions are
exactly stdlib/thread.ml once in its header comment
(ThreadUnix is not here at all; a program that mentions
it should be pointed at Unix) plus that file's own
wait_pid forwarding to Unix.waitpid once; docs/
THREADS-RESULT.md likewise records it as not done.  No
tracked path carries a threadunix token (this audit
aside).  A user program opening ThreadUnix therefore
has no vendored unit to resolve against today; that
absence should change only deliberately, with a
vendored unit and primitive table entries, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- vendored stdlib .ml set exactly as censused (41 units,
  no threadUnix.ml);
- ThreadUnix under every spelling and timed_wait appear
  nowhere in bin;
- wait_pid in bin exactly as censused (main comment 1);
- non-bin tracked .ml mentions exactly as censused;
- tracked threadunix-token paths exactly none
  (this audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_threadunix_surface_audit.py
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
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]
ZERO = [
    "ThreadUnix", "Thread_unix", "thread_unix",
    "threadunix", "timed_wait",
]
WAIT_PID_BIN = {"bin/dce.ml": 0, "bin/main.ml": 1,
                "bin/spawn_plan.ml": 0}
NON_BIN = {
    "ThreadUnix": {"stdlib/thread.ml": 1},
    "timed_wait": {},
    "wait_pid": {"stdlib/thread.ml": 1},
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
texts = {p: read_text(p) for p in bin_ml}
zero_hits = collections.Counter()
for token in ZERO:
    for p in bin_ml:
        n = len(re.findall(r"\b" + token + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + token] += n
check("ThreadUnix spellings and timed_wait nowhere in bin",
      not zero_hits, str(dict(zero_hits)))
got = {p: len(re.findall(r"\bwait_pid\b", texts[p]))
       for p in bin_ml}
check("wait_pid in bin exactly as censused",
      got == WAIT_PID_BIN, str(got))
for token, expected in sorted(NON_BIN.items()):
    hits = {}
    for p in tracked:
        if p.endswith(".ml") and not p.startswith("bin/"):
            n = len(re.findall(r"\b" + token + r"\b",
                               read_text(p)))
            if n:
                hits[p] = n
    check("non-bin .ml %s mentions exactly as censused" % token,
          hits == expected, str(hits))
paths = sorted(
    p for p in tracked
    if ("threadunix" in p.lower() or "thread_unix" in p.lower())
    and p != "scripts/ocaml_threadunix_surface_audit.py")
check("tracked threadunix-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_threadunix_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_threadunix_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
