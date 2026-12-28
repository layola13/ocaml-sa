# Forkservers for the unit workers, and what the fork tax turned out to be

> Status (2026-12-28): the design rationale in this note is
> current; the readings are a dated section record on the
> baseline named below, not the current surface. The current
> surface is README's feature section plus the release
> readings that ship with each package.

Single typing forks a worker for every unit, and the parent it forked
from holds every fragment finished so far. The frontend CPU account
of 2026-12-19 put that tax at 9±3 seconds on ococ and made it the
second-largest cut available. The forkservers here remove the fork
from the fat parent entirely — and the measured saving from doing so
is about nothing, because the tax was never mostly the fork. What
does save real time is the thing the investigation found next to it:
a worker that lives for one unit shouldn't run the parent's GC
settings. Together the two changes take about 1.5 seconds of CPU off
a cold ococ frontend and make the reading noticeably steadier under
load, and the `.cmi` and `.sa` bytes don't move at all.

This document keeps the disappointing number in front because the
estimate is still quoted elsewhere. The design is sound and cheap,
but nobody should plan a schedule around 7–11 seconds from it.

## Why the workers can't simply stay alive

The obvious pool — four resident workers checking unit after unit —
is the one shape identifier stamps forbid. A `.cmi` records real
stamps and compiler-libs has no way to rewind the counter
(docs/SINGLE-TYPING.md has the probe), so the second unit a resident
worker checked would carry the first unit's stamps into its `.cmi`,
and a body-only edit, whose whole promise is that the `.cmi` doesn't
move, would rebuild every downstream unit whenever the pairing of
units to workers had shifted.

What a resident process may do is fork. The servers start before the
first fragment is read or made, they never type-check anything
themselves, and each task runs in a one-shot child forked from a
small, stamp-clean heap. There's one server a job slot, one task a
server at a time, because a single server forking every worker would
save three forks at startup and buy a SIGCHLD protocol. A server
answers a task with the worker's pid before it waits, since the
failure path still has to kill workers in flight and they're the
server's children now. Tasks travel as length-prefixed Marshal over
the raw descriptor, never a channel: the parent selects on these
descriptors, and a channel buffer holding a completion the descriptor
no longer shows would hang the scheduler on a worker that had already
finished.

The server forks at the start of the scheduling pass, when the bundle
tables are known and can simply be inherited. It still holds the
bundle's 12.2MiB of fragment text, in a heap of 38.3MiB all in on
ococ, against the several hundred the parent reaches. Forking before
the bundle would shave that text and cost a per-attempt config
channel, because a widening retry changes the vendored set, the keys
and the bundle tables together; 12MiB wasn't worth the seam. The one
big thing a server can simply drop is the cache reader's reused
buffer, 13MB the bundle read left behind, and it compacts only when
the heap it inherited is genuinely fat — a widening retry, where the
parent holds the previous pass's discarded fragments as garbage, is
the case that earns it. Measured on ococ, the server heap starts at
38.3MiB and is still 38.3MiB at its largest, tasks included.

A task carries only what the worker needs: the unit, and for a full
compile its direct dependencies' tables. Those tables are small —
2.50MB of Marshal for all 262 ococ tasks, 9.3KB on average, 285KB
for Cli at the worst, about 0.03s of the parent's CPU to send them
all. Sending the bundle tables a task would have been 89KB a unit
for nothing, since inheritance already delivered them. The
scheduler's job also carries cache keys and, for a missing `.cmi`
under a good fragment, the whole fragment; none of that travels,
because handing the server fragment text is exactly what this design
keeps out of it.

## The tax, measured properly

The original estimate compared the same units at jobs=1 against
jobs=4 under the old driver, where jobs=1 ran in the parent. That
comparison bundles at least four different things: the fork itself,
the parent reading every fragment back from the unit cache (170MB of
Marshal on a cold build, which no pool removes), four workers
contending for about one and a half cores, and a parent heap that was
already full of 240 cache hits before the batch started. Comparing
the same scheduler with only the fork source changed separates the
first of those from the rest, and it's small.

On ococ 0.1.24 cold, jobs=4, frontend without DCE so the DCE
summaries don't add their own variance, interleaved rounds on the
shared machine (load 0.6–8.3, everything niced, CPU from rusage
including children):

| shape | total CPU | of which sys | worker CPU | parent user-units |
|---|---|---|---|---|
| direct fork, GC inherited (the old shape) | 33.64–35.98 | 8.13–9.12 | 27.66–29.20 | 0.81–0.98 |
| forkservers only | 33.69–34.41 | 6.72–7.50 | 28.28–29.14 | 0.28–0.31 |
| forkservers + worker GC (the new shape) | 32.13–32.62 | 6.45–7.35 | 27.10–27.53 | 0.29–0.31 |

The forkservers alone do what they were built to do to the parent:
its user-units CPU falls by about 0.55s, and system CPU falls by
roughly a second, which is the page-table copying and copy-on-write
faulting the estimate saw. Then the worker gives it back. A worker
forked from a 38MiB heap has to grow that heap to hold a Typedtree,
while a worker forked from the fat parent inherits a heap with free
space already in it, and the fragment text it supposedly sweeps is a
few hundred large no-scan strings, not the million small blocks the
estimate pictured. Its major collections do drop, from about 1010 to
924 across the 262 workers, but the user CPU rises by about as much
as the sys fell. The full-heap batch says the same thing more
cleanly: delete the 24 largest units' fragments, let 238 cache hits
fill the parent first, and those workers cost 10.81–10.87s forked
directly against 10.96–11.17s from a server, with the parent saving
about 0.1s of fork time across the 24.

So the honest accounting is that the fork source is worth about zero
net CPU on this machine, a steadier reading under load, and workers
whose largest heap is 174MiB instead of 333MiB. On a quiet machine
with real cores the parent's half second sits on the scheduling path
and the copy-on-write faults are still real, so the servers shouldn't
hurt there either, but that claim isn't measured and this document
doesn't make it.

## The GC setting that does pay

A worker lives for one unit and then exits, so most of what its major
GC collects is a Typedtree the exit was about to throw away anyway.
Letting the heap run looser — `space_overhead` 1000 against the
parent's 200 — cut the 24-unit batch from 152 major collections to
105 and took about 0.6s off its 11s of worker CPU in each of three
interleaved rounds. Across a whole cold frontend it's worth about a
second of worker CPU, which is most of the 1.5s the new shape saves
in total. The largest worker heap rises to 223MiB, still well under
what a direct fork started near. Going much further isn't free:
2000 put the largest heap at 495MiB, and an effectively unbounded
setting ran a worker out of memory at an 8.5GiB heap, which at least
proved the failure path kills the workers in flight and exits
cleanly. An explicit `OCAMLRUNPARAM` stays the user's word, and
`OCAML_SA_WORKER_SPACE_OVERHEAD` overrides the number for a machine
where memory is the tighter budget.

Under `OCAML_SA_TIMING` a worker now leaves its own CPU, major
collections and top heap beside the need file on the way out, and the
timing report sums them. The parent's `Sys.time` never saw a worker's
CPU, which is how this tax stayed out of every profile until someone
compared rusage; the next estimate shouldn't have to guess.

## What was verified

- ococ 0.1.24 whole: the full frontend with DCE writes the same
  149,644,840-byte `.sa` single typing wrote (sha256 `fe5fca7c…`),
  and all 262 `.cmi` files are byte-identical between the old shape,
  the new shape, jobs=1 and jobs=4, and two cold runs of the same
  shape. The pairing of units to servers varies across those runs,
  which is the stamp property that matters.
- All eight `test/projects` projects and the single-typing custom
  corpus — functors behind `.mli` files, a lone `.mli`, bundle
  widening through exit 3, shadowing, capitalised filenames,
  deprecated alerts, type errors, interface mismatch, cycles — give
  byte-identical `.sa` and `.cmi` files with the pool on and off,
  and the diagnostics match too.
- The incremental chain from single typing, rerun through the pool:
  a length-changing body edit recompiles one unit with the `.cmi`
  unchanged, including right after the bundle cache was cleared.
  Every step's `.sa` and `.cmi` hashes match the single-typing run's.
- The cacheless path (results back through a temp file), a type error
  with 30 other units in flight (refused cleanly, no processes left
  behind), and a hot ococ build, where spawning four servers costs
  less than the noise in a 1.5s CPU reading.
- `test/compile_perf.py` 41/0 and `test/unit_cache.py` 15/0. The full
  gate hasn't run on this branch.

`OCAML_SA_NO_WORKER_POOL=1` forks each worker from the parent again,
through the same task shape and the same worker code, so an A/B
compares the fork source and nothing else. The old driver without
`--cmi-dir` is untouched.

## Still on the table

DCE's summary workers fork from the same fat parent, and the account
put about 2.5s of tax there. Given what the unit workers turned out
to cost, that estimate probably bundles the summary read-back and
contention the same way, and it wants the same treatment: measure
with only the fork source changed before building anything. The
worker GC setting is the part more likely to transfer as-is, since a
summary worker is just as short-lived. `bin/dce.ml` wasn't touched
here because another line is rewriting its classifier.

The bundle worker still runs with the parent's GC settings, and the
parent still reads 170MB of fragments back from the unit cache on a
cold build. Both are small, and both are now visible in the timing
report rather than folded into a tax nobody had measured.
