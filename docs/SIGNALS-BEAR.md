# The exits signals, termios and the pty master need

> Status (2026-12-28): a dated request list from the section
> that landed this surface, not the current surface. The
> not-yet-landed claims below (section 3, the kernel mask and
> itimers) were true when written and are kept as the record;
> the exits asked for have landed and are wired in bin/main.ml
> (sa_sigprocmask, sa_sigpending, sa_signal_pending), in the
> differential gate (test/signals, run by test/run_tests.sh).
> The current surface is README's feature section.

Bear landed most of this while the frontend was being written, which
is the best outcome a note like this can have: signals and
`sa_alarm` in dbd7e1a, the pty master in fcfeaee, `sa_ioctl` in
cab813b. The frontend now follows those shapes exactly, and the
smoke runs signals and the pty against the real fa972af backend
with no shim anywhere, byte-identical to stock. What follows keeps
the whole contract in one place, marks what's landed, and asks for
the pieces that haven't: the kernel mask, an itimer that answers the
old setting, and three small fixes around EINTR and status words.

Nothing here needs OCaml knowledge. The handler sets a bit, the
frontend does everything with meaning at safe points, and the number
mapping, the masks' spelling and the termios record all live on our
side.

One convention throughout: a call answers 0 on success and the
negated errno on failure, the way the raw syscall does. The
frontend turns that into Sys_error or Unix_error in context. Signal
numbers are always the operating system's, and a mask is one word
of bit (signum-1), the kernel's own sigset_t first word.

## 1. Signals: landed in dbd7e1a, exactly as asked

```
sa_signal_watch(signum: i64) -> i64
sa_signal_pending() -> i64
sa_signal_ignore(signum: i64) -> i64
sa_signal_default(signum: i64) -> i64
```

`sa_signal_watch` installs a sigaction handler whose whole job is
to set bit (signum-1) in a pending mask, atomically. Please no
`SA_RESTART`, and this is the load-bearing detail of the batch: a
blocking read has to come back EINTR, because notty's `Term.event`
catches exactly that and loops back to check its winched flag, and
ococ's reader does the same around `select`. The handler also
shouldn't block other signals (an empty sa_mask), since the
frontend queues in ascending number and stock's handler doesn't
mask its neighbours either. SIGKILL, SIGSTOP and the C library's
32/33 should simply answer the kernel's -EINVAL; stock surfaces
that as `Sys_error("Invalid argument")` and the frontend already
does too.

`sa_signal_pending` atomically takes the mask and clears it, one
xchg. The frontend polls it on every allocation while any handler
exists, so it wants to be exactly that cheap and nothing more.

`sa_signal_ignore` and `sa_signal_default` set the disposition for
real. Two things depend on them beyond politeness: notty restores
the previous handler when it releases a terminal, and that previous
handler can be `Signal_default`; and a program that asked for the
default on SIGPIPE should die of it, which recorded dispositions
can't arrange.

What this unblocks is out of proportion to its size.
`Notty_unix.Term.create` installs a SIGWINCH handler, so today no
program can create a terminal at all, and it fails with the
terminal already raw (docs/NOTTY-BEAR.md measured that). ococ's
goal timers are SIGALRM plus `Unix.alarm`. Those are the only two
handlers in the whole target, and this one shape carries both.

## 2. EINTR from the blocking exits, two small fixes

`Unix.read` already carries the kernel's errno, so reads and writes
are fine. The other two blocking exits hide the interruption, and
the frontend currently works around both:

- **epoll used to fold EINTR into zero events, and dbd7e1a answers
  status 4 instead.** The frontend also tells an interruption from
  a timeout by polling the pending mask the instant the wait
  returns, which it needs anyway to run the handler, but one race
  stays: a
  signal that lands between the frontend's poll and `epoll_wait`
  has already been recorded by your handler, so the wait won't be
  interrupted and the handler waits out the whole timeout. The
  clean close is on your side — answer EINTR (a distinct status, or
  -4) when the pending mask is nonzero at entry as well as when the
  syscall itself is interrupted.
- **`sa_time_sleep_ns` retries EINTR with the original timespec**
  and no remainder, read in the emitter. A signal a third of a
  second into a two-second sleep doesn't just stay hidden until the
  end, it makes the sleep run long by everything that had already
  passed. The frontend sleeps in ten-millisecond chunks against a
  deadline while signals exist, which keeps the duration exact, but
  a sleep that answers EINTR (or uses the remainder and reports
  that it was interrupted) deletes the chunks.

Neither fix blocks the batch; both are worth doing while sigaction
is open, because they're invisible until a handler exists and then
they're every resize.

## 3. Masks and itimers: the part that hasn't landed

```
sa_sigprocmask(how: i64, mask: i64, &old: ptr) -> i64
sa_sigpending() -> i64
sa_setitimer(which: i64, interval_ns: i64, value_ns: i64,
             &old_interval: ptr, &old_value: ptr) -> i64
sa_getitimer(which: i64, &interval: ptr, &value: ptr) -> i64
```

`how` is the kernel's: 0 block, 1 unblock, 2 setmask. The mask is
one word, so rt_sigprocmask's sigsetsize is 8, and `sa_sigpending`
answers the same shape directly. A frontend-only mask wasn't an
option, and the reason is worth a sentence: deferring delivery
would carry blocked handlers correctly, but a blocked SIGTERM would
still kill the process, because only the kernel can hold a default
disposition.

`which` is 0 real, 1 virtual, 2 prof. Times are nanoseconds, which
is finer than the kernel's timeval and loses nothing on the way
back; the frontend owns the float and alarm's rounding.

`Unix.alarm` already works over bear's `sa_alarm(ms)`, with the
remaining time tracked in the frontend because the exit doesn't
answer the old timer. That tracking is exact while alarm is the
only timer, and cli_wire's pair is complete today. Two things the
itimer exits would still settle. `setitimer` and `getitimer` have
no honest spelling over `sa_alarm`, so they refuse by name. And
`sa_alarm` caps at a day, while stock hands the int to alarm(2) as
an unsigned 32-bit count of seconds — `alarm (-1)` arms 4294967295
seconds rather than cancelling, which the smoke found by evaluating
its arguments right to left — so a request past a day refuses by
name here rather than arming a shorter timer than the program asked
for. Raising the cap and answering the old value in `sa_alarm`
would close most of this without the full itimer pair, if that's
cheaper.

Masks and the itimers have no ococ sites at all, so rank them below
spawn stdio honestly. They're written and shim-smoked on our side,
so whenever they land it's a capability flip.

## 4. ioctl: landed in cab813b

```
sa_ioctl(fd: i64, request: i64, arg: i64) -> i64
```

The raw syscall shape, result or negated errno. The third word is a
buffer address for TCGETS/TCSETS and a plain value for
TCFLSH/TCXONC/TCSBRK, which is why it takes a word rather than a
pointer; the frontend's primitive table carries two rows so neither
spelling has to lie about its type.

The frontend is exact against it already: the kernel's 36-byte
struct termios, tcsetattr starting from the kernel's current struct
so flags OCaml has no name for (IUTF8, ECHOCTL, IEXTEN) survive a
call that only clears echo, baud rates as CBAUD codes with glibc's
"a nonzero input rate wins" reading, and TCSETSW/TCSETSF for the
drain and flush spellings. TIOCSWINSZ rides the same exit for pty
resize, and the kernel sends SIGWINCH to the foreground group
itself.

What it fixes: ococ's auth prompt clears only `c_echo`, and until
now the secret echoed, because a record that doesn't clear
`c_icanon` got recorded and never reached the kernel. notty's
four-flag setup stops becoming the whole of cfmakeraw, which was
three measured differences from stock — ICRNL, OPOST, IEXTEN. One
whitelist addition would finish the family: TCSBRKP (0x5425) for a
break with a duration. Without it `tcsendbreak` still sends a break
and the kernel picks the length, which is the one thing that call
can't honour yet. cab813b wasn't pulled on this machine when the
smoke ran, so termios is shim-verified against the documented shape
and wants one real-backend run at merge time.

## 5. The pty master descriptor: landed in fcfeaee

```
sa_pty_master_fd(handle: i64, &out_fd: ptr) -> i64
```

This was the cheapest item on the list and it unblocked a whole
engine. The frontend follows bear's ownership contract to the
letter: the descriptor is borrowed, so the spawn dups it at once and
the program closes, selects and sets nonblocking on its own copy,
while `Unix.close` takes both halves — the dup goes, and the
session closes through its handle, because skipping that would
leave the terminal open and the child would never see the hangup.

One neighbour remains. `sa_pty_try_wait` compresses the status to
an exit code or 128 plus the signal, which makes exit 137 and death
by SIGKILL the same word; the frontend answers `WEXITED` with the
code and records the loss. `sa_unix_waitpid` from the fork batch
answers the raw word, so the merger can settle this by reaping pty
children by pid once that line lands — with bear's warning in mind
that handle wait and pid wait ECHILD each other, so it has to be one
or the other, consistently.

## A backend bug the smoke walked into

At fa972af, `string_of_int` negates every positive integer: 9 prints
as -9, 1000 as -1000, while `%d` and negative inputs stay right. The
same program at 4f3e917 is correct, so it came in between, and the
peephole at 40ad4dc is the obvious suspect. The pty smoke found it
by printing a killed child's status as -129. It doesn't block this
line — the differential programs print through `%d` — but it'll
poison any gate run against this backend, so it wants fixing before
anyone re-baselines on fa9 or later.

## What the frontend does until the rest lands

Each family sits behind a named capability (`--exits
signals,sigmask,itimer,ioctl,pty_fd`, or `OCAML_SA_EXITS`), off by
default. That's not timidity about the shape; it's that an unknown
extern becomes a stub that exits 99, this tree's compile.sh still
points at 4f3e917, and a program that only ignores SIGPIPE or only
wants raw mode works today and shouldn't start dying over an exit it
never needed. Off, the old behaviour is exactly what it was and
anything that needs a missing exit raises `Failure` naming it. The
merger flips signals, pty_fd and ioctl on in one place when the
backend pointer moves, and the smoke driver already refuses to run
the shim against a backend that defines its symbols, so the shim
can't quietly outlive the real exit.
