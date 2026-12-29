#!/usr/bin/env python3
"""Audit: the dup2/fcntl contract (descriptor aliasing and
close-on-exec).

Two exits carry it. This audit pins the frontend half so a
host implementing them (sunny's JS host, xiaohuoche's WASM
host) knows the exact shapes. It is written the day sunny's
js144 (relay 106729) corrected its own root cause: the hang
was not in close but in a dup that reopened a fifo by path
and slept in a blocking open. That is exactly what this
contract forbids:

- two exits, both declared exactly once in the runtime text
  and never stripped (only sigmask/itimer declarations are
  ever removed), so every host must supply both imports:
  sa_dup2(oldfd i32, newfd i32, flags i32) -> i32 and
  sa_fcntl(fd i32, cmd i32, arg i64) -> i32. Neither has a
  capability name, so there is no exits-mask bit a host can
  leave off to refuse them by name -- a host that cannot do
  one must answer a negated errno itself (ENOSYS is -38),
  never fake success: a faked dup2 leaves the program
  writing to the wrong descriptor, a faked F_SETFD leaks
  the descriptor into every exec;
- descriptors cross bare (no fd+1000000 handle offset --
  this is the raw family, like lockf and the fd read/write
  exits). The return family is negated errno, not the
  compressed status of the net exits: unix.ml raises
  fail (-r) for any negative r. For sa_dup2 the success
  value itself is never read, only its sign; for fcntl
  cmd 1030 the success value IS the new descriptor;
- dup2 flags is exactly 0 or 524288 (Linux O_CLOEXEC):
  flags 0 is plain dup2, whose target close-on-exec flag
  the host must clear; 524288 is dup3, setting it
  atomically with the alias. The frontend registry mirrors
  both (dup_to registers false, dup2 ?cloexec registers
  the named value), and socket materialize relies on the
  clearing: it carries a placeholder's cloexec across the
  dup2 by hand precisely because the dup2 itself clears
  it. A host that preserves the target flag under flags 0
  disagrees with the registry and with stock;
- src == dst: the no-cloexec paths (dup_to, and the
  runtime's dup_onto) never call the exit at all, so a bad
  descriptor dup2ed onto itself without ?cloexec succeeds
  silently, matching stock's probed edge. Naming ?cloexec
  either way always calls, even src == dst, and then the
  host must judge the descriptor: a bad one answers -9
  EBADF, a good one gets its flag set or cleared in place;
- the alias must be a true alias of the same open file
  description, atomically replacing whatever dst held:
  shared file offset and status flags (O_NONBLOCK is
  shared), per-descriptor close-on-exec. Reopening by
  path is not a dup: on a fifo whose write end has closed
  it blocks in open (sunny js144), on a regular file it
  silently splits the offset, and close-then-dup as two
  steps lets another thread's open land on dst in between
  -- the race the real dup2 replaced a dup loop to kill.
  Neither wrapper releases the GIL, so a blocking dup
  hangs the whole VM, not one thread;
- fcntl is only ever called with two commands: cmd 2
  (F_SETFD) with arg 0 or 1, and cmd 1030
  (F_DUPFD_CLOEXEC) with arg 0, meaning the lowest free
  descriptor with close-on-exec set in the same act --
  plain dup goes through sa_std_fd_dup_raw instead (see
  the fd io contract), only dup ?cloexec:true takes this
  exit, so no other thread's exec can catch the copy
  flagless. No F_GETFD or F_GETFL ever crosses here;
  nonblock state rides its own exit. A bad descriptor
  answers -9 under both commands;
- who checks the result differs by caller, and the host
  must not rely on being caught: Unix.set_close_on_exec
  and clear_close_on_exec check and raise (both name
  set_close_on_exec in the error, stock's diagnostic),
  but the runtime's cloexec_set and unix.ml's
  apply_cloexec ignore the fcntl result on purpose --
  internal cleanup names numbers that may already be
  closed -- while still updating the registry. A host
  whose F_SETFD silently does nothing therefore leaks
  descriptors through exec with no error anywhere; the
  flag must really be set, because a kernel exec closes
  by the flag and only the backend spawn routes close by
  registry number.

Pinned, 2026-12-29:
- the two extern declarations, each exactly once;
- no capability name for either; only sigmask and itimer
  declarations are ever stripped;
- each exit called exactly once, neither wrapper
  releasing the GIL;
- negated-errno family in unix.ml for both;
- dup2 flags exactly 0 / 524288, src == dst frontend
  guard on the no-cloexec paths, ?cloexec always calls;
- fcntl commands exactly 2 (arg 0/1) and 1030 (arg 0);
- checked versus ignored fcntl results by caller;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dup2_fcntl_contract_audit.py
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
    "@extern sa_dup2(oldfd: i32, newfd: i32, flags: i32) -> i32",
    "@extern sa_fcntl(fd: i32, cmd: i32, arg: i64) -> i32",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no capability name for either",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);'
          in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml
      and '("dup2"' not in main_ml
      and '("fcntl"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern sa_dup2' not in main_ml
      and 'sub "@extern sa_fcntl' not in main_ml)

check("each exit called exactly once, no GIL release",
      main_ml.count("call @sa_dup2(") == 1
      and main_ml.count("call @sa_fcntl(") == 1
      and "@ocaml_u_dup2(src: i64, dst: i64, flags: i64) -> i64:\n"
          "L_ENTRY:\n    r = call @sa_dup2(src, dst, flags)\n"
          "    return r" in main_ml
      and "@ocaml_u_fcntl(fd: i64, cmd: i64, arg: i64) -> i64:\n"
          "L_ENTRY:\n    r = call @sa_fcntl(fd, cmd, arg)\n"
          "    return r" in main_ml)

check("negated-errno family in unix.ml for both",
      'if r < 0 then fail (-r) fn "";' in unix_ml
      and 'if r < 0 then fail (-r) "dup2" "";' in unix_ml
      and 'if d < 0 then fail (-d) "dup" "";' in unix_ml
      and unix_ml.count('if r < 0 then fail (-r) "set_close_on_exec" "";')
          == 2)

check("dup2 flags exactly 0 or 524288 O_CLOEXEC",
      "let r = u_dup2 src dst 0 in" in unix_ml
      and "let r = u_dup2 src dst (if b then 524288 else 0) in" in unix_ml
      and unix_ml.count("u_dup2 ") == 3)  # external decl + 2 calls

check("src == dst: no-cloexec paths never call, ?cloexec always does",
      "let dup_to fn src dst =\n  if src <> dst then begin\n"
      "    let r = u_dup2 src dst 0 in\n"
      "    if r < 0 then fail (-r) fn \"\";\n"
      "    cloexec_set dst false\n  end" in unix_ml
      and "let dup2 ?cloexec src dst =\n  match cloexec with\n"
      "  | None -> dup_to \"dup2\" src dst\n  | Some b ->" in unix_ml
      and "let dup_onto src dst =\n"
      "  if src <> dst then ignore (raw_dup2 src dst 0)" in main_ml)

check("registry mirrors the flag dup2 clears or sets",
      "cloexec_set dst b" in unix_ml
      and "let clo = List.mem fd (cloexec_list ()) in" in unix_ml
      and "if clo then apply_cloexec fd true;" in unix_ml)

check("fcntl commands exactly 2 (arg 0/1) and 1030 (arg 0)",
      unix_ml.count("u_fcntl ") == 5  # external decl + 4 calls
      and "| Some true -> u_fcntl fd 1030 0" in unix_ml
      and "let r = u_fcntl fd 2 1 in" in unix_ml
      and "let r = u_fcntl fd 2 0 in" in unix_ml
      and "ignore (u_fcntl fd 2 (if b then 1 else 0));" in unix_ml)

check("plain dup bypasses fcntl, only ?cloexec:true takes 1030",
      "    match cloexec with\n"
      "    | Some true -> u_fcntl fd 1030 0\n"
      "    | _ -> u_dup fd" in unix_ml)

check("internal fcntl results ignored, registry still updated",
      "    cloexec_fds := nw;\n"
      "    ignore (raw_fcntl fd 2 (if on then 1 else 0))" in main_ml
      and "let apply_cloexec fd b =\n"
      "  ignore (u_fcntl fd 2 (if b then 1 else 0));\n"
      "  cloexec_set fd b" in unix_ml)

check("README scripts index lists this audit",
      "- scripts/dup2_fcntl_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/dup2_fcntl_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
