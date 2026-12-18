# Vendored libraries

Third-party OCaml libraries this compiler supplies itself, unmodified,
because a program that mentions one should not have to carry its
sources and this machine has no opam to fetch them from. The driver
pulls in only the units a program references, in dependency order,
exactly as it does for `stdlib/`. What differs is the signatures:
there is no stock `.cmi` for these, so `compile.sh` builds them from
the vendored `.mli` files with stock ocamlc and caches them under
`_build/ocaml-sa-libraries`.

- `notty/` is notty 0.2.3 (tag `v0.2.3`,
  `e035d069370da436f1fc53525c1e16bff3ed687e`, ISC, see
  `notty/LICENSE.md`): the pure core, its bundled Unicode tables and
  grapheme segmentation from `src/no-uucp`, and `notty_unix` from
  `src-unix`. `winsize.c` is here too, not because our compiler uses
  it — the two C stubs are rows in the primitive table over the
  backend's `sa_term_winsize` — but because the differential harness
  builds the same sources with stock ocamlc as its referee, and stock
  needs the stub. The lwt and toplevel parts are not vendored;
  nothing we compile mentions them.
- `uutf/` is uutf 1.0.4 (tag `v1.0.4`,
  `28f8d4437e354f01c59b04dcf6588bfc8b6a1e09`, ISC), notty's one
  runtime dependency. It is a single pure module with no externals.

These are the versions ococ pins (`"notty" {>= "0.2.3"}` in its opam
file, and its spike notes record uutf 1.0.4 beside it), which is the
point: the target program's TUI is built on them.

`Term.create` does not work yet. It installs a SIGWINCH handler, the
backend has no signal exit, and `Sys.signal` with a handler raises
`Failure` by design. `docs/NOTTY-BEAR.md` has the measured gap list
and `docs/NOTTY-PRINTEXC-RESULT.md` the readings for everything that
does work.
