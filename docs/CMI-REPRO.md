# Canonical .cmi bytes, and why the server cache doesn't pay yet

> Status (2026-12-28): the design rationale in this note is
> current; the readings are a dated section record on the
> baseline named below, not the current surface. The current
> surface is README's feature section plus the release
> readings that ship with each package.

The worker-stages section left a clear next target and a clear
warning attached to it. Type checking is the biggest worker stage,
project .cmi files are loaded over and over inside it, and the
stamp probe said a forkserver couldn't simply cache them, because
the pairing of tasks to servers would change .cmi bytes. This
section settled the reproducibility question first, and the answer
is that a .cmi can be made a function of the unit's source and the
.cmi files it depends on, and of nothing else. Then it measured
the cache that reproducibility allows, and the cache lost money at
every threshold tried. Both results ship: the canonical bytes are
always on, and the cache is opt-in behind `OCAML_SA_CMI_CACHE=1`.

## How much duplicate loading there actually is

The dependency graph bounds the set but doesn't say what the
checker reads, so the frontend grew `OCAML_SA_CMI_TRACE`, which has
each worker record the persistent units its check actually loaded.
On ococ 0.1.42, 271 units made about 1,400 project .cmi loads of
271 files, roughly five a unit against 27 transitive names. Json
was loaded 160 times and Message 90. The loading itself isn't the
unmarshal: `Cmi_format.read_cmi` over all 271 files takes 0.05s,
while Env's refresh of a signature's identifiers and the component
substitution behind the first lookup inside a module are the
seconds. That distinction matters, because it kills the cheap
versions of the idea -- caching raw bytes or unmarshalled
`cmi_infos` in a server would save almost nothing.

## Where the history lives in the bytes

Three probes, each checking the same unit after different
histories, put the history in exactly three places.

- Loading a .cmi refreshes its signature's identifiers with fresh
  local stamps, in signature order. A cached signature therefore
  carries the stamps of whoever loaded it first, and a unit that
  includes it writes those stamps into its own .cmi. Aligning the
  stamp counter before a check can't fix this, because the cached
  signature itself is the history.
- `cmi_crcs` records every persistent unit loaded in the process,
  plus the imports those units recorded. An unrelated unit a
  server served earlier shows up in the .cmi of a unit that never
  mentions it.
- Declaration uids come from a process counter, and lazy component
  work during a check mints a few of them. Resetting the counter
  before the check isn't enough: Skill_discovery's uids moved by
  exactly four depending on what its server had already touched,
  which the first ococ matrix caught and a single-unit probe then
  reproduced.

What doesn't move is just as important. `Subst.for_saving` already
renumbers type_expr ids when a signature is saved -- they land in
the file as small negative numbers that depend on the signature
alone -- levels are generic, and expansion scopes are cleared. So
this didn't need a new signature format or a stage-snapshot
scheduler. The snapshot design was worth ruling out on paper,
anyway: if a unit's starting state included unrelated units from
earlier stages, an unrelated interface edit would invalidate every
later stage, or the cache keys would quietly serve bytes a cold
build wouldn't produce.

## The canonical rewrite

The worker names its unit and resets the uid counter before
checking, which is what stock's Compile_common does for a fresh
process. After the check, the task that wrote a .cmi rewrites it:

- Local and scoped identifier stamps are renumbered by first
  occurrence in a typed traversal of the signature. The traversal
  is written by hand because it has to see every identifier a
  saved signature can hold; a missed block would keep its
  historical stamp and could even collide with a canonical one.
  Attributes and locations carry no identifiers, and the abstract
  pieces -- row descriptions, field kinds, commutable flags --
  are reached through their accessors.
- The unit's own declaration uids get the same treatment. A
  dependency's uids keep their values, because cross-unit uid
  identity is the point of them and the dependency's own .cmi
  already canonicalised them.
- The kept imports are the ones this build guarantees: the stock
  universe the parent preloaded, which is the same for every
  worker, and the unit's transitive dependencies in the graph. A
  dependency ocamldep named but the checker never looked inside
  isn't in the recorded union, so its CRC comes from its own .cmi.
  That detail is what lets the worker skip preloading anything
  itself; an earlier version loaded and touched every direct
  dependency in the worker to guarantee presence, which cost 3.3s
  on ococ to save the checker 1.5s.

`Cmi_format.output_cmi` recomputes the unit's own CRC, and it
digests the named file to do it. The first version named the
original while writing a temporary, which digested the
pre-canonical bytes and put the history straight back into the one
field that still moved. The object-graph diff showed a single
16-byte difference, which made that one easy to find once the
matrix was looking at real units instead of probes.

The cache keys downstream don't change at all, and that's the
point of doing it this way. A body-only edit still stops at the
edited unit, an interface edit still reaches exactly its
dependents, and a cold build and a hot build can't disagree about
what a .cmi contains.

## The readings

`test/cmi_repro.py` holds the property on a project shaped for the
ways history could leak: a diamond so servers share hot
dependencies, unrelated branches, includes and aliases, functors
and destructive substitution, GADTs, open types, polymorphic
variants with open and closed rows, inline records, recursive and
first-class modules, a lone interface, and interfaces over
implementations. One job and four, the server cache on at a
threshold that caches everything, the pool off entirely, and each
hot layer deleted under the others all write the same .cmi bytes
and the same SA. Stock ocamlc keeps reading the canonical files,
CRCs included.

The ococ matrix is in the section's evidence directory, with the
stream and .cmi hashes for each configuration. The compile
readings are same-session interleaved frontend runs, jobs=2,
because this machine's absolute numbers drift by more than the
effect being measured -- the parse stage alone moved from 6.4s to
9.7s for identical code in one session. Major collection counts
don't drift, and they tell the cache story cleanly:

| | worker CPU | majors | server preload |
|---|---|---|---|
| v0.1.43 | 50.73 / 50.68s | 873 / 874 | -- |
| canonical, no cache | 53.08 / 52.09s | 874 | -- |
| cache, hot >= 20 | 55.67 / 54.33s | 884 | 0.10-0.14s, 20 loads |
| cache, hot >= 8 | 58.48 / 60.20s | 943 / 941 | 0.37-0.40s, 85 loads |
| cache, hot >= 4 | 57.96 / 58.74s | 966 / 963 | 0.68-0.74s, ~180 loads |

The canonical rewrite itself is 0.42-0.48s of worker CPU across
271 units; the rest of the gap to v0.1.43 is inside this machine's
drift, since the collection counts match. The cache is a real
loss, and the mechanism isn't mysterious. The preload is cheap,
but every worker inherits the live Env cache and its major GC
sweeps it through parsing, checking and generation. Stock
preloading paid in the last section because each worker was going
to hold those signatures anyway; a project cache holds units most
tasks never mention. Not touching components, a looser worker
heap, and dropping Env's cache after the check were all tried --
the last one just makes generation reload what it needs.

That leaves the duplicate loading where it was, roughly 1,400
loads the checker does for itself, and it says the next compile
money in type checking probably isn't sharing Env state across
forks at all. What this section buys is that the question can now
be asked again cheaply: the bytes no longer care who loaded what
first, so a future design -- a smaller cache, a different heap
discipline, checking in a process that doesn't also generate --
doesn't have to solve reproducibility again.
