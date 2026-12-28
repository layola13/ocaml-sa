# What notty needs from the backend

> Status (2026-12-28): a dated request list from the section
> that landed this surface, not the current surface. The
> present-tense asks below were true when written and are kept
> as the record; the exits asked for have landed and are wired
> in bin/main.ml (sa_signal_pending, sa_sigprocmask,
> sa_sigpending), in the differential gate (test/printexc_notty
> and test/signals, run by test/run_tests.sh). The current
> surface is README's feature section.

Measured on 2026-12-18 by vendoring notty 0.2.3 and uutf 1.0.4
unmodified and compiling them, against backend `4f3e917`. The Unix
gaps note already asks for signal delivery and a generic ioctl in
general terms; this one says what notty specifically does with them,
which parts turned out to exist already, and one correction to the
earlier guess that SIGWINCH could be polled around. It cannot, and
the reason is worth having in writing before anyone schedules around
it.

## What already works, so nobody builds it twice

The pure core is done. Image algebra, truecolor, `Render.to_buffer`
under both caps, the terminal machine's frame diffing and `Unescape`
over keys, mouse and bracketed paste all compile from the unmodified
sources and produce byte-identical output to stock ocamlc building
the same files. uutf is pure and came along free.

`sa_term_winsize` also already existed, which the Unix section missed
when it asked for TIOCGWINSZ to ride along with ioctl. We probed it
on a pty set to 123x41 — status 0, row 41 and col 123 on all three
standard descriptors — and on pipes (status 8) and a bad descriptor
(status 2), and notty's one C stub now maps onto it exactly,
including the 0x0 pty that packs to zero and reads as `None`. The
winch number is Linux's 28 and the frontend hands it out. So the
window size is not on this list at all; termios is the half of the
ioctl request that remains.

## 1. Signal delivery, because Term.create installs a handler

This is the whole blocker for the TUI, and it is one call.

`Notty_unix.Term.create` forces a lazy `Winch.add`, which calls
`Sys.signal 28 (Signal_handle ...)`. The backend has no signal exit,
so our `Sys.signal` raises `Failure` rather than recording a handler
that would never run. That refusal is deliberate and it stays, but
its cost is total: no program can create a terminal. ococ calls
`create_term` on every TUI path it has.

The Unix gaps note suggested the notty line might poll the winsize
instead, and ococ really does poll it on its idle timeout as a safety
net. Polling still cannot save us, for two separate reasons.
`Term.create` raises before any polling code runs, so there is no
terminal to poll for. And even if the handler were quietly recorded,
notty's own handler is what updates the terminal machine's size;
`Term.size` would stay frozen at the startup size while ococ's draw
code reads its width from exactly there, so the TUI would render at
the wrong width after the first resize and say nothing about it. A
recorded-but-never-called handler is the silent difference this
project keeps refusing.

One side effect deserves naming because it makes the current failure
nastier than a clean refusal: `Term.create` sets up the terminal
before it forces the winch handler, so on a real tty the exception
escapes with the terminal already in raw mode and no `at_exit`
cleanup registered yet. We measured it on a pty — iflag, oflag and
lflag all left raw, and the program's own newline stopped being
translated. Anyone who tries the TUI today gets a broken terminal
for their trouble, which is an argument for ranking this exit by what
it blocks rather than by its size.

What the frontend needs is small, because an OCaml handler is
ordinary code that runs at a safe point, never in signal context:

- `sa_signal_watch(signum) -> i64`, installing a sigaction handler
  whose whole job is to set a bit in a pending mask. No `SA_RESTART`,
  please: a blocking read has to come back with EINTR, since notty's
  `Term.event` catches exactly that and loops back to check its
  winched flag, and ococ's own reader does the same around `select`.
- `sa_signal_pending() -> u64`, atomically taking the mask and
  clearing it. The frontend polls it where OCaml polls and delivers
  the closures there.
- `sa_signal_ignore(signum)` and `sa_signal_default(signum)` for the
  dispositions we currently only record. notty needs the default
  half: releasing a terminal restores the previous handler, and
  `Winch.add`'s revert can be handing back `Signal_default`.
- EINTR has to surface from the blocking exits. `Unix.read` already
  carries the kernel's errno through, but the backend folds EINTR
  from epoll into zero events, so our `select` reports a timeout
  where stock raises. With a handler installed that stops being a
  corner case and becomes every resize.

Two frontend facts to keep on our side of the line. OCaml's own
signal constants are negative abstract numbers, while a positive
number means the operating system's, and notty passes 28 directly;
mapping the negative ones is our work, not the exit's. And delivery
points are ours too. A handler that only runs when the program does
IO would carry notty and still leave a compute-bound loop deaf to
SIGALRM, so the poll belongs somewhere allocation already goes,
which is a frontend design question we should settle when the exit
exists rather than asking the backend to guess.

## 2. ioctl, for termios that is not only raw mode

A generic `sa_ioctl(fd, request, &buf)` still closes this in one
wrapper: TCGETS and TCSETS on the kernel's 36-byte termios, with
TCFLSH, TCXONC and TCSBRK for `tcflush`, `tcflow` and `tcsendbreak`
riding along. notty itself wants none of those three.

Here is the measured difference today. notty's setup clears four
flags — ICANON, ECHO, and with `nosig` also ISIG and IXON. Our
`tcsetattr` recognises a cleared `c_icanon` and calls the backend's
raw_enter, which is the whole of cfmakeraw. On a pty, stock's iflag
went `0o2400 -> 0o400` while ours went to `0`; oflag stayed `0o5`
under stock and became `0o4` under us; lflag differed by IEXTEN.
VMIN and VTIME agreed, and revert restored the saved termios exactly
on both sides.

Read plainly, that is three observable differences:

- **ICRNL.** Stock notty leaves it on, so the return key arrives as
  LF and `Unescape` reports `Enter`. Ours clears it, so CR arrives
  as CR and reads as Ctrl-M. For ococ this happens to be what it
  wants — it clears CR translation itself before `Term.create`,
  precisely because return must submit and ctrl+j must insert a
  newline — but a plain notty program would see different keys than
  stock, and "accidentally right for one caller" is not a semantics.
- **OPOST.** Ours turns output processing off, so a bare `\n`
  staircases. notty's own frames survive because the terminal
  machine moves the cursor with escapes rather than newlines, but
  anything the program prints beside the TUI does not.
- **IEXTEN**, the smallest: Ctrl-V literal-next and friends stop
  being interpreted under us and stay interpreted under stock.

The recorded-but-not-applied half matters as much. `tcgetattr`
answers a conventional cooked record rather than the kernel's, and
a record that changes something without clearing `c_icanon` — ococ
clearing CR translation, or its auth prompt clearing only `c_echo`,
which the Unix gaps note found echoing secrets today — is accepted,
remembered, and never reaches the kernel. TCGETS makes the record
real and TCSETS makes every one of those calls mean what it says,
which deletes our session table along with the deviation.

## 3. Nothing else, which is the good news

notty's native surface is two C stubs totalling twenty lines, and
everything else in `notty_unix.ml` goes through the Unix module we
already have: read, isatty, tcgetattr and tcsetattr, the channel and
descriptor conversions, `Sys.getenv`, `at_exit`. All of it compiled
unmodified. There is no terminfo, no curses, no dlopen and no
callback into OCaml from C anywhere in the library.

So the TUI is two exits away, and only one of them blocks it. Signal
delivery unblocks `Term.create`, resize and ococ's SIGALRM timers in
the same batch; ioctl makes the terminal settings exact instead of
approximately raw. Everything above those two lines is already
byte-identical to stock.
