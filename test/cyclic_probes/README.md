# Cyclic probes that do not belong in the gate

These were written on a machine with no OCaml toolchain, so none of
them has run yet. Run them against stock 4.14.1 first, with a timeout
where noted, and only then decide what the corpus should lock.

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
