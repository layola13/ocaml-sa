# Vendored OCaml standard library units

Most of these `.ml` files are unmodified copies of the OCaml
4.14.1 standard library sources from the installed toolchain (`/usr/lib/ocaml/*.ml`,
`ocamlc -version` = 4.14.1), taken on 2026-12-17. Each file keeps its
own copyright header: GNU Lesser General Public License version 2.1
with the special exception on linking described in OCaml's LICENSE
file.

The exceptions are ours, not vendored official source: `unix.ml`,
`thread.ml`, `mutex.ml`, `condition.ml`, `event.ml` and
`semaphore.ml`, written over the runtime unit's cores because the
official units lean on runtime internals this compiler replaces.
They carry no INRIA copyright header; every other unit here does.

They are here because the standard-library plan is mapping, not
reimplementation: a pure-value module whose official source only
needs primitives we already have is compiled by ocaml-sa itself, as
an ordinary unit, when a program references it. The compiler finds
this directory relative to its own executable (or through
`OCAML_SA_STDLIB`) and pulls in only the units a program mentions,
plus their dependencies:

- `camlinternalAtomic.ml` (Seq's suspension memoization rides on it)
- `seq.ml` (needs the Lazy primitives and CamlinternalAtomic)
- `list.ml` (needs Seq and `Sys.backend_type`)
- `option.ml`, `result.ml` (need Seq)
- `queue.ml` (needs Seq), `stack.ml` (needs List and Seq)
- `bool.ml`, `int.ml`, `char.ml` (need the `external` primitive
  table: `%identity`, `%addint`, `caml_format_int`, and friends)

No `.mli` files are vendored. User code type-checks against the
stock 4.14.1 `.cmi` files, so the official signatures, abstract
types and diagnostics are the stock ones; the vendored unit is
type-checked on its own and its values are resolved by name at the
use site. A user unit with the same name (their own `list.ml` in a
project) shadows the vendored one, exactly as it shadows the stock
module for their own references.

Modules whose official source leans on the runtime or the system
(`String`, `Array`, `Hashtbl`, `Printf`, `Sys`, `Unix`, ...) are not
vendored; they map onto sa_std and the primitive table instead, in
later sections.

Section 16 added `uchar.ml`, `bytes.ml`, `string.ml`, `array.ml` and
`buffer.ml` the same way. Their externals live in the compiler's
primitive table (safe and unsafe byte and array access, the
int16/32/64 family, `caml_make_vect` and friends, Floatarray), and
byte copying, filling and comparison underneath map onto sa_std's
`memmove`, `memset` and `memcmp`, probed for overlap and sign first.
Buffer keeps the official self-doubling bytes rather than sa_std's
growvec, which is a fixed reservation that panics past its limit.

Section 17 added `map.ml`, `set.ml`, `hashtbl.ml` and `random.ml`.
Hashtbl's source has exactly one external, `caml_hash`, which the
runtime now implements value for value against 4.14.1, so bucket
layout, resize timing and iteration order come from the official
source for free. Random seeds through Digest; Digest itself is not
vendored, because its MD5 core maps onto sa_std's `sa_md5` and only
the hex face is ours. `Digest.channel`, `Digest.file` and
`Digest.input` wait for the IO section, and the sweep lists them as
uncovered rather than pretending.

Section 18 added `filename.ml`, `in_channel.ml` and `out_channel.ml`.
The channel wrappers ride on the real channel runtime, which is an
OCaml unit the compiler builds first over raw fd primitives mapped
onto sa_std; Filename needs only `caml_sys_open`/`caml_sys_close`
rows in the primitive table and one literal `Printf.sprintf` for
temporary names, which the frontend's narrow literal-format path
covers until the Printf section does formats properly.

The Printf section added `camlinternalFormatBasics.ml`,
`camlinternalFormat.ml`, `printf.ml`, `format.ml` and `arg.ml`,
again unmodified. The format GADT needed nothing special -- a format
literal arrives from the type checker as an ordinary constructor
tree, and the uniform representation does not care that its type was
indexed -- so the only new runtime work is the C-shaped conversions
the official sources declare as externals (`caml_format_int` and its
sized siblings, `caml_format_float`, `caml_hexstring_of_float`),
which live in the compiler's OCaml runtime unit and round exactly.
Format extends its own `stag` type, which is what opened extensible
variants up beyond `exn`. Arg came along because the CLI programs
needed it, and it only wanted Printf.

The Unix section added `unix.ml`, and it is the one file here that is
not vendored official source. It is ours, written for this compiler,
and it should not be mistaken for a copy of anything. The official
unit declares some two hundred `caml_unix_*` externals before it does
anything else, and an external with no row in the primitive table
refuses at its declaration, so vendoring it whole would make the unit
uncompilable even for a program that only calls `getpid`. What stays
official is the signature: user code type-checks against the stock
4.14.1 `unix.cmi`, so types, abstractness and diagnostics are the
stock ones, and every type in our unit keeps the stock declaration
order because constructor tags and field indices come from that
`.cmi`. The driver includes the unit only when a program mentions
`Unix` or `UnixLabels`, which matters more here than anywhere else in
this directory, since the unit is large and a program that prints a
line should not carry a time zone parser. `docs/UNIX-RESULT.md` has
the coverage, the deviations and the readings.

The Scanf section added `scanf.ml`, again unmodified. The toolchain
was not installed that day -- the system's own apt replay held the
lock -- so the file came out of the cached 4.14.1 `.deb` instead,
and it is byte-identical to `stdlib/scanf.ml` at the upstream
4.14.1 tag (sha256
`eabda24303f1e8315fc2402e10195fec72f4edcd441d50b768fe3666d9be96b7`).
The five files vendored in the Printf section were checked against
that same tag at the same time and all matched, which is what makes
the provenance one line rather than two. `Scanning` comes with it,
signature constraint and all, because the scanning buffer is an
ordinary record over a `unit -> char` closure and the channels
under it were already real. The only new runtime work is the three
sized integer parsers `scanf.ml` declares as externals
(`caml_int32_of_string` and its siblings, since the sized modules
are not reachable from Scanf in stock either); they follow the
stock runtime's `parse_intnat`, unsigned accumulation and range
rules included, and the module names `Int32.of_string` and friends
reach the same functions. Float tokens go through the exact parser
the Printf section built, so there is no second float parser to
disagree with the first.
The notty and Printexc line added `printexc.ml`, `atomic.ml` and
`fun.ml`, again unmodified official sources. Printexc needed less
than it looked like it would, because exception identifiers already
had the real tag-248 shape, so `to_string`, the printer registry,
the exception slots and the uncaught handler are the official code
over Obj rather than a reimplementation. Atomic is
`include CamlinternalAtomic`, and Fun was waiting for Printexc
specifically: it registers a printer for `Finally_raised`. The
backtrace externals underneath answer the way stock answers a
program that never turned recording on, and `backtrace_status` stays
false, because no call stack is recorded here and claiming otherwise
would be the one lie in the section. `docs/NOTTY-PRINTEXC-RESULT.md`
has the probes. Third-party libraries live under `libraries/`
instead, with their own README.

The Marshal, Weak and Threads sections added `marshal.ml`, `weak.ml`,
`ephemeron.ml` and `obj.ml`, again unmodified official sources, and
the five ours units named at the top beside `unix.ml`: `thread.ml`,
`mutex.ml`, `condition.ml`, `event.ml` and `semaphore.ml` are faces
over the runtime unit's scheduler and lock cores, type-checked
against the stock 4.14.1 `.cmi` files like everything else here.
