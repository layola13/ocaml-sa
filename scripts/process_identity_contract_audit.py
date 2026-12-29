#!/usr/bin/env python3
"""Audit: the process identity / session / umask contract.

Ten exits carry it. This audit pins the frontend half so a
host implementing them (sunny's JS host, xiaohuoche's WASM
host) knows the exact shapes:

- ten exits, all declared exactly once in the runtime text
  and never stripped (only sigmask/itimer declarations are
  ever removed), so every host must supply all ten imports
  even if no program asks who it is: four no-argument i64
  identity exits (sa_std_process_id, _parent_id, _user_id,
  _group_id), sa_std_process_child_id(handle, &out) -> i64,
  four i32 session exits (sa_unix_setsid, _setpgid,
  _getpgid, _getsid) and sa_umask(mask i32) -> i32. None
  of the ten has a capability name, so there is no
  exits-mask bit a host can leave off to refuse them by
  name; a host that cannot answer must still import them
  and whatever it answers is believed;
- identity has no status and no error channel. The u_ids
  wrapper calls all four exits on every call, in pid, ppid,
  uid, gid order, packs them into a 4-slot array, and
  unix.ml reads one slot per getter: getpid slot 0,
  getppid slot 1, getuid slot 2, getgid slot 3. Nothing
  is cached frontend-side, so each getter re-asks the host
  all four questions; the host must answer the current
  process each time (after a fork the child's pid and ppid
  are the child's, not the parent's snapshot). Values are
  tagged raw into OCaml ints with no range check, so a
  negative or huge answer passes through as a nonsense id
  rather than failing. group_id is the real gid, not the
  process group: there is no getpgrp exit at all;
- effective ids do not come from these exits. geteuid and
  getegid parse /proc/self/status (real, effective, saved,
  filesystem order) and fall back silently to the real
  uid/gid when the file is absent; getgroups reads the
  same file and answers empty without it. A host that
  supplies the four identity exits but no /proc has not
  supplied effective ids, and nothing reports the gap;
- child_id's status is never read. In the spawn wrapper
  the out slot is preset 0 and read back as i32, so a host
  that fails child_id on a live spawn handle yields pid 0
  silently, and that 0 is what create_process returns as
  the child pid;
- the session four answer the negated errno in i32, like
  the rest of the sa_unix family: setsid success is the
  new session id, failure is -errno, and unix.ml raises
  the kernel's own name (a process-group leader gets
  EPERM). But only op 0 has an OCaml caller: Unix.setsid,
  plus the spawn path, which calls u_session 0 0 0 and
  ignores the result entirely. setpgid, getpgid and getsid
  (ops 1, 2, 3) are reachable only through the u_session
  external, which nothing calls with those ops; the
  dispatch's final else is getsid, so any op other than
  0, 1 or 2 -- negative included -- is getsid(x). The host
  must still supply all four imports;
- umask answers the previous mask directly and unix.ml
  returns it unchecked: there is no failure channel, and
  the mask crosses as i32, so wider bits truncate at the
  boundary. It is process state, not a query: the host's
  umask must be the same state its file-creation exits
  (open, mkdir, mkfifo) consult, or modes silently differ
  from what the program set;
- no wrapper in the group releases the GIL, so all ten
  must be cheap and non-blocking in the host. setsid,
  setpgid and umask mutate the process the other exits
  see: a host that fakes success without applying the
  change breaks kill-by-process-group and file modes
  downstream with no error anywhere.

Pinned, 2026-12-29:
- the ten extern declarations, each exactly once;
- no capability name for any of the ten; only sigmask and
  itimer declarations are ever stripped;
- u_ids call order and slot order; getters uncached, one
  slot each; group_id is gid, no getpgrp exit;
- geteuid/getegid/getgroups from /proc/self/status with
  silent real-id / empty fallback;
- child_id status unread, preset 0, i32 read;
- setsid negated errno raised by name; spawn ignores the
  result; ops 1-3 uncalled, dispatch else is getsid;
- umask previous mask unchecked, i32 boundary;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/process_identity_contract_audit.py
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
    "@extern sa_std_process_id() -> i64",
    "@extern sa_std_process_parent_id() -> i64",
    "@extern sa_std_process_user_id() -> i64",
    "@extern sa_std_process_group_id() -> i64",
    "@extern sa_std_process_child_id(handle: u64, &out_pid: ptr) -> i64",
    "@extern sa_unix_setsid() -> i32",
    "@extern sa_unix_setpgid(pid: i32, pgid: i32) -> i32",
    "@extern sa_unix_getpgid(pid: i32) -> i32",
    "@extern sa_unix_getsid(pid: i32) -> i32",
    "@extern sa_umask(mask: i32) -> i32",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no capability name for any of the ten",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);'
          in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml
      and '("process_id"' not in main_ml
      and '("setsid"' not in main_ml
      and '("umask"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern sa_std_process' not in main_ml
      and 'sub "@extern sa_unix_setsid' not in main_ml
      and 'sub "@extern sa_umask' not in main_ml)

check("u_ids calls all four in pid/ppid/uid/gid order",
      "a1 = call @sa_std_process_id()\n"
      "    a2 = call @sa_std_process_parent_id()\n"
      "    a3 = call @sa_std_process_user_id()\n"
      "    a4 = call @sa_std_process_group_id()" in main_ml)
check("getters uncached, one slot each",
      "let getpid () = (u_ids ()).(0)" in unix_ml
      and "let getppid () = (u_ids ()).(1)" in unix_ml
      and "let getuid () = (u_ids ()).(2)" in unix_ml
      and "let getgid () = (u_ids ()).(3)" in unix_ml)
check("group_id is gid; no getpgrp exit declared",
      "@extern sa_getpgrp" not in main_ml
      and "sa_std_process_group_id" not in unix_ml)

check("effective ids from /proc/self/status, silent fallback",
      'match status_fields "Uid:" with _ :: e :: _ -> e | _ -> getuid ()'
          in unix_ml
      and 'match status_fields "Gid:" with _ :: e :: _ -> e | _ -> getgid ()'
          in unix_ml
      and 'let getgroups () = Array.of_list (status_fields "Groups:")'
          in unix_ml)

check("child_id status unread, out preset 0, i32 read",
      main_ml.count("call @sa_std_process_child_id(") == 1
      and "st2 = call @sa_std_process_child_id(z, &o2)" in main_ml
      and "zp = load out+8 as i32" in main_ml)

check("setsid negated errno raised by name",
      "let r = u_session 0 0 0 in\n"
      '  if r < 0 then fail (-r) "setsid" "" else r' in unix_ml)
check("spawn path ignores the setsid result",
      "if setsid_flag <> 0 then ignore (u_session 0 0 0);" in unix_ml
      and unix_ml.count("u_session 0 0 0") == 2
      and "u_session 1" not in unix_ml
      and "u_session 2" not in unix_ml
      and "u_session 3" not in unix_ml)
check("session dispatch else is getsid",
      main_ml.count("call @sa_unix_setsid()") == 1
      and main_ml.count("call @sa_unix_setpgid(") == 1
      and main_ml.count("call @sa_unix_getpgid(") == 1
      and main_ml.count("call @sa_unix_getsid(") == 1
      and "br c2 -> L_GPG, L_GSID" in main_ml)

check("umask previous mask returned unchecked",
      "let umask mask = u_umask mask" in unix_ml
      and main_ml.count("call @sa_umask(") == 1)

check("README scripts index lists this audit",
      "- scripts/process_identity_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/process_identity_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
