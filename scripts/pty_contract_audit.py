#!/usr/bin/env python3
"""Audit: the pty contract behind ococ's terminal engine.

Eleven exits carry it. This audit pins the frontend half so
a host implementing them (sunny's JS host, xiaohuoche's
WASM host) knows the exact shapes:

- eleven exits, all declared exactly once in the runtime
  text and never stripped (only sigmask/itimer declarations
  are ever removed), so every host must supply all eleven
  imports even if no program spawns a pty:
  sa_pty_spawn_cwd(&file, file_len, &argv, argv_len, cols
  u16, rows u16, &cwd, cwd_len, &out_handle) -> i32 -- the
  only i32 in the group -- and ten i64 exits: read, write,
  poll, resize, winsize, pid, kill, try_wait, close and
  master_fd. Only master_fd has a capability name (pty_fd,
  bit 16, on by default): with it off the OCaml spawn stub
  refuses by name before any call, because a handle is not
  a Unix.file_descr and the frontend will not fake one;
  the other ten have no capability name at all;
- spawn wire format: file and cwd are pointer+length, no
  NUL; argv is an array of (ptr, len) pairs, 16 bytes
  each, staged in a fixed 8192-byte stack buffer -- 512
  pairs fit, and the staging loop has no bound check, so
  a longer argv overruns the buffer (pinned as a known
  frontend corner, not hidden). cols/rows cross as u16,
  so wider values truncate at the boundary. An empty cwd
  (length 0) inherits; a cwd the child cannot enter is a
  child exiting 127 with a live master, never an
  exception in the parent, and the parent never chdirs
  around the call. A missing program and a cwd over 7936
  bytes take the same 127 path via /bin/sh in the
  frontend, before the host is asked. The child inherits
  the original environ and every open descriptor except
  what the spawn wrapper's close-on-exec closings remove;
- spawn answers [status; handle; pid]. The pid comes from
  a second call, sa_pty_pid, whose status is never read:
  the out slot is preset 0, so a host that fails pid on a
  live handle yields pid 0 silently, and that 0 is what
  the registries record. On spawn failure handle and pid
  are both forced to -1 and unix.ml fails with EIO (5)
  whatever the status was -- the compressed status has no
  errno, so spawn failure reasons do not cross;
- master_fd is borrowed: the session owns the descriptor,
  the out slot is preset -1 and read as i32, and any
  nonzero status collapses to -9 (EBADF) regardless of
  cause. unix.ml dups it at once, sets close-on-exec on
  the dup, and records (pid, handle) and (master, handle)
  in its registries; the program only ever holds the dup.
  A host that answers a descriptor it does not keep owned
  by the session, or that closes it when the dup closes,
  breaks the stale-registry reasoning the dup exists for;
- read/write/poll release the GIL around the host call;
  resize, winsize, try_wait, kill and close hold it, so
  those five must be cheap and non-blocking in the host.
  read/write bounce through per-thread scratch (the host
  never sees a heap address), answer [status; count] with
  partial counts, and the copy-in is clamped to the
  request. pty_read folds EIO and EINTR into a zero read
  on the backend side, so end-of-output and interruption
  are the same answer. poll answers events in the out
  slot; winsize answers u16 cols and rows in two slots
  the frontend presets to 0 (the backend does not clear
  them), so failure reads 0x0 beside a nonzero status.
  try_wait answers [status; done; exit_status] but ococ's
  children are reaped by the real waitpid, which answers
  the raw status the handle compresses away;
- close is two halves and only one is checked. Unix.close
  on a pty master closes the dup, then calls pty close
  through the handle and ignores its status; if the host
  close does not actually hang up the session, the child
  never sees EOF and nothing anywhere reports it. Resize
  prefers ioctl TIOCSWINSZ on the descriptor when the
  ioctl capability is on (works on any terminal, kernel
  sends SIGWINCH) and only falls back to sa_pty_resize
  through the fd-to-handle map otherwise, answering EBADF
  (9) for a descriptor it did not spawn.

Pinned, 2026-12-29:
- the eleven extern declarations, each exactly once;
- pty_fd capability bit 16, on by default, gating only
  master_fd; no capability name for the other ten;
- spawn staging: 8192-byte argv buffer, 16-byte pairs,
  no bound check; cwd 7936 cap and exit127 path;
- pid status unread, preset 0; spawn failure -1/-1 and
  EIO 5 in unix.ml;
- master_fd preset -1, i32 read, nonzero status to -9,
  immediate dup, close-on-exec, both registries;
- GIL released for read/write/poll only; bounce and
  clamped copy-in; winsize preset-0 u16 slots;
- close ignores the handle-close status; resize ioctl
  first, handle fallback, EBADF 9 for foreign fds;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/pty_contract_audit.py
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
    "@extern sa_pty_spawn_cwd(&file: ptr, file_len: u64, &argv: ptr, argv_len: u64, cols: u16, rows: u16, &cwd: ptr, cwd_len: u64, &out_handle: ptr) -> i32",
    "@extern sa_pty_read(handle: u64, &buf: ptr, cap: u64, &out_read: ptr) -> i64",
    "@extern sa_pty_write(handle: u64, &buf: ptr, len: u64, &out_written: ptr) -> i64",
    "@extern sa_pty_poll(handle: u64, timeout_ms: i32, &out_events: ptr) -> i64",
    "@extern sa_pty_resize(handle: u64, cols: u16, rows: u16) -> i64",
    "@extern sa_pty_winsize(handle: u64, &out_cols: ptr, &out_rows: ptr) -> i64",
    "@extern sa_pty_pid(handle: u64, &out_pid: ptr) -> i64",
    "@extern sa_pty_kill(handle: u64, sig: u32) -> i64",
    "@extern sa_pty_try_wait(handle: u64, &out_done: ptr, &out_status: ptr) -> i64",
    "@extern sa_pty_close(handle: u64) -> i64",
    "@extern sa_pty_master_fd(handle: i64, &out_fd: ptr) -> i64",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("pty_fd capability bit 16, on by default, gates master_fd only",
      '("pty_fd", 16); ("term_restore", 32)' in main_ml
      and '[ "signals"; "sigmask"; "ioctl"; "pty_fd"; "term_restore" ]'
          in main_ml
      and "let have_pty_fd () = exits_mask () land 16 <> 0" in unix_ml
      and "if not (have_pty_fd ()) then" in unix_ml)
check("no capability name for the other ten pty exits",
      '("pty_spawn"' not in main_ml
      and '("pty_read"' not in main_ml
      and '("pty_close"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern sa_pty' not in main_ml)

check("spawn argv staged as 16-byte pairs in 8192-byte buffer",
      "av = stack_alloc 8192" in main_ml
      and "po = mul i, 16" in main_ml
      and "st = call @sa_pty_spawn_cwd(&file, fn, &av, n, cols, rows, &cwd, cn, &out)"
          in main_ml)
check("cwd cap 7936 and missing program take the exit127 path",
      'let exit127 = [| "/bin/sh"; "-c"; "exit 127" |] in' in unix_ml
      and "if String.length cwd > 7936 then (exit127, \"\")" in unix_ml)
check("empty argv refused by name before the host call",
      'if Array.length argv = 0 then invalid_arg "pty_spawn: empty argv"'
          in unix_ml)

check("pid status unread, out slot preset 0",
      main_ml.count("call @sa_pty_pid(") == 1
      and "st2 = call @sa_pty_pid(hd, &o2)" in main_ml
      and "store out+8, 0" in main_ml)
check("spawn failure forces handle/pid -1, unix.ml fails EIO 5",
      "pid = -1" in main_ml
      and "hd = -1" in main_ml
      and 'if r.(0) <> 0 || r.(1) < 0 then fail 5 "pty_spawn" "";'
          in unix_ml)

check("master_fd preset -1, i32 read, nonzero status to -9",
      main_ml.count("call @sa_pty_master_fd(") == 1
      and "store out+0, -1" in main_ml
      and "fd = load out+0 as i32" in main_ml
      and "fd = -9" in main_ml)
check("master duped at once, close-on-exec, both registries",
      "let master = u_dup borrowed in" in unix_ml
      and "cloexec_set master true;" in unix_ml
      and "pty_children := (pid, handle) :: !pty_children;" in unix_ml
      and "pty_masters := (master, handle) :: !pty_masters;" in unix_ml)

check("read/write/poll release the GIL, bounce through scratch",
      "thr_tok = call @ocaml_thr_release()" in main_ml
      and "p = call @ocaml_io_scratch(n)" in main_ml
      and "call @ocaml_io_bounce_in(d, p, got, n)" in main_ml
      and main_ml.count("call @sa_pty_read(") == 1
      and main_ml.count("call @sa_pty_write(") == 1
      and main_ml.count("call @sa_pty_poll(") == 1)
check("resize/winsize/try_wait/kill/close hold the GIL via op",
      main_ml.count("call @sa_pty_resize(") == 1
      and main_ml.count("call @sa_pty_winsize(") == 1
      and main_ml.count("call @sa_pty_try_wait(") == 1
      and main_ml.count("call @sa_pty_kill(") == 1
      and main_ml.count("call @sa_pty_close(") == 1
      and "a1 = load out+0 as u16" in main_ml
      and "a2 = load out+8 as u16" in main_ml)
check("pty_read folds EIO/EINTR into a zero read, stated",
      "pty_read folds EIO and EINTR into a zero" in main_ml)

check("close ignores handle-close status, both halves run",
      "(match handle with Some h -> ignore (pty_op 5 h 0 0) | None -> ());"
          in unix_ml
      and "let r = raw_close fd in" in unix_ml)
check("resize ioctl first, handle fallback, EBADF 9 foreign fd",
      "if have_ioctl () then begin" in unix_ml
      and "let r = pty_op 1 h cols rows in" in unix_ml
      and '| None -> fail 9 "pty_resize" ""' in unix_ml)

check("README scripts index lists this audit",
      "- scripts/pty_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/pty_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
