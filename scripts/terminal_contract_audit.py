#!/usr/bin/env python3
"""Audit: the terminal contract behind Unix.isatty, raw mode,
notty winsize and ococ's fatal-signal terminal restore.

Six exits carry all of it. This audit pins the frontend half
so a host implementing them (sunny's JS host, xiaohuoche's
WASM host) knows the exact shapes:

- six exits, all declared exactly once in the runtime text
  and never stripped, so every host must supply all six
  imports: sa_std_fd_is_terminal(handle, &out_flag) -> i64,
  sa_term_raw_enter(handle, &out_session) -> i64,
  sa_term_raw_leave(session) -> i64,
  sa_term_winsize(handle, &out_size) -> i64,
  sa_term_restore_install(&seq, seq_len) -> i32 and
  sa_term_restore_set_active(active) -> i32. The handle on
  the first, second and fourth is the fd+1000000 handle, not
  the bare fd. Only the restore pair has a capability name
  (term_restore, bit 32, on by default): with it off the
  OCaml layer raises by name and never calls them, but the
  declarations still ride along. is_terminal, raw_enter/
  leave and winsize have no capability name at all;
- isatty reads only the out flag, never the status: the
  wrapper presets out to 0, calls, and returns whatever the
  host wrote. Unix.isatty is flag <> 0, and the tcgetattr/
  tcsetattr/tcdrain fallbacks fail with 25 (ENOTTY) when it
  reads 0. A host error and a plain pipe are therefore the
  same answer, and leaving out untouched on failure is safe
  (the preset 0 reads as not-a-terminal) -- but writing a
  nonzero flag for a non-terminal, or failing to write one
  for a real terminal, silently flips every one of those
  decisions;
- raw mode is a session, not a termios struct. There is no
  tcgetattr/tcsetattr exit: with the ioctl capability on,
  termios rides sa_ioctl; with it off, tcsetattr to a
  non-canonical mode calls raw_enter once per fd and keeps
  the returned session beside a frontend-invented cooked
  termios record, re-entering non-canonical reuses the live
  session without a second host call, and returning to
  canonical calls raw_leave(session) and forgets it. The
  wrapper returns [session; status] as an int array;
  unix.ml fails tcsetattr with 25 when status <> 0 and
  ignores raw_leave's status entirely, so a host that
  fails to restore leaves the terminal raw with no error
  anywhere. Silent corner, stated not hidden: a successful
  raw_enter must answer a NONZERO session -- unix.ml treats
  session 0 as no session, so status 0 with session 0 means
  raw_leave is never called and the terminal stays raw;
- winsize answers an 8-byte out slot, row as u16 at +0 and
  col as u16 at +2, the rest ignored. Any nonzero status
  collapses to 0, which notty reads as None; success packs
  (col << 16) + ((row & 0x7fff) << 1), so a genuine 0x0
  success also packs to 0 and reads as None, exactly as
  stock. A host with no terminal must answer nonzero status
  (or 0x0), never an invented 80x24 -- notty would lay out
  against a size nothing has;
- restore is best-effort by construction. install takes
  the caller's escape sequence by pointer and length, not
  NUL-terminated; the backend copies it (255-byte cap),
  saves stdin's termios and the owner pid, and its fatal-
  signal handler writes the sequence to stdout and restores
  termios only while active and in the owner process, then
  re-raises. set_active receives exactly 1 or 0 and only
  flips the flag the handler consults. Both statuses are
  ignored all the way up (unit whatever happened, like the
  C stubs), so a JS/WASM host with no signals to catch can
  answer 0 and simply never restore -- but that is a
  declared silent corner, not a fake success anyone checks:
  the capability is on by default, the calls will come,
  and a host that can hook process death should.

Pinned, 2026-12-29:
- the six extern declarations, each exactly once;
- term_restore capability bit 32, on by default, and no
  capability name for is_terminal/raw/winsize;
- isatty wrapper: preset 0, status unread, flag returned;
  unix.ml isatty and the three ENOTTY-25 fallbacks;
- raw_enter [session; status] array, status checked,
  session-0-means-none, raw_leave status ignored;
- winsize u16 row/col offsets, nonzero status to 0, the
  pack formula;
- restore seq by length, set_active 1/0, statuses ignored,
  refusal by name without the capability;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/terminal_contract_audit.py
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
    "@extern sa_std_fd_is_terminal(handle: u64, &out_flag: ptr) -> i64",
    "@extern sa_term_raw_enter(handle: u64, &out_session: ptr) -> i64",
    "@extern sa_term_raw_leave(session: u64) -> i64",
    "@extern sa_term_winsize(handle: u64, &out_size: ptr) -> i64",
    "@extern sa_term_restore_install(&seq: ptr, seq_len: u64) -> i32",
    "@extern sa_term_restore_set_active(active: i64) -> i32",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("term_restore capability bit 32, on by default",
      '("pty_fd", 16); ("term_restore", 32)' in main_ml
      and '[ "signals"; "sigmask"; "ioctl"; "pty_fd"; "term_restore" ]'
          in main_ml
      and "let have_term_restore () = exits_mask () land 32 <> 0"
          in unix_ml)
check("no capability name for is_terminal/raw/winsize",
      '("is_terminal"' not in main_ml
      and '("raw"' not in main_ml
      and '("winsize"' not in main_ml
      and '("terminal"' not in main_ml)

check("isatty wrapper presets 0, status unread, flag returned",
      "st = call @sa_std_fd_is_terminal(v, &out)" in main_ml
      and main_ml.count("call @sa_std_fd_is_terminal(") == 1)
check("unix isatty plus three ENOTTY-25 fallbacks",
      "let isatty fd = u_isatty fd <> 0" in unix_ml
      and unix_ml.count('if u_isatty fd = 0 then fail 25') == 3
      and 'else if u_isatty fd = 0 then fail 25 "tcdrain" ""' in unix_ml)

check("raw_enter returns [session; status], status checked",
      main_ml.count("call @sa_term_raw_enter(") == 1
      and "let r = u_raw_enter fd in" in unix_ml
      and 'if r.(1) <> 0 then fail 25 "tcsetattr" "";' in unix_ml
      and "(fd, r.(0), t)" in unix_ml)
check("session 0 means none, raw_leave status ignored",
      "| Some (_, s, _) when s <> 0 -> ignore (u_raw_leave s)"
          in unix_ml
      and main_ml.count("call @sa_term_raw_leave(") == 1)
check("raw only on the ioctl-off tcsetattr path, session reused",
      "if have_ioctl () then begin" in unix_ml
      and "| Some (f, s, _) when s <> 0 ->" in unix_ml)

check("winsize u16 row at +0 col at +2, nonzero status to 0",
      main_ml.count("call @sa_term_winsize(") == 1
      and "row = load out+0 as u16" in main_ml
      and "col = load p+0 as u16" in main_ml
      and "bad = ne st, 0" in main_ml)
check("winsize pack formula, 0x0 reads as None",
      "a = shl col, 16" in main_ml
      and "m = and row, 32767" in main_ml
      and "b = shl m, 1" in main_ml
      and "packs to 0, and notty calls that None" in main_ml)

check("restore seq by pointer and length, status passed through",
      main_ml.count("call @sa_term_restore_install(") == 1
      and "n = call @ocaml_str_len(seq)" in main_ml
      and "st = call @sa_term_restore_install(&seq, n)" in main_ml)
check("restore set_active exactly 1 or 0, statuses ignored",
      main_ml.count("call @sa_term_restore_set_active(") == 1
      and "ignore (u_term_restore_install seq)" in unix_ml
      and "ignore (u_term_restore_set_active (if active then 1 else 0))"
          in unix_ml)
check("restore refusal by name without the capability",
      'no_signal_exit "term_restore_install (sa_term_restore_install)"'
          in unix_ml
      and 'no_signal_exit "term_restore_set_active '
          '(sa_term_restore_set_active)"' in unix_ml)

check("README scripts index lists this audit",
      "- scripts/terminal_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/terminal_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
