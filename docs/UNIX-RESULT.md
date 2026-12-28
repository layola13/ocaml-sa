# Unix, sized by ococ

> Status (2026-12-28): dated readings from the section that
> landed this surface, not the current surface. The refusal
> claims below (fork/exec/signal handlers failing loudly for
> want of a backend exit, lockf refusing by name) were true
> when written and are kept as the section's ledger. Fork,
> exec, signal handlers and lockf are real now: the current
> surface is README's feature section, and the gate evidence
> is the test/unix corpus (21_exec through 26_lockf) run by
> test/run_unix.py against stock.

The Unix unit covers every lowercase `Unix.` name ococ's main code
uses. That's the headline, and it needs its qualifier in the same
breath: covered doesn't mean true all the way down. Fork, exec in
place, signal handlers and a handful of others are defined, so a
program that mentions them compiles, and then they fail loudly at
the call because the backend has no exit to build them on. The
process surface ococ actually runs SQLite and curl through is real
and corpus-checked, and a long-lived sqlite3 subprocess with two
close-on-exec pipes and a sentinel row works end to end, which is
the shape this section was really about.

## Readings

The corpus is 20 differential cases in `test/unix/`, run by
`test/run_unix.py` against stock 4.14.1 with `unix.cma`, comparing
stdout, stderr, exit code and the whole directory tree including
permission bits. Nineteen pass byte for byte. The twentieth is a
declared known failure: our pipe is a socketpair and stays
bidirectional, so writing to the read end succeeds where stock
answers `EBADF`.

Those runs happened in batches on 2026-12-18 rather than as one
gate, because the section was written in a worktree while
Marshal/Weak owned the main tree. It has since merged onto the
Marshal baseline as 0.1.2: `test/run_unix.py` is part of the full
project gate, the corpus gained 87_unix, and the snapshot was
deliberately regenerated (61,527 to 63,678 lines; the function set
gained exactly the 44 Unix runtime functions and lost none, the
rest is renumbering). One merge-time bug is worth recording:
`compile.sh --project` passed `-I +unix` unconditionally, which
ocamldep rejects on Debian's flat layout, so every project case
failed until the flag went on only when the directory exists.
What still hasn't happened: anything at ococ's scale. A first Unix program takes
about ten to twenty seconds through `compile.sh` and produces
roughly 197,000 lines of SA, and I wouldn't extrapolate either
number to a program with ococ's dependency tree.

The backend probes ran against `4f3e917` on 2026-12-18, dropped to
nobody so root wouldn't flatter the permission readings. Programs
and output live in `test/unix_probes/`, and they found three silent
errors worth knowing about even if you never touch Unix:
`sa_fs_mkfifo` issues chdir, `sa_std_fs_read_link` truncates a long
target at 512 bytes without a word, and `sa_std_fs_canonicalize`
reports success on a dangling link. `docs/UNIX-BEAR.md` turns all of
it into the draft note for bear.

## How the unit gets in

Unix is an ordinary top-level unit in the existing library
machinery, included only when a program mentions `Unix` or
`UnixLabels`. User code type-checks against the stock 4.14.1
`unix.cmi`, so signatures and diagnostics are official, and the
driver adds the unix candidate directories to the load path when
they exist. On this Debian machine the layout is flat and the
standard library path finds it anyway. Writing `open Unix` doesn't
need a package flag, which is a one-way widening: a program stock
rejects for want of `-I +unix` compiles here, against the same
`.cmi`.

Our `stdlib/unix.ml` is ours, not vendored. The official unit
declares some two hundred `caml_unix_*` externals up front, and an
external with no primitive row refuses at its declaration, so the
whole unit would be uncompilable for a program that only calls
`getpid`. Every type keeps the stock declaration order, because
constructor tags and field indices in the user's Typedtree come from
the stock `.cmi`. That rule earned its keep during the section:
checking against the installed `unix.mli` caught `O_SHARE_DELETE`
sitting before `O_CLOEXEC` in 4.14.1, which the web's 4.14.5 page
doesn't show.

`UnixLabels` maps to the same unit, the way `ListLabels` does, since
labels are positional by the time we see them. The labels corpus
case passes, though one case can't prove argument order agrees
everywhere.

## What's true

The file and descriptor surface is close to complete: the full
`error` type with real errno, `Unix_error` in stock's shape,
openfile/read/write/lseek/truncate/fsync, stat and lstat from the
raw `struct stat` with nanoseconds, `LargeFile`, links and
realpath, chmod, chown, access, utimes, directory cursors, dup and
dup2, nonblocking, close-on-exec, and the channel bridge. The fs
family sets `sa_last_errno`, which is why this part can be exact
where sockets can't.

Processes run on spawn, with a child table behind `waitpid` and
`kill`. The environment is real: the initial one comes from
`/proc/self/environ`, `putenv` keeps an ordered table in step with
the backend's, and a changed environment reaches the child through
`/usr/bin/env -i`, with bash inside it when argv0 differs from the
program. Both exec rather than fork, so the pid, the exit code and
the signal death are the real program's. Close-on-exec goes through
the same bash wrapper, which closes the registered numbers in the
child. The first design hid them in the parent around the spawn, and
the corpus killed it instructively: the copies duped aside are open
descriptors too, so the child inherited every secret under another
number, and a cat whose pipe write-end came along never saw EOF.

Sockets are a small state machine over the backend's bundled exits.
`socket` hands out a socketpair endpoint as a placeholder number and
records options; bind or connect materializes the real socket and
dups it onto the number the caller holds. After that, read, write,
select, peek and the sockopts are direct. TCP server and client,
Unix stream sockets, `MSG_PEEK`, shutdown, timeouts and DNS all pass
against stock. Select rides on epoll, which turned out to fit
unusually well: timeouts are accurate, and regular files,
directories and `/dev/null` come back with exactly the status stock
treats as ready at once. A bad descriptor is `EBADF` and an
out-of-range one `EINVAL`, as stock has it; the first version
counted a bad descriptor as ready and passed locally only because
fd 99 was open in that environment, which CI caught on the 0.1.2
push (run 50226035977, 173 passed, 1 failed, the failure being
exactly this). Fixed in 0.1.3, and the test now closes its own
descriptor instead of trusting a magic number.

Time didn't surrender to UTC. The unit does its own calendar
arithmetic, parses TZif 1 to 3 and common POSIX TZ strings, and
caches by TZ string so ococ's putenv-convert-restore pattern works.
The time case compares New York, Sydney, Tokyo, UTC and a POSIX
string against stock, including the spring gap and the autumn
repeat, and every field matched. `gettimeofday` appears 243 times
in ococ, so it's worth saying plainly that the clock is the real
one.

## The deviations, without varnish

A few things differ quietly, and quiet differences are the ones this
project tries hardest not to ship, so they're listed rather than
summarized away.

Socket errors are named from context. The net family returns a
compressed status and doesn't set errno, so `EADDRINUSE` and
`ECONNREFUSED` arrive as the same number and the unit picks the name
the call makes likely. It's right in the ordinary cases and it's
still a guess. TCP backlog is always the backend's 128,
`SO_REUSEADDR` is always on, and a nonblocking connect finishes
synchronously instead of answering `EINPROGRESS`, which turns the
caller's connect deadline into the kernel's.

SIGPIPE still kills the process. `Sys.set_signal` with
`Signal_ignore` or `Signal_default` records the disposition and
returns the old one truthfully, because refusing at compile time
would have taken ococ down over five call sites, but nothing reaches
the kernel. A handler, by contrast, raises `Failure` at the call: a
handler that never runs would turn an alarm timeout into a hang, and
a crash that names the problem beats a hang that doesn't.

Termios has two honest states. `tcgetattr` returns a conventional
cooked record, clearing `c_icanon` calls the backend's real raw
mode, and the original record restores it. A middle state, like
clearing only CR translation, gets recorded and doesn't reach the
kernel until raw mode. ococ's four sites all want raw and restore,
so this carries the TUI; it isn't termios.

The rest are smaller. `Sys.command` still spawns directly, so its
child doesn't see `Unix.putenv`, and dash can't spell a two-digit
descriptor, so it closes only single-digit close-on-exec numbers.
access can't see ACLs, and it has no root shortcut, because this
machine's mapped root proved the shortcut wrong. `opendir` takes a
snapshot, so entries created afterwards wait for `rewinddir`.
Passwd and group come from `/etc`, which means NSS accounts are
invisible. The resolver doesn't give `::1` for localhost. The TZif
footer isn't parsed, so a date far past the last transition keeps
the last type. Arguments plus environment past 7,000 bytes refuse
with the numbers in the message, because the backend's staging area
is about 7.9 KB and unchecked, and ococ's shell tool may really hit
that wall.

Loud failures use `Failure` rather than `Unix_error`, on purpose.
ococ catches `Unix_error` around much of its process code and
degrades, and a silently degraded sqlite store is worse than a
crash that says which exit is missing. Refusing at the call: fork,
the exec family, setsid, nice, alarm, lockf, mkfifo, umask, fstat
and fchmod on anonymous descriptors, non-stream sockets,
`MSG_OOB`/`MSG_DONTROUTE`, flagged sends, `SO_LINGER`,
`NI_NAMEREQD`, tcflush, tcflow and tcsendbreak, plus process-group
waits, arbitrary-pid and process-group kills, and `WUNTRACED`.
Twenty stock values aren't defined at all and get the Unix-specific
compile-time diagnostic that points at the bear note: map_file, the
signal mask family, pause, the itimers, setuid and friends,
recvfrom, sendto and its substring form, establish_server, and the
protocol and service lookups.

## Examples and where things live

`examples/unix_sqlite.ml` runs the ococ-shaped sqlite3 subprocess,
sentinel rows and all, and `examples/unix_server.ml` is a TCP server
and client in one program, peeking at the request before reading it.
Both ran on 2026-12-18 and printed what they should.

The compiler changes sit in `bin/main.ml`: module loading, the
reference scan, the missing-value diagnostic, the primitive table,
the SA raw layer, and the runtime's channel, close-on-exec and
signal disposition handling. That last file is also where
Marshal/Weak worked, so a textual merge conflict wouldn't surprise
me, even though the semantics shouldn't fight, since this section
didn't touch the GC or Marshal. `compile.sh` gained `-I +unix` for
the stock tools in the project route.
