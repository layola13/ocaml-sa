#!/usr/bin/env python3
"""Audit: the process-control contract (kill/waitpid/execve/lockf).

Four exits carry it. This audit pins the frontend half so a
host implementing them (sunny's JS host, xiaohuoche's WASM
host) knows the exact shapes:

- four exits, all declared exactly once in the runtime text
  and never stripped (only sigmask/itimer declarations are
  ever removed), so every host must supply all four imports
  even if no program kills, waits, execs or locks:
  sa_unix_execve(&path, path_len u64, &argv, argv_len u64,
  &envp, envp_len u64) -> i32,
  sa_unix_waitpid(pid i32, &out, options i32) -> i32,
  sa_unix_kill(pid i32, sig i32) -> i32 and
  sa_unix_lockf(fd i32, cmd i32, len i64) -> i32. None of
  the four has a capability name, so there is no exits-mask
  bit a host can leave off to refuse them by name -- a host
  that cannot do one must answer a negated errno itself
  (ENOSYS is -38), never fake success: a faked kill leaves
  grandchildren running, a faked waitpid loses the exit
  status, a faked lockf breaks mutual exclusion silently;
- the return family is negated errno, not the compressed
  status of the net exits: unix.ml raises fail (-r) for any
  negative r, so the host answers the true Linux errno
  negated (ESRCH -3, EPERM -1, ECHILD -10, EINVAL -22).
  Answering a compressed code here names the wrong error;
- kill: pid crosses untouched (positive pid, 0 for the
  caller's group, negative for a process group), signal
  crosses as a Linux number -- unix.ml translates OCaml's
  negative abstract Sys.sig* through its linux_signals
  table, positive numbers pass through as OS numbers, an
  abstract number with no table entry is refused frontend
  as EINVAL 22 and never reaches the exit, and signal 0
  is the existence probe (ESRCH vs EPERM told apart by the
  host). The wrapper does not release the GIL, so the host
  side must be cheap and non-blocking;
- waitpid: pid crosses untouched (-1 any child, 0 and
  negative for process groups), options is exactly
  WNOHANG 1 | WUNTRACED 2, nothing else is ever set. The
  GIL is released around the call, so a blocking wait is
  expected. Return is the reaped pid, 0 for WNOHANG with
  nothing ready (unix.ml answers (0, WEXITED 0)), or a
  negated errno; -4 EINTR is special-cased (signal poll
  runs, then EINTR raises). The out slot is preset 0 and
  read back as i32 raw wait status, decoded frontend:
  low 7 bits 0 is WEXITED with code at bits 8..15, low
  byte 127 is WSTOPPED with the stop signal at bits
  8..15, anything else is WSIGNALED with the low 7 bits
  as the killing signal; signal numbers in the status are
  Linux numbers, mapped back to abstract frontend. A host
  must therefore deliver a true raw status, not a
  compressed one, and a stopped child must stay waitable
  (the frontend keeps it in its table);
- execve: path crosses as ptr+len with no NUL, argv and
  envp as vectors of 16-byte (ptr, len) pairs, strings
  not NUL-terminated. The frontend caps each vector at
  1024 entries and answers -7 E2BIG itself past that, so
  the host never sees a longer vector. Empty argv never
  crosses either: unix.ml substitutes [|prog|]. Inherit
  vs empty environment are different calls: has_env 0
  passes envp_len 0 with the ev slot still 0, has_env 1
  passes an allocated vector whose length may be 0 -- a
  host must not collapse the two into one. Only failure
  returns, as negated errno; success never returns, so a
  host that cannot replace the image must answer -38,
  not return 0. PATH search, ENOEXEC/interpreter checks
  and close-on-exec descriptor closing all happen
  frontend before the call, so the path that crosses is
  the resolved one and descriptors the program marked
  cloexec are already closed when the host sees it. The
  wrapper does not release the GIL;
- lockf: fd crosses bare (no fd+1000000 handle offset --
  this is the raw family), cmd is this layer's own order
  F_ULOCK 0, F_LOCK 1, F_TLOCK 2, F_TEST 3, F_RLOCK 4,
  F_TRLOCK 5, len is i64 bytes from the current offset
  (0 means to end of file). The GIL is released around
  the call because F_LOCK blocks. The semantics owed are
  POSIX record locks, not flock: per-process ownership,
  closing any descriptor for the file releases the locks,
  fork does not inherit them, re-locking in the same
  process does not block against itself. A host that
  fakes success here silently breaks the credential-file
  mutual exclusion ococ holds F_LOCK for.

Pinned, 2026-12-29:
- the four extern declarations, each exactly once;
- no capability name for any of the four; only sigmask
  and itimer declarations are ever stripped;
- negated-errno family in unix.ml for all four;
- kill pid/signal passthrough, abstract table, EINVAL
  refusal, no GIL release;
- waitpid options 1|2, GIL released, out preset 0 read
  i32, raw-status decode, EINTR -4, WNOHANG 0 shape;
- execve pair vectors, 1024 caps answering -7, empty
  argv substituted, inherit vs empty env distinct,
  cloexec closed before the call;
- lockf bare fd, cmd order 0..5, GIL released;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/process_control_contract_audit.py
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
unix_ml = read_text("stdlib/unix.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

DECLS = [
    "@extern sa_unix_execve(&path: ptr, path_len: u64, &argv: ptr, argv_len: u64, &envp: ptr, envp_len: u64) -> i32",
    "@extern sa_unix_waitpid(pid: i32, &out: ptr, options: i32) -> i32",
    "@extern sa_unix_kill(pid: i32, sig: i32) -> i32",
    "@extern sa_unix_lockf(fd: i32, cmd: i32, len: i64) -> i32",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no capability name for any of the four",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);'
          in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml
      and '("kill"' not in main_ml
      and '("waitpid"' not in main_ml
      and '("execve"' not in main_ml
      and '("lockf"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern sa_unix_' not in main_ml)

check("each exit called exactly once",
      main_ml.count("call @sa_unix_execve(") == 1
      and main_ml.count("call @sa_unix_waitpid(") == 1
      and main_ml.count("call @sa_unix_kill(") == 1
      and main_ml.count("call @sa_unix_lockf(") == 1)

check("negated-errno family in unix.ml for all four",
      'if r.(0) < 0 then fail (-r.(0)) "waitpid" "";' in unix_ml
      and 'if r < 0 then fail (-r) "kill" ""' in unix_ml
      and 'if r < 0 then fail (-r) "lockf" ""' in unix_ml
      and "fail (-r) fn prog" in unix_ml)

check("kill: abstract table, EINVAL refusal, no GIL release",
      "[ 6; 14; 8; 1; 4; 2; 9; 13; 3; 11; 15; 10; 12; 17; 18; 19; 20; 21;"
          in unix_ml
      and 'if sg < 0 then fail 22 "kill" "";' in unix_ml
      and "@ocaml_u_kill(pid: i64, sg: i64) -> i64:\nL_ENTRY:\n"
          "    r = call @sa_unix_kill(pid, sg)\n    return r" in main_ml)

check("waitpid: options WNOHANG 1 | WUNTRACED 2 only",
      "(if List.mem WNOHANG flags then 1 else 0)\n"
      "    lor (if List.mem WUNTRACED flags then 2 else 0)" in unix_ml
      and "let wait () = waitpid [] (-1)" in unix_ml)

check("waitpid: GIL released, out preset 0 read as i32",
      "    out = stack_alloc 8\n    store out+0, 0\n"
      "    thr_tok = call @ocaml_thr_release()\n"
      "    r = call @sa_unix_waitpid(pid, &out, opts)\n"
      "    call @ocaml_thr_acquire(thr_tok)\n"
      "    raw = load out+0 as i32" in main_ml)

check("waitpid: EINTR -4 special, WNOHANG 0 shape, raw decode",
      'if r.(0) = -4 then begin ignore (signal_poll ()); fail 4 "waitpid" "" end;'
          in unix_ml
      and "if r.(0) = 0 then (0, WEXITED 0)" in unix_ml
      and "if raw land 255 = 127 then WSTOPPED (abstract_signal ((raw lsr 8) land 255))"
          in unix_ml
      and "else if low = 0 then WEXITED ((raw lsr 8) land 255)" in unix_ml
      and "else WSIGNALED (abstract_signal low)" in unix_ml)

check("execve: 1024-entry caps answer -7 frontend",
      main_ml.count("big = sgt n, 1024") == 1
      and "big2 = sgt m, 1024" in main_ml
      and main_ml.count("return -7") == 2)

check("execve: 16-byte ptr/len pair vectors, path ptr+len",
      "    po = mul i, 16\n    d = add av, po\n"
      "    store d+0, str\n    store d+8, ln" in main_ml
      and "    r = call @sa_unix_execve(&path, pn, &av, n, &ev, m)"
          in main_ml
      and "    av = stack_alloc 16384" in main_ml
      and "    ev = stack_alloc 16384" in main_ml)

check("execve: inherit vs empty env distinct, empty argv substituted",
      "    ev = 0\n    m = 0\n    have = ne has_env, 0" in main_ml
      and "let args = if Array.length args = 0 then [| prog |] else args in"
          in unix_ml
      and "let r = u_execve real args env (if env_changed then 1 else 0) in"
          in unix_ml)

check("execve: cloexec closed frontend before the call",
      "List.iter (fun fd -> ignore (raw_close fd)) (cloexec_list ());\n"
      "  let r = u_execve real args env" in unix_ml)

check("lockf: cmd order 0..5, bare fd, GIL released",
      "| F_ULOCK -> 0 | F_LOCK -> 1 | F_TLOCK -> 2 | F_TEST -> 3\n"
      "    | F_RLOCK -> 4 | F_TRLOCK -> 5" in unix_ml
      and "@ocaml_u_lockf(fd: i64, cmd: i64, len: i64) -> i64:\nL_ENTRY:\n"
      "    thr_tok = call @ocaml_thr_release()\n"
      "    r = call @sa_unix_lockf(fd, cmd, len)\n"
      "    call @ocaml_thr_acquire(thr_tok)" in main_ml)

check("README scripts index lists this audit",
      "- scripts/process_control_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/process_control_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
