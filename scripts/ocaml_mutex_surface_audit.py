#!/usr/bin/env python3
"""Audit: the frontend's own Mutex surface stays known.

The thread audit pins bare Mutex 10 in main and the
lock/unlock/create spellings once each.  The rest of
the Mutex module surface was unpinned (found
2026-12-29).  Census: bare Mutex is main 10, dce and
spawn_plan zero; the 10 are exactly the quoted unit
name three times (the dependency table "Mutex" with
no dependencies, the stdlib unit list, and the
thread-family module match), the dotted spellings
three times (the quoted "Mutex.create" dispatch
name once, and Mutex.lock / Mutex.unlock once each
inside stock Sys_error message strings), and a
comment residual of four, with no plain code call:
the frontend never drives a Mutex itself, it only
names the unit and reproduces stock error text.
open Mutex, the mangled prefix and Stdlib.Mutex are
zero, as are the t/try_lock/protect entry spellings
listed below: locking stays inside the vendored
module and the sa_thr_mutex_* primitives the thread
audit already pins.  There is a vendored
stdlib/mutex.ml (12 lines, a face over the runtime
lock core).  The lowercase mutex seam is dce 0,
main 16, spawn_plan 0.  Tracked paths carrying mutex
as a whole token are exactly stdlib/mutex.ml and
test/threads/02_mutex_counter.ml,
03_mutex_errors.ml and 04_mutex_structure.ml (this
audit aside), and exactly 24 tracked non-bin .ml
files name Mutex, 176 mentions in all
(24_fork_threads 18, 22_ococ_shape 16).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Mutex exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly lock/unlock/create
  once each in main, the create quoted;
- open/mangled/Stdlib.Mutex and the unused dotted
  entries appear nowhere in bin;
- vendored stdlib/mutex.ml present;
- lowercase mutex seam exactly as censused;
- tracked mutex-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Mutex exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_mutex_surface_audit.py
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
NON_BIN_MUTEX = {'stdlib/condition.ml': 2,
 'stdlib/mutex.ml': 1, 'test/threads/01_create_join.ml': 5,
 'test/threads/02_mutex_counter.ml': 10,
 'test/threads/03_mutex_errors.ml': 10,
 'test/threads/04_mutex_structure.ml': 10,
 'test/threads/05_condition_prodcons.ml': 9,
 'test/threads/06_condition_barrier.ml': 15,
 'test/threads/08_gc_roots_blocked.ml': 13,
 'test/threads/10_exceptions.ml': 10,
 'test/threads/12_blocking_io.ml': 3,
 'test/threads/13_socket_server.ml': 5,
 'test/threads/14_event.ml': 4,
 'test/threads/15_semaphore.ml': 5,
 'test/threads/16_channels_concurrent.ml': 4,
 'test/threads/18_finaliser_weak.ml': 3,
 'test/threads/19_churn_stack.ml': 7,
 'test/threads/20_init_threads.ml': 5,
 'test/threads/22_ococ_shape.ml': 16,
 'test/threads/24_fork_threads.ml': 18,
 'test/threads/25_deep_thread_exit.ml': 3,
 'test/threads_smoke/smoke1.ml': 3,
 'test/threads_smoke/smoke2.ml': 10,
 'test/threads_smoke/smoke3.ml': 5}
ZERO = [
    r"\bMutex__", r"\bStdlib\.Mutex\b",
    r"\bMutex\.t\b", r"\bMutex\.try_lock\b",
    r"\bMutex\.protect\b",
]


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
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bMutex\b", texts[p]))
        for p in bin_ml}
check("bare Mutex exactly dce 0, main 10, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 10,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Mutex"') for p in bin_ml}
check("quoted Mutex exactly main 3",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 3,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bMutex\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 4",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 4,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Mutex\b", texts[p]))
         for p in bin_ml}
check("open Mutex exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bMutex\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Mutex entries exactly lock/unlock/create 1 in main",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"lock": 1, "unlock": 1,
                                  "create": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
dispatch = {p: texts[p].count('"Mutex.create"') for p in bin_ml}
check("quoted Mutex.create exactly main 1",
      dispatch == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(dispatch))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Mutex/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/mutex.ml present",
      "stdlib/mutex.ml" in tracked)
lower = {p: len(re.findall(r"\bmutex\b", texts[p]))
         for p in bin_ml}
check("lowercase mutex exactly dce 0, main 16, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 16,
                "bin/spawn_plan.ml": 0}, str(lower))
mutex_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])mutex(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_mutex_surface_audit.py")
check("tracked mutex-token paths exactly as censused",
      mutex_paths == ["stdlib/mutex.ml",
                      "test/threads/02_mutex_counter.ml",
                      "test/threads/03_mutex_errors.ml",
                      "test/threads/04_mutex_structure.ml"],
      str(mutex_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bMutex\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Mutex mentions exactly as censused",
      non_bin == NON_BIN_MUTEX, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_mutex_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_mutex_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
