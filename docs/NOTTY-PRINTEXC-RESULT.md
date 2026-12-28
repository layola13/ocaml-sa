# notty and Printexc: readings

> Status (2026-12-28): dated readings from the parallel line
> as it landed, not the current surface. The opening below
> (smoked rather than gated, waiting in the merge queue) was
> true when written; the surface is in the differential gate
> now (test/printexc_notty, run by test/run_tests.sh), and the
> current surface is README's feature section.

A parallel line off `e0667d5`, smoked rather than gated, waiting its
turn in the merge queue. Two halves that turned out to share a moral:
the official and upstream sources do almost all the work, and the
honest gaps are small enough to name exactly.

## Printexc is the official source, and Fun came with it

`stdlib/printexc.ml` is 4.14.1's file unmodified, and it needed less
than expected because our exception identifiers already have the real
tag-248 shape. `to_string`, the printer registry, `exn_slot_id` and
`exn_slot_name`, `print`, `catch` and the uncaught handler are all
ordinary OCaml over Obj, so none of it got reimplemented. Atomic is
`include CamlinternalAtomic` in stock, which in 4.14.1 is a
sequential cell, and Fun was waiting for exactly this section: its
source registers a printer for `Finally_raised` and re-raises with
backtraces, so vendoring it now gives the registered printer,
`protect`'s exact paths and the exception's real identity together.

The uncaught printer is where the probing paid for itself. Which
printer stock uses depends on whether the program mentions Printexc,
and the two really differ: without it the C fallback prints a string
argument as raw bytes, truncates at a NUL and calls a float an
underscore, while a program that mentions Printexc gets
`to_string`, with `%S` escaping, real floats, a match failure spelled
as a file and line, registered printers honoured and
`set_uncaught_exception_handler` in charge. Our SA printer is the C
fallback and stays that for programs that never mention Printexc, so
the old uncaught corpus does not drift; a program that does mention
it goes through the vendored `handle_uncaught_exception`, which runs
`do_at_exit` itself. A slot test covers an exception raised before
the Printexc unit finished initializing, when there is no closure to
call yet.

Two old bugs surfaced because Printexc can finally see them. The
identifier counter started at 2, past nothing, so the second user
exception shared a number with `Lazy.Undefined` and the fourth with
`Finally_raised`; it starts at 6 now. And vendored standard library
exceptions were missing their `Stdlib` prefix, so `Queue.Empty`
printed without it where stock stores `Stdlib.Queue.Empty`. Exact
nonnegative numbers are not a contract, by the way — stock assigns
them by link order, `Sys.Break` is 1 compiled and 2 in script mode,
and a user exception moved from 5 to 11 when Unix and Format joined
the link — so the corpus pins the negative builtins and uniqueness,
not accidents of the referee.

### The backtrace we do not have

No call stack is recorded at a raise here. Exceptions travel as a
flag in the bounce buffer and the shadow stack holds GC roots, not
function identity, so there is no trace to hand out and these rows do
not invent one. They answer the way stock answers a program that
never turned recording on, probed on ocamlc and ocamlopt, with and
without `-g`: an empty raw backtrace, which printexc.ml's own logic
turns into `backtrace_slots` None and `get_backtrace` `""`, and
`get_raw_backtrace_slot` raising stock's exact `Invalid_argument`
because every index into an empty trace really is out of bounds.

`record_backtrace` accepts the flag and does nothing with it, since
ococ calls it unconditionally at startup and refusing would take the
program down over diagnostics. The honesty lives in
`backtrace_status`, which stays false: we are not recording, and a
program that asks should hear that. `get_callstack` is empty too,
where stock answers real frames even with recording off, and that
one is a plain deviation rather than a shape stock ever produces.
Both are pinned in `test/printexc_notty/deviations.ml`, and the sweep
lists the slot family as uncovered with reasons.

ococ degrades gracefully, which we checked rather than hoped. Its
two `get_backtrace` sites both handle the empty string — the HTTP
defect log tests for it explicitly, and the CLI's pretty error just
prints no frame lines. `to_string` is the surface it actually leans
on, 35 sites against those two, and that one is exact.

A real backtrace is frontend work, not a backend exit, and it is
worth recording why it's reachable. Exceptions here propagate
through the ordinary return channel, so every `check_exn` knows the
call site it's propagating past and every raise site knows its own
location; instrumentation could append those to a trace when
recording is on. That's a design with a performance question
attached, so it belongs in its own section rather than smuggled into
this one.

## notty's core is byte-identical; Term.create waits on a signal

notty 0.2.3 and uutf 1.0.4 are vendored unmodified under
`libraries/`, the versions ococ pins, and the compiler supplies them
itself: `compile.sh` builds their `.cmi` files from the vendored
`.mli` files with stock ocamlc when a program mentions them, the
driver adds that directory to the load path, and the same closure
that carries the standard library carries these units in dependency
order. A lone file mentioning Notty keeps its fixed unit name, a
project gets them through ocamldep and ocamlc as well, and a program
that mentions none of it carries none of it.

The core probe covers what ococ actually uses — truecolor images,
`Render.to_buffer` under both caps, the terminal machine's frame
diffing through create, a small change, cursor, resize, refresh and
release, and `Unescape` over Chinese text, ctrl keys, arrows,
shift-tab, function keys, alt, SGR mouse, bracketed paste, split
escape sequences and invalid UTF-8. The Tmachine half matters most,
because it's what `Term.image` writes and it needs no terminal. All
4,759 bytes match stock ocamlc building the same vendored sources.
`winsize` maps onto the backend's existing `sa_term_winsize` and
answered `Some (123,41)` on a pty set to that size, `None` on pipes.

`Term.create` raises `Failure`, because it installs a SIGWINCH
handler and the backend has no signal exit. `docs/NOTTY-BEAR.md` has
the full list with measurements, including the correction that
polling cannot work around it — create raises before any polling
runs, and notty's handler is what updates the terminal machine's
size — and the termios difference, which is ICRNL, OPOST and IEXTEN
between notty's four cleared flags and the backend's whole cfmakeraw.
Raw input itself behaves where ococ needs it: CR, Ctrl-C and Ctrl-S
all arrive as bytes, and revert restores the kernel's termios
exactly, checked from outside the pty.

One dependency changes the merge order. `notty.ml`'s demux is
`let rec f = let chr = Char.chr in function ...`, a recursive
function under a let wrapper, and the cyclic-values section is what
taught `gen_bindings` that shape. Without it the library does not
compile at all, so cyclic is no longer a section ococ doesn't need —
it's on notty's critical path, ahead of this line. Its patch applied
to this tree with offsets only, which is how the smoke below ran.

## Readings, and what they don't cover

- `test/printexc_notty/run.py`, on this tree with the cyclic patch
  applied in a scratch copy: core (4,759 bytes), unix_io (204),
  deviations and winsize on a pty passed together, and the tcattr
  pty case passed on its own run after it went in — raw input kept
  CR, Ctrl-C and Ctrl-S as bytes, and revert restored the termios
  exactly. The whole harness in one go belongs to the gate.
- Corpus `95_printexc` byte-identical to stock script mode; the new
  sweep cases for Atomic, Printexc and Fun — 35 of 44 enumerated
  names, the other 9 being the backtrace family — byte-identical in
  isolation, since the full sweep belongs to the gate.
- Uncaught u22 to u28 all pass against ocamlc, stdout, stderr and
  exit code, and u15, u6, u4, u1 and u18 still do. Corpus 53 and 70
  still match.
- Generated functions stay under sci's line: largest 1,641 in the
  notty programs, notty's own init at 1,418. Size is another story.
  A tiny program that mentions Notty_unix produces about 311,000
  lines of SA, because Unix, Format, Ephemeron and the rest come
  whole; that's the dead-code elimination's argument, not a surprise
  to discover at ococ scale.

No full gate ran on this line, on purpose. The snapshot was updated
deliberately — the winsize runtime, the counter starting at 6 and
`Lazy.Undefined` at 2 are the whole drift — and two negative cases
that used Printexc as their unsupported example now use Lexing and
Callback instead. Merge order wants cyclic first, and the sweep and
gate readings belong to whoever merges it.
