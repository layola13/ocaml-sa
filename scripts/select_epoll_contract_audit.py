#!/usr/bin/env python3
"""Audit: the select-over-epoll contract behind serve.

After sunny's serve gate (relay 106637/106656,
2026-12-29) clears the sqlite3 subprocess and the
listener materializes (socket_materialize audit),
the REST loop lives in Unix.select. The frontend
half is select over the four sa_term_epoll exits,
and this audit pins it -- including the failure
that used to be silent:

- ocaml_u_epoll builds a fresh epoll per call
  (create flags 524288, ctl op 1 per fd addressed
  as fd + 1000000, wait with the GIL released,
  close), answering one mask per fd in arrival
  order: the event mask, or the negated ctl
  status (2 bad fd, 6 epoll-refused regular file);
- epoll_create failing used to return the
  zero-initialized masks, which unix.ml reads as
  a plain timeout: a host with no epoll (the JS
  and WASM hosts today) hung select forever with
  no error. Now every mask answers the tagged
  -38 sentinel (stored -75) and unix.ml raises
  ENOSYS. -38 sits outside the compressed ctl
  status space, so it cannot collide with a
  per-fd refusal;
- unix.ml folds reads/writes/excepts into bits
  1/4/2, refuses fd outside 0..1023 with EINVAL,
  dup-probes each fd for EBADF before epoll sees
  it, runs a zero-timeout first round so refused
  descriptors (mask < 0) count ready at once in
  every set asked, maps mask -2 to EBADF and
  -38 to ENOSYS, and turns a signal during the
  wait into EINTR (fail 4) via signal_poll
  immediately after the wait;
- readiness extras: EPOLLHUP|EPOLLERR (24) count
  readable and writable, EPOLLERR (8) exceptional;
- timeout: negative waits forever (-1 ms),
  otherwise rounded to ms; a bare select with no
  fds is a sleep that still interrupts on signal.

Pinned, 2026-12-29:
- the four sa_term_epoll extern declarations
  verbatim in bin/main.ml, each exactly once;
- ocaml_u_epoll body shapes above, create-failure
  sentinel included;
- primitive arity and the unix.ml external;
- unix.ml select shapes above;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/select_epoll_contract_audit.py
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
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

for decl in (
        "@extern sa_term_epoll_close(epoll: u64) -> i64",
        "@extern sa_term_epoll_create(flags: u32, &out_handle: ptr) -> i64",
        "@extern sa_term_epoll_ctl(epoll: u64, op: u32, target: u64, "
        "events: u32, data: u64) -> i64",
        "@extern sa_term_epoll_wait(epoll: u64, &events: ptr, "
        "max_events: u64, timeout_ms: i32, &out_count: ptr) -> i64"):
    check("extern declared once: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

m = re.search(r"@ocaml_u_epoll\(.*?(?=\n@|\Z)", main_ml, re.S)
body = m.group(0) if m else ""
check("ocaml_u_epoll body found", bool(body))
check("create flags 524288, failure branches to sentinel fill",
      "st = call @sa_term_epoll_create(524288, &out)" in body
      and "br bad -> L_NC, L_EP" in body)
check("create failure fills tagged -38 sentinel (-75 stored)",
      re.search(r"L_NC:.*?store q\+0, -75", body, re.S) is not None)
check("ctl op 1 per fd at fd + 1000000, status negated into mask",
      "v = add fd, 1000000" in body
      and "st = call @sa_term_epoll_ctl(ep, 1, v, want, i)" in body
      and "neg = sub 0, st" in body)
check("wait releases GIL, caps events at 512, closes epoll",
      "thr_tok = call @ocaml_thr_release()" in body
      and "st = call @sa_term_epoll_wait(ep, &ev, mx, tms, &o2)" in body
      and "call @ocaml_thr_acquire(thr_tok)" in body
      and "mx = 512" in body
      and "st = call @sa_term_epoll_close(ep)" in body)
check("masks zero-initialized as tagged 0 before ctl",
      "store q+0, 1" in body)
check("primitive ocaml_sa_u_epoll arity 3",
      '("ocaml_sa_u_epoll", ary 3' in main_ml)
check("unix.ml declares u_epoll external once",
      unix_ml.count('external u_epoll : int array -> int array -> int '
                    '-> int array = "ocaml_sa_u_epoll"') == 1)

check("select folds read/write/except bits 1/4/2",
      "add a fd 1" in unix_ml and "add a fd 4" in unix_ml
      and "add a fd 2" in unix_ml)
check("fd outside 0..1023 is EINVAL, dup probe EBADF",
      'if fd < 0 || fd >= 1024 then fail_e EINVAL "select" ""' in unix_ml
      and 'if d < 0 then fail_e EBADF "select" ""' in unix_ml)
check("zero-timeout first round before the real wait",
      "let first = u_epoll fds wants 0 in" in unix_ml
      and "let m = u_epoll fds wants tms in" in unix_ml)
check("mask -38 raises ENOSYS, mask -2 raises EBADF",
      'if Array.exists (fun m -> m = -38) masks then '
      'fail_e ENOSYS "select" "";' in unix_ml
      and 'if Array.exists (fun m -> m = -2) masks then '
      'fail_e EBADF "select" "";' in unix_ml)
check("refused descriptor (mask < 0) counts ready in every set",
      "m < 0 || m land (bit lor extra) <> 0" in unix_ml)
check("HUP|ERR 24 readable/writable, ERR 8 exceptional",
      "(ready 1 24 reads, ready 4 24 writes, ready 2 8 excepts)"
      in unix_ml)
check("signal during wait is EINTR (fail 4)",
      'else if delivered > 0 then fail 4 "select" ""' in unix_ml)
check("negative timeout waits forever, else ms rounded",
      "if timeout < 0.0 then -1" in unix_ml
      and "int_of_float (timeout *. 1000.0 +. 0.5)" in unix_ml)
check("bare select is an interruptible sleep",
      'if signal_poll () > 0 && u_now_ns () < deadline then\n'
      '            fail 4 "select" "";' in unix_ml)

check("README scripts index lists this audit",
      "- scripts/select_epoll_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/select_epoll_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
