# Signals, termios and the pty stubs: the frontend half

> Status (2026-12-28): dated readings from the section that
> landed this surface, not the current surface. The stub and
> off-by-default claims below were true when written and are
> kept as the section's ledger. Signals, ioctl and the pty
> master are real and on by default now, in the
> differential gate (test/signals, run by test/run_tests.sh): the current
> surface is README's feature section plus that harness.

This line writes everything above the exits docs/SIGNALS-BEAR.md
describes. SIGWINCH and SIGALRM came first, because they're the two
handlers the target actually installs — notty's terminal and
cli_wire's goal timers — but the shape that carries them carries the
rest of the surface with it, so masks, itimers, pause, exact termios
and ococ's two pty stubs are here too.

The sprint outran the assignment in the good direction. Bear landed
signals and `sa_alarm` (dbd7e1a), the pty master (fcfeaee) and
`sa_ioctl` (cab813b) while this frontend was being written, so it
follows his shapes where they exist — the borrowed master gets dup'd
at spawn and closed through its handle, alarm tracks its own
remaining time over `sa_alarm`, a break with a duration degrades to
the whitelisted TCSBRK and says so. The smoke runs signals and the
pty against the real fa972af backend with no shim anywhere. The
kernel mask, the itimers and ioctl still ride a syscall shim that
lives in the test and nowhere else, ioctl only because cab813b
wasn't pulled on this machine yet. Each family keeps a capability
that's off by default, because this tree's backend pointer is still
4f3e917 and an unknown extern there becomes a stub that exits 99;
the merger flips signals, pty_fd and ioctl on when the pointer
moves.

## How delivery works, and why allocation is the safe point

The backend's handler sets a bit. Everything with OCaml meaning
happens in the frontend, because a handler is ordinary code that
allocates and raises, and it must never run in signal context.

The collector's state holds the handler table beside the finalisers,
so the marker roots the closures with the same walk, and a watched
mask beside it is the fast path: a program with no handler pays one
load and one branch per allocation for signals. Delivery takes the
pending mask, queues the handlers it names in ascending
operating-system number into the collector's pending queue, and lets
`ocaml_gc_run_pending` decide whether this is a place user code can
run. That reuse is the point. The bounce guards, the
pending-exception guard and the running flag are exactly the rules a
signal handler needs, so a signal that lands while the trampoline
holds a call in its argument area waits for the next safe point
instead of running underneath it, and a handler that allocates can't
re-enter the queue under itself.

`ocaml_alloc` polls first, the way stock does, because a handler
that only ran around IO would carry notty and still leave a
compute-bound loop deaf to SIGALRM — and cli_wire's timers are
exactly that case. Generated allocation checks the exception flag
afterwards while signals are on, since a loop of pure allocations
would otherwise run forever with a raised handler's flag set. The
blocking calls poll on both sides: before, because a signal the
backend already recorded won't interrupt `epoll_wait` or a read at
all, and on EINTR, because the handler has to run before the
`Unix_error` goes up. notty's winched flag is already set when
`Term.event` catches the interruption, and a handler that raises
wins over the EINTR entirely. Channel IO delivers and then retries,
which is what makes `Sys.Break` interrupt a blocked `read_line`.

Three readings shaped the rest. The older backend folded epoll's
EINTR into zero events (dbd7e1a answers status 4 now), so select
tells an interruption from a timeout by
polling the instant the wait returns — the very next thing, because
the smoke caught an `Array.exists` closure allocating in between and
delivering the signal first, leaving the count at zero and the
handler run but the answer still a timeout. The backend's sleep
retries EINTR with the original timespec, so the frontend sleeps in
chunks against a deadline while signals exist; the duration stays
exact and the handler doesn't wait for the end. And blocking
`waitpid` polls for the same reason, raising EINTR with the handler
already run.

## What the surface looks like

`Sys.signal` and `set_signal` are real in both directions, with
dispositions keyed on the system number, because 14 and
`Sys.sigalrm` are one signal and the old table would have answered
"default" for a handler installed under the other spelling. A
handler sees the abstract number when the signal has one and the
system's otherwise, so notty's plain 28 hears 28 while a handler
installed on 14 still hears -2. Stock's refusals keep their exact
shapes, probed: a number outside both systems is `Invalid_argument`,
0 and SIGKILL and SIGSTOP are the kernel's EINVAL as `Sys_error`.
`Sys.catch_break` is a SIGINT handler raising `Sys.Break`, and it
moved from a compile-time refusal to a run-time one, because a
program that arms it on a path it never takes should still compile.

In Unix: `alarm` and the itimers, `sigprocmask`, `sigpending`,
`sigsuspend`, and `pause`, which needs no exit of its own — the
pending bit stays set until a safe point takes it, so there's no
wakeup to lose between checking and sleeping. Mask answers come back
in descending system number with abstract names, stock's order,
probed rather than guessed. Termios is exact with ioctl and keeps
the raw-mode shape without it, deviation written at the site.
`tcflush`, `tcflow` and `tcsendbreak` ride the same exit and refuse
by name until it lands.

The pty stubs are ococ's own declarations, `ocaml_pty_spawn` and
`ocaml_pty_resize`, implemented in unix.ml where the program search,
the environment wrapper and the close-on-exec registry already live.
The C stub's failure shape matters as much as its success: a missing
program or a missing cwd is a child that exits 127 with a live
master, not an exception, because ococ surfaces it as an
immediately-exited terminal. `waitpid`, `kill` and `close` consult
the pty tables too, since the engine reaps and hangs up its terminals
through the ordinary calls. One loss stays recorded: the backend's
try_wait compresses the status, so exit 137 and death by SIGKILL are
the same word and the frontend answers `WEXITED` rather than guessing.

## The smoke, and what it doesn't prove

`test/signals/run.py`, no full gate by instruction. The real-backend
run matters most: against bear's fa972af with no shim anywhere, a
program covering alarm in an allocating loop and its remaining time,
SIGWINCH interrupting a read and a select with the handler run
before the EINTR, an ignored SIGUSR2, and `Sys.Break` in a blocked
`read_line` prints byte-identically under stock and under us, and the
pty checks all pass on the real master descriptor. That run also
walked into a backend bug that isn't ours — at fa972af
`string_of_int` negates every positive integer, while 4f3e917 is
correct, so the peephole between them is the suspect. Bear has the
repro in the relay, and nobody should re-baseline a gate on fa9
until it's fixed. The rest:

- **Signals, byte-identical to stock.** One program, one driver
  sending the same signals at the same READY lines, run under stock
  4.14.1 and under us: SIGALRM in an allocating loop, a raising
  handler leaving through the allocation, read and select EINTR with
  the handler already run, sleep keeping its full duration, a blocked
  signal waiting in the kernel and showing in `sigpending`, ignore,
  previous dispositions under both spellings, pause, sigsuspend,
  `Sys.Break` in a blocked `read_line`, timer rounding, the refusals,
  and a handler closure surviving collections beside a finaliser.
  47 lines each side, no difference, both exit 0.
- **Termios, record and kernel.** Eight cases on a real pty, with the
  kernel's struct read back afterwards, because the record agreeing
  while the kernel disagrees is the failure this section exists to
  remove. Cooked and deliberately weird starting states, echo off
  alone, notty's four flags and restore, baud changes, bad values,
  and the flush/flow/break/drain family. All eight match stock in the
  record and in iflag/oflag/cflag/lflag/speeds/control characters.
- **Pty, ours only, real backend.** Controlling terminal, exact environment, cwd,
  33x111 winsize, echo, resize seen by the child as 20x90, waitpid
  exit 5, missing program and missing cwd both 127, kill by pid, and
  a closed master refusing resize. Fifteen checks, all ok.
- **Without the exits.** SIGPIPE ignore, bare select and sleep still
  work, and the handler, alarm, sigprocmask, tcflush, pty spawn and
  catch_break each refuse by name. Four existing Unix differential
  cases (pipe, select, process, process signals) also pass unchanged,
  and the GC root gate holds at 207 runtime functions.

The shim is the honest caveat for what hasn't landed. It's the
specified exits spelled over syscalls, so the frontend met a real
kernel — a blocked signal really showed in sigpending, the termios
really landed in a pty driver — but it proves the contract, not
bear's implementation, and ioctl wants one real-backend run once
cab813b is pulled on this machine. The driver refuses to run the
shim against a backend that defines its symbols, which is why the
shim parts build with the older backend and the real parts don't use
it at all. Timing in the driver is sleep-based; it passed repeatedly
here, and a heavily throttled machine could still flake the
sleep-duration bucket, which is wide on purpose.

## Collisions the merger should know about

This tree is 0.1.4 with unix-gaps cherry-picked clean on top, so it
carries exec and the pty handle prims that master doesn't have yet.

- **Threads is the real overlap.** The watched mask and handler table
  are process-wide in the collector's state, and delivery runs on
  whichever thread reaches a safe point. Stock delivers on the main
  thread and `sigprocmask` redirects to `Thread.sigmask` when
  systhreads is loaded. Nothing here is thread-safe yet — the pending
  queue it reuses isn't either — so the threads line owns the decision
  of who polls, and this line deliberately didn't guess at it. The
  kernel mask exit is per-thread by nature, which is the right shape
  to build that on.
- `ocaml_alloc` gained a poll and the collector's state gained two
  words at 1024 and 1032, past the free-list buckets at 256..776.
  The first attempt put them at 256 and the sweep ate them, which is
  recorded at the site. Anything else claiming state words should
  start past 1040.
- Generated allocation checks the exception flag only while signals
  are on, so snapshots and code size don't move today. Flipping the
  default will move both, and the snapshot expectations want
  regenerating in that same change rather than after it.
- `waitpid` and `kill` were touched for pty children and EINTR. A
  fork line rewriting those two will conflict textually, though the
  semantics compose: forked children, spawn handles and pty handles
  are three tables until waitpid-by-pid makes two of them unnecessary.
- Kill by pid for strangers and process groups still refuses. That's
  the fork batch's `sa_kill`, and this line didn't add a second
  spelling of it; the smoke sends signals from the driver instead.

## Left for later, by choice

`Unix.sigpending` answers the kernel's mask only. A signal the
backend's handler already recorded isn't in it, which matches stock
in practice — stock's handler records it too, and the next safe point
is usually an allocation away — but a program that blocks nothing,
allocates nothing and asks could see an empty list with a handler
about to run. Interval timers for virtual and prof are wired and
unprobed beyond the exit shape, since nothing in the target uses
them. And the select race between the frontend's poll and
`epoll_wait` stays open until the backend answers EINTR for a nonzero
pending mask at entry, which the note asks for.
