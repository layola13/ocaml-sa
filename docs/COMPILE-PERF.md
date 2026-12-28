# Compile time: where it went, and the cuts that landed

> Status (2026-12-28): dated readings from the compile-time
> campaign as each cut landed, not the current surface. The
> headline below (ococ 0.1.24, a full compile at about five
> minutes) was true when written and is kept as the ledger;
> the current surface is README's feature section, and current
> compile readings are reported with each release, not here.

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

## No whole .sa when the splitter is its only reader

Incremental DCE left an edit build at about 16s of wall, and the
breakdown was no longer elimination: the frontend and its hashing
were about 11s of that wall, `ld` another two to three. Profiling
the hashes found the same 150MB being paid for four times. DCE
hashed the whole output to fill the split index's header, the
frontend wrote the file, the splitter read it back and hashed it
again to check the index, and only then did the chunk hashes --
the ones a cache actually needs -- run. Behind those, the frontend
cache key re-hashed all 262 sources and 262 .cmi files that the
.cmi phase had just hashed, DCE re-hashed every unchanged unit's
text to key its summaries, and the driver re-read a popular .cmi
once per dependent.

Separate project builds now stream. The frontend writes DCE's
index and the SA to stdout (`--split-stream`, one length header,
index first), compile.sh pipes it into the splitter, and no whole
.sa is written at all. The index header's digest field is `-`
streamed, because there is no file to be stale against; the size
is the check that remains, and a truncated stream stops the build.
The build's identity for the ld cutoff is the chunk digests in
link order, so a comment-only edit streams the same chunks and
skips the backend and `ld` with the same confidence the .sa digest
gave. The hot cutoff is the frontend key plus the splitter's stamp
-- backend, budgets, constprop -- checked before the frontend
runs, which is what replaces the whole-program cache file on this
path. `OCAML_SA_KEEP_SA=1` keeps the old shape, whole .sa and index
beside the binary, for bisection and for handing bear a file; the
single-file and non-separate paths never changed.

The link's hashes slimmed with it. A unit fragment carries its
four sections' digests out of the unit cache, computed in the
worker that generated it, so DCE keys summaries without re-hashing
unchanged text. The .cmi phase hands its source and .cmi digests
to the frontend key instead of the key re-hashing 15MB in Python.
The driver's file digests and consulted-table digests are
memoised for the run. The splitter parses the index as bytes with
field-level decoding, which took its split phase from about 2s to
about 1.3s on an edit. One correctness rider: chunk stamps now
carry `SA_NO_CONSTPROP`, so the day bear's srem fix lands and
compile.sh drops the variable, stamps miss and objects rebuild
instead of the constprop-off ones quietly outliving the workaround.
The price is one finish+`as` rebuild on upgrade, with bear's batch
cache serving the .s.

The interface bear's object mode consumes is unchanged where it
matters: the index is still item-shaped and versioned, chunking is
still the splitter's policy, and a chunk's cache key is still its
own text. What changed is only how the index and the bytes arrive.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, load about
1.6-3.6 on the shared cell, compile plus --version/--help only:

| build | wall | CPU | v0.1.22 wall / CPU |
|---|---|---|---|
| cold | 151.2s | 189.3s | 141.9 / 183.4 |
| hot, nothing moved | 1.46s | 0.41s | 1.9 / 1.0 |
| main.ml, one real line | 19.4s | 7.19s | 16.1 / 8.0 |
| json.ml, length-changing body edit | 16.6s | 7.36s | 16.9 / 8.4 |

Cold wall and CPU both read higher this round, and so did the
load; the backend segment's summed work inflates with neighbours,
while the frontend (DCE 3.10s CPU on the main edit, from 3.72;
frontend total 3.76, from 4.66) and the split both fell.
Incremental CPU fell on all three. A second incremental round
after the index-parse slimming, load about 3.4, read hot
1.35/0.38, main 14.0/7.81, json 6.62/6.87, with split at about
1.3s; `ld` reading 0.36s there against 2.3-4.2s in the first
round is page cache, not a cut, and is not claimed as one. The
326 chunk files after the json edit are byte-identical to
v0.1.22's once the evidence path is normalised out. What is left
in an edit is DCE itself at about 3.1-3.3s of CPU -- summary
reads plus emitting 150MB into the pipe -- then the split, then
`ld`. Cold is still bear's segment: `as` at about 85s of work is
direct .o U2's target, assembly finishing behind it. Evidence is
in komodo-evidence/ococ-compile-0.1.23/.

## Emit was a hash lookup per line, and the index arrived first

The streamed build left three incremental costs standing: DCE at
about 3.1-3.3s of CPU, the split at about 1.3s, and `ld`. Profiling
each before cutting any of them paid off in the first one.
`OCAML_SA_DCE_TIMING=1` on a one-line edit split DCE into summary
reads (0.9-1.3s), the worklist (about 0.6s), emit (1.1-1.5s) and
the index tail (0.2-0.4s). Emit was the surprise: the loop asked a
hash table, with a fresh tuple key, whether each of five million
kept lines was the one rewrite an emptied init chunk leaves behind,
and then the index builder walked every kept line a second time to
collect its calls and amps, hashing each name into a stamp table.
The summary reads were the honest cost they looked like: 2,392
files, 107MB, of which open-plus-read is 0.06s and the rest is
Marshal allocating the objects. The split's 1.3s was load_index
(0.65-0.82s building 77k items with a set per function), partition
(0.22s), and joining, hashing and newline-counting 150MB of chunk
text (0.33s) to learn that 325 of 326 chunks were already built.

The cuts, in the order the profile ranked them:

**Emit asks once per function, and collects the index as it goes.**
Which functions contain a rewrite -- main and its segments -- is a
boolean array now, and the per-line question is an array read. The
calls and amps the index needs are collected in the emit loop
itself, deduplicated by stamps indexed on the fragment's reference
ids. Those ids are the other half: a summary now carries each
fragment's distinct @/& names once (`p_ref_names`) and occurrences
as indexes into it, resolved against the program's tables once per
build, where the worklist and the index used to hash a string per
occurrence. The output buffer is sized for the program instead of
half of it, and it leaves as a buffer: copying 150MB into a string
so a pipe could read it was the index tail. Emit fell from
1.1-1.5s to 0.41-0.61s of CPU, the index tail to 0.03-0.07s, and
DCE on an edit to 1.95-2.77s. Summary shape changed, so the summary
version moved to `dce-summary-2` and the first build after upgrade
recomputes summaries in the workers, once.

**The splitter reads the index while the SA is still in the pipe.**
The stream already sent the index first; the splitter read all
160MB before looking at it. It now reads the header and index,
starts a drain thread copying the SA into a preallocated buffer,
and parses and partitions during the transfer -- neither needs the
SA's bytes, only its promised length, which the drain checks
before a byte is trusted. Inside that, calls and amps are lists
(DCE already deduplicated them; 77k sets were built to be iterated
once), the partition filters amps onto the item instead of a
parallel refs table, and a chunk's text is hashed and, when stale,
written piece by piece from slices of the SA, so an unchanged chunk
costs a hash and no join. Index version 2 adds each item's emitted
line count as an eleventh field, which makes a chunk's .sa lines
arithmetic instead of a newline scan; version 1 indexes still read,
with the scan as fallback. The format stays item-shaped and
versioned for bear's object mode; the only new field is the count.

**`ld.lld` when it is there.** It links the 326 objects in about
0.15s against GNU ld's 0.4s warm, for about a megabyte of binary
(67,444,072 against 66,559,776 bytes on the big target).
`OCAML_SA_LD` overrides, including back to plain `ld`, and the
build stamp carries the linker -- in the splitter and in
`frontend_cache.py`'s hot cutoff, spelled the same way -- so
switching relinks instead of serving the other linker's binary.
One cold-cache link in the readings below took 2.08s under lld;
that is page cache, not the linker, and is not claimed either way.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, load about
1.4-1.8 on the shared cell, compile plus --version/--help only.
The main edit is a live line (`space_overhead` 80 to 81) and the
json edit lengthens a string in a function body; the two accumulate:

| build | wall | CPU | v0.1.23 wall / CPU |
|---|---|---|---|
| cold | 144.4s | 186.7s | 151.2 / 189.3 |
| hot, nothing moved | 1.05s | 0.40s | 1.35 / 0.38 |
| main.ml, one real line | 13.5s | 5.24s | 14.0 / 7.81 |
| json.ml, length-changing body edit | 12.9s | 6.37s | 6.62 / 6.87 |

The v0.1.23 incremental round ran at load about 3.4, so CPU is the
comparison: main 7.81 to 5.24, json 6.87 to 6.37, with DCE at
1.95s and 2.77s against about 3.1-3.3 before. Cold is still bear's
segment: `as` at about 90s of work is direct .o U2's target,
assembly finishing (33.3s) behind it, and the backend batch at
96.0s of work. What is left in an edit is the summary reads
(0.87-1.42s of CPU for 107MB of Marshal), the worklist, and the
split's index parse -- the next cuts there are slimmer summaries
or a partition the frontend hands over, both bigger than this
section. The 326 chunk files after the json edit are byte-identical
to the ones cut from a kept .sa through the file path and the
version 2 index. Evidence is in
komodo-evidence/ococ-compile-0.1.24-final/.

## Summaries pack, schedulers stop rescanning

The previous section left the summary reads as the target: 2,392
files, 107MB, of which open-plus-read is 0.06s and the rest was
Marshal allocating the objects, 0.87-1.42s of CPU on an edit.
Profiling said the allocation was the shape, not the volume: the
summaries' big integer tables -- line offsets, reference starts,
operands, register edges -- were int arrays, which marshal element
by element and land in the heap at eight bytes an entry plus a
header per array, about 400MB of heap for the big target's
summaries alone. Those tables now pack four bytes to an entry in a
bytes. A bytes marshals as one block copy and reads back at four
bytes an entry; the decode is four byte loads and shifts with no
allocation, which the worklist pays per access and still comes out
ahead. Carry offsets are spelled with their sign, so three of the
tables pack signed, and a value that does not fit 32 bits stops
the build by name rather than truncating -- a fragment past two
gigabytes is a shape this pass has not audited. The summary
version moved to `dce-summary-3`. Summary reads (parse plus
classify) fell from about 1.30s of CPU to about 0.37, and DCE on
an edit from 2.74s to 1.43-1.75. The worklist slimmed with it:
each function's classification and parse summary ride on the
record the worklist already holds instead of being re-derived
through two array indexes and an `Option.get` per instruction,
the activate scan lets pure, shadow and fresh lines -- most of a
generated function -- fall through before asking its five
questions, and emit spells index lines into the buffer by hand
instead of a Printf and two list concats per item. Worklist reads
about 0.53s, emit about 0.41.

Both schedulers stopped rescanning. The .cmi phase rebuilt its
ready list from all 262 files on every completion, with a set
difference per file -- 262 squared set constructions of serial
Python in front of a parallel phase, and on a hot build, where
every file is a cache hit, most of the phase. It is an adjacency
walk with a heap now, and a hit is answered inline: a key, a
stat and a digest of a small file, not a thread-pool round trip
to learn it hit. The hot .cmi phase fell from 0.72s of wall to
0.08, and the hot build from 1.26s to 0.32. The frontend's unit
scheduler took the same shape, and two of its habits went with
it: cache hits no longer queue behind compiles for a worker slot
(the old sweep checked the slot count before asking the cache),
and name and table lookups are hash tables where building the
specs used to walk the 262-name list once per dependency edge
and checking a hit walked the table list once per consulted
table. Workers also write the unit cache themselves and the
parent reads the entry back; the old shape marshalled each
fragment to a temp file in the worker, read it in the parent,
and marshalled it again into the cache, so a cold build paid two
serialisations of every unit's text in the parent. A cache
directory that will not take the write costs a recompute in the
parent, not the build. The parent's user-units CPU on an edit
fell from 0.78s to about 0.30-0.41.

In the splitter, `load_index` was decoding fields nobody reads:
52k of the index's 77k items are consts, and a const is only ever
asked for its head text and its vtable target, but the parse
decoded five integers and two name lists per const anyway. Consts
and externs now decode only the head span and the vtable; the
fields stay spelled in the index -- the format is item-shaped for
bear's object mode and that did not move -- they are just not
decoded here. `load_index` alone went from about 0.45s of CPU to
about 0.27, and reads 0.31-0.39s of wall in the build, overlapped
with the SA transfer as before. The partition's and manifest's
per-name regexes became hand-checked name shapes, chunk pieces
sort as (order, name) tuples instead of calling a key function
per name, and `OCAML_SA_SPLIT_TIMING=1` now splits the split the
way `OCAML_SA_DCE_TIMING` splits DCE: load_index, partition,
drain-wait, chunks. The chunks phase, about 0.5s on an edit, is
chunk pieces plus a sha256 over 150MB; giving the index a
per-item kept-set digest so chunk identity never hashes the text
is the obvious next cut and a dangerous one -- an identity that
misses an input serves a stale object silently -- so it gets its
own section with its own corpus, not a ride-along here.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing. Bear's new head
was not checked out, built or tested this round; the pin stays
f8a20a0 with `SA_NO_CONSTPROP=1`. The main edit is a live line
(`space_overhead` 80 to 81, then 81 to 82) and the json edit
lengthens a string in a function body, twice; the edits
accumulate:

| build | wall | CPU | v0.1.24 wall / CPU |
|---|---|---|---|
| cold | 136.3s | 185.5s | 144.4 / 186.7 |
| hot, nothing moved | 0.32s | 0.30s | 1.05 / 0.40 |
| main.ml, one real line | 12.5 / 10.8s | 5.05 / 4.29s | 13.5 / 5.24 |
| json.ml, length-changing body edit | 11.5 / 10.2s | 5.71 / 4.94s | 12.9 / 6.37 |

Load ran about 0.6-1.6 across the incremental rounds and `ld`
page cache took 1-2s of their wall, so CPU is the comparison; a
low-load profile round read the json edit at 4.05s wall / 4.31
CPU with DCE at 1.43. Cold is still bear's segment: `as` at about
84s of work and assembly finishing at 33.6 behind the backend
batch's 89.9. The 326 chunk files after the json edit are
byte-identical to the ones cut from a kept .sa through the file
path. Evidence is in komodo-evidence/ococ-compile-0.1.25/.

## Chunk identity from kept digests, not from the text

The previous section left the splitter's chunks phase as the target:
about 0.5s on an edit, `chunk_pieces` plus a sha256 over 150MB, paid
to learn that 325 of 326 chunks were already built. It also left the
warning that makes this its own section: an identity composed from
digests that misses an input serves a stale object silently. So the
inputs were enumerated before any code moved. A chunk's object is
determined by its name (spelled in the header comment), the
preamble, the extern heads it declares (all of them, for the
runtime), the foreign declarations, the const heads it carries, each
function's emitted span in order, the backend, every environment
variable that steers backend emission, and the splitter's own
assembly and finishing shape. A function's emitted span is
determined by its original span in its fragment, which body lines
DCE kept, the resolved text of its slot lines (the offset is the
linked program's, and a unit growing past its slot region moves its
referrers without moving their fragments), a rewritten init call
and which line it was, and the trivia inherited from the previous
fragment's tail, which is not in the span at all.

Index version 3 carries that composition per function: the original
span's digest, computed where the parse summary is -- in a worker,
on the build that generates the unit, carried in the summary
(`dce-summary-4`) -- the kept bitmap's digest, and the extras
emission collected, nested-digest style so emit does not copy five
megabytes of bitmaps through a scratch buffer on a heap already
carrying the summaries. Consts and externs spell `-`: the splitter
places only their head line and hashes that where it stands, which
is also what keeps a foreign function's body from moving the chunks
that only declare it. The chunk identity is a count-framed line list
-- identity version, stamp inputs, name, preamble, extern heads,
foreign declarations as placed, const heads, kept digests -- hashed
once. A hit builds no pieces; a stale chunk builds them to write,
exactly as before, and the sets both paths use come from one
function so they cannot disagree about what a chunk carries. A
version 1 or 2 index, or the text path, has no kept digests and
keeps the old identity, a hash over the chunk text; a malformed
version 3 digest refuses the whole index for the text rather than
naming chunks with a digest nobody composed. The index grew from
10.71MB to 11.65MB on the big target.

The stamp inputs widened with it, because they were the other half
of the same audit. The backend is named by stat identity -- device,
inode, size, nanosecond mtime -- so a backend replaced at the same
size and timestamp still misses, where size-plus-seconds could not
tell them apart. Every `SA_*` variable is in, not the known ones:
bear adds emission switches per segment, and enumerating them here
would silently keep the other setting's objects the day a new one
appears; `SA_NO_CONSTPROP` rides along, which is what retires the
constprop-off objects when compile.sh drops it. The hot cutoff in
`frontend_cache.py` spells the same tail. A deleted chunk `.sa`
beside a live stamp no longer hits. The price is one upgrade build
of finish+`as` over every chunk, with bear's batch cache serving
the `.s`, the same price the constprop stamp charged. The one
inexactness is conservative and pinned by a test: a dead line
moving inside a kept function moves its original digest and
rebuilds the chunk, where hashing the emitted text would have hit.
A wholly dead item is in no kept digest and costs nothing.

`test/chunk_identity.py` is the corpus, 39 cases walking the inputs:
body and dead-line edits, a dropped and restored reference moving
the kept set in an untouched unit, a slot region moving under a
referrer, a string const, an `SA_*` toggle the backend does not
know, a backend replaced at the same size and mtime, a deleted
chunk file, a tampered stamp, a deleted object, budgets, the linker
(which must not move chunk identity), version 2 falling back to the
text hash with identical chunks, a malformed digest refusing the
index, synthetic fragments against `bin/dce.ml` for the three
extras no OCaml source can isolate (inherited trivia, a resolved
slot offset, a rewritten init call), and identity against pieces on
a real program -- same sets, same line counts, a foreign body
moving only its owner's chunk.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing. Bear's new head
content triggered an execution-risk check and was not checked out,
built or tested; the pin stays f8a20a0 with `SA_NO_CONSTPROP=1`,
pending the user's explicit go-ahead. The chunks phase is the
reading this section claims: 0.49-0.76s of wall on an edit in
v0.1.25, 0.17-0.22s here, across the main and json edits below.
Emit, which now composes the digests, read 0.44-0.71s of CPU across
rounds against 0.41 in v0.1.25's profile round; the shared cell's
CPU accounting moves that much between rounds, so the net is
claimed at the phase level, not the build level.

| build | wall | CPU | v0.1.25 wall / CPU |
|---|---|---|---|
| cold | 151.7s | 188.9s | 136.3 / 185.5 |
| hot, nothing moved | 0.28s | 0.27s | 0.32 / 0.30 |
| main.ml, one real line | 11.59s | 5.78s | 10.8 / 4.29 |
| json.ml, length-changing body edit | 4.82 / 4.43s | 5.14 / 4.73s | 10.2 / 4.94 |

Load ran about 1.5-1.7 on the cold build against 0.78 for
v0.1.25's, and `ld` page cache moved the incremental wall the other
way, so neither cold nor incremental wall is claimed; CPU is the
comparison and it is in the same band within the cell's noise, with the
chunks phase cut underneath it. Cold is still bear's segment:
backend batch 91.2s of work, `as` 83.3, finish 30.2, split 1.70 of
which chunks 0.70 -- every chunk stale, pieces written as before.
The 326 chunk files after the edits are byte-identical to the ones
cut from a kept `.sa` through the file path and the version 3
index. Evidence is in komodo-evidence/ococ-compile-0.1.26/.
The gate ran 215 passed, 1 failed: the signals section's pty.real
30s timeout, which reran green alone (12 PASS), recorded as load
variance rather than claimed as a clean gate -- the same shape
v0.1.24's gate had. Chunk-identity 39, compile-perf 41, seplink 26,
unit-cache 12 and dce-cache 18 are green inside it, sweep
1344/1344, and both snapshots are byte-identical, because this
section changed how chunks are named, not what they contain.

## Summaries pack at the width their values need

The chunks phase was last section's target; this one profiled what
an edit still pays after it. On the v0.1.26 steady json edit the
frontend was 2.71s of CPU -- DCE 2.11 of it (parse summaries 0.29,
tables and edges 0.12, classify summaries 0.37, worklist 0.57,
emit 0.68), user-units 0.37 -- and the splitter's load_index,
partition and chunks read 0.49, 0.19 and 0.20s of wall. The
summary reads are the slice with a shape problem left: the packed
tables from the 0.1.25 section are four bytes an entry whatever
they hold, and most of them hold small numbers -- a function's
operand count, a register number, a slot index. Added up, the
2,392 summary files were 186MB, more than the .sa they describe,
read back through Marshal on every edit before the worklist
starts.

Each table now packs at its own width, one to four bytes, spelled
in its first byte and chosen by the largest value it actually
holds; signed tables choose by range and the decode sign-extends
from the width, and a value outside 32 bits still stops the build
by name. Line offsets in a large fragment still take three or
four bytes. The summary version moved to `dce-summary-5`, and the
binary digest was already in every key, so the upgrade price is
one frontend recompile and summary recompute with chunk stamps
hitting throughout -- the SA and the kept digests did not move,
325 of 326 chunks cached on the first build with the new binary.
Summaries are 89.9MB now. In profile rounds classify summaries
fell from 0.37-0.53s of CPU to 0.17-0.20 and parse summaries from
0.29-0.51 to about 0.26; the worklist and emit pay a width branch
per packed read and did not move outside noise (0.58 and 0.60).
The corpus gained the boundary cases: 320 helpers called from
main, a 400-deep let chain, 600 slots of data, cached against
uncached byte for byte, because a width decoded wrong truncates a
value the worklist then trusts.

Two smaller cuts ride along. The splitter's item names stay bytes
end to end, like the text already did: decoding 77k names and
every call/amp list to hash them back into dicts was part of
load_index, and the only readers that need str -- chunk file
names, the manifest, the assembler's glue -- decode the few
hundred names they spell. Offline on the big target's index,
load_index plus partition plus chunk identity went from 0.96s of
CPU to 0.91, min of rounds. And the frontend sets its GC for the
shape of an edit build -- 262 unit fragments and a few thousand
summaries landing in one heap, a few hundred megabytes of mostly
long-lived blocks -- a 16MB minor heap and space_overhead 200
where stock is 2MB and 120, unless OCAMLRUNPARAM says otherwise.
On the summaries alone that read 0.64s of CPU to 0.55, at about
20MB more heap; the forked unit workers inherit it. GC tuning was
tried and dropped in an earlier section, when the heap was
int-array summaries; the Marshal-reader shape is what changed.

One cut was tried and reverted, recorded so it is not retried on
the same evidence: a fully-kept function emitting as the runs
between its slot lines, references collected flat from the
summary. Emit read 0.60s of CPU before and 0.65-0.70 with it --
too few functions are kept whole for the bitmap scan to pay, and
emit's cost sits elsewhere (the index spelling, the kept digests,
the slot-line resolves, copying 150MB into the pipe buffer).

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing. Bear's new head
content triggered an execution-risk check and was not checked out,
built or tested; the pin stays f8a20a0 with `SA_NO_CONSTPROP=1`,
pending the user's explicit go-ahead. Load ran 4.5-6.7 across
these readings against 0.8-1.7 for v0.1.26's, and both wall and
the summed CPU inflate with the neighbours -- the backend batch's
own work read 124.9s cold against 91.2 last round -- so the build
level is reported as measured and not claimed; the phase and byte
readings above are the claim.

| build | wall | CPU | v0.1.26 wall / CPU |
|---|---|---|---|
| cold | 208.2s | 275.4s | 151.7 / 188.9 |
| hot, nothing moved | 0.43s | 0.42s | 0.28 / 0.27 |
| main.ml, one real line | 10.87 / 8.56s | 6.87 / 6.03s | 11.59 / 5.78 |
| json.ml, length-changing body edit | 10.51 / 7.04s | 6.71 / 6.24s | 4.82 / 5.14, 4.43 / 4.73 |

The 326 chunk files after the edits are byte-identical to the
ones cut from a kept .sa through the file path, the index is the
same 11.65MB, and the binary answers `--version`/`--help` with
rc=0. What is left in an edit is the worklist and emit at about
0.6s of CPU each, the summary reads at about 0.45 together, and
the splitter's index parse -- the next cuts there are a partition
the frontend hands over or summaries that are not Marshal at all,
both bigger than this section. Evidence is in
komodo-evidence/ococ-compile-0.1.27/.

## The frontend hands over the partition

Last section named two bigger cuts: a partition the frontend hands
over, or summaries that are not Marshal at all. Profiling a steady
json edit on v0.1.27 chose between them. The frontend was 3.19s of
CPU (DCE 2.15: parse summaries 0.42, classify 0.38, worklist 0.58,
emit 0.59) and the splitter's load_index, partition and chunks
were 0.42, 0.21 and 0.49s of wall, 1.43s of split in all; offline
on the big target's index, load_index plus partition plus chunk
identity were 0.55, 0.19 and 0.16s of CPU. The summary reads cap
at about 0.80s of CPU and taking them off Marshal means rewriting
every worklist access to a flat blob; the splitter's 0.9s of
Python is parsing 77k item lines to re-derive tables DCE already
holds, and it compresses to stamp comparisons. That was the cut.

Streamed, the index is now version 4: DCE partitions the program
after emit, rule for rule the splitter's partition (units own
their init chunks and what they reach through vtables, first unit
keeps a shared function and the note says so, orphans to
Ocaml_sa_shared, runtime is hand-written plus segments plus main,
size cuts parts), and spells it chunk-shaped and binary -- a
directory of 326 records, header sets and function spans into the
SA, one interned name blob, each chunk's content digest. 1.76MB
against version 3's 11.65MB of text. The splitter reads the
directory while the SA drains, compares stamps, and materialises
pieces only for a stale chunk; load_partition reads 0.04-0.07s of
wall and chunks 0.04-0.10, split about 0.46s in all. The budgets
the partition was cut under ride in the header
(OCAML_SA_UNIT_LINES/FUNCS, read by the frontend exactly as the
splitter reads them); a run asked for other budgets, a malformed
index, or a partition DCE cannot spell exactly -- duplicate name,
vtable naming no function, call to neither function nor extern --
refuses the index for the text path, where the Python partition
still decides, loudly in the stats. The file path keeps the
version 3 item index, and the two partitions are held to each
other by the chunk bytes and stamps, which must agree exactly.

Chunk identity became compositional to let the frontend precompose
it: the content lines past the stamp inputs (chunk name, preamble,
extern heads, foreign declarations, const heads, kept digests,
counts framing each section) are MD5'd -- the digest DCE already
composes kept identities from -- and the stamp inputs only the
splitter knows wrap that digest under sha256. Identity version
ocaml-sa-chunk-2; either path names a chunk identically, and the
upgrade price is one build of finish+`as` over every chunk with
bear's batch cache serving the `.s`. The frontend partition itself
runs on resolved integer ids end to end -- emit collects calls and
const references as ids, chunk sets are stamp arrays -- because a
first version that hashed names the way Python does cost 0.77s of
CPU and handed most of the win back; on ids it reads 0.35-0.39
(tables 0.11-0.15, owner walk 0.03, sets and digests 0.18-0.19,
encode 0.02-0.04), and emit no longer spells 11MB of decimal.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing. Bear's new head
content triggered an execution-risk check and was not checked out,
built or tested; the pin stays f8a20a0 with `SA_NO_CONSTPROP=1`,
pending the user's explicit go-ahead. Load ran about 1.4-3.3
across these readings, so wall is reported as measured with its
load and the phase readings above are the claim; cold is still
bear's segment (backend batch 122.0s of work, `as` 116.0, finish
44.6, all inflated with the neighbours).

| build | wall | CPU | v0.1.27 wall / CPU |
|---|---|---|---|
| cold | 205.7s | 273.3s | 208.2 / 275.4 (load 4.5-6.7) |
| hot, nothing moved | 0.37s | 0.36s | 0.43 / 0.42 |
| main.ml, one real line | 12.21 / 4.58s | 6.08 / 4.92s | 10.87 / 8.56, 6.87 / 6.03 |
| json.ml, length-changing body edit | 6.02 / 4.82s | 5.37 / 5.24s | 10.51 / 7.04, 6.71 / 6.24 |

After the edits, a kept-.sa build through the file path and
version 3 index cuts 326 chunk `.sa` files and stamps
byte-identical to the streamed partition build (652 files, 0
diff), manifest records and notes agree, and the binary answers
`--version`/`--help` with rc=0. What is left in an edit is the
worklist and emit at about 0.6s of CPU each, the summary reads at
about 0.6 together, user-units about 0.6, and now the frontend
partition at about 0.37 -- the summary format is the next big
shape, and it is still bigger than one section. Evidence is in
komodo-evidence/ococ-compile-0.1.28/.

## Summaries off the channel, and out of the small-block graph

The next named shape was summaries that are not Marshal at all.
Profiling said to cut it differently. A steady edit reads 2394
summary files, 1197 parse and 1197 classify, 89.9MB. Reading those
files raw is about 0.09-0.13s of CPU and Marshal's decode of the
bytes about 0.08; what an edit actually paid was
`Marshal.from_channel` over a fresh `open_in_bin` a file, 0.28s of
CPU in isolation and 0.5-0.86 for the parse and classify phases
together in situ, where the heap already carries the unit
fragments. A hand-written decoder building the same graph in
OCaml cannot beat the C decoder's 0.08; the cost is the channel
path and the graph itself, some 0.9M small blocks -- 120k
(kind, name) head-reference tuples, 89k parameter strings and
their cons cells, 30k bounce options, 30k return-register
options, eight packed-table bytes blocks a classification and
three a function parse, a digest string and a vtable option a
function or const -- allocated on every edit and scanned by the
collector through the worklist and emit that follow.

So the summary shape changed (dce-summary-6) where the blocks
were, and the read path changed with it. Parameter names and the
bounce register are not stored: they are spelled in the head
line, `bounce_of` re-derives them where classification asks, and
the carry chain reads the second parameter off the head line the
same way; a return register is stored for segments only, the
only functions anyone asks. A classification's eight tables and
a function parse's three travel concatenated in one blob each,
offsets in the record, read where they sit. Head references are
packed at fragment level as ref-name index and kind, function
digests sit 32 hex chars each in one fragment blob, and a const's
vtable target is the ref-name index it already was in the
fragment's interned names. The file is read whole with Unix into
a buffer the fetch reuses and decoded from the bytes, with the
header's own length checked against the file's size first: the
reused buffer still holds the previous summary past a torn
file's end, and without the check a truncated summary decodes
into a neighbour's facts -- the dce-cache corpus now tears
summaries and holds the build to the uncached output byte for
byte, which is how that was caught. Summaries are 86.9MB now;
in isolation the read is 0.16s of CPU against 0.22 for the old
files through the same path and 0.28 through the channel. The
full flat access layer -- summaries as one blob the worklist
reads by offset, no records at all -- is still the bigger shape
behind this: what is left of the read is the 0.08 decode, the
records that remain, and the payload itself, and that rewrite
touches every worklist and emit access for it.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing. Bear's new head
content triggered an execution-risk check and was not checked out,
built or tested; the pin stays f8a20a0 with `SA_NO_CONSTPROP=1`,
pending the user's explicit go-ahead. Load ran about 1.6-2.8
across these readings and every phase's CPU inflated with the
neighbours -- worklist and emit read 0.83-0.99 and 0.80-0.90
against 0.58 and 0.60 last round, on code this section did not
touch -- so wall is reported as measured with its load and the
summary phases and the isolated read above are the claim: parse
plus classify summaries read 0.39s of CPU in the best edit round
(0.19 + 0.19) against 0.50-0.80 in v0.1.28's rounds and 0.86 in
this round's own baseline at load 0.6.

| build | wall | CPU | v0.1.28 wall / CPU |
|---|---|---|---|
| cold | 298.8s | 401.0s | 205.7 / 273.3 (load 1.4-3.3) |
| hot, nothing moved | 0.53s | 0.52s | 0.37 / 0.36 |
| main.ml, one real line | 12.88 / 5.72s | 6.96 / 6.06s | 12.21 / 4.58, 6.08 / 4.92 |
| json.ml, length-changing body edit | 7.31 / 6.26s | 6.47 / 6.48s | 6.02 / 4.82, 5.37 / 5.24 |

Cold is still bear's segment and this round's cold ran under a
load that rose to 5.75, so it is reported and not claimed either
way. After the edits, a kept-.sa build through the file path and
version 3 index cuts 326 chunk `.sa` files and stamps
byte-identical to the streamed partition build (652 files, 0
diff), manifest records agree apart from `asm_lines` being None
on cached chunks, notes agree, and the binary answers
`--version`/`--help` with rc=0. What is left in an edit is the
worklist and emit at about 0.6s of CPU each on a quiet round, the
summary reads at about 0.4 together, user-units about 0.6, and
the frontend partition at about 0.37 -- the flat summary access
layer is the next big shape, and it is still bigger than one
section. Evidence is in komodo-evidence/ococ-compile-0.1.29/.

## Worklist, emit and user-units, profiled and cut

The three phases the last section left at about 0.6s of CPU each
were profiled before they were cut. Census on a steady json edit
(v0.1.29, load about 0.7-1.3; worklist 0.46-0.50s of CPU, emit
0.35-0.58, user-units 0.42-0.63) counted the worklist's pushes:
435,308 function pushes for 25,324 activations, 109,531 const
pushes for 52,306 live consts, 38,811 slot pushes for 3,636 live
slots, 4,803,462 register pushes for 1,727,515 needed registers,
and 4,027,472 instruction pushes for 4,026,779 kept -- about
3.5M of the 9.4M stack triples were duplicates, pushed, popped
and checked to learn nothing. Activation scans 4,993,182 body
lines by class (trivia 861,124, root 1,199,081, pure 1,612,901,
shadow 817,748, fresh 475,246, slot and carry stores 25,741,
apply 1,341); emit scanned 4,998,455 body lines to keep
4,893,220, in 240,320 runs, with 42,447 slot lines, 25,317 kept
digests and 520,813 reference occurrences for 188,658 distinct
index entries. 99.1% of instruction/register pops are the same
function as the pop before, and the stack peaks at 4,517 triples.
Inside user-units, specs read 0.060-0.072s of CPU, the fragment
cache reads 0.221-0.272 and validity 0.010-0.012. Ablations
frontend-only (the splitter's share removed): emit without its
body scan read 0.207s of CPU against 0.326, without kept digests
0.312, without reference collection 0.328; doubling the
worklist's operand reads cost about 0.20s of its 0.45, doubling
the load reads about 0.06, and doubling the activation scan
about 0.01 -- activation was never the problem, and the operand
tables are.

So the cuts are where the counts are. Facts are marked when they
are queued, not when they are popped, so a known function, const,
slot, register or instruction never enters the stack again; the
closure is the same set of monotone facts, and only the order
facts are first processed in can move. The hot tables' widths
ride on the function record (`packed_get_w`), read once where the
tables are built, instead of every packed read loading the width
byte from the table's head -- tens of millions of reads a build
on the big target, in bursts from one function at a time. The
parse summary now carries each function's emit lines, the body
lines carrying a call/address reference or a symbolic slot
(about 0.45M of 5.0M), and emit walks kept segments out of the
bitmap eight lines at a time and examines only those lines
inside them; a function carrying a rewritten init call keeps the
line-at-a-time walk, where the rewrite sits in line order. The
summary version moved to `dce-summary-7`; the upgrade price is
one summary recompute, chunk stamps hitting throughout. Emit
also reads const and extern ids from arrays the table walk
filled, instead of hashing 60k const names again. In user-units,
the fragment cache reads whole with Unix into a reused buffer
and decodes from the bytes, header length checked against the
file's size first -- the shape the summary reader landed on, with
a torn-entry case in the unit-cache corpus -- and building the
unit specs no longer re-reads and re-hashes every source and
.cmi: project_cmi.py writes the digests it already computed as a
TSV keyed by absolute path, compile.sh hands it to the frontend
with `--digests`, and a path it does not name falls back to
hashing, so a partial file costs time rather than correctness.
Specs read 0.004-0.006s of CPU in the edit rounds below, against
0.060-0.072 in the census rounds; the fragment reads stayed in
their band (0.219-0.245 against 0.221-0.272), because a fragment
is mostly text and Marshal's decode of it is the cost the channel
was hiding behind. Phase timing now also prints allocated
megabytes per DCE phase, and user-units splits into specs,
cache-read and valid under `OCAML_SA_TIMING=1`.

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing. Bear's new head
content triggered an execution-risk check and was not checked out,
built or tested; the pin stays f8a20a0 with `SA_NO_CONSTPROP=1`,
pending the user's explicit go-ahead. Load ran about 2.5-3.1
across these readings against 0.7-1.3 for this section's own
baseline, so wall is reported as measured with its load and the
census counts, the specs phase and the ablations above are the
claim; the edit phases read worklist 0.413-0.452s of CPU, emit
0.417-0.508 and user-units 0.242-0.268.

| build | wall | CPU | v0.1.29 wall / CPU |
|---|---|---|---|
| cold | 159.2s | 205.4s | 298.8 / 401.0 (load to 5.75) |
| hot, nothing moved | 0.26s | 0.26s | 0.53 / 0.52 |
| main.ml, one real line | 9.65 / 6.41s | 3.59 / 3.19s | 12.88 / 6.96, 5.72 / 6.06 |
| json.ml, length-changing body edit | 10.71 / 7.82s | 3.86 / 3.60s | 7.31 / 6.47, 6.26 / 6.48 |

Cold is still bear's segment and is reported, not claimed. After
the edits, a kept-.sa build through the file path and version 3
index cuts 326 chunk `.sa` files and stamps byte-identical to
the streamed partition build (652 files, 0 diff), manifest
records agree apart from cached/timing/`asm_lines` fields, notes
agree, and the binary answers `--version`/`--help` with rc=0.
What is left in an edit is the operand and by-register table
reads themselves, the summary reads at about 0.4s of CPU
together, the fragment decode inside user-units, and the
frontend partition at about 0.25 -- the flat summary access
layer is still the next big shape behind them. Evidence is in
komodo-evidence/ococ-compile-0.1.30/.

## The SA itself was carrying a fifth of control flow that says nothing

Every section above made a consumer cheaper. This one shrinks what
they all consume, because SA text is a tax collected five times:
the frontend writes it, DCE's cold summaries parse it back, the
splitter hashes it, bear's backend parses and verifies it, and the
assembler reads what the backend made of it. A census of ococ
0.1.24's 326 chunks (5,033,561 lines, 151.7MB) said where the
lines were. Labels were 862,329 of them. Exception checks were
256,787, and each one carried a private two-line trampoline, a
label and a `return 1` or a jump to a handler the branch could
have named itself. Another 361,208 lines sat in blocks no path can
reach, most of them Match_failure blocks behind patterns that
cannot fail: 2,861 of 2,914 parameter patterns, 967 of 970 let
patterns, and 6,116 match cases nothing could fall out of, each
with its string, block and exception check intact.

The fix is in the emitter, which now knows three things about the
function it is writing: what the last line was, which labels any
branch has named, and whether some check wants an exception exit.
`check_exn` branches straight to the handler, or to one `L_EXNRET:`
per function written at the end, where it also replaces the
unconditional `L_END:` and dummy return. A jump is held back by
one label, so `jmp L` immediately before `L:` never gets written
(SA falls into labels), and a dead label is invented only when an
instruction really does follow a terminator. `L_RECUR:` is
remembered by position and spliced in for the 1,266 functions that
loop, not the 23,137 that don't. Pattern sites ask the branch
record whether anything named their failure label, and a match
case that always runs and ends in a terminator ends the match.
Deciding from the branches this function emitted, rather than from
a second irrefutability analysis over the Typedtree, is what keeps
this honest: a pattern shape that grows a test later keeps its
failure block without anyone remembering to update a list.

Two constraints shaped the exit's placement. DCE's pure-outline
rule wants every jump in a part helper to go forward, and an exit
at the end is as forward as it gets. An initialization chunk's
carry block is recognised from the chunk's final `return`, so a
chunk writes its exit before that return, behind a jump over it;
appending `return 1` after it would have hidden the carry and kept
every carry field in the program alive, quietly.

ococ 0.1.24, frontend cold with fresh unit and summary caches,
four jobs, then the real chunks through the pinned backend
(f8a20a0, `SA_NO_CONSTPROP=1`, one job) and `as`. The machine was
shared throughout (load 0.3-8), so CPU is the claim and wall is in
the evidence:

| | before | after |
|---|---|---|
| SA before DCE | 5,750,237 lines | 4,764,773 (-17.1%) |
| SA after DCE | 4,997,132 lines, 149.6MB | 4,129,740, 134.3MB (-17.4% / -10.2%) |
| labels | 862,329 | 512,137 (-40.6%) |
| functions / chunks | 25,317 / 326 | 24,845 / 320 |
| frontend cold CPU | 72.2 / 69.7s | 68.9 / 64.9s |
| backend, all chunks | 32.02s CPU, 4.89M insts | 29.36s, 4.03M |
| assembly | 12.56M lines, 330.0MB | 11.05M, 281.9MB |
| `as`, all chunks | 30.73s CPU | 27.55s |

Frontend CPU moved less than the text did, and the two runs of each
side spread by two to four seconds under this load, so the honest
reading is three to five seconds there. The backend and assembler
together give back about six seconds of CPU on top, before the
Python finishing pass, which also reads 15% less assembly. Fewer
lines also means fewer outline helpers and init chunks, which is
where the function count went.

What didn't get cut, with the numbers that decided it. Shadow
mirrors are now the largest line class by far, 738,745 lines, and
a liveness pass over sampled chunks found 40% of them rooting a
register that isn't live across any call. Deleting every mirror
in five large chunks took the backend from 6.36 to 4.45 seconds
of CPU over three repetitions, so the 40% is worth roughly four
seconds across backend and `as`, plus the runtime stores. It
belongs in DCE's classifier, where the operands already are, and
it needs the collector's safepoint argument written down and
reviewed rather than smuggled in beside this section; the
flat-summary line owns that file right now anyway. Cold summaries
cost about 12.3 seconds of CPU (a warm-unit build at 14.9 against
2.6 with summaries present), which is the case for recording
summary facts during code generation, but the emitter is string
based and the classifier wants items, operands and guards, so that
is a refactor with perhaps half of those seconds in it, not a cut.
Indentation is 16.1MB and worth nothing measurable to the backend
(6.32 against 6.36); shortening `v_bounce_N`, `v_shadow` and the
exception labels saved 1.0MB in the sample and about 5% of backend
CPU there, which extrapolates to a second or so. Readable SA is
the product, so neither ships by default. If a compile-only short
spelling is ever wanted, those are its numbers.

Correctness here is the corpus, because the text is supposed to
move. `test/corpus/101_sa_volume.ml` pairs every cut with a
refutable or reachable twin -- a refutable let and parameter still
raise Match_failure, a guard still falls through, cases behind a
sometimes-case still run -- and it matches stock 4.14.1 along with
34 neighbouring corpus cases, DCE's 14, seplink's 26 (segmented
initialization and an uncaught exception inside a segment
included) and unit-cache's 15. Both snapshots were regenerated
after the snapshot program matched stock: 90,187 to 78,722 lines
without DCE, 12,582 to 10,051 with it. One behaviour does change
on purpose: a case behind a case that always runs is no longer
generated at all, so an unsupported shape hiding in a case the
type checker already calls unused no longer refuses the program.
The full gate belongs to the merge. Evidence is in
komodo-evidence/frontend-cold-2026-12-19/sa-volume/.
## Pin raise f8a20a0 to f4454a7, segment by segment (0.1.31)

ococ 0.1.24 (`ff080bf`), `--separate`, four jobs, compile plus
`--version`/`--help` only, no network testing, shipped
configuration `SA_NO_CONSTPROP=1`. Each segment checked out the
backend commit, rebuilt it, ran the srem corpus against stock
OCaml 4.14.1, then a fresh cold build and a one-line real edit
in main.ml (`Gc.space_overhead +1`). The splitter gained
`OCAML_SA_BACKEND_PROFILE_LOG` so the batch backend's
`[timing]`/`[profile]`/`[inline]` stderr survives for the same
cold build that was timed.

| segment | cold wall | cold CPU | backend work | edit wall / CPU |
|---|---|---|---|---|
| 0 f8a20a0 (baseline) | 152.0s | 200.8s | 88.4s | 11.3 / 3.2s |
| 1 a44b7b8 | 153.1 | 200.0 | 79.3 | 11.5 / 4.0 |
| 2 5311057 | 151.2 | 201.3 | 82.3 | 10.8 / 3.2 |
| 3 658bbdc | 145.5 | 194.9 | 78.4 | 12.4 / 3.3 |
| 4 9b97bbf | 153.9 | 202.6 | 83.2 | 11.0 / 3.0 |
| 5 48a9ef0 | 148.3 | 201.7 | 81.7 | 12.2 / 3.5 |
| 6 2c74dac | 150.7 | 200.9 | 82.5 | 11.3 / 3.1 |
| 7 623d977 | 147.3 | 198.6 | 83.3 | 14.2 / 3.5 |
| 8 b30fa90 | 148.8 | 201.9 | 83.3 | 11.2 / 3.3 |
| 9 11f00d9 | 147.3 | 196.7 | 77.2 | 11.9 / 3.0 |
| 10 3472557 | 145.2 | 195.4 | 76.4 | 13.2 / 3.5 |
| 11 035b11e | 146.9 | 198.1 | 80.5 | 11.4 / 3.2 |
| 12 d8da015 | 151.6 | 198.4 | 78.4 | 9.7 / 3.0 |
| 13 aec16ec | 153.6 | 197.1 | 79.0 | 11.3 / 3.2 |

Segment 1 is a fourteen-commit bundle (verify row-direct, raw
templates, the srem power-of-two fix 5dd6ed3, inline reject
counters, wider multi-call inline): backend work drops 9.0s,
verify 24.0 to 16.0 and its process phase 13.7 to 6.4, but cold
wall does not move because `as` (about 79s) and the frontend
dominate. Segments 2-13 are flat as predicted. Inline refusal
buckets at segment 1: 411,159 sites, 1,492 expanded, sig_kind
408,868 (99.4%), site_budget 593, body_gt64 84, multi_call_gt4
49 -- widening inline has a low ceiling on ococ. Constprop at
segment 1: srem matches stock on and off (5dd6ed3 fixed it), but
backend work is 91.3s on against 79.3s off, about 12s of cold
compile for an 81KB smaller binary, so `SA_NO_CONSTPROP=1`
stays, now for cost rather than correctness.

From segment 14 (398220b, cache key once + manifest single-read)
cold CPU jumps to the 250-303 band and batch wall goes 51.9 to
132.3s while the per-chunk timing sum only moves 79 to 86s --
the parent computing 326 cache keys/manifests serially before
fork, outside per-file timing, is the standing hypothesis
(relay 66491 to bear); 77e88e4's child-side cache keying is the
fix for exactly that shape. Parallel load from other agents
polluted wall and CPU from segment 14 on, so per-segment
performance attribution past 13 is void and only correctness is
claimed: segments 0-31 each passed srem and ococ
`--version`/`--help`, and segments 32-65 (the rest of the queue
plus the extension through direct .o, the movsx fix 0c78d59 and
bear's head f4454a7) each rebuilt the backend and matched stock
on srem, hello and maps_sets, 34 of 34. The pin is f4454a7;
direct .o is ready in the backend behind `--emit-obj` with `as`
fallback, and the splitter still takes the `.s` path until
object mode lands. Evidence is in
komodo-evidence/pin-raise-0.1.31/.

The gate at f4454a7 with defaults is 213 passed / 3 failed:
`33_exn_control` and `55_polyvariant_basic` segfault and the gc
stress fails on the same program. Bisect over the 78 commits:
55 first breaks at 623d977 (depth-2 transitive inlining), 33 at
b30fa90 (body 128 / multi 8 widening the same shape), and
`SA_INLINE_DEPTH2=0` alone makes both match stock at the pin.
compile.sh therefore defaults depth-2 off, like constprop, until
bear fixes it; the backend cache key carries the switch.

## Critical path first, ocamldep in shards (0.1.45)

This round stayed outside the type checker itself, and it started
by re-measuring rather than trusting the last round's ledger. Two
numbers from that ledger did not survive a quiet window. The
backend's 88.50s was the sum of per-file wall times under load;
the same 331 chunks (156.4MB of SA, pin cf62ab5, jobs=2) cost
31.7-34.2s of real CPU, about 1.7s of it the cold cache. And the
generated SA turned out leaner than the plan assumed: instructions
are 87.5% of the bytes, comments 1.0%, externs 1.2%. The shapes
that remain in bulk -- shadow mirrors, argument-buffer stores,
exception tests, entry ticks -- are each load-bearing for roots,
exceptions or thread preemption. Deleting every entry tick moved
backend CPU by 0-1s of noise across repeats, so ticks stayed:
a preemption argument is not worth a gain the machine cannot
even resolve. Raising the outline budget was refused by the
function-size guard itself, which is the guard working as
intended.

What the profile did show was scheduling. The single-typing
scheduler started units largest-first, but a unit that had just
unlocked went straight into a free slot ahead of units that had
been waiting, and the queue kept arrival order. Size is also the
wrong priority on its own: the build ends when the longest chain
ends, and a small unit three large leaves wait for matters more
than a large unit nothing waits for. The scheduler now prices
each node by the longest chain behind it -- a fixed worker cost
plus source size, plus the heaviest dependent -- and every real
compile goes through one queue ordered by that price. On ococ's
real graph the simulation puts the gain at about 4% of frontend
wall at jobs=2, 12% at jobs=4 and 15-19% at jobs=8. This machine
has roughly 1.5 CPUs and throttles hard, so only the jobs=2 end
of that curve is measurable here; the multi-core claim rests on
the simulation, and the readings below say so.

ocamldep was the other serial segment worth cutting. It parses
every source in one process, 1.8-2.9s on ococ before anything
else can start. Above 16 files and 256KiB of source the driver
now shards the file list by size across the jobs and runs
`-modules` in parallel, since per-file module lists are
independent by definition. A small edit still starts one process.
Any shard failure falls back to stock `-sort` over the whole
list, because the diagnostic a user sees for a syntax error
should be stock's, not a shard's fragment of one -- the gate
checks exactly that.

The third cut is per-line scanning in generation, kept
byte-identical. `emit` used to walk every 'c' in a line looking
for a call to generated code; it now anchors on the at-sign.
The shadow-mirror test copied the operator out of every
arithmetic line and matched it against thirty-odd spellings; it
now asks the same table by first letter and length, without the
substring. The bounce-test drop scanned every 'L' in the function
text, and labels are a sixth of that text; it anchors on the 'B'
of `L_BOUNCE_` instead. Function and unit buffers start nearer
the size they end at. None of this changes a byte of SA, which
the A/B below checks directly rather than arguing.

ococ 0.1.42 (2e7e077), cold, jobs=2, alternating rounds on the
throttled local machine (load 1.6-2.7): wall 60.00/58.09/57.80s
against v0.1.44's 60.62/60.28/57.48s, medians 58.09 against
60.28, about 3.6%. Total CPU medians 81.90 against 83.07s.
ocamldep itself read 1.33-1.48s against 1.84-2.52s. Worker CPU
sits inside the machine's drift (27.39-28.99 against
27.62-29.83s, 873 against 874 major collections), so the
scanning cuts are claimed as removed work, not as a resolved
wall gain. A jobs=4 pair read 63.24s wall against 67.10s, with
the same caveat: four jobs on 1.5 CPUs mostly measures the
throttle. The SA stream is byte-identical to v0.1.44's once the
tree path is normalised (152,929,209 bytes, same md5), the binary
is the same 77,028,824 bytes, and the TUI behaves as the identical
program it is: first frame about 0.9s, settle about 10s of CPU,
15 keys at 17.6ms median, slash menu, Ctrl-P, resize and idle
unchanged, clean exit 0. Evidence is in
komodo-evidence/cold-next-2026-12-20/.

## DCE summaries overlap the bundle and the units

This section started by giving the phase timing a wall clock, and
the wall clock immediately corrected the account the section was
planned from. DCE stood in every profile as about 1.9s, because
that is the parent's CPU and the summary phases fork. The workers
behind them spend about ten seconds of CPU between them on ococ
0.1.42 -- parse summaries about 3.7s, classify about 6.4s -- and
the build stands in those two phases for most of it, after every
unit has finished and nothing is left to overlap them with. That
makes the summaries the second largest thing in the frontend,
behind type checking and ahead of generation, and no parent-side
timer could see them. The bundle child was the same shape in
miniature: three hundredths of a second of parent CPU, about two
seconds of wall.

A section's summaries do not need the program. The parse summary
is the section's own text, and classification adds only the carry
chain, which the link builds one unit at a time -- a reset, then
that unit's init chunks in order, with segment functions
transparent to the edge walk. So the chain a chunk sits in is known
the moment its fragment is, and the driver now warms the summary
cache as fragments arrive. The bundle goes in first, before a
single user unit starts, because its summaries have the whole user
phase to hide in. Warming is a hint and never an authority: every
summary lands under the content key the pass itself computes, with
the context re-spelled from the parsed items rather than from the
prediction, so a chain the prediction got wrong costs a summary
nobody reads and the pass computes the right one exactly as before.

Where the warmers may run took two measurements to get right.
Running them beside the workers, merely niced, was a clear loss on
a CPU-limited machine: nice does not help against a quota the whole
build shares, the user phase stretched by half, and forty-odd
children each sweeping the parent's inherited heap added seconds
the summaries themselves never cost. Jobs is a budget, so warmers
live inside it. A warmer starts only in a slot the dependency graph
could not fill, takes everything queued split across the free
slots so forks stay few, and runs niced for the moment a unit
becomes ready while it is still working. What the graph cannot
hide is warmed at the end, where one child parsing and classifying
a fragment in a single pass still beats two summary phases forking
separately. A looser worker heap was tried and dropped: it bought
no resolvable CPU and took peak RSS from about 600MiB past a
gigabyte.

The summaries also got cheaper in their own right. Sampling the
workers -- they have their own SIGPROF switch now -- put the parse
at the top of its own profile for cutting every line out of the
text two or three times: once to learn it was not a comment, once
to learn it was not a head, and again to read its references.
Trivia, heads and references are settled on spans now, and the
classifier's span comparisons ask the last byte first, because the
names they compare share their prefixes and differ at the end.

On this machine, which has about 1.5 CPUs and throttles hard, the
honest claim is CPU and shape rather than a resolved wall gain.
The frontend on ococ 0.1.42 at jobs=2 reads about 42.9s of CPU
against v0.1.46's 45.2-46.4s in alternating rounds, with wall
inside the machine's drift. DCE itself goes from 8.7-11.4s of wall
to about 1.6s, plus about 0.6s waiting for what the graph could
not hide; the rest of the summaries moved into the user phase,
which is the point and also why the total wall here does not move
by the same amount. The graph leaves about 1.8 idle slot-seconds
at jobs=2, 8.8 at jobs=4 and 57 at jobs=8 on this machine's
stretched clock, so the overlap is worth most exactly where the
machine is better than this one, and the readings say so rather
than claiming a multi-core number nobody measured. That is also
why the warmer ships off by default, on muse's ruling: jobs=2
already oversubscribes this machine's quota, so the overlap here
is a wash at best, and OCAML_SA_DCE_WARM takes a positive number
for a machine with cores to spare. What ships on for everyone is
the wall clock, the worker accounting and the cheaper summaries. The SA stream
matches v0.1.46's line for line apart from 601 string lengths the
tree path explains, jobs=2, 4 and 8 write the same stream, and
the TUI is the identical program: first frame 0.44s, settle 10.0s
of CPU, 15 keys at 16.1ms median, clean exit 0. Evidence is in
komodo-evidence/dce-bundle-2026-12-20/.

## Inside the summary workers (0.1.48)

The warmer hid the summaries where a machine has cores to spare; this
section priced the workers themselves, because on this machine they
are paid in full either way. SIGPROF samples blur across the
collector, so the workers carry sub-phase accounting now
(OCAML_SA_DCE_SUBTIMING=1, one boolean a function when it is off).
On ococ 0.1.42 the two parse workers spend about 3.0s of CPU between
them -- offsets 0.82, walk 0.21, build 1.59 with 0.60 of per-function
MD5 inside it, assemble 0.22, cache write 0.21 -- and the classify
workers about 6.4s, in four bills of similar size rather than one
large one: shape scan 1.32, main token loop 1.47, mirror pass 1.37,
exception-check pass 1.23, plus closure, purity, blob packing and the
cache write.

The largest single cut was not inside any one of those bills but
between two of them. The mirror pass and the exception-check pass each
derived the whole control-flow graph for themselves -- labels,
terminators, terminator targets -- and each re-asked its questions as
it walked: the collection-point test re-audited a call's name on every
fixpoint walk that crossed it, about seventeen million times for 5.6
million body lines, and the terminator test re-read a line's first
bytes for the block walk, the successor walk, every region a check
walked and every line the safety question asked about. The graph is
tables now, read once and shared, with one validity flag for both
passes; blocks start after terminators, so the terminators the mirror
pass validated were always the same set the check pass validated. The
mirror pass keeps its block successors in the order its token scan
used to cons them, so its queues walk exactly as they did.

Alternating frontend rounds against v0.1.47 on ococ 0.1.42 at jobs=2,
the classify workers read 6.14/5.81/5.58s of CPU against
6.42/6.55/6.35s -- about 0.7s, roughly a ninth of the summary bill,
in the same direction in every pair -- while parse, which this section
did not touch, stayed where it was. Wall is inside this machine's
drift and the readings say so: one pair's DCE wall doubled under
throttling with the worker CPU nearly unchanged. The generated SA is
the same program: zero differing lines against the same tree before
the change, and against v0.1.47 in its own tree only the 625 lines the
tree path and its string lengths explain, none unexplained. What
remains is named rather than chased here: the shape and main scans
still hash every token into the name table, parse still walks the text
by bytes for offsets and references and hashes each function with MD5,
and muse's next section is the type segment's own accounting, which is
the larger bill. Evidence is in
komodo-evidence/summary-workers-2026-12-20/.

## Inside the type segment (0.1.49)

`user:type` is the frontend's largest single bill, about thirteen
seconds of worker CPU on ococ 0.1.42, and almost all of it is
compiler-libs, which this driver may not rewrite. This section split
the bill anyway, because the useful question is narrower: how much is
the checker itself, and how much is work around it that a driver could
move, share or skip. The answer is that the checker is four fifths of
it, and nothing outside the checker clears the bar for a cut. The
section ships the ledger and the accounting that produced it, not a
speedup.

compiler-libs exposes only a few seams a driver may wrap -- the
persistent-signature loader, module strengthening, functor application
and well-formedness checks, all forward references meant to be filled
in -- so under timing those seams time themselves, charged to the
section that was running, with a nested seam's time coming off its
caller's row. What has no seam is priced from SIGPROF samples that now
carry their section and forty frames instead of fourteen, because
fourteen cut the identifying frames off the deep checker stacks they
were meant to name; the bundle child samples too, worker dumps carry
wall beside CPU, the interface save and the parent's preload time
directly. Off, none of it exists: the wrappers install only under
timing, and a section change is one boolean read.

On ococ 0.1.42 at jobs=2, `user:type` reads 12.6-13.2s of worker CPU
and 17.2-18.0s of wall across 271 units. Two sampling rounds of about
4,500 type samples each barely move: the checker itself is 80.6%
(unification the largest line, then Env lookups), Env's refresh of
loaded signatures and the lazy component substitution behind a first
lookup are 8.7% between them, the annotation walk is 5.0%, saving the
signature is 2.7%, and loading .cmi files -- the one row timed
directly, 1,412 loads -- is 0.26-0.29s, about 2%. The samples put
loading at 3.0%, a small I/O bucket SIGPROF overstates, so the ledger
takes the direct row and the rest reconciles inside five percent.
Around the segment: load-path setup 0.22s, initial environments 0.19s,
.cmi canonicalisation 0.24s, the bundle's own type work about 1.0s in
the same shape, and the parent's stock preload 0.02s.

Each outside row is closed for its own reason. Sharing the Env state
across workers was measured as a net loss in 0.1.44, because every
worker then sweeps the inherited cache through its whole check. The
annotation walk runs even with annotations off -- probed, and no
`.annot` lands -- because the unused warnings live in that walk, and
stock ocamlc pays it too; cutting it means copying
`type_implementation` and dropping warnings, which is touching the
checker by another name. The major GC inside the segment is worth
about 0.7-1.0s by the space_overhead variant, at a largest worker heap
of 3.2GiB against 376MiB, so that stays a priced candidate with an RSS
bill rather than a change made quietly; a larger minor heap bought
nothing.

With accounting off, alternating frontend rounds against v0.1.48 read
43.38/43.10/43.09s of CPU against 42.82/43.50/42.90s, inside this
machine's drift in both directions. The generated SA is the same
program: zero differing lines timing on against off in one tree, and
against v0.1.48 only the 625 lines the tree path explains. A full cold
build runs 330 blocks with no fallback, the gate is 229/0, and the TUI
settles at 9.7s of CPU with 15 keys at a 17.8ms median and a clean
exit. Evidence is in komodo-evidence/type-internal-2026-12-20/.
