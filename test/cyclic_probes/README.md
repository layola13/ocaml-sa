# Cyclic probes that do not belong in the gate

These were written on a machine with no OCaml toolchain. The stock
4.14.1 side was run 2026-12-31 (readings at the end); ours has not
been run against them yet, and only a two-sided run decides what
the corpus should lock.

## What the sources already settle

Compare has no cycle detection. In `runtime/compare.c`,
`do_compare_val` answers equal for the same word only when `total`
is set, which is `Stdlib.compare`; the relational operators pass
`total = 0`, because `x = x` still has to find the NaN inside `x`.
Everything else walks fields with an explicit stack that doubles to
a cap and then raises `Out_of_memory`. The manual says the same thing
in politer words: comparison between cyclic structures may not
terminate. Our `ocaml_compare` has the same shortcut and the same
walk, but it recurses on the machine stack, so the non-terminating
cases differ in how they die rather than in what they answer.

Hashing does terminate. `caml_hash` stops after ten meaningful
values and a hundred queued ones for `Hashtbl.hash`, so a cycle
hashes like its unfolding. Our `ocaml_hash` already carries both
limits, which is why the corpus prints hash numbers for cycles and
expects them to match stock exactly.

Legality is Rec_check's, not the manual's. The manual still describes
the older "statically constructive" rule; 4.14.1 assigns access modes
(Ignore, Delay, Guard, Return, Dereference) and separately asks
whether a size is static. `rec_block_size` in `bin/main.ml` follows
the checker where it can and refuses the rest by name.

## Probes to run

- `order.ml` — side effects across one group. We evaluate plain
  values first, then cyclic right-hand sides in source order, then
  discarded bindings. A plain value written after a cyclic one, and a
  discarded binding written before one, are the cases that can show a
  difference. If stock disagrees, the fix is a dependency order, and
  the corpus should then lock whatever stock does.
- `nonterminating.ml` — run each case on its own under `timeout 5`,
  stock and ours. The point is to record how each one dies, not to
  make either of them answer.
- `shapes.ml` — shapes we refuse or have not claimed. Stock should
  accept most of them; the question is which ones are worth teaching
  `rec_block_size`, and whether any of them is illegal after all.
- `copy_identity.ml` — whether stock's dummy update breaks physical
  identity for a local name that escapes through a closure, the way
  our copy does. If stock keeps it, the copy needs a second look for
  the `let rec xs = let rec ys = ... in ys` shape.

## Stock 4.14.1 readings, 2026-12-31

Run at last against stock ocamlc 4.14.1 (compiled, then run; the
non-terminating cases one at a time under timeout). Ours has not
been run against these yet -- the backend chain was not available
on the day -- so nothing below claims a two-sided match.

- `order.ml` exits 0 printing, in order: plain n, cyclic xs,
  cyclic ys, discarded, then done 1 42 1. That is the order this
  section already implements (plain values, cyclic right-hand
  sides in source order, discarded bindings last), so the corpus
  may lock it once ours prints the same.
- `shapes.ml` compiles whole and exits 0 printing "stock accepted
  all of these": all five refused shapes are legal stock, none is
  illegal after all. Teaching rec_block_size any of them is a
  coverage choice, not a legality correction.
- `copy_identity.ml` exits 0 printing "tail is xs true, closure
  returns xs false". Stock's dummy update breaks the closure's
  physical identity exactly the way our copy does, so the copy
  needs no second look for this shape.
- `nonterminating.ml`: equal, self-equal and compare each ran the
  full timeout 5 with no output and no answer (timeout exit 124);
  compare under a 512 MiB address-space cap still had not answered
  or raised Out_of_memory after 20 seconds. The explicit-stack cap
  is not reached on these timescales, so "how stock dies" is
  still unrecorded; what is recorded is that stock does not answer
  quickly, and neither may we claim to.
