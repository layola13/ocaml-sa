#!/usr/bin/env python3
"""Audit: the runtime plumbing contract (diagnostic write,
modstate slot, raw process wait).

Four exits carry the runtime itself rather than any OCaml
surface. This audit pins the frontend half so a host
implementing them (sunny's JS host, xiaohuoche's WASM host)
knows the exact shapes:

- all four declared exactly once in the runtime text and
  never stripped (only sigmask/itimer declarations are ever
  removed), none capability-gated, so every host must supply
  all four imports: sa_io_write_all(handle u64, msg ptr,
  len u64) -> i32, sa_modstate_get_u64(key u64) -> u64,
  sa_modstate_set_u64(key u64, value u64) -> i32 and
  sa_std_process_wait_raw(handle u64, out_raw ptr) -> i64;
- sa_io_write_all is called 83 times, every call with
  handle 3 (the stderr handle; no other handle ever crosses
  here, stdout and channel IO ride other exits) and a
  ptr/len pair over runtime-owned constant text or a
  message buffer. It is the diagnostic path: GC fatals,
  bad-environment reports, stack-overflow and thread-kill
  notices. No caller reads the i32 result, so a host that
  drops the bytes fails silently -- the write must really
  land on stderr, whole (write_all, not a partial write
  the caller would have to resume, because nobody resumes
  it), and it must work when the heap is exhausted and
  from inside fatal paths, so it may not allocate in the
  guest or wait on anything the fatal path holds;
- modstate carries exactly one slot: key 3405737795, set
  once in gc_init to the GC state pointer, read in
  gc_state. A get answering 0 means uninitialised and
  triggers gc_init; the set result is ignored. So the
  host store must answer 0 for a never-set key (never
  garbage, never an error), must return the exact u64
  stored (it is a guest pointer, bit-for-bit), and must
  persist for the life of the instance across every call
  boundary. A host that loses the slot re-runs gc_init on
  the next allocation and orphans the heap; a host that
  answers nonzero for an unset key hands the runtime a
  wild state pointer. The slot is inserted first so the
  linear scan behind it costs almost nothing -- hosts with
  a scan should keep that property, it sits under every
  runtime helper that holds no state buffer;
- sa_std_process_wait_raw is called exactly once, from
  ocaml_raw_command (Sys.command): spawn first (argv
  ptr/len pairs, stdio inherited), on spawn failure the
  frontend answers 32512 (127 << 8) without waiting, on
  success it releases the GIL, waits, reacquires, and
  reads the raw wait status as an i32 from the out slot.
  The host must write the genuine raw status word
  (exit code in bits 8-15, killing signal in bits 0-6),
  not a decoded exit code: sys_command decodes it as
  stock does -- signal death answers 255 whatever the
  signal, clean exit answers the code -- and a decoded
  value would turn exit 143 and death by TERM into the
  same answer, the exact confusion wait_raw exists to
  avoid. The i64 status return itself is never read, so
  the out slot is the only channel: a host that waits but
  writes nothing leaves the preset 0, which reads as a
  clean exit 0. The wait must really block until the
  child ends (the GIL is released around it precisely so
  other threads run meanwhile) and must reap the child,
  not leave a zombie per Sys.command.

Pinned, 2026-12-29:
- the four extern declarations, each exactly once;
- no capability name for any; only sigmask and itimer
  declarations are ever stripped;
- io_write_all: 83 calls, all handle 3, result unread;
- modstate: one key 3405737795, one set in gc_init, one
  get in gc_state, 0 means initialise, set result ignored;
- wait_raw: one call, GIL released around it, raw status
  read as i32 from the out slot, spawn failure answers
  32512 without waiting;
- sys_command decoding: signal death 255, clean exit the
  code, command length refused past 7000;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/runtime_plumbing_contract_audit.py
"""

import os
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

DECLS = [
    "@extern sa_io_write_all(handle: u64, &msg: ptr, len: u64) -> i32",
    "@extern sa_modstate_get_u64(key: u64) -> u64",
    "@extern sa_modstate_set_u64(key: u64, value: u64) -> i32",
    "@extern sa_std_process_wait_raw(handle: u64, &out_raw: ptr) -> i64",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no capability name for any of the four",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);'
          in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml
      and '("io_write_all"' not in main_ml
      and '("modstate"' not in main_ml
      and '("process_wait_raw"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern sa_io_write_all' not in main_ml
      and 'sub "@extern sa_modstate' not in main_ml
      and 'sub "@extern sa_std_process_wait_raw' not in main_ml)

check("io_write_all: 83 calls, every one handle 3",
      main_ml.count("call @sa_io_write_all(") == 83
      and main_ml.count("call @sa_io_write_all(3,") == 83,
      "calls %d handle3 %d" % (main_ml.count("call @sa_io_write_all("),
                               main_ml.count("call @sa_io_write_all(3,")))

check("modstate: one key, set in gc_init, get in gc_state",
      main_ml.count("3405737795") == 2
      and "x = call @sa_modstate_set_u64(3405737795, st)" in main_ml
      and "st = call @sa_modstate_get_u64(3405737795)" in main_ml
      and main_ml.count("call @sa_modstate_set_u64(") == 1
      and main_ml.count("call @sa_modstate_get_u64(") == 1)
check("modstate 0 means initialise, set result ignored",
      "@ocaml_gc_state() -> i64:\nL_ENTRY:\n"
      "    st = call @sa_modstate_get_u64(3405737795)\n"
      "    z = eq st, 0\n"
      "    br z -> L_INIT, L_OK\n"
      "L_INIT:\n"
      "    st = call @ocaml_gc_init()" in main_ml)

check("wait_raw: one call, GIL released around it, i32 raw read",
      main_ml.count("call @sa_std_process_wait_raw(") == 1
      and "    thr_tok = call @ocaml_thr_release()\n"
          "    st2 = call @sa_std_process_wait_raw(h, &slot)\n"
          "    call @ocaml_thr_acquire(thr_tok)\n"
          "    raw = load out+8 as i32" in main_ml)
check("spawn failure answers 32512 without waiting",
      "    st = call @sa_std_process_spawn(&av, 4, &out)\n"
      "    bad = ne st, 0\n"
      "    br bad -> L_FAIL, L_OK\n"
      "L_FAIL:\n"
      "    !out\n"
      "    !av\n"
      "    return 32512" in main_ml)

check("sys_command decodes raw status the stock way",
      "if raw land 127 = 0 then (raw lsr 8) land 255 else 255"
          in main_ml
      and "if string_length cmd > 7000 then" in main_ml)

check("README scripts index lists this audit",
      "- scripts/runtime_plumbing_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/runtime_plumbing_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
