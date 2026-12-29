#!/usr/bin/env python3
"""Audit: the time contract behind gettimeofday, sleep, Sys.time.

serve deadlines, select timeouts, Thread.delay and every
timestamp ococ prints ride four exits. This audit pins the
frontend half so a host implementing them (sunny's JS host,
xiaohuoche's WASM host) knows the exact shapes:

- four exits, NO capability gate: sa_time_unix_ns,
  sa_time_instant_ns, sa_time_cpu_ns (all () -> i64
  nanoseconds) and sa_time_sleep_ns (u64 ns -> i64 status).
  Unlike sigmask/itimer they are never stripped and no
  OCAML_SA_EXITS name selects them, so every host must
  supply all four imports unconditionally;
- unix_ns is wall-clock epoch nanoseconds and is the only
  clock OCaml can see: ocaml_u_now_ns forwards it raw,
  gettimeofday is float_of_int ns /. 1e9 (at the current
  epoch that conversion quantizes to 256ns steps -- finer
  host resolution is invisible), time () floors it;
- deadlines run on the WALL clock, not the instant clock:
  sleep chunking, the select timeout loop and pause all
  compute deadline = u_now_ns () + span. A host clock step
  backwards stretches a sleep/select by the step, a step
  forwards cuts it short. Stated, not hidden: switching
  these to instant needs a second OCaml-visible primitive;
- instant_ns is never exposed to OCaml. It is the thread
  tick pacing clock: stamped into state+1072 at thread
  birth/ensure/detach, and the tick refills its 20000
  budget without switching while dt < 10ms. A host whose
  instant clock runs backwards reads as dt < 0, i.e.
  always early: no crash, but tick switching starves --
  monotonicity is a hard host requirement;
- cpu_ns is process CPU nanoseconds: Sys.time is
  sitofp cpu_ns /. 1e9, and the timing instrumentation
  pairs it against instant_ns. A host answering wall time
  here makes Sys.time lie and the pairs meaningless;
- sleep_ns takes unsigned nanoseconds; the frontend never
  passes a negative (every caller guards > 0 and chunks
  take min left), releases the GIL around the call
  (ocaml_thr_release/acquire) so other threads run, and
  IGNORES the status at every call site -- a host refusal
  reads as an instant return, and only the chunked
  deadline loop (signals on) re-sleeps the remainder;
  without signals one call is the whole sleep, so a
  refusing host turns Unix.sleep into a no-op silently.
  The backend retries EINTR with the original timespec,
  which is why sleep chunks at 10ms when signals exist;
- times () has no exit: it parses /proc/self/stat fields
  14-17 at USER_HZ 100 and answers all zeros when the file
  is unreadable -- silent, so a host without /proc gets
  plausible-looking zeros, not an error;
- the calendar has no exit either: gmtime/localtime/
  mktime are pure OCaml (civil algorithms) plus TZif
  files from /usr/share/zoneinfo and /etc/localtime;
  mktime ignores tm_isdst as stock does. A host supplies
  files, not a time-zone service.

Pinned, 2026-12-29:
- the four extern declarations, each exactly once;
- no time capability in exit_capabilities;
- ocaml_u_now_ns / ocaml_u_sleep_ns body shapes (GIL
  release around sleep), primitive arities;
- Sys.time emit shape; unix.ml gettimeofday/time/sleep/
  times/calendar shapes above;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/time_contract_audit.py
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
        "@extern sa_time_unix_ns() -> i64",
        "@extern sa_time_instant_ns() -> i64",
        "@extern sa_time_cpu_ns() -> i64",
        "@extern sa_time_sleep_ns(ns: u64) -> i64"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no time capability gate exists",
      '("time"' not in main_ml
      and '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);'
          ' ("ioctl", 8);' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


now = body_of("ocaml_u_now_ns")
check("now_ns forwards wall clock raw",
      "v = call @sa_time_unix_ns()" in now
      and "return v" in now)
slp = body_of("ocaml_u_sleep_ns")
check("sleep_ns releases GIL around the exit",
      slp.find("call @ocaml_thr_release()")
      < slp.find("call @sa_time_sleep_ns(ns)")
      < slp.find("call @ocaml_thr_acquire(thr_tok)"))
check("instant clock stamps state+1072, tick dt under 10ms",
      main_ml.count("store st+1072, now") >= 3
      and "dt = sub now, last" in main_ml
      and "early = slt dt, 10000000" in main_ml)
check("Sys.time is cpu_ns sitofp over 1e9",
      'let ns = call "sa_time_cpu_ns" [] in' in main_ml
      and 'emit_raw f "%s = sitofp %s" x ns' in main_ml)
for prim, ary in (("ocaml_sa_u_sleep_ns", 1),):
    check("primitive %s arity %d" % (prim, ary),
          '("%s", ary %d' % (prim, ary) in main_ml)
check("now primitive is a unit one-shot",
      '("ocaml_sa_u_now_ns", one ' in main_ml)

check("gettimeofday float_of_int ns over 1e9, time floors",
      "let gettimeofday () = float_of_int (u_now_ns ()) /. 1e9"
      in unix_ml
      and "let time () = floor (gettimeofday ())" in unix_ml)
check("sleep deadline on wall clock, 10ms chunks with signals",
      "let deadline = u_now_ns () + ns in" in unix_ml
      and "ignore (u_sleep_ns (min left 10_000_000));" in unix_ml
      and "end else ignore (u_sleep_ns ns)" in unix_ml)
check("sleep/sleepf guard non-positive before the exit",
      "let sleepf t = if t > 0.0 then" in unix_ml
      and "let sleep n = if n > 0 then" in unix_ml)
check("select timeout deadline also wall clock",
      "let deadline = u_now_ns () + int_of_float (timeout *. 1e9) in"
      in unix_ml)
check("times parses /proc/self/stat at USER_HZ 100, zeros fallback",
      'read_whole_opt "/proc/self/stat"' in unix_ml
      and "/. 100.0" in unix_ml
      and "tms_utime = 0.0; tms_stime = 0.0" in unix_ml)
check("calendar pure OCaml plus TZif files, no exit",
      "let gmtime t = tm_of_seconds" in unix_ml
      and 'read_whole_opt "/etc/localtime"' in unix_ml
      and "mktime with tm_isdst ignored" in unix_ml)

check("README scripts index lists this audit",
      "- scripts/time_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/time_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
