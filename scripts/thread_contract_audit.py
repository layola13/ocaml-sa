#!/usr/bin/env python3
"""Audit: the thread contract behind Thread and the GIL.

Every program rides these exits before any OCaml runs (main
itself is moved onto a created thread), and Thread/Mutex/
Condition ride them after. This audit pins the frontend half
so a host implementing them (sunny's JS host, xiaohuoche's
WASM host) knows the exact shapes:

- ten exits, NO capability gate: sa_thr_create, sa_thr_join,
  sa_thr_detach, sa_thr_exit, sa_thr_tls_get, sa_thr_tls_set,
  sa_thr_mutex_lock, sa_thr_mutex_unlock, sa_thr_cond_wait,
  sa_thr_cond_broadcast. None is stripped and no
  OCAML_SA_EXITS name selects them, so every host must supply
  all ten imports unconditionally -- even a program that
  never mentions Thread starts through create+join;
- create(*entry, arg u64, stack_bytes u64, &out) -> i32:
  entry is a function pointer whose one argument is arg
  verbatim (a descriptor pointer for workers, a stack slot
  for main), out receives an opaque u64 handle. Status 0 is
  success, nonzero is the negative errno and the OCaml side
  raises Sys_error with it -- there is NO synchronous
  fallback: a host that cannot really run entry on another
  execution context must answer failure, never run the thunk
  inline inside create (the creator still holds the GIL, so
  inline execution deadlocks or corrupts the queue; the WASM
  spin of 2026-12-28 was exactly this). Stack is 512MiB by
  default (536870912), env-tunable in KiB between 256 and
  1048576 with a loud fatal outside, and only touched pages
  may cost memory -- a host that commits the whole stack per
  thread makes 128 parked threads unaffordable;
- workers are detached immediately after create and the
  detach status is never read; sa_thr_join is used exactly
  once in the whole runtime, by the parked original main
  waiting for the program thread, and its status is also
  never read -- the exit code comes from the out slot and
  goes to sys_exit. OCaml-level Thread.join is park/wake on
  the GIL queue, never sa_thr_join, so a host join that only
  works for the main pair is sufficient, but it must block
  until entry returns and write entry's u64 result;
- sa_thr_exit(result u64) -> i32 is called with 0 from
  worker death, after DONE is published and the GIL granted,
  and it must not return: Thread.exit runs no finally
  because there is no return to run it on. Known silent
  corner, stated not hidden: if a host exit does return,
  the frontend simply returns 0 from finish and the dead
  thread's frame unwinds into its entry wrapper -- nothing
  checks. Exit from the main/program thread is a different
  door (exit_group), never this one;
- tls is ONE u64 word per thread: 0 means no descriptor yet
  (build main's), 1 is the bootstrap sentinel distinguishing
  the program thread's first entry from a re-entry, anything
  else is a descriptor pointer. tls_set status is assigned
  and never read at every call site, so a host that fails to
  store gets silent descriptor confusion, not an error --
  the word must round-trip exactly;
- the GIL itself is frontend: one OS mutex at GC state
  +1536 and one condition at +1568, both zero-initialized
  32-byte blocks inside a 64-byte span the fork child
  re-zeroes whole. mutex_lock/unlock and cond_broadcast
  statuses are never read. cond_wait(&c, &m, -1) is the only
  wait shape ever issued -- timeout always -1, infinite --
  and the waiter loops re-checking ownership, so spurious
  wakeups are harmless but lost wakeups are fatal: wait must
  atomically release the mutex while blocking, and broadcast
  must wake every waiter (only the FIFO head leaves; waking
  one arbitrary waiter can wake a non-head and strand the
  head asleep). A host whose wait/broadcast are no-ops
  hangs the first contended switch, silently;
- scheduling above the exits: FIFO queue, grant only to the
  head, yield/tick re-queue at the tail so the yielder
  cannot retake the lock, 10ms tick quantum with a 20000
  budget, lone thread budget 1099511627776. Descriptor is a
  32768-byte mmap, shadow stack 33554432, switch copies
  40 + 16392 transient bytes each way. After fork the child
  keeps only the survivor: queue emptied, live count 1,
  other descriptors marked done with thunks dropped, mutex
  and condition re-zeroed, tls set to the survivor.

Pinned, 2026-12-29:
- the ten extern declarations, each exactly once;
- no thread capability in exit_capabilities;
- spawn failure path, immediate detach, stack size/env gate;
- join used once (bootstrap), detach/exit/tls statuses unread;
- entry queues for the GIL before running the thunk;
- finish publishes DONE and grants before sa_thr_exit;
- cond_wait only with -1 inside the owner re-check loop;
- tick quantum, budgets, descriptor/shadow sizes;
- after-fork reset shape;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/thread_contract_audit.py
"""

import os
import re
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

for decl in (
        "@extern sa_thr_create(*entry: ptr, arg: u64, "
        "stack_bytes: u64, &out: ptr) -> i32",
        "@extern sa_thr_join(handle: u64, &out: ptr) -> i32",
        "@extern sa_thr_detach(handle: u64) -> i32",
        "@extern sa_thr_exit(result: u64) -> i32",
        "@extern sa_thr_tls_get() -> u64",
        "@extern sa_thr_tls_set(v: u64) -> i32",
        "@extern sa_thr_mutex_lock(&m: ptr) -> i32",
        "@extern sa_thr_mutex_unlock(&m: ptr) -> i32",
        "@extern sa_thr_cond_wait(&c: ptr, &m: ptr, "
        "timeout_ms: i64) -> i32",
        "@extern sa_thr_cond_broadcast(&c: ptr) -> i32"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no thread capability gate exists",
      '("thread"' not in main_ml and '("thr"' not in main_ml
      and '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);'
          ' ("ioctl", 8);' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


spawn = body_of("ocaml_thr_spawn")
check("spawn: descriptor 32768, shadow 33554432, thunk rooted "
      "before create",
      "d = call @ocaml_gc_mmap(32768, 3)" in spawn
      and "shadow = call @ocaml_gc_mmap(33554432, 3)" in spawn
      and spawn.index("store d+48, thunk")
      < spawn.index("ocaml_thr_create_os"))
check("spawn: failure marks done, live--, answers status, "
      "no synchronous fallback",
      "bad = ne c, 0" in spawn and "store d+16, 4" in spawn
      and "return c" in spawn
      and "ocaml_apply" not in spawn)
check("spawn: detach immediately, status never read",
      "z2 = call @sa_thr_detach(h)" in spawn
      and spawn.count("z2 =") == 1
      and "store d+8, h" in spawn)

stack = body_of("ocaml_stack_bytes")
check("stack: 512MiB default, env KiB 256..1048576 loud fatal",
      "return 536870912" in stack
      and "lo = slt kb, 256" in stack
      and "hi = sgt kb, 1048576" in stack
      and "ocaml_gc_fatal_num" in stack)

check("join used exactly once, by main bootstrap, status unread",
      main_ml.count("call @sa_thr_join") == 1
      and "j = call @sa_thr_join(h, &res)"
          in body_of("ocaml_main_bootstrap"))
boot = body_of("ocaml_main_bootstrap")
check("bootstrap: tls 1 sentinel, 0 spawns, other returns; "
      "exit code from join slot",
      "mine = eq t, 1" in boot and "other = ne t, 0" in boot
      and "code = load res+0" in boot
      and "call @sys_exit(code)" in boot)
check("bootstrap create failure: warning, run on inherited "
      "stack, not silent",
      "bad = ne c, 0" in boot and "OCAML_STACK_WARN" in boot)

entry = body_of("ocaml_thr_entry")
check("entry: tls_set descriptor, queue for GIL before thunk",
      "r = call @sa_thr_tls_set(d)" in entry
      and entry.index("ocaml_thr_wait_gil")
      < entry.index("ocaml_apply"))
finish = body_of("ocaml_thr_finish")
check("finish: DONE + live-- + grant before sa_thr_exit(0), "
      "returning exit falls through unchecked",
      "store me+16, 4" in finish
      and finish.index("ocaml_thr_grant")
      < finish.index("z = call @sa_thr_exit(0)")
      and finish.count("z =") == 1)

wait = body_of("ocaml_thr_wait_gil")
check("cond_wait: only -1 timeout in runtime, owner re-check "
      "loop, mutex +1536 cond +1568",
      main_ml.count("call @sa_thr_cond_wait") == 1
      and "r = call @sa_thr_cond_wait(&c, &m, -1)" in wait
      and "jmp L_C" in wait
      and "c = add st, 1568" in wait
      and "m = add st, 1536" in wait)
grant = body_of("ocaml_thr_grant")
check("grant: FIFO head only, broadcast wakes all waiters",
      "h = load st+1032" in grant
      and "store st+1024, h" in grant
      and "r = call @sa_thr_cond_broadcast(&c)" in grant)
check("mutex lock/unlock statuses never read",
      "r = call @sa_thr_mutex_lock(&m)"
          in body_of("ocaml_thr_os_lock")
      and "r = call @sa_thr_mutex_unlock(&m)"
          in body_of("ocaml_thr_os_unlock"))

tick = body_of("ocaml_thr_tick")
check("tick: 10ms quantum, budget 20000, lone budget "
      "1099511627776, tail re-queue",
      "early = slt dt, 10000000" in tick
      and "store b+16568, 20000" in tick
      and "store b+16568, 1099511627776" in tick
      and "call @ocaml_thr_switch_out(me, 1)" in tick)
save = body_of("ocaml_thr_save")
check("switch copies 40 + 16392 transient bytes",
      "r = call @memmove(&dst, &b, 40)" in save
      and "r2 = call @memmove(&dst2, &src, 16392)" in save)

fork = body_of("ocaml_thr_after_fork_child")
check("after fork: survivor tls, queue empty, live 1, others "
      "done, mutex+cond 64B re-zeroed",
      "z = call @sa_thr_tls_set(me)" in fork
      and "store st+1032, 0" in fork
      and "store st+1064, 1" in fork
      and "store d+16, 4" in fork
      and "q = call @memset(&m, 0, 64)" in fork)

check("README scripts index lists this audit",
      "- scripts/thread_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/thread_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
