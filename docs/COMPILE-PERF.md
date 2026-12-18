# Compile time: where it went, and the cuts that landed

A full ococ 0.1.24 (`ff080bf`, 262 .ml) compile took about five
minutes against lion's native build at about 110 seconds. This
section profiled first and cut second. The headline is not one hot
spot; it's three kinds of repeated work. The frontend type-checked
every user unit twice, the .cmi phase compiled 262 bytecode files
nobody reads in serial order, and the splitter ran a regex over
twelve million lines of assembly under Python's GIL, inside the
phase that was supposed to be parallel.

## How the numbers were taken, and why CPU sits beside wall

The development cell shares about 1.5 CPUs across every agent, and
the 0.1.15 gate was running in the main tree throughout this work.
Wall clock here therefore measures the neighbours as much as the
compiler: the same frontend ran in 186s of wall for 93s of CPU, and
backend processes showed 20-30% CPU each while four of them ran.
Every reading below gives CPU, which is stable, and wall where the
comparison was taken back to back. On a quiet four-core machine the
parallel phases should land much closer to their CPU divided by
four; we didn't have one to prove it on, so this document doesn't
claim it.

`OCAML_SA_TIMING=1` now prints every phase. The frontend reports
CPU per phase from `Sys.time`, `scripts/project_cmi.py` reports its
graph and cache, and the splitter's stats line gained the assembly
finishing time it used to hide.

## The profile

Cold ococ 0.1.24, before any cut:

| phase | CPU | notes |
|---|---|---|
| .cmi, serial `ocamlc -c` | 31.5s | includes lambda and bytecode for .cmo files with no consumer |
| frontend: user pass 1 (scan only) | 20.7s | thrown away after scanning for references |
| frontend: user pass 2 | 21.7s | parse 2.9, initial env 0.8, type 17.6 |
| frontend: stdlib, libraries, runtime | 1.5s | 33 + 6 + 1 units |
| frontend: code generation | 17.4s | serial, global counters |
| frontend: DCE | 30.4s | 5.80M lines in, 5.05M out |
| splitter: parse and partition | ~11s | 18.0s of wall in the old manifest |
| backend + `as`, 4 jobs | most of ~190s | 422s of summed wall in the old manifest |
| splitter: assembly guards | 42s | `check_local_refs` alone, serial under the GIL |

The old manifest is the tell. Backend and `as` summed to 422s of
work on four jobs, the biggest chunk was six seconds, and the wall
was 171s. A straggler can't explain that gap; untimed serial work
inside the workers can, and it did.

## The cuts

**One type-check per user unit.** Stock .cmi files record every
interface their typing loaded, which is a superset of what the
value-level scan finds. The driver reads the imports (0.08s), checks
that vendored closure first, checks the user units once, and then
runs the exact scan anyway. Units the scan doesn't need are dropped
and the rest go back into the scan's order, so the .sa came out
byte-identical to the two-pass driver's. If the scan ever finds
something the imports missed, the driver says so and falls back to
the exact set plus a second pass. A lone file has no .cmi and keeps
the two passes. This was the biggest single cut: frontend CPU
93.0s to 67.7s.

**The .cmi phase schedules by graph and caches by content.**
`scripts/project_cmi.py` keeps `ocamldep -sort` as the authority on
order and cycles, then runs a ready queue over `ocamldep -modules`
(graph depth 26 for ococ, so there's plenty of width). Implementations
stop after typing, since the .cmo had no consumer; all 262 .cmi
files came out byte-identical to the serial full compile. Each
unit's cache key is its source plus its dependencies' .cmi digests,
which is what gives early cutoff: a comment-only edit to Json, which
146 units depend on, recompiled exactly one file in 0.39s, while a
new exported value correctly reached 191. The dependency graph is
cached per file too, because a full `ocamldep` pair cost about 5s of
CPU, more than every hit it guarded; a changed file re-runs ocamldep
for itself alone. Cold, the phase went from 68.9s of contended wall
to 29.9s; warm it's 0.3-0.7s.

**DCE stopped allocating per question.** `starts_with` built a
substring on every call, every definition was tokenized twice, and
three walks over each function re-parsed every line's shape. The
pass now compares in place and shares one parse per line. DCE alone
over the ococ .sa went from 27.6s of CPU to about 23.3s, output
identical. GC tuning was tried and dropped: a 32M minor heap bought
under two seconds for 200MiB on a process that already peaks near
3GiB.

**The splitter's guards read only lines that can fail them.** Only a
line spelling `.L` can reference a local label, and only a line with
a quote can hide one in string data. Strip plus check over all 326
assembly files went from 52.2s to 11.3s. The SA parse no longer
regexes every line, references don't join each function into one
string, and chunks schedule longest first instead of saving Cli and
Tui_app for the tail. Split itself went from 15.3s to 9.8s of wall
in the profile harness.

**Two cache layers with honest scopes.** The whole-program frontend
is cached on everything it reads: binary, flags, environment
switches, sources, .cmi files, and the vendored stdlib and library
sources it reads off disk. The splitter cuts off on the .sa digest,
so a comment-only edit, whose .sa doesn't move, never touches the
backend. A warm full ococ rebuild is 1.9s of wall. A real edit to
`main.ml` reran the frontend and then found 326 of 327 objects
cached, because the chunk cache that already existed does its job
once the counters upstream of the edit haven't moved.

## What didn't land, and what blocks it

Module-level frontend parallelism and per-unit frontend caching are
the same wall, and the wall is naming. Identifier stamps are
process-global and the driver already has a comment about a functor
parameter that stopped resolving when a vendored unit was checked
out of order, so Typedtrees from separate processes would carry
colliding stamps. Code generation allocates global slots, function
names and consts from shared counters, which is why an edit
renumbers downstream units and why the chunk cache misses there.
`bin/dce.ml`'s fragment type was shaped for per-unit work on
purpose; the work itself is unit-scoped names and slot assignment at
link time, and it deserves its own section rather than a cache that
pretends the renumbering away. The prize is real but bounded: user
type-checking is about 19s of CPU and code generation about 16s,
while DCE's 25s and the backend stay whole-program and per-chunk
respectively.

Frontend-direct unit emission would save the splitter's re-parse,
about 8s of CPU, at the cost of a second implementation of the
partition and its guards in OCaml. After the guard fix that trade
looks poor; the cheaper version, if it's ever wanted, is DCE handing
its kept items to the splitter in a form Python doesn't have to
re-lex.

The backend phase is now the bulk of a cold build, about 189s of CPU
for 327 chunks, split between bear's `build-asm` and `as`. Fixed
cost per chunk is small (a 23-line chunk costs about 0.06s of CPU),
so bigger budgets aren't an obvious win, and the prelude that every
chunk carries is bear's object-mode work, already on that line.

## Cold, warm, and edited, as measured

All on the shared cell with the gate running, so wall is pessimistic
and CPU is the number to compare:

| build | wall | CPU |
|---|---|---|
| cold, after cuts | 313s | 279s |
| warm, nothing moved | 1.9s | 1.2s |
| comment-only edit to Json | 97s | 67s |
| one-line edit to main.ml | 130s | 76s |

The cold CPU before the cuts was roughly 31.5 + 93 + 230, where the
last figure is the backend phase with the 42s guard and the slower
split put back. The frontend and .cmi phases together went from
about 125s of CPU to about 91s, and they were the serial part; the
rest already runs four wide and will show its real wall on a machine
that isn't shared.

## Correctness

The .sa from the one-pass frontend is byte-identical to the two-pass
one on full ococ, all 262 .cmi files are byte-identical to the serial
compile, and the snapshot pair didn't move. `test/compile_perf.py`
covers the ways a cache can lie, including an edit after a cache hit
rewriting the cached .sa through the hard link, which the driver now
unlinks first. Projects, cycle diagnostic, DCE cases and seplink all
pass; the full gate belongs to the merge. Evidence is in
`komodo-evidence/compile-perf/`.

## Locations out of the .cmi, and one backend invocation

The unit cache made the next wall easy to see. Editing a string in
json.ml by one comma -- a body edit, no interface anywhere near it
-- recompiled 191 downstream .cmi files for about 53s of ocamlc
work, while the frontend's unit cache and the backend's chunk
cache both hit. A .cmi records the absolute source offset of
every interface item, json.ml has no .mli, and a length-changing
edit shifts every offset after it, so the digest the downstream
keys are built on moved for a reason that has nothing to do with
the interface.

The obvious fix, stripping locations out of the cache key, turns
out to be wrong on its own. A downstream .cmi records the stock
CRC of the interface it was compiled against, so leaving it stale
while Json's .cmi moves makes any unit importing both fail with
"inconsistent assumptions over interface Json". We checked that
on a three-unit case before choosing. Stock already ships the
right switch: `-no-keep-locs` never writes the locations, the
.cmi comes out byte-identical under a body edit of any length,
and the CRCs stay true. A real interface change still moves the
digest, including the breaking kind, which the test checks by
name. The price is one diagnostic nicety: a signature mismatch
names the value and both types, and no longer prints where the
actual declaration sits. Errors in the unit being compiled keep
their exact positions.

The backend half is bear's chain, taken as a pin rather than
reimplemented. f8a20a0 brings batch build-asm with a content
cache (9449e68), the hash name sets, template data, flattener
fast paths, leaf inlining, and direct .o U1 (25bb4f0), which is
a parser and shape classification behind SA_OBJ_STATS --
observation only, and only in --object mode, so there's nothing
to switch on yet and the splitter says so. What the splitter does
now is hand every stale chunk to one batch invocation, longest
first, and let bear's fork pool schedule it. Our .o stamp still
catches the common rebuild before the backend runs at all; the
backend cache catches what the stamp can't see, which is a chunk
returning to an earlier text after a revert, and a deleted units
directory whose project build directory kept its cache. Both
cases are in test/compile_perf.py, because they're the two that
have to hit. Single files go through the same cache.

One part of the chain isn't on. The first gate run at this pin
turned `x mod 2 = 1` always false in three corpus cases, and the
cause is the strength reduction for a signed remainder by a power
of two (6f6596c): srem 3, 2 comes out as a sign-bit extraction
and answers -1. Constant propagation is what folds our register
divisors into the immediates that reach it, our own SA never
spells that immediate, and sdiv by a power of two measured
correct, so compile.sh sets SA_NO_CONSTPROP=1 until bear's fix
lands. The minimal SA case went to bear with the shape table. The
readings below are the shipped configuration, re-measured after
the switch, because the first round's binary was miscompiled and
its timings weren't worth keeping.

ococ 0.1.24 (ff080bf), --separate, four jobs, load about 0.6-1.4
on the shared cell, compile plus --version/--help only:

| build | wall | CPU | before |
|---|---|---|---|
| cold | 149.4s | 191.6s | 210.8 / 210.4 |
| hot, nothing moved | 0.7s | 0.7s | 1.7 |
| main.ml, one real line | 34.5s | 28.1s | 39.3 / 26.9 |
| json.ml, length-changing body edit | 30.4s | 28.1s | 90.8 / 68.0 |

Cold backend work fell from 317.5s to 98.0s (326 files, 56.2s of
batch wall); `as` at 77.2s of work and assembly finishing at
23.2s are what's left in that phase, and bear's .o encoder is
aimed at the first of those. Incremental builds are now mostly
whole-program DCE, about 18s of CPU either way, which is the
incremental-DCE section's target and not this one's. The cold
.sa is byte-identical to the previous round's once the evidence
directory name is normalised out of the embedded paths, so the
frontend didn't move; binary differences all come from the
backend pin. A separate profile round, kept out of the timings,
gives bear the join counters on real chunks: 92,235 joins,
62,833 fast, 1,495,798 merge rows, 27,883 changed, join itself
0.4s of a 25.0s verify-body. Evidence is in
komodo-evidence/ococ-compile-0.1.21/.
