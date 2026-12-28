# Incremental DCE, and handing the splitter what DCE already knows

> Status (2026-12-28): the design rationale in this note is
> current; the readings are a dated section record on the
> baseline named below, not the current surface. The current
> surface is README's feature section plus the release
> readings that ship with each package.

The unit cache ended with elimination as the incremental build: about
17s of CPU over 5.8M lines to answer a one-line edit, with the
splitter re-lexing the result for another seven seconds. Profiling
said something useful about both. Reachability itself was never the
expensive part; parsing and classifying text that had not moved was,
and then Python parsed it again to learn where the items sat.

## What a cache may remember

Liveness is a property of the linked program. An edit that drops the
last reference to a library function makes a subtree dead in units
nobody touched, and putting the reference back makes it live again,
so a cache that stored what was kept would link a program nobody
compiled. The invalidation argument therefore cuts the pass in a
specific place, and `bin/dce.ml` states it at the top as well:

- A fragment summary remembers only facts about its own text. The
  link hands elimination its sections apart — the runtime, then each
  unit's vtables, consts, bodies and init chunks, then main — and a
  summary records where that section's items and lines sit, what
  each instruction is, which registers it reads, which names it
  mentions, which slot or carry field it touches, and which guards
  its own lines would trip. The key is the text and this binary, so
  an edited unit has a different summary and its neighbours'
  summaries still describe their own text exactly.
- Anything that depends on the rest of the program stays out.
  Reachability is recomputed from main on every build, which the
  readings below put at about 0.6s. A `&name` is stored raw and only
  becomes a const reference if this program defines that const.
  Whether an outlined helper in another fragment is pure is stored
  as a named question, not an answer. Slot numbers stay symbolic
  until the output is printed, so a region that moves invalidates
  nothing. The one piece of outside context classification needs —
  which init chunk carries into which, which main's calls decide —
  is spelled out in the cache key, so a program that chains its
  chunks differently gets different summaries rather than wrong
  ones. Guards are recorded per function and applied when the
  program reaches the function, because the old pass classified on
  activation and a dead function's guard never fired.

Summaries live beside the unit cache, since they have the same
lifetime, and they run to about 110MB for ococ. Misses are computed
in forked workers, longest fragment first, which is what makes the
cold build cheaper too; the old pass could skip classifying a
function nobody reached, and parallelism plus the cache is the trade
that pays for classifying it now. The worklist that remains runs over
integers — registers are numbers inside a function, the stack is an
array of triples — and printing copies contiguous kept runs straight
out of the fragment text, because most lines survive. A function
nobody reaches still costs its summary on a cold build, and that is
the honest price recorded here rather than hidden.

## The split index

Elimination knows where every kept item sits in the output, what its
body calls, which names it takes by address and which vtable target a
const names, so it writes those down in `<out>.sa.idx` while the
offsets are in hand. The splitter checks the header's size and
digest against the `.sa` it was given and slices chunk text out of
the bytes; a stale or missing index falls back to reading the text,
which says so in the stats and is slow rather than wrong. Chunk
digests are decided while the chunk text is in hand, so an unchanged
chunk's file is neither read back nor rewritten, and the assembly
workers are processes rather than threads, because the label guard
is Python and under the GIL it ran serially inside the parallel
phase. The guard itself does two regex scans in C and then examines
only the lines a missing candidate actually appears on, strings and
comments excluded, which keeps its exact meaning.

The format is item-shaped rather than chunk-shaped on purpose.
Chunking is policy — budgets, unit grouping, what a backend wants in
one object — and nothing in the index bakes one in, so bear's batch
cache and direct object mode can read the same items under their own
grouping. The version in the header is where that negotiation
happens. Version 3 adds each function's kept digest, composed from
its original span, the kept bitmap, resolved slot lines, a rewritten
init call and inherited trivia; a chunk's identity is composed from
those digests and the header lines the splitter places, so a foreign
function's body moving still does not rebuild the chunks that only
declare it — their identity names its head line, not its digest.
docs/COMPILE-PERF.md carries the audit and the readings, and
test/chunk_identity.py walks the ways that identity can lie.

## The readings

ococ 0.1.24 (`ff080bf`, 262 .ml), `--separate`, four jobs, on the
shared cell with other agents working; load ran between about 0.5 and
6.3 during these runs, so wall clock moves around and CPU is the
number to hold onto. The baseline is this branch's base, measured the
same way on the same night, not the quieter readings in
UNIT-CACHE.md.

| build | baseline wall / CPU | summaries wall / CPU | + split index wall / CPU |
|---|---|---|---|
| cold | 212.6s / 215.7s | 199.1s / 210.0s | 197.4s / 211.3s |
| one-line edit to main.ml | 38.4s / 27.0s | 27.7s / 13.0s | 20.4s / 8.3s |
| body edit to json.ml | 37.9s / 27.0s | 24.8s / 12.5s | 18.9s / 8.6s |

Inside the edit builds, elimination went from about 17s of CPU to
about 4s, of which reachability is 0.6s, printing and the index 1.7s,
and digesting text plus reading summaries most of the rest; 2,392
summaries hit and 2 are computed. The link's own concatenation and
slot numbering, 1.9s, are simply gone. Splitting went from 7–8s to
about 3s, and what remains there is hashing the `.sa`, building chunk
text and hashing chunks, before `ld` takes its three seconds. Cold
moves less, honestly: the frontend went from 62s to about 50s of wall
and the backend segment from 126s to 121s, while the backend's own
304s of work and 116s of `as` are untouched and are bear's line.
Peak memory on the edit builds fell from about 2.1GiB to about 1GiB,
because nothing holds a string per line any more. A warm rebuild is
1.6s.

## How it was checked

`test/dce_cache.py` covers the ways this can lie. Dropping the last
reference to a library kills its subtree while its summaries hit,
restoring the reference revives it, and growing a unit far past its
slot slack still prints the right offsets. Every build there is
compared byte for byte against the same build directory with the
summary cache off and one job, which is the comparison that cannot be
argued with. A file whose init chains through dozens of carry blocks
matches the whole-file pass over its `--no-dce` output exactly, the
splitter's index chunks match its text chunks, and a stale index is
refused. On ococ itself the cached `.sa` is byte-identical to the
uncached one, all 327 chunk files from the index match the ones cut
from the text, and the assembly finisher's output matches the old
one's on the runtime and the largest chunks. Evidence is in
`komodo-evidence/dce-incremental/`.

What's left in an edit is mostly not elimination: printing 150MB of
`.sa` and hashing it twice (once here, once in the splitter), chunk
text and chunk hashes, `ld`, and the frontend's own cache traffic.
Not writing the whole `.sa` at all when the splitter is the only
reader would be the next real cut, and it wants bear's object-mode
shape settled first, since both change what the frontend hands over.
