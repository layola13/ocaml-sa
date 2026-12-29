#!/usr/bin/env python3
"""Audit: the signal contract behind Sys.signal and Unix alarms.

serve installs SIGPIPE ignores and a SIGINT handler,
ococ arms SIGALRM around goal timers, and every
blocking exit polls for delivery. This audit pins
that frontend half so a host implementing the exits
(sunny's JS host, xiaohuoche's WASM host) knows the
exact shapes, the capability gates, and the one
asymmetry that decides what it must supply:

- nine exits in three capability families:
  signals=1 (sa_signal_watch/pending/ignore/
  default, all i64 signum in, 0 or negated errno
  out, pending answers the mask itself),
  sigmask=2 (sa_sigprocmask/sa_sigpending, i32
  how/status, u64 mask by value, old mask through
  an out slot), itimer=4 (sa_setitimer/
  sa_getitimer, nanosecond i64s, old pair through
  out slots) plus sa_alarm (milliseconds i64).
  Signal numbers crossing are always the OS
  numbers; negative abstract numbers map in OCaml;
- defaults: signals, sigmask, ioctl, pty_fd and
  term_restore on, itimer off until wired and
  verified. OCAML_SA_EXITS / --exits select the
  set, unknown names refuse loudly (exit 2);
- STRIP ASYMMETRY: with sigmask or itimer off,
  runtime_for_exits removes those extern
  declarations and rewrites the calls to r = -38
  (ENOSYS), so a host without them never sees the
  imports. The signals exits and sa_alarm are
  never stripped: their declarations stay in the
  emitted SA even with the capability off, so a
  JS/WASM host must still supply those five
  imports (or a backend stub) although the
  frontend then never calls watch/ignore/default
  and poll stays unreachable (no handler can
  install, the watched mask stays 0);
- install is backend-first: sa_signal_watch runs
  before the handler table is touched, so a
  refusal (SIGKILL/SIGSTOP answer EINVAL) leaves
  the old handler alone. Table is 16 bytes per
  signal at state+1112, watched mask state+1104,
  bit (signum-1);
- delivery is polling, never asynchronous into
  OCaml: sa_signal_pending is a locked exchange
  taking the mask, handlers queue ascending OS
  number into the collector pending queue kind 3,
  a bit whose handler was cleared since landing
  drops, and the count queued is the answer.
  Allocation polls once per 1024 blocks (countdown
  state+792), blocking exits in unix.ml poll
  explicitly, so an interrupted read/select hears
  its signal at once. A raising handler wins over
  the EINTR the caller was about to raise
  (check_exn in the poll primitive);
- dispose how: 0 ignore, 1 default. With signals
  off, ignore/default are only recorded (Sys.signal
  still answers the previous disposition, ococ's
  five SIGPIPE ignores run) and a handler refuses
  by name rather than recording one that never
  runs. Signal 0 is Sys_error EINVAL, outside both
  number systems is Invalid_argument, catch_break
  is abstract -6 raising Sys.Break;
- masks cross to OCaml as two 32-bit halves
  (bit 63 does not fit an OCaml int, signal 64 is
  real), how is BLOCK 0 / UNBLOCK 1 / SETMASK 2,
  numbers outside 1..64 drop quietly, answers come
  back descending. sigprocmask polls before and
  after the move; pause is 10ms sleep chunks on
  the poll, no exit of its own; sigsuspend is
  setmask + pause + restore. Without sigmask all
  three refuse by name -- a frontend-only mask
  would let a blocked SIGTERM still kill;
- itimer which is REAL 0 / VIRTUAL 1 / PROF 2,
  times are float seconds in OCaml, nanoseconds
  at the exit, negative refuses EINVAL in OCaml
  before the exit can read it as enormous;
- alarm prefers the itimer (interval 0, previous
  value rounded up to seconds), else sa_alarm in
  milliseconds with the previous deadline tracked
  in unix.ml because the exit does not answer it,
  one-day cap refusing by name past 86400, the
  request masked to unsigned 32-bit seconds first
  (alarm (-1) arms 4294967295 seconds in stock,
  which the cap then refuses here -- stated, not
  silently shortened). Neither capability: refuse
  by name.

Pinned, 2026-12-29:
- the nine extern declarations in bin/main.ml,
  signals/alarm exactly once (never stripped),
  sigmask/itimer twice (declaration plus the
  strip substitution), and the -38 rewrites;
- capability bits, defaults, unknown-name refusal;
- install/clear/dispose/poll/sigprocmask/
  sigpending/itimer/alarm body shapes, the 1024
  allocation poll cadence, primitive arities;
- unix.ml and embedded Sys.signal shapes above;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/signal_contract_audit.py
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

# Signals family and alarm: declared once, never stripped.
for decl in (
        "@extern sa_signal_watch(signum: i64) -> i64",
        "@extern sa_signal_pending() -> i64",
        "@extern sa_signal_ignore(signum: i64) -> i64",
        "@extern sa_signal_default(signum: i64) -> i64",
        "@extern sa_alarm(ms: i64) -> i64"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

# Sigmask/itimer: declaration plus strip substitution.
for decl in (
        "@extern sa_sigprocmask(how: i32, set: u64, &old: ptr) -> i32",
        "@extern sa_sigpending(&out: ptr) -> i32",
        "@extern sa_setitimer(which: i64, interval_ns: i64, "
        "value_ns: i64, &old_interval: ptr, &old_value: ptr) -> i64",
        "@extern sa_getitimer(which: i64, &interval: ptr, "
        "&value: ptr) -> i64"):
    check("extern declared plus strip sub: " + decl.split("(")[0],
          main_ml.count(decl) == 2,
          "count %d" % main_ml.count(decl))

check("capability bits signals 1 sigmask 2 itimer 4",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);' in main_ml)
check("defaults: signals/sigmask on, itimer off",
      '[ "signals"; "sigmask"; "ioctl"; "pty_fd"; "term_restore" ]'
      in main_ml)
check("unknown exit name refuses loudly",
      "ocaml-sa: unknown backend exit %s (known: %s)" in main_ml)
check("sigmask off strips decls, calls answer -38",
      'if not (has_exit "sigmask") then begin' in main_ml
      and 'sub "r = call @sa_sigprocmask(how, mask, &out)" '
          '"r = -38";' in main_ml
      and 'sub "r = call @sa_sigpending(&out)" "r = -38"' in main_ml)
check("itimer off strips decls, calls answer -38",
      'if not (has_exit "itimer") then begin' in main_ml
      and '"r = call @sa_setitimer(which, iv, v, &out, &o2)" '
          '"r = -38";' in main_ml
      and 'sub "r = call @sa_getitimer(which, &out, &o2)" '
          '"r = -38"' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


ins = body_of("ocaml_signal_install")
check("install body found", bool(ins))
check("install: backend watch before table store",
      ins.find("r = call @sa_signal_watch(sig)")
      < ins.find("store p+0, clos")
      and "bad = slt r, 0" in ins)
check("install: 16-byte slots at state+1112, mask state+1104",
      "base = load st+1112" in ins
      and "off = mul idx, 16" in ins
      and "store st+1104, w" in ins
      and "bit = shl 1, idx" in ins)

clr = body_of("ocaml_signal_clear")
check("clear: slot zeroed, mask bit dropped, no exit call",
      "store p+0, 0" in clr and "nb = not bit" in clr
      and "call @sa_" not in clr)

dis = body_of("ocaml_signal_dispose")
check("dispose: how 0 ignore else default, negated errno out",
      "z = eq how, 0" in dis
      and "r = call @sa_signal_ignore(sig)" in dis
      and "r2 = call @sa_signal_default(sig)" in dis)

pol = body_of("ocaml_signal_poll")
check("poll: no watched mask answers 0 without the exit",
      pol.find("w = load st+1104")
      < pol.find("mask = call @sa_signal_pending()")
      and "br z -> L_NONE, L_GO" in pol)
check("poll: ascending walk, cleared handler drops, kind 3 queue",
      "more = slt i, 64" in pol
      and "z3 = eq clos, 0" in pol
      and "call @ocaml_gc_queue(st, clos, arg, 3)" in pol
      and "return n" in pol)

spm = body_of("ocaml_sigprocmask")
check("sigprocmask: halves rejoined, old split back, [|r;lo;hi|]",
      "h = shl hi, 32" in spm
      and "r = call @sa_sigprocmask(how, mask, &out)" in spm
      and "olo = and old, 4294967295" in spm
      and "ohi = lshr old, 32" in spm)
spd = body_of("ocaml_sigpending")
check("sigpending: out slot split into halves",
      "r = call @sa_sigpending(&out)" in spd
      and "lo = and m, 4294967295" in spd)
itm = body_of("ocaml_itimer")
check("itimer: op 0 set else get, ns pair through out slots",
      "z = eq op, 0" in itm
      and "r = call @sa_setitimer(which, iv, v, &out, &o2)" in itm
      and "r = call @sa_getitimer(which, &out, &o2)" in itm)
alm = body_of("ocaml_alarm_ms")
check("alarm_ms: straight to sa_alarm milliseconds",
      "r = call @sa_alarm(ms)" in alm)

check("allocation polls signals once per 1024 blocks",
      "store st+792, 1024" in main_ml
      and "sr = call @ocaml_signal_poll()" in main_ml)
check("poll primitive checks exn (raising handler wins EINTR)",
      '("ocaml_sa_signal_poll", { prim_arity = 1;' in main_ml)
for prim, ary in (("ocaml_sa_signal_install", 3),
                  ("ocaml_sa_signal_clear", 1),
                  ("ocaml_sa_signal_dispose", 2),
                  ("ocaml_sa_sigprocmask", 3),
                  ("ocaml_sa_itimer", 4),
                  ("ocaml_sa_alarm_ms", 1)):
    check("primitive %s arity %d" % (prim, ary),
          '("%s", ary %d' % (prim, ary) in main_ml)

check("unix.ml capability readers land 1/2/4",
      "let have_signals () = exits_mask () land 1 <> 0" in unix_ml
      and "let have_sigmask () = exits_mask () land 2 <> 0" in unix_ml
      and "let have_itimer () = exits_mask () land 4 <> 0" in unix_ml)
check("unix.ml refusals name the signal note",
      "let no_signal_exit what =" in unix_ml
      and "docs/SIGNALS-BEAR.md" in unix_ml)
check("mask halves: 1..64 only, split at 32, descending answer",
      "if os < 1 || os > 64 then (lo, hi)" in unix_ml
      and "abstract_signal os :: acc" in unix_ml)
check("sigprocmask how BLOCK 0 UNBLOCK 1 SETMASK 2, poll both sides",
      "SIG_BLOCK -> 0 | SIG_UNBLOCK -> 1 | SIG_SETMASK -> 2"
      in unix_ml
      and unix_ml.count("ignore (signal_poll ());") >= 2)
check("pause is 10ms chunks on the poll, sigsuspend restores",
      "ignore (u_sleep_ns 10_000_000);" in unix_ml
      and "let prev = sigprocmask SIG_SETMASK sigs in" in unix_ml)
check("itimer which REAL 0 VIRTUAL 1 PROF 2, negative EINVAL here",
      "| ITIMER_REAL -> 0 | ITIMER_VIRTUAL -> 1 | ITIMER_PROF -> 2"
      in unix_ml
      and 'if st.it_interval < 0.0 || st.it_value < 0.0 '
          'then fail 22 "setitimer" ""' in unix_ml)
check("alarm: itimer first, previous rounded up",
      "let r = u_itimer 0 0 0 ((n land 4294967295) * 1_000_000_000) in"
      in unix_ml
      and "(r.(2) + 999_999_999) / 1_000_000_000" in unix_ml)
check("alarm: sa_alarm fallback, one-day cap refuses by name",
      "if secs > 86400 then" in unix_ml
      and "past sa_alarm's one-day cap" in unix_ml
      and "let r = u_alarm_ms (secs * 1000) in" in unix_ml)
check("alarm: neither capability refuses by name",
      'no_signal_exit "alarm (sa_alarm is the exit it waits on)"'
      in unix_ml)

check("Sys.signal handler refuses without signals capability",
      "if exits_mask () land 1 = 0 then" in main_ml
      and "refusing rather than recording a handler that would "
          "never run" in main_ml)
check("Sys.signal ignore/default recorded when capability off",
      "if exits_mask () land 1 <> 0 then begin" in main_ml
      and "signal_dispositions := (os, h) :: drop "
          "!signal_dispositions;" in main_ml)
check("Sys.signal 0 is EINVAL, outside systems Invalid_argument",
      "if os = 0 then sys_error 22;" in main_ml
      and 'invalid_arg "Sys.signal: unavailable signal"' in main_ml)
check("catch_break is abstract -6 raising Sys.Break",
      "sys_set_signal (-6) (Signal_handle (fun _ -> raise Sys.Break))"
      in main_ml)

check("README scripts index lists this audit",
      "- scripts/signal_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/signal_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
