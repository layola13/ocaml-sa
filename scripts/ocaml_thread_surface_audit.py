#!/usr/bin/env python3
"""Audit: the frontend's own thread surface stays known.

The OCaml frontend's Thread/Mutex/Condition/Event/
Semaphore surface was unpinned (found 2026-12-29):
bin holds exactly three .ml files, and the spelling
census (strings, comments and emitted runtime names
included, as in the sibling surface audits) has, all
in main, Thread 18 (create 5, exit 4, self 2, id 1;
no Thread.join/delay/yield spelling -- those go
through the sa_thr_* primitives), Mutex 10,
Condition 8, Event 7, Semaphore 5, and 46 distinct
sa_thr_* names totalling 77 spellings (ocaml_-prefixed
primitive names included, hence no leading word
boundary on those patterns). Domain spellings are
zero. The thread primitives are the exact seam the
WASM/JS/C backends must each supply or refuse loudly,
so one new sa_thr_* name or Thread entry point
slipped into bin would quietly widen that contract,
surfacing only at backend integration.

Pinned, 2026-12-29 (counts include this audit itself):
- tracked census at least 750, bin .ml set exactly the
  known three;
- Thread/Mutex/Condition/Event/Semaphore and every
  sa_thr_* count exactly as censused, per file;
- the unused thread entry points and Domain spellings
  appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_thread_surface_audit.py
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
    r"\bThread\b": {'bin/main.ml': 18},
    r"\bThread\.create\b": {'bin/main.ml': 5},
    r"\bThread\.exit\b": {'bin/main.ml': 4},
    r"\bThread\.self\b": {'bin/main.ml': 2},
    r"\bThread\.id\b": {'bin/main.ml': 1},
    r"\bMutex\b": {'bin/main.ml': 10},
    r"\bMutex\.lock\b": {'bin/main.ml': 1},
    r"\bMutex\.unlock\b": {'bin/main.ml': 1},
    r"\bMutex\.create\b": {'bin/main.ml': 1},
    r"\bCondition\b": {'bin/main.ml': 8},
    r"\bCondition\.wait\b": {'bin/main.ml': 1},
    r"\bCondition\.create\b": {'bin/main.ml': 1},
    r"\bEvent\b": {'bin/main.ml': 7},
    r"\bEvent\.choose\b": {'bin/main.ml': 1},
    r"\bEvent\.sync\b": {'bin/main.ml': 1},
    r"\bEvent\.new_channel\b": {'bin/main.ml': 1},
    r"\bSemaphore\b": {'bin/main.ml': 5},
    r"\bSemaphore\.Counting\b": {'bin/main.ml': 1},
    r"\bSemaphore\.Binary\b": {'bin/main.ml': 1},
    r"sa_thr_after_fork_child\b": {'bin/main.ml': 2},
    r"sa_thr_cond_broadcast\b": {'bin/main.ml': 2},
    r"sa_thr_cond_wait\b": {'bin/main.ml': 2},
    r"sa_thr_condition_broadcast\b": {'bin/main.ml': 1},
    r"sa_thr_condition_create\b": {'bin/main.ml': 1},
    r"sa_thr_condition_signal\b": {'bin/main.ml': 1},
    r"sa_thr_condition_wait\b": {'bin/main.ml': 1},
    r"sa_thr_create\b": {'bin/main.ml': 4},
    r"sa_thr_current_id\b": {'bin/main.ml': 2},
    r"sa_thr_delay\b": {'bin/main.ml': 1},
    r"sa_thr_detach\b": {'bin/main.ml': 2},
    r"sa_thr_event_always\b": {'bin/main.ml': 1},
    r"sa_thr_event_choose\b": {'bin/main.ml': 1},
    r"sa_thr_event_guard\b": {'bin/main.ml': 1},
    r"sa_thr_event_new_channel\b": {'bin/main.ml': 1},
    r"sa_thr_event_poll\b": {'bin/main.ml': 1},
    r"sa_thr_event_receive\b": {'bin/main.ml': 1},
    r"sa_thr_event_send\b": {'bin/main.ml': 1},
    r"sa_thr_event_sync\b": {'bin/main.ml': 1},
    r"sa_thr_event_wrap\b": {'bin/main.ml': 1},
    r"sa_thr_event_wrap_abort\b": {'bin/main.ml': 1},
    r"sa_thr_exit\b": {'bin/main.ml': 4},
    r"sa_thr_finish\b": {'bin/main.ml': 2},
    r"sa_thr_join\b": {'bin/main.ml': 3},
    r"sa_thr_mutex_create\b": {'bin/main.ml': 1},
    r"sa_thr_mutex_lock\b": {'bin/main.ml': 3},
    r"sa_thr_mutex_try_lock\b": {'bin/main.ml': 1},
    r"sa_thr_mutex_unlock\b": {'bin/main.ml': 3},
    r"sa_thr_park\b": {'bin/main.ml': 2},
    r"sa_thr_print_uncaught\b": {'bin/main.ml': 2},
    r"sa_thr_self\b": {'bin/main.ml': 1},
    r"sa_thr_sem_acquire\b": {'bin/main.ml': 1},
    r"sa_thr_sem_binary_make\b": {'bin/main.ml': 1},
    r"sa_thr_sem_counting_make\b": {'bin/main.ml': 1},
    r"sa_thr_sem_get_value\b": {'bin/main.ml': 1},
    r"sa_thr_sem_release\b": {'bin/main.ml': 1},
    r"sa_thr_sem_try_acquire\b": {'bin/main.ml': 1},
    r"sa_thr_spawn\b": {'bin/main.ml': 2},
    r"sa_thr_thread_create\b": {'bin/main.ml': 1},
    r"sa_thr_thread_id\b": {'bin/main.ml': 1},
    r"sa_thr_tls_get\b": {'bin/main.ml': 3},
    r"sa_thr_tls_set\b": {'bin/main.ml': 6},
    r"sa_thr_token\b": {'bin/main.ml': 2},
    r"sa_thr_wake\b": {'bin/main.ml': 2},
    r"sa_thr_yield\b": {'bin/main.ml': 2},
    r"sa_thr_yield_fn\b": {'bin/main.ml': 1},
}
ZERO = [r"\bThread\.join\b",
        r"\bThread\.delay\b",
        r"\bThread\.yield\b",
        r"\bThread\.kill\b",
        r"\bThread\.equal\b",
        r"\bThread\.wait_signal\b",
        r"\bThread\.wait_timed_signal\b",
        r"\bThread\.mask\b",
        r"\bMutex\.try_lock\b",
        r"\bCondition\.signal\b",
        r"\bCondition\.broadcast\b",
        r"\bEvent\.send\b",
        r"\bEvent\.receive\b",
        r"\bEvent\.wrap\b",
        r"\bEvent\.guard\b",
        r"\bEvent\.poll\b",
        r"\bEvent\.always\b",
        r"\bSemaphore\.Counting\.make\b",
        r"\bDomain\b",
        r"\bDomain\.\w+"]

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
check("tracked census at least 750", len(tracked) >= 750,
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
check("no unused thread entry points in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_thread_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_thread_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
