# Single typing: each unit checked once

> Status (2026-12-28): the design rationale in this note is
> current; the readings are a dated section record on the
> baseline named below, not the current surface. The current
> surface is README's feature section plus the release
> readings that ship with each package.

A project build used to type-check every unit twice. Stock ocamlc ran
first, one process a file, because the project needed `.cmi` files;
then the frontend checked each unit again through compiler-libs,
because code generation needs the Typedtree and a `.cmi` doesn't
hold one. The second check also wrote a `.cmi` — `Typemod.type_implementation`
always does — and the driver pointed it at `/tmp` so it wouldn't
overwrite the stock file. Single typing deletes the ocamlc phase and
lets the worker that checks a unit for its Typedtree write that
unit's `.cmi` where its neighbours can read it.

On ococ 0.1.24 (262 units, no `.mli` files) the deleted phase is
about 19 seconds of CPU, and the 149,644,840-byte `.sa` comes out
byte-identical either way.

## The road not taken

The alternative was `-bin-annot`: ocamlc writes a `.cmt`, the frontend
reads the Typedtree back and skips its own parse and check. It saves
less and risks more. Measured on ococ units, `-bin-annot` adds
10–20% to the ocamlc process and reading the `.cmt` costs about a
tenth of a check (`cli.ml`: check 0.86s of CPU, `+cmt` 1.07s, read
0.11s, 6.8MB of `.cmt`), so the road keeps 262 processes, the phase
barrier in front of the frontend, and most of the graph depth twice.
It also puts a Typedtree minted in another process in front of code
generation that mints its own identifiers and consults `Env` for
module layouts — stamps and persistent-env state that were never
designed to meet. Deleting the ocamlc phase has no such seam: the
Typedtree, the `.cmi` and the code generation all belong to the one
worker process that checked the unit.

## How the one graph works

`scripts/project_cmi.py --graph-only` stops after ocamldep. The graph
is the part the frontend can't cheaply learn for itself. The script
runs `ocamldep -modules` once and computes the link order from that
graph with stock's own algorithm, sweep for sweep, rather than
parsing every file again for `-sort`; a cycle or a syntax error still
goes to the real `-sort`, so ocamldep owns those diagnostics word for
word. `test/dep_order.py` holds the algorithm against stock. Its deps
file now also carries each interface on its own line, path included,
because interfaces are nodes and a lone `.mli` — module types other
units share, with no `.ml` behind it — is not an input the driver
could otherwise find.

The frontend (`--cmi-dir`, which compile.sh passes by default)
schedules interfaces and implementations together. An interface
waits for the `.cmi` files it reads, whoever produces them. An
implementation waits for its own interface, for the implementations
whose tables its generation may consult, and for any lone interface
it names. A ready node's cache keys are built when it becomes ready,
because only then are the dependency `.cmi` digests known. Cache
answers stay inline; work forks, largest source first, a serial
build included — the reason for that is stamps, below.

Vendored units come from ocamldep's module names instead of `.cmi`
imports, which fixes a real hole on the way: the old candidate
couldn't see a library a unit uses only in its body behind an `.mli`,
and generation then failed on a missing table rather than widening
the bundle (a `Map.Make` inside a sealed functor reproduces it).
ocamldep has its own blind spots — `Stdlib.List.map` reports only
Stdlib, `(^^)` reports nothing — so a worker scans its own Typedtree
before generating, and a unit that needs vendored units the bundle
doesn't hold asks the parent for a wider bundle. The `.cmi` it just
wrote stays good, workers in flight finish and cache their work, and
the exact scan still has the last word on what the program uses.

## Stamps, or why the parent never type-checks

A `.cmi` records real identifier stamps, and compiler-libs has no way
to rewind the stamp counter (`Ident.reinit` doesn't touch it,
probed). That's the one hard constraint in the design. A unit checked
after the bundle would write different `.cmi` bytes from the same
unit checked on a bundle hit, and a body-only edit — whose whole
promise is that the `.cmi` doesn't move — would rebuild every
downstream unit whenever the bundle's cache state had changed since
the last build.

So in single typing the parent type-checks nothing. The bundle forks
too, and every unit worker forks from the stamp counter the process
started with. Stamps become a function of the unit and the `.cmi`
files it reads, which is what a fresh ocamlc process gave the old
pipeline for free. Locations stay out of the `.cmi`
(`Clflags.keep_locs`, the `-no-keep-locs` argument
`project_cmi.py` already made), so a length-changing body edit
recompiles to the same bytes and stops at the edited unit.

The bytes are not stock ocamlc's, and they can't be: the two
processes mint different stamps before they reach the unit, and
nothing normalises that away. Stock ocamlc reads them happily, CRCs
included, and the frontend binary's digest sits in every cache key,
so a new binary rechecks rather than mixing stamp regimes. The
`.cmi` identity check in `test/compile_perf.py` now asserts the
property that matters — the official checker accepts the interfaces —
while the comment and `.mli` cases in the same test are where byte
instability would show up as downstream work.

## Caches and diagnostics

The `.cmi` cache moved into the scheduler with its semantics intact:
a unit's key is its source plus the digests of the `.cmi` files it
reads, an index beside the `.cmi` files records the key and the
digest each check wrote, and a hit requires the file to still hash
to that digest. A `.cmi` deleted by hand under a good fragment costs
a check with no generation. The fragment key drops the unit's own
`.cmi` digest, because with reproducible stamps that digest is a
function of the source, the dependency `.cmi` files and the binary,
and all three are already in the key; an interface's `.cmi` stays,
since the `.mli` source alone doesn't say what its dependencies made
of it. The whole-program frontend key now carries every source,
interfaces included, and the build directory left its includes —
those `.cmi` files are this build's outputs, and keying on them would
miss every hot build that follows a cold one.

Diagnostics got better, which wasn't the goal but is worth keeping.
Warnings print once instead of once a phase. The worker sets the
contextual error style, and `typecheck` now sets
`Location.input_name` and `input_lexbuf` the way stock's
Compile_common does, so an error carries the source line ocamlc would
have shown. Cycle, type error and interface-mismatch diagnostics
match stock's text; the file path is absolute where ocamlc printed
`./a.ml`, because the frontend is handed absolute inputs.

## Readings

All from 2026-12-19 on the shared 1.5-core machine with other lines
running (load 0.7–6.5, everything `nice -n 19`), so CPU is the number
to trust and wall mostly measures the neighbours. Evidence is in
`komodo-evidence/frontend-cold-2026-12-19/single-typing/`.

| ococ 0.1.24, cold | CPU | wall (loaded) |
|---|---|---|
| stock `.cmi` phase, 262 ocamlc, jobs 2 | 22.3s | 80.5s |
| graph only (ocamldep pair + digests) | 3.6s | 9.4s |
| frontend, single typing, jobs 2 | 47.8s | 132.8s |
| frontend, after stock `.cmi` files, jobs 2 | 68.2s | 161.1s |

The clean claim is the first two rows: about 18.7s of CPU deleted,
which is the old `.cmi` phase's wall minus the graph on a quiet
machine (that phase read 16–29s of wall in earlier cold runs, graph
included). The frontend rows shouldn't be read as a 20s win. The
stock run went second under heavier load, and most of its extra time
is system CPU (20.3s against 8.5s), which memory pressure inflates.
Some of it is plausibly real — the bundle no longer fattens the
parent that 262 workers fork from — but one pair of runs on a loaded
machine doesn't prove how much.

Per unit, one process at a time, min of three: `cli.ml` (829KB) costs
0.86s of CPU in ocamlc and 0.83s in a frontend-style check,
`tui_app.ml` (495KB) 1.08s and 0.96s, `json.ml` 0.044s and 0.037s, a
784-byte unit 0.014s either way. It's the same work done twice, plus
a process and an initial environment a file; single typing saves the
whole ocamlc side of it.

Incremental behaviour on ococ itself: a length-changing body edit to
`json.ml`, which 147 dep lines name, recompiled 1 unit with 261
cache hits, wrote 1 `.cmi` with 261 hits, and `json.cmi` came back
with the same SHA-256. The `.sa` moved, because the edit was real.

## What was verified

- `.sa` byte-identical, stock against single, for all eight
  `test/projects` projects, for a custom corpus (functors behind
  `.mli` files, a lone `.mli`, `Stdlib.List` and `(^^)` bundle
  widening, shadowing, capitalised filenames, deprecated alerts),
  and for ococ 0.1.24 whole.
- End to end through `compile.sh --separate`, the corpus programs
  print what stock OCaml 4.14.1 prints, and the hot rebuild is a
  frontend cache hit.
- `test/compile_perf.py` 41/0 and `test/unit_cache.py` 15/0, the
  latter including the cacheless serial build producing the cached
  parallel `.sa`.
- An incremental chain covering body edits with and without an
  `.mli`, interface and `.mli` edits, a comment, a deleted `.cmi`,
  and a body edit right after the bundle cache was cleared — the
  case stamp instability would have broken.

`OCAML_SA_STOCK_CMI=1` restores the ocamlc phase whole. The frontend
keeps the old path untouched when `--cmi-dir` isn't passed, which is
what made the two comparable in one tree and what makes bisection
cheap if single typing ever has to answer for something.

## Known edges

- A project that discovers its vendored units only through
  `Stdlib.`-qualified names pays a bundle-widening retry on a cold
  build. Cached units and `.cmi` files survive the retry, but the
  wider bundle is a different cache entry, so the bundle itself
  regenerates once. ococ doesn't hit this; its ocamldep names are
  complete.
- Vendored library `.cmi` files (notty, uutf) still come from stock
  ocamlc in compile.sh. There are six, they're cached by a stamp
  file, and moving them in is a separate, smaller piece of work.
- Interface nodes wait for whole implementations when a dependency
  has no `.mli`, because the worker checks and generates in one go.
  The old frontend graph already had that shape, so the critical
  path didn't get longer; splitting check from generation would
  shorten it, at the price of carrying a Typedtree between
  processes, which is the seam this design avoided.
- The lone-file path still checks twice (a scan pass, then the real
  one). It's one file, and the corpus gate runs it constantly, so
  it's worth doing — the worker-scan-and-widen shape here would
  transfer — but it wasn't this section's target.
