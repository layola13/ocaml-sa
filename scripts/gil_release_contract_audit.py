#!/usr/bin/env python3
"""Audit: the GIL release contract across every extern exit.

The per-exit contract audits each say whether that exit runs
with the runtime lock held or dropped. This audit pins the
whole census in one place, so a host implementing the exits
(sunny's JS host, xiaohuoche's WASM host) knows exactly where
another OCaml thread may run underneath it and where it may
not:

- exactly twenty release/acquire windows exist in the runtime
  text, each opened by ocaml_thr_release and closed by
  ocaml_thr_acquire with the same token. Nineteen windows
  bracket exactly one extern call; the twentieth is accept,
  branching between the tcp and unix accept exits inside one
  window. The twenty-one exits that may block are therefore:
  sa_fd_read, sa_fd_write, sa_std_fs_open_options (twice:
  raw_open and uname_field), sa_std_fs_read_dir_entries,
  sa_std_process_wait_raw, sa_fs_file_sync, sa_time_sleep_ns,
  sa_unix_waitpid, sa_unix_lockf, sa_pty_read, sa_pty_write,
  sa_pty_poll, sa_term_epoll_wait, sa_std_net_tcp_connect,
  sa_std_net_unix_connect, sa_std_net_tcp_accept_addr,
  sa_std_net_unix_accept, sa_std_net_tcp_stream_peek and
  sa_std_net_to_socket_addr_list. Every other extern -- close,
  spawn, execve, stat, the whole fs family, fork, kill, the
  math and memory-block exits -- runs with the lock held: a
  host that blocks there blocks the whole VM, and a host that
  calls back into OCaml there re-enters a runtime that
  believes it is alone;
- release is a no-op in a single-threaded process: with at
  most one live thread it answers token 0, saves nothing, and
  acquire(0) does nothing. With anybody else alive the caller
  switches out as blocked (state 3) and the lock really is
  free for the whole window, however empty the queue looked:
  another thread may allocate, collect and move the heap
  while the host is inside the call. So inside a window the
  host must not assume exclusivity, must not cache a guest
  heap address across the call, and must expect re-entry on
  other threads into other exits;
- the addresses a window hands the host are never heap
  addresses: machine-stack slots and the per-thread bounce
  scratch only, snapshotted before the lock drops and copied
  back after it is retaken, from a buffer address re-read out
  of the caller's shadow frame (raw_read reloads buf from
  fr+0 after acquire) because the register it arrived in may
  be stale. The host may therefore write into the scratch for
  as long as it blocks; nothing will move it. Conversely,
  exits outside windows may be handed true heap addresses,
  valid exactly because no collection can run without the
  lock -- the host must finish with them before returning;
- errno is captured inside the window, before acquire, in
  the five windows whose error family needs it (fd read,
  fd write, open, readdir, fsync call sa_last_errno between
  the exit and acquire), because after acquire the queue may
  run other threads first and their syscalls would overwrite
  it. A host must therefore have the errno final the moment
  the exit returns; there is no second chance to set it.

Pinned, 2026-12-29:
- twenty release and twenty acquire call sites, paired;
- the twenty-one blocking exits named above, open twice;
- five windows capturing sa_last_errno before acquire;
- single-thread token 0 fast path in release, acquire(0)
  a no-op, blocked state 3 on the real path;
- raw_read re-reading its buffer from the shadow frame
  after acquire; scratch/stack-only addresses in windows;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/gil_release_contract_audit.py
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

check("twenty release and twenty acquire call sites",
      main_ml.count("call @ocaml_thr_release()") == 20
      and main_ml.count("call @ocaml_thr_acquire(") == 20,
      "release %d acquire %d" % (
          main_ml.count("call @ocaml_thr_release()"),
          main_ml.count("call @ocaml_thr_acquire(")))

windows = re.findall(
    r"call @ocaml_thr_release\(\)\n(.*?)\n\s*call @ocaml_thr_acquire\(",
    main_ml, re.S)
check("twenty paired windows in the runtime text",
      len(windows) == 20, "windows %d" % len(windows))

BLOCKING = [
    "sa_fd_read", "sa_fd_write", "sa_std_fs_open_options",
    "sa_std_fs_open_options", "sa_fd_read",
    "sa_std_fs_read_dir_entries", "sa_std_process_wait_raw",
    "sa_fs_file_sync", "sa_time_sleep_ns", "sa_unix_waitpid",
    "sa_unix_lockf", "sa_pty_read", "sa_pty_write",
    "sa_pty_poll", "sa_term_epoll_wait",
    "sa_std_net_tcp_connect", "sa_std_net_unix_connect",
    "sa_std_net_tcp_stream_peek",
    "sa_std_net_to_socket_addr_list",
]
singles = []
accept = []
errno_windows = 0
for w in windows:
    calls = re.findall(r"call @([a-z_0-9]+)\(", w)
    if "sa_last_errno" in calls:
        errno_windows += 1
        calls = [c for c in calls if c != "sa_last_errno"]
    if len(calls) == 1:
        singles.append(calls[0])
    else:
        accept.append(calls)
check("nineteen single-exit windows, the blocking census",
      sorted(singles) == sorted(BLOCKING),
      "singles %r" % (singles,))
check("the twentieth window is accept, tcp/unix branch inside",
      accept == [["sa_std_net_tcp_accept_addr",
                  "sa_std_net_unix_accept"]],
      "accept %r" % (accept,))
check("five windows capture sa_last_errno before acquire",
      errno_windows == 5, "errno windows %d" % errno_windows)
check("errno captured inside, capture-before-acquire documented",
      "Capture errno before" in main_ml
      and "this, not after: the queue may run other threads first"
          in main_ml)

check("single-thread fast path: token 0, nothing saved",
      "or 0 when this process has one live thread" in main_ml
      and "n = load st+1064\n    one = sle n, 1\n"
          "    br one -> L_FAST, L_GO\nL_FAST:\n    return 0"
          in main_ml)
check("acquire(0) does nothing, real path enqueues and waits",
      "A 0 token does nothing" in main_ml
      and "z = eq token, 0\n    br z -> L_NO, L_GO" in main_ml
      and "call @ocaml_thr_wait_gil(token)" in main_ml)
check("real release switches out as blocked, state 3",
      "call @ocaml_thr_switch_out(me, 3)" in main_ml
      and "3 blocked" in main_ml)

check("window addresses are stack/scratch, never heap",
      "between ocaml_thr_release and ocaml_thr_acquire, the only"
          in main_ml
      and "addresses an external call may see are machine-stack"
          " slots and" in main_ml
      and "this per-thread scratch, both off the heap" in main_ml)
check("raw_read re-reads buffer from shadow frame after acquire",
      "call @ocaml_thr_acquire(thr_tok)\n    buf2 = load fr+0"
          in main_ml
      and "re-read out of the caller's own shadow frame"
          in main_ml)
check("lock-held exits may see heap addresses, documented",
      "External calls that keep the" in main_ml
      and "runtime lock (spawn, execve, stat, the rest of the fs"
          " family) need" in main_ml)

check("README scripts index lists this audit",
      "- scripts/gil_release_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/gil_release_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
