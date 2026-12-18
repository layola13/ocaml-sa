# What Unix needs from the backend

> Superseded in part, 2026-12-18: `docs/UNIX-GAPS.md` remeasured
> this list against ococ's actual call sites and a fresh probe
> round. SIGPIPE is closed, exec in place turned out to exist
> (`sa_std_process_exec_command_ext`) and is real in the frontend
> now, and forkpty shrank to one missing descriptor exit. Read the
> gaps note for the current order; this one keeps the original
> probe detail.

The exit list for bear, sent over the relay with the 0.1.2 merge
report on 2026-12-18. It comes from the Unix section of
ocaml-sa, written against backend `4f3e917` and probed on
2026-12-18; the probe programs and their output are in
`test/unix_probes/`. The target behind the ordering is ococ, a real
OCaml program whose main code has 2,647 `Unix.` uses across 157
names, with SQLite and curl running as subprocesses. The list runs
from what blocks that program outright down to what only costs us
honesty in an error message.

Most of these are thin syscall wrappers. Where a wrapper would let
us delete an adaptation layer rather than just add a function, the
entry says so, because several of those layers are the most
delicate code in the section.

## 1. Ignore SIGPIPE, or give us a way to

This is one line and it outranks everything else. The probe in
`sigpipe.out` writes to a pipe whose reader has closed and the
process exits 141. OCaml ignores SIGPIPE at startup, and ococ also
says `Sys.set_signal Sys.sigpipe Sys.Signal_ignore` in five places,
because a curl or sqlite3 child that dies mid-request is an
ordinary Tuesday there. Right now that call records the disposition
and changes nothing, since there's no exit to call, so the first
dead child takes the whole program with it instead of raising
`EPIPE` where ococ is ready to catch it.

Either shape works: ignore SIGPIPE in the runtime's startup the way
OCaml and Python do, or export something like
`sa_signal_ignore(signum) -> i64` plus `sa_signal_default(signum)`
and we'll do it from the frontend.

## 2. fork, exec in place, waitpid by pid, kill by pid

Spawn covers a lot, and the process surface ococ needs for sqlite3
and curl runs on it today. What spawn can't cover is fork itself.
ococ forks in 18 places; most children dup2 and exec, but
`lib/cli_wire.ml` double-forks and runs a database migration in the
grandchild in OCaml. No spawn arrangement lets the caller's own code
continue in the child, so `Unix.fork` currently fails loudly at the
call, along with `execv`, `execve`, `execvp`, `execvpe` and
`setsid`, which has to change the caller rather than a child.

The useful set is the raw syscalls:

- `sa_fork() -> i64`
- `sa_execve(path, argv, envp) -> i64`, with errno in
  `sa_last_errno` on return
- `sa_waitpid(pid, options, &status) -> i64`, returning the raw
  status word, so process groups and `WUNTRACED` stop being
  refusals
- `sa_kill(pid, signum) -> i64` for any pid, negative ones
  included. `send_signal` only reaches a spawn handle, and ococ
  kills process groups in its shell tool and probes strangers with
  signal 0, neither of which we can do at all right now.
- `sa_setsid()`, `sa_setpgid(pid, pgid)`, `sa_getpgrp()` (getpgrp
  we read from `/proc/self/stat` today, so it's the least urgent of
  these)

Fork also has a runtime question attached that we should settle
together rather than discover later. Our GC keeps a shadow stack
and a non-moving mark-sweep heap, so a forked child inherits a
coherent copy; the hazards are buffered channels flushing twice and
whatever state the backend runtime itself caches. If the backend
keeps anything that fork would make incoherent, we'd rather hear it
in the reply than find it in a corpus case.

## 3. Spawn with stdio, an environment, and an honest failure

Even with fork, spawn stays the fast path, and three gaps in it
shape a lot of our code.

Stdio first. `spawn_command_ext` takes no descriptors, so we
redirect 0, 1 and 2 in the parent around the spawn and restore them
afterwards, and close-on-exec goes through a `/bin/bash` wrapper
that closes the registered numbers before execing the real program.
That works, and the corpus proves the child really doesn't inherit
them, but it's single-threaded reasoning. The day Threads arrives,
a parent that rewrites its own stdout while another thread prints
is a bug waiting for a schedule. Three fd parameters and a
close list would delete both dances.

The environment is the same story. The child sees the parent's real
environment and not `set_var`'s table, so a changed environment
routes through `/usr/bin/env -i` with the full environment on the
command line. An `envp` parameter removes that, and it also removes
the environment from `/proc/<pid>/cmdline`, where anyone on the
machine can currently read what ococ passes its children.

Failure reporting is the third. A spawn whose exec fails looks
exactly like a program that exited 127, so we search PATH and check
executability ourselves first, which narrows the race without
closing it. A CLOEXEC pipe from the child, or a status that carries
the exec errno, would make `ENOENT` and `EACCES` true rather than
predicted. While you're in there: the argv staging area is about
7.9 KB and unchecked. The IO section measured 9,000 bytes coming
back as a silent 127 and 20,000 bytes segfaulting the parent. We
refuse past 7,000 bytes of arguments plus environment and say the
numbers out loud, and ococ's shell tool will plausibly hit that wall
with a long command and a fat environment. Bounds-checking it
matters more than growing it, but it needs both.

## 4. Raw sockets, and errno from the net family

`raw_socket` refuses `SOCK_STREAM` by design, and `tcp_listen`
bundles socket, `SO_REUSEADDR`, bind and listen with the backlog
fixed at 128. OCaml's API separates all five steps and lets a
program set options between them, so our `Unix.socket` is a small
state machine: a socketpair endpoint stands in as the descriptor,
options get recorded, and bind or connect materializes the real
socket and dups it onto the number the caller already holds.

The state machine works. What it can't do is tell the truth about
errors, because the net family returns a compressed status and
doesn't set `sa_last_errno`: `EADDRINUSE` and `ECONNREFUSED` both
arrive as 6, and we name the error from the call's context, which
is a guess wearing a uniform. Backlog is always 128,
`SO_REUSEADDR` is always on, and a nonblocking connect completes
synchronously instead of answering `EINPROGRESS`, which turns
ococ's connect deadline into the kernel's.

Raw `socket`/`bind`/`listen`/`accept`/`connect` exits with a
sockaddr buffer and `sa_last_errno` would delete the state machine
whole, and they'd also unlock datagrams, which we refuse today
along with `recvfrom` and `sendto`. Short of that, setting
`sa_last_errno` in the net and process families is worth doing on
its own; the fs family already does it, and it's why the file
surface can be exact.

Two smaller net items. The generic `getsockopt` passes the capacity
integer where the kernel wants a pointer to the length, so only the
`_int` and timeval forms are usable. And the resolver answers
localhost with the IPv4 entry alone where glibc also gives `::1`;
it also answered for a name that doesn't exist on this machine,
though that may be this network's wildcard resolver rather than the
backend, and we couldn't separate the two from here.

## 5. The descriptor basics: pipe, dup2, fcntl, umask, access

Our pipe is a socketpair, because that's the only pipe-shaped exit.
Reads, writes, EOF, nonblocking and select are all real, and one
thing isn't: it stays bidirectional, so writing to the read end
succeeds where stock answers `EBADF`. The corpus carries that as a
known failure rather than hiding it. We tried shutting down the
wrong direction at creation and the next write died of SIGPIPE,
which is entry 1 again.

The rest of the group:

- `sa_dup2(old, new)`. We build it from close plus dup, relying on
  dup taking the lowest free number, which the probe confirmed.
  It's correct single-threaded and racy in principle.
- `sa_fcntl(fd, cmd, arg)`, at least `F_GETFL`/`F_SETFL` and
  `F_GETFD`/`F_SETFD`. Real `FD_CLOEXEC` would retire our registry
  and the bash wrapper with it.
- `sa_umask(mask)`, `sa_faccessat` or `access` with a mode,
  `sa_fchmod`, and `stat`/`fstat` beside the existing lstat. Today
  stat opens `O_PATH` for a true errno, canonicalizes, then reads
  metadata; fstat goes through `/proc/self/fd/N`, which means an
  anonymous descriptor fails loudly instead of answering. access we
  decide from mode bits, ids and groups, so it can't see an ACL, and
  we dropped the root shortcut after this machine's mapped root
  proved it wrong.
- `sa_mkfifo`, with a warning attached: the existing
  `sa_fs_mkfifo` issues syscall 80, which is chdir, and calling it
  on an existing directory really does change the working
  directory. That's the most dangerous bug the probes found,
  because it succeeds.

## 6. ioctl, for termios and the window size together

A generic `sa_ioctl(fd, request, &buf)` solves two problems at
once. termios is the bigger one. ococ's four sites all want raw
mode and restore, and the backend's raw_enter/raw_leave carry
exactly that, so `tcgetattr` hands out a conventional cooked record
and `tcsetattr` maps a record with `c_icanon` cleared to raw_enter
and the original to raw_leave. Anything between those two states,
like `tui_notty.ml` clearing only CR translation, gets recorded and
doesn't reach the kernel until raw mode. We chose that over refusing
`tcgetattr` outright, which would have taken the whole TUI down
over four raw/restore sites, but it is a silent difference and we
don't love it. `TCGETS`/`TCSETS` make it exact, and `TIOCGWINSZ`
comes free in the same wrapper, which ococ needs through notty
anyway. `tcflush`, `tcflow` and `tcsendbreak` refuse today.

## 7. Signal handlers, alarms, masks

Ignore and default are entry 1. Handlers are a bigger conversation,
because a handler that runs OCaml needs the runtime to notice the
signal at a safe point, and that's a design we'd rather do with you
than ask for blind. What we can say now is what ococ wants: one
`SIGALRM` handler in `cli_wire.ml` paired with `Unix.alarm`, turning
a stuck read into a timeout. `Signal_handle` currently raises
`Failure` at the call, deliberately, since recording a handler that
never runs would turn that timeout into a hang.

If a self-pipe or a pending-bitmask exit is easier than real
handlers, we can poll it where OCaml polls. `sa_alarm`,
`sa_setitimer`, `sigprocmask` and `sigsuspend` belong in the same
conversation; `pause` and the itimer pair aren't defined at all in
our unit yet.

## 8. Smaller bugs and gaps the probes turned up

- `sa_std_net_hostname` segfaults. The frame is 256 bytes and
  `struct utsname` is 390. We read `/proc/sys/kernel/hostname`.
- `sa_std_fs_read_link` has a 512-byte buffer and silently truncates
  a 600-byte target. We detect the full buffer and refuse, but a
  length out-parameter or a bigger buffer with a flag would be
  better than our suspicion.
- `sa_std_fs_canonicalize` returns its input and reports success for
  a dangling link. We stat first, so it doesn't bite us, but the
  next caller won't know.
- The metadata accessors mask off the mode's type bits and report
  `rdev` as 0 always. The raw `struct stat` at handle `+16` is
  exact, offsets and nanoseconds included, and that's what we read;
  a documented struct or fixed accessors would make that less of a
  private arrangement.
- `lockf` has no exit. ococ locks its database directory with it, so
  `sa_flock` or `fcntl` record locks matter more than their size
  suggests; today the call refuses loudly.
- epoll swallows `EINTR` into zero events, so our select reports a
  timeout where stock raises. It's otherwise a very good select:
  timeouts are accurate, a bad descriptor answers 2, and regular
  files, directories and `/dev/null` answer 6, which is exactly the
  set stock calls ready immediately.
- `nice`, `chroot`, `setuid`/`setgid`/`setgroups`/`initgroups` and
  `map_file` have no exits. None of them block ococ's main code, so
  they're here for completeness rather than urgency.
- Directory reading gives a snapshot with no `.` or `..`. We add
  both and keep a cursor, so entries created after `opendir` stay
  invisible until `rewinddir`. A real `getdents` cursor would match
  stock, but this is a small difference and probably not worth your
  time before the items above.

## 9. Two things that aren't Unix, but ococ needs them

The parent asked for these in the same note because they're backend
questions wearing different clothes. Neither lives in the Unix unit.

ococ's TUI calls `forkpty` through a C external to run a shell in a
pane. That's fork plus `openpty` plus login tty setup, and it can't
be faked from spawn for the same reason fork can't. If entry 2 lands
with a `posix_openpt`/`grantpt`/`unlockpt` set beside it, we can
write forkpty in the frontend.

The image code `dlopen`s system libraries and hands them a decode
callback, which means a C-callable function pointer that re-enters
OCaml. That's the deepest item on this page: it touches calling
conventions, the shadow stack, and what happens when C calls back
while a collection is possible. We'd rather scope it together than
pretend it's an exit or two. The frontend side is ours, since the
external mechanism exists; the trampoline is the question.

## What we don't need

Local time was on the original list and it isn't any more. The unit
does its own calendar arithmetic, parses TZif versions 1 to 3 and
common POSIX TZ strings, and caches by TZ string so ococ's
putenv-convert-restore works. The corpus checks New York, Sydney,
Tokyo, UTC, a POSIX string, and both sides of a DST transition
against stock 4.14.1, including the spring gap and the autumn
repeat, and every field matched. The TZif footer isn't parsed, so a
date far past the last recorded transition keeps the last type; if
that ever matters it's frontend work, not yours.
