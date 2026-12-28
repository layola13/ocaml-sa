# The Unix gaps, measured against ococ

> Status (2026-12-28): dated readings from the section that
> landed this surface, not the current surface. The refusal
> claims below (fork/exec/signal handlers failing loudly for
> want of a backend exit, lockf refusing by name) were true
> when written and are kept as the section's ledger. Fork,
> exec, signal handlers and lockf are real now: the current
> surface is README's feature section, and the gate evidence
> is the test/unix corpus (21_exec through 26_lockf) run by
> test/run_unix.py against stock.

This line rechecked `docs/UNIX-BEAR.md` against two things it did not
have: ococ's actual call sites, counted at `b1a9653`, and a fresh
probe round against backend `32c649e`. Both changed the list. The
exec family turned out not to be a backend gap at all, and it is real
in the frontend now. SIGPIPE is closed. What remains is shorter than
the old note, but fork sits at the top of it with more weight than
the note gave it, because ococ's SQLite store is itself a fork.

The census counts lowercase `Unix.` names in `lib/` and `bin/`:
1,810 uses across 97 names, with constructors and record fields
excluded, which is why the number is smaller than the merge report's
2,647. The script and the full site list are in
`komodo-evidence/unix-gaps/` (`census.py`, `census.json`,
`gap-sites.txt`). Line numbers below are `b1a9653`'s and will drift;
the file and the shape are the durable part.

## Fork landed, and the exec under it changed

Bear pushed the pid-shaped family the same day this note was written
(`ada3181`, then the PTY master descriptor in `fcfeaee` and signal
dispositions with `sa_alarm` in `dbd7e1a`, head `fa972af`), and the
frontend now stands on it whole. Item 1 below is closed, item 2 is
half closed in a way worth stating precisely, and item 6 is exactly
where it was.

Fork is real, with `after_fork_child` forgetting the parent's spawn
handles and the alarm deadline while buffered channel bytes duplicate
the way stock duplicates them. Waitpid and kill are the raw syscalls,
so the handle polling, the /proc existence probe and the refusals for
groups and stops all left together: a named pid works however the
child was made, -1, 0 and negative pids are the kernel's, WUNTRACED
reports a stop once, and a group kill reaches grandchildren a setsid
child created, which was the cleanup path that used to fail quietly
inside `try ... with _ -> ()`. Setsid is real in a child that keeps
running OCaml, which is the pty daemon's shape. `sa_unix_setpgid`,
`getpgid` and `getsid` ride in the runtime too, though 4.14.1's Unix
has no surface for them; the pty engine will want them first.

Exec moved to `sa_unix_execve` at the same time, and that was not
tidying. The old route put a changed environment on /usr/bin/env's
command line and counted the whole thing against a 7.9KB staging
area, and ococ's forked children exec with the server's full
environment, injected secrets included, so the budget and the /proc
exposure were both going to bite in ordinary use. Now argv and envp
are vectors, a failure names its errno, and an empty environment is
empty. The prechecks stayed, because PATH search, ENOEXEC and
glibc's shell fallback are decisions execve does not make. Spawn
still has every problem item 5 describes; only exec escaped them.

Alarm rings, and what it rings into is honest in both directions the
frontend can carry today. The default kills the process with SIGALRM
as stock does, `Signal_ignore` is a real kernel ignore, and the
previous timer's remaining seconds come back rounded up the way
glibc rounds them. A handler still refuses when it is installed. The
pending-bit exit exists, but delivering a callback needs a safe point
the collector and the trampoline agree on -- stock polls in allocation
and on the way out of blocking calls, and our finaliser queue already
has half of that machinery -- and that is its own section rather than
a side effect of the fork family. ococ's goal timers want that
section; the alarm alone does not carry them, and nothing here
pretends otherwise. Two smaller things went to bear with it: `sa_alarm`
caps at a day where setitimer caps nothing, so a longer request
refuses by name instead of ringing early, and the backend still
ignores SIGPIPE at startup. Stock does not, probed -- a 4.14.1 program
that never mentions the pipe dies at 141, and an ignore inherited
across exec is visible to `Sys.signal`. Our startup ignore destroys
both readings, so the frontend resets SIGPIPE across exec unless the
program ignored it on purpose, and the right fix is in the backend's
startup now that `sa_signal_ignore` exists.

Lockf has no exit yet and still refuses by name, for the reasons item
6 gives. Blocking calls, meanwhile, are already bracketed for Threads:
the SA wrappers drop the runtime lock through `ocaml_thr_release`
tightly around each blocking extern -- reads, writes, waitpid, select's
epoll wait, accept, connect, sleep, fsync, the pty and resolver calls,
Sys.command's wait -- and take it back with `ocaml_thr_acquire` before
allocating anything. The two entries are single-thread no-ops here; the
Threads line replaces them, and nobody has to retrofit the list.

The smoke is four differential cases, byte for byte against stock
4.14.1: `22_fork_wait` (a child running OCaml, buffered duplication,
stops, groups of errors, alarm and dispositions), `23_fork_groups`
(setsid, a group kill that reaches the grandchild, cli_wire's double
fork with its handler, setsid+chdir+execve), `24_fork_sqlite`
(sqlite_store's spawn as written -- fork, dup2, execvp, nonblocking
pump, sentinel, 2000 bulk rows, respawn, kill) and `25_execve_env`
(20KB of environment, an empty one, argv0, SIGPIPE both ways). One
warning belongs with those readings: backend `40ad4dc`'s peephole
prints `string_of_int 42` as "-42", verified by reverting that commit
alone in a local test build, so the smoke ran on `fa972af` with the
peephole reverted and wants a retest on bear's fixed head. The full
gate has not run, and CI still pins `4f3e917`, which has none of these
exits; bumping the pin is part of merging this, not a detail after it.

## What this line landed in the frontend

Exec in place works. `sa_std_process_exec_command_ext` is a true
execve in the ASM emitter — the interpreter fakes it as spawn plus
wait, and the first probe round grepped for `execve` and `sa_exec`
and missed it. The probes in `test/unix_probes/exec1-3.out` show PATH
search, a separate argv0 and a working setsid flag. `execv`,
`execve`, `execvp` and `execvpe` now sit on it, sharing spawn's argv
preparation, and the frontend covers what the exit folds into a bare
127: the prechecks name ENOENT, EACCES, ENOEXEC and the bad
interpreter, the p forms get glibc's `/bin/sh` fallback, a changed
environment rides `/usr/bin/env -i` with no shell in the ordinary
shape so the environment stays exact, and close-on-exec numbers get
closed in-process once the prechecks pass. Buffered channels are not
flushed, because stock does not flush them. `test/unix/21_exec.ml`
checks eighteen shapes against stock 4.14.1 byte for byte, and it
passes alongside the process cases it could have broken.

Two smaller things came with it. Signal 0 on a process this program
did not start is answered from `/proc`, ESRCH and EPERM told apart
the way the kernel tells them, because the probe sends nothing and
ococ's service code decides whether another server is running on
exactly that distinction (`lib/service.ml:818`). It was smoked as
nobody against pid 1, since root cannot see the EPERM branch, and
the reading matched stock. And the PTY handle layer is exposed as
`ocaml_sa_pty_*` prims and smoked end to end — shell in its own
session on a controlling terminal, winsize, resize, echo, exit
status — so that only the descriptor mapping waits on bear.

`after_fork_child` is written and waiting in `stdlib/unix.ml`. The
child forgets the parent's child table and keeps everything else,
buffered bytes included, because stock fork duplicates them.

## The exits still missing, in ococ's order

### 1. fork, and the pid-shaped process calls behind it

`sa_fork() -> i64` with errno, plus `sa_waitpid(pid, options,
&status)`, `sa_kill(pid, signum)` for any pid including negative
ones, `sa_setsid()`, `sa_setpgid(pid, pgid)` and `sa_getpgrp()`.

Fork has eighteen sites in ococ's main code, and the first one to
matter is not an edge case. `lib/sqlite_store.ml:146` spawns sqlite3
with fork, dup2 and execvp, so the store every session runs on dies
at the fork before it does anything else. Our sqlite example passes
because it uses `create_process`; ococ's own code does not. The rest
of the eighteen:

- Children that dup2, maybe setsid or chdir, then exec: formatter
  (`lib/formatter.ml:165,187`, execvpe), MCP servers
  (`lib/mcp.ml:2686`), OAuth and browser openers (`lib/cli.ml:9622,
  10458`, `lib/oauth_exec.ml:541,3338`, `lib/identity.ml:1020`), the
  plugin host (`lib/plugin_js.ml:53`), ripgrep (`lib/tool_glob.ml:191`),
  worktree shell commands (`lib/worktree.ml:689`), the shell tool's
  registry (`lib/shell_registry.ml:249`, setsid then execve), pipe
  processes (`lib/pty.ml:2137`) and a server shell
  (`lib/server_gap.ml:4773`). Every exec in ococ sits in one of these
  children, so exec landing does not unblock any of them by itself.
- Children that keep running OCaml, which no spawn arrangement can
  impersonate: `lib/cli_wire.ml:836` double-forks at server start
  and runs the v1 database migration in the grandchild, and
  `lib/pty.ml:1723` forks this same code into the PTY daemon when no
  daemon binary exists. The migration one is worth a sentence of its
  own. Its handler catches only `Unix_error`, and our refusal is a
  `Failure`, so today the missing fork does not degrade the
  migration, it takes server start down with it
  (`lib/cli.ml:13278` calls it).

The pid-shaped calls belong in the same batch because fork makes
them load-bearing immediately. A forked child has no spawn handle,
so `waitpid` and `kill` by handle cannot see it. ococ waits 53
times, always on a named pid with `[]` or `[WNOHANG]` — no
`WUNTRACED`, no process-group wait, no `wait ()` anywhere in the
main code — so the exit only has to be honest about named pids and
the raw status word to carry ococ, though the raw syscall gives the
rest for free. Kill has 45 sites. Most are the caller's own
children, but the ones that refuse today are the cleanup paths:
process-group kills for shell jobs and terminals
(`lib/shell_registry.ml:109,164,179`, `lib/pty.ml:107,3248,3292,
3359,3625,3654`), and real signals to a pid read out of a service
file (`lib/service.ml:840,842,1984`). Those group kills sit inside
`try ... with _ -> ()`, so they do not crash; they quietly leave a
shell job's grandchildren running, which is worse in a different
way. The backend can already signal a group it created at spawn —
the `pgrp` probe killed a sleeper grandchild that way — but ococ's
groups come from setsid in a forked child, so there is no handle to
reach them through.

Setsid itself has three sites (`lib/shell_registry.ml:252`,
`lib/pty.ml:1725,2139`), all in forked children, two of them before
an exec. The exec exit's setsid flag works, probed, and could cover
the exec shapes through a pending-setsid trick. We did not build it:
the daemon fork at `lib/pty.ml:1723` calls setsid and then runs
OCaml, so a setsid that only takes effect at the next exec would
report success and do nothing there, and a loud refusal beats that.

### 2. Signal delivery: one handler shape carries ococ

A pending-bitmask or self-pipe exit, plus `sa_alarm` (or
`sa_setitimer`), and `sa_signal_ignore`/`sa_signal_default` for the
dispositions we currently only record.

ococ's own code installs exactly one handler. `lib/cli_wire.ml:248`
puts a `Signal_handle` on SIGALRM and pairs it with `Unix.alarm`
(`:235,243`) to run goal timers: the handler fires due callbacks and
re-arms. Today `Sys.set_signal` with a handler raises `Failure`, so
arming the first timer crashes rather than hanging, which was the
deliberate choice and is still the right one. The callbacks are
ordinary OCaml running at a safe point, not async-signal work, so
the frontend can poll a pending mask where OCaml polls and deliver
the handler there. Notty adds a second shape from underneath:
`Term.create` installs a SIGWINCH handler, and `lib/tui_notty.ml`
chains into it for resize. The notty line may poll the winsize
instead — `lib/mini.ml:752` already does exactly that — so SIGWINCH
is not on the critical path, but the same pending-mask exit would
serve both.

`Signal_ignore` has four sites, all SIGPIPE (`lib/cli.ml:16342`,
`lib/mcp.ml:1`, `lib/mcp_remote.ml:1`, `lib/sqlite_store.ml:745`),
and the backend's startup ignore now makes those true by accident of
design rather than by the call. What is not true is the reverse:
nothing can restore a default or ignore another signal, and the
exec probes found the concrete cost. The ignored SIGPIPE stays
ignored across `exec_command_ext`, where spawn and pty children
reset it to SIG_DFL, so a program execed from us inherits a
disposition stock would not have given it. Resetting it in the exec
exit is the same two lines as the spawn fix; a general
`sa_signal_default` would let the frontend restore whatever the
recorded disposition actually says.

Masks, `sigsuspend`, `pause` and the itimers have no ococ sites at
all. They stay compile-time refusals for completeness, not urgency.

### 3. The PTY master descriptor

`sa_pty_master_fd(handle) -> i64`, or return the descriptor beside
the handle at spawn.

This is the cheapest item on the list and it unblocks a whole
engine. `sa_pty_spawn` is a real forkpty shape: the probe child had
a controlling terminal, its own session, the winsize it was asked
for, working echo, resize and exit status, and only the descriptors
it inherited. What it returns, though, is a registry handle — the
first handle is 1, `sa_fd_read` on it answers EBADF, and writing to
it writes to stdout. ococ's C stub (`lib/pty_stubs.c`, declared at
`lib/pty.ml:22,26`) returns `(pid, master_fd)`, and the engine then
sets the master nonblocking and close-on-exec, selects on it, reads
and writes it as a `Unix.file_descr` and closes it
(`lib/pty.ml:100,114,123,126,134,143`). None of that can be spelled
over a handle without faking a descriptor, and the frontend will not
fake one. The master sits at +8 in the backend's handle entry, so
the exit is a lookup.

Environment and cwd are not bear's problem here. The child sees the
original environ, probed, and `/usr/bin/env -i -C` carries both the
environment ococ builds and the cwd, with the bash closings wrapper
inside it for close-on-exec, exactly as spawn already works. Resize
by descriptor needs a fd-to-handle map on our side, which is
frontend bookkeeping. One reading to keep: `pty_read` folds EIO and
EINTR into a zero read, which stops mattering once the descriptor is
real and `Unix.read` sees the kernel directly.

### 4. ioctl, because termios is not only raw mode

A generic `sa_ioctl(fd, request, &buf)`, which brings TCGETS/TCSETS
and TIOCGWINSZ in one wrapper.

The old note said ococ's four termios sites all want raw and restore.
The census says five sites, and two of them are not raw mode.
`lib/cli.ml:9935` clears only `c_echo` to read a secret at an auth
prompt, so today the secret echoes to the terminal — the record gets
recorded and never reaches the kernel, and nothing says so. That is
the quiet difference this project tries hardest not to ship, and it
is the reason ioctl ranks here rather than with the descriptor
basics. `lib/tui_notty.ml:807` clears CR translation only, before
notty takes the terminal. The raw-and-restore sites
(`lib/cli.ml:8634`, `lib/mini.ml:864`, `lib/tui.ml:602`) genuinely
work today. TIOCGWINSZ comes free in the same wrapper, and ococ
reads the live winsize through notty (`lib/tui.ml:551`) and polls it
for resize (`lib/mini.ml:757`). `sa_term_winsize` already exists, so
the notty line may not need to wait for ioctl; termios has no such
luck. `tcflush`, `tcflow` and `tcsendbreak` have no ococ sites and
keep refusing.

### 5. Spawn with stdio, an environment, and bounds

Three descriptor parameters, a close list, an `envp`, an exec errno,
and a bounds check on the staging area that matters more than
growing it.

ococ spawns through `create_process` 17 times and
`create_process_env` 11, from a multithreaded server, and our spawn
redirects 0, 1 and 2 in the parent around the call. That reasoning
is single-threaded, and Threads is landing, so a spawn that rewrites
the process's stdout while another thread prints is a bug waiting
for a schedule. The environment routes through `/usr/bin/env -i`
with the whole environment on the command line, readable in
`/proc/<pid>/cmdline` — and ococ's shell tool injects secrets into
that environment on purpose (`lib/tool_bash.ml:430`, the
`env-secret shell create.before` injection just above it), so the
cmdline exposure is not hypothetical there. The same call passes a
full environment plus a command into our 7,000-byte budget, which
exists because the backend's roughly 7.9KB staging area is
unchecked and 20,000 bytes segfaulted the parent when the IO section
measured it. A long command with a fat environment will meet that
wall in ordinary use. Exec shares the staging shape — strings at
rsp+256, pointers at rsp+8192 — so one fix should cover both.

### 6. lockf

`sa_flock(fd, operation)` or fcntl record locks.

Two sites, one lock: `lib/oauth_refresh.ml:48,50` takes `F_LOCK`
around an OAuth credential refresh and releases it in a `finally`.
The old note said the database directory; it is the credential file,
which makes the stakes clearer. Two ococ processes refreshing the
same token without the lock can both spend the refresh token, and
today the call refuses loudly, so the refresh path crashes instead.
An `O_EXCL` lockfile would not be a substitute worth shipping: it
survives the crash that a real lock dies with, and it would wedge
every later refresh. `F_LOCK` and `F_ULOCK` with length 0 are the
whole ococ surface; `F_TLOCK` and `F_TEST` would finish the API.

### 7. Raw sockets, and errno from the net family

Raw `socket`/`bind`/`listen`/`accept`/`connect` with a sockaddr
buffer and `sa_last_errno`, or short of that, errno set by the net
and process families on its own.

The census narrows what ococ actually needs. Nine socket sites, all
`SOCK_STREAM`, TCP and Unix; no datagrams, no `recvfrom`, no
`MSG_OOB`, `MSG_PEEK` twice and it works. What bites is one connect
and one bind. `lib/service.ml:610` sets the socket nonblocking,
connects, catches `EINPROGRESS`, selects for writability against its
own timeout, then asks `getsockopt_error`. Our connect completes
synchronously, so a blackholed address hangs for the kernel's
timeout instead of ococ's, and the deadline code below it never gets
a say. `lib/oauth_exec.ml:290` branches on `EADDRINUSE` by name to
tell the user the loopback port is taken; our error name comes from
the call's context, which is right in the ordinary case and is still
a guess wearing a uniform. Backlog is always the backend's 128 where
ococ asks for 4, 8, 16 and 64 (`lib/cli.ml:13731`,
`lib/oauth_exec.ml:300`, `lib/drive_ui.ml:256`, `lib/pty.ml:3945`),
and `SO_REUSEADDR` is always on where ococ sets it explicitly five
times. Neither difference has bitten yet; both are recorded rather
than hidden. One widening in our favour, checked this line: binding
`::1` on a `PF_INET` socket succeeds here and stock answers
EAFNOSUPPORT, so if ococ ever passes an IPv6 host through
`lib/http_server.ml:780`, stock is the one that fails.

### 8. The descriptor basics

`sa_pipe`, `sa_dup2`, `sa_fcntl`, `sa_umask`, `access` with a mode,
`sa_fchmod`, real `stat`/`fstat`, and a `mkfifo` that is not chdir.

ococ's exposure here is smaller than the API surface suggests, and
the census is worth quoting so bear can rank it honestly. Pipe has
65 sites and dup2 has 40, but the socketpair pipe carries reads,
writes, EOF, nonblocking and select truthfully, and nothing in ococ
writes to a read end; the bidirectional difference lives in our
corpus as a known failure rather than in ococ's behaviour. Dup2
built from close plus dup is correct until another thread opens a
file in the window, which is the same Threads clock as spawn's
stdio. `fstat` appears once, on a file just opened
(`lib/http_engine.ml:172`), and `fchmod` four times, all on files
just created, so the named-descriptor route covers every site ococ
has; anonymous descriptors refuse. `access` has twelve sites, all
`X_OK` on executables about to run, which permission bits answer
correctly even though ACLs stay invisible. Umask, mkfifo and nice
have no sites at all. The mkfifo bug still deserves its sentence,
because `sa_fs_mkfifo` issues syscall 80 and calling it on an
existing directory really does change the working directory, and a
bug that succeeds is the dangerous kind. Real `FD_CLOEXEC` through
fcntl would retire our registry and the bash wrapper with it, which
is the strongest reason in this group.

### 9. Smaller readings, unchanged from the old note

`sa_std_net_hostname` segfaults on a 256-byte frame holding a
390-byte `struct utsname`, and we read `/proc` instead; ococ never
calls `gethostname`. `sa_std_fs_read_link` truncates at 512 bytes
quietly, canonicalize reports success on a dangling link, and the
metadata accessors mask the mode's type bits where the raw struct at
handle +16 is exact. Epoll folds EINTR into zero events, so select
reports a timeout where stock raises; ococ matches EINTR around its
reads in several places (`lib/cli.ml:8264`, `lib/formatter.ml:213`,
`lib/http_engine.ml:216`), and once signal delivery exists this
stops being theoretical. The resolver gives no `::1` for localhost,
and `lib/service.ml:608` is the one `gethostbyname` site. Directory
reading is a snapshot, which ococ meets through `Sys.readdir` rather
than `opendir`, so it costs nothing there. Chroot, the uid family,
`map_file`, the protocol and service lookups and `establish_server`
have no sites; the backend's `sa_fs_chroot` was probed and answers
EPERM correctly as nobody, so chroot could be defined tomorrow if a
program wanted it, and none does yet.

## Not Unix, still on the list

The image code dlopens system libraries through a C stub
(`sqrequest/sq_stubs.c`, `sqrequest/sqrequest.ml:52`) and hands them
a decode callback, which means a C-callable function pointer that
re-enters OCaml. That is the deepest item anywhere in this note and
it wants scoping together rather than an exit or two. Forkpty used
to sit beside it and does not any more: item 3 above is all that is
left of it.

## What closed since the old note

SIGPIPE, by bear's `37702f3`, verified here at `32c649e` in relay
62728: writes to a closed pipe raise EPIPE where ococ is ready to
catch it. Exec, by the probe round above, which found the exit the
first round missed and built the family on it. Signal 0 on a
stranger, by `/proc`. Local time was already closed and stays
closed.
