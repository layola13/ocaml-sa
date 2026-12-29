#!/usr/bin/env python3
"""Audit: the fork/spawn/pipe-close failure contract.

Sunny's SA-JS serve+REST gate (relay 106637, 2026-12-29)
found ococ 0.1.194 serve is foreground by default, so
the daemonize assumption behind the no-fork ordering
was wrong: startup opens the sqlite store, which
spawns the sqlite3 CLI as a subprocess, the host
answers fork ENOSYS, and closing the pipe write end
then hung in the host close, so listen was never
reached and the failure never surfaced loudly.

The frontend half of that path is a contract, and this
audit pins it so a host-side hang cannot be mistaken
for a frontend silent fallback, and so the contract
changes only deliberately:

- the extern exits are sa_unix_fork() -> i32,
  sa_pipe(&out, flags) -> i32 and
  sa_fd_close(fd) -> i64, all answering the negated
  errno on failure (close via sa_last_errno);
- ocaml_u_fork passes a negative fork answer through
  the parent path unchanged after unlocking, so
  Unix.fork and the fork under create_process raise
  Unix_error with the host errno (ENOSYS included)
  instead of hanging or degrading;
- create_process/open_process* go through fork plus
  execve, not the backend spawn: ocaml_u_spawn over
  sa_std_process_spawn_command_ext is declared but
  has no stdlib caller, so a host without fork gets
  no spawn route from this frontend today -- reviving
  that route is a deliberate change this audit will
  flag;
- open_process_args* close both pipe ends on the
  spawn exception and re-raise, so after a fork
  ENOSYS the only remaining frontend act is
  raw_close on each end: if that hangs, the hang is
  in the host sa_fd_close, not here;
- Unix.close and Unix.pipe likewise raise on a
  negative answer.

Pinned, 2026-12-29:
- the three extern declarations verbatim in
  bin/main.ml, each exactly once;
- ocaml_u_fork / ocaml_u_pipe / ocaml_raw_close
  bodies keep the shapes above;
- stdlib/unix.ml fork, spawn, pipe, close and the
  open_process_args* exception paths keep the
  raise-and-close shapes above;
- u_spawn declared once in stdlib/unix.ml with zero
  callers in stdlib;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/fork_spawn_pipe_close_contract_audit.py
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
unix_ml = read_text("stdlib/unix.ml")

for decl in ("@extern sa_unix_fork() -> i32",
             "@extern sa_pipe(&out: ptr, flags: i32) -> i32",
             "@extern sa_fd_close(fd: i32) -> i64",
             "@extern sa_std_process_spawn_command_ext("):
    check("extern declared once: " + decl,
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("ocaml_u_fork passes negative answer through parent path",
      re.search(r"@ocaml_u_fork\(\) -> i64:.*?r = call @sa_unix_fork\(\)"
                r".*?kid = eq r, 0.*?br kid -> L_CHILD, L_PARENT"
                r".*?L_PARENT:\s+call @ocaml_thr_os_unlock\(st\)\s+return r",
                main_ml, re.S) is not None)

check("ocaml_u_pipe returns both ends plus the raw answer",
      re.search(r"@ocaml_u_pipe\(flags: i64\) -> i64:.*?"
                r"r = call @sa_pipe\(&out, flags\)",
                main_ml, re.S) is not None)

check("ocaml_raw_close maps failure to negated sa_last_errno",
      re.search(r"@ocaml_raw_close\(fd: i64\) -> i64:\s+L_ENTRY:\s+"
                r"r = call @sa_fd_close\(fd\)\s+bad = slt r, 0\s+"
                r"br bad -> L_ERR, L_OK\s+L_ERR:\s+"
                r"e = call @sa_last_errno\(\)\s+r2 = sub 0, e\s+return r2\s+"
                r"L_OK:\s+return 0",
                main_ml) is not None)

check("Unix.fork raises on negative fork answer",
      re.search(r"let fork \(\) =\s+let r = u_fork \(\) in\s+"
                r"if r < 0 then fail \(-r\) \"fork\" \"\";",
                unix_ml) is not None)

check("spawn under create_process raises on negative fork answer",
      re.search(r"let pid = u_fork \(\) in\s+"
                r"if pid < 0 then fail \(-pid\) fn prog;",
                unix_ml) is not None)

check("create_process routes through fork-based spawn",
      'let create_process prog args i o e =\n  spawn "create_process"'
      in unix_ml)

for fn, ends in (("open_process_args_in", "[ r; w ]"),
                 ("open_process_args_out", "[ r; w ]"),
                 ("open_process_args", "[ ir; iw; or_; ow ]"),
                 ("open_process_args_full",
                  "[ ir; iw; or_; ow; er; ew ]")):
    body = re.search(r"let %s .*?(?=\nlet |\Z)" % fn, unix_ml, re.S)
    text = body.group(0) if body else ""
    check(fn + " closes pipe ends and re-raises on spawn failure",
          "with exn ->" in text and "raise exn" in text
          and "raw_close" in text,
          "body not found" if not text else "shape drifted")

check("Unix.pipe raises on negative pipe answer",
      'if r.(2) < 0 then fail (-r.(2)) "pipe" "";' in unix_ml)

check("Unix.close raises on negative close answer",
      'if r < 0 then fail (-r) "close" ""' in unix_ml)

check("u_spawn declared once in stdlib/unix.ml",
      unix_ml.count('external u_spawn : string array -> string -> int '
                    '-> int array = "ocaml_sa_u_spawn"') == 1)

stdlib_dir = os.path.join(ROOT, "stdlib")
callers = []
for name in sorted(os.listdir(stdlib_dir)):
    if name.endswith(".ml"):
        text = read_text(os.path.join("stdlib", name))
        # the declaration itself is not a caller
        text = text.replace(
            'external u_spawn : string array -> string -> int '
            '-> int array = "ocaml_sa_u_spawn"', "")
        if re.search(r"\bu_spawn\b", text):
            callers.append(name)
check("u_spawn has zero stdlib callers (spawn route not revived)",
      callers == [], "callers %r" % callers)

readme = read_text("README.md")
check("README scripts index lists this audit",
      "- scripts/fork_spawn_pipe_close_contract_audit.py" in readme)

ci = read_text(".github/workflows/ci.yml")
check("ci.yml runs this audit",
      "python3 scripts/fork_spawn_pipe_close_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
