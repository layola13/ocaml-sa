# Unit-scoped names, a module cache, and workers

> Status (2026-12-28): the design rationale in this note is
> current; the readings are a dated section record on the
> baseline named below, not the current surface. The current
> surface is README's feature section plus the release
> readings that ship with each package.

The compile-perf section ended at a wall it named honestly: the
frontend was whole-program because its names were. Identifier
stamps are process-global, and code generation allocated global
slots, function names, consts and registers from shared counters,
so an edit to one unit renumbered every unit after it. A cache that
pretended otherwise would have linked a program nobody compiled.
The baseline that made this section first priority was a real edit:
one line in ococ's `main.ml`, 130s of wall, almost all of it the
frontend redoing 262 units to change one.

That edit now recompiles one unit. The whole build is about 36s,
and what's left is mostly dead-code elimination, which is still
whole-program on purpose.

## The readings

ococ 0.1.24 (`ff080bf`, 262 .ml), `--separate`, four jobs, on the
shared cell. The machine was quieter for these runs than for the
compile-perf baseline -- a VM replacement landed in between, and
the gate that had been running next door was gone -- so wall clock
flatters us somewhat and CPU is the number to hold onto. The old
cold build was 279s of CPU; this one is 206s, and the backend's
share didn't change at all.

| build | wall | CPU | frontend units | backend chunks |
|---|---|---|---|---|
| cold | 161s | 206s | 262 compiled | all |
| warm, nothing moved | 1.4s | 0.8s | whole-program hit | cached |
| one-line edit to main.ml | 35.5s | 27.9s | 1 compiled, 261 hits | 326 of 327 cached |
| body edit to json.ml | 40.1s | 29.0s | 1 compiled, 261 hits | 326 of 327 cached |
| new top-level value in json.ml | 61.2s | 67.5s | 191 compiled, 71 hits | 326 of 327 cached |

The frontend alone went from 108.6s cold to 42.9s, and from 109s
on the main.ml edit to 22.3s, of which DCE is about 17s and the
link about 2s. The json body edit matters more than the main one:
146 units depend on Json, and none of them recompiled, because
Json's table didn't move. The last row is the honest limit. A new
exported value changes Json's .cmi, the .cmi layer correctly
recompiles 191 units (11.7s of its own), and the frontend follows,
because a unit's type-checking really can change under a new
interface. Stock dune behaves the same way. Even there the backend
barely noticed: slot slack kept every downstream offset still, so
326 chunks hit.

## How the names stopped being global

Every counter lives in a unit context now, and every name a unit
mints carries the unit's key: `ocaml_fn_part__Json_3`,
`OCAML_STR_Json_12`, `ocaml_init_Json_2`. Function names keep the
display first because DCE's pure-outline-helper rule matches the
`ocaml_fn_part_` prefix literally, and that rule shouldn't have to
learn about units. Registers needed no key -- `v_shadow` already
repeats in every function, so they were always function-local.

Slots were the one family a unit can't finish alone, since a slot
is a word in a buffer the whole program shares. `alloc_slot` mints
a symbolic reference instead, control characters around
`key:index`, which escaped string consts can never contain. The
link assigns each unit a region with slack -- an eighth again, at
least eight words -- and a build directory remembers where regions
landed. A unit that grows a few top-level values keeps its base,
every downstream offset stands still, and the backend's chunk
cache hits. A unit that outgrows its region moves to the end,
which costs its referrers their chunks and nobody else's. The
collector scans the whole buffer, so the slack stays modest.

String consts are the one thing that got slightly worse. They used
to deduplicate across the program; now each unit keeps its own, so
ococ's .sa carries about 13,000 more const lines (5,058,513
against 5,045,704 after DCE, with function and slot counts
identical). Link-time deduplication would rewrite downstream text
whenever an edit changed who owned a string, which is exactly the
renumbering this section removed, so the duplication stays.

## What a cache entry promises

A unit's fragment is plain data -- four sections of text, its slot
count, its init names, and its module table -- so Marshal carries
it to disk and back from a worker. The key covers the binary, the
flags, the source, the unit's own .cmi, and the .cmi digests of
its implementation dependencies. That last part isn't redundant: a
unit behind an interface records only what the interface loaded,
so Stream, whose body forces `Config.answer`, imports no Config
at all. `project_cmi.py` writes the ocamldep graph it already
paid for, and the frontend schedules and keys against that.

The entry also records what generation actually read from the rest
of the program: every unit table it consulted, by digest, and
every vendored-membership answer it got. A hit has to reproduce
both. That's the whole invalidation argument -- a neighbour whose
body changed but whose table didn't costs its dependents nothing,
while a table that really moved, a slot renumbered inside the
neighbour included, refuses the hit.

Workers are forked, one unit each, scheduled by the dependency
graph. A worker type-checks its own unit, so identifier stamps
never leave the process that minted them, and the tables it
consults arrived by fork as plain data. `OCAML_SA_JOBS=1` runs
everything in-process, and the test checks that the cached
parallel .sa matches the cacheless serial one byte for byte.

## Two traps the old order had been hiding

Generating the vendored bundle before the user units exposed both.
Uchar's initialization reads `Char.unsafe_chr`, so a bundle that
happened to start Uchar first failed outright; vendored generation
now follows the declaration table's order, while type-checking
keeps the order references arrived in, because compiler-libs
stamps don't forgive new orders either. And generation reads
module layouts through Env, which loads .cmi files from the
current load path. The old driver generated after the user units
type-checked, so it saw the user's path; the bundle, generated
right after the runtime, saw a stdlib-only path, and notty's
`let module Uuseg = Notty_grapheme_cluster` quietly got an empty
layout. Every group restores the user's load path first.

The runtime and vendored units cache as one bundle keyed by the
set, with per-unit fragments inside it. Their bodies may consult
each other's tables beyond the declared dependencies, a user edit
almost never moves the set, and they're a few seconds cold, so
per-unit entries would buy little for real risk. User units
generate against the .cmi candidate set and each scans its own
Typedtree; if the exact set differs in a way that changes an
answer somebody actually got, the pass runs again against the
exact set and the cache keeps the rest. Usually the second pass
never happens.

## What's left

DCE is now the incremental build: about 17s of CPU over 5.8M
lines, against 7s of splitter re-parse and 3-4s of `ld`. Liveness
is a property of the linked program, so an incremental DCE needs
its own argument -- per-fragment summaries with the analysis
rebuilt over them is the shape `bin/dce.ml` already hints at --
and it deserves its own section. The splitter's re-parse is the
cheaper neighbour: DCE handing over kept items in a form Python
doesn't have to re-lex would take most of those 7 seconds.

`test/unit_cache.py` covers the ways the cache can lie, and the
snapshots moved deliberately: names carry unit keys, the shared
buffer has slack, and consts no longer deduplicate across units.
Evidence is in `komodo-evidence/unit-cache/`.
