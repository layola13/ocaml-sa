# IO/Sys differential corpus

Run it with `python3 test/run_io.py`, or `python3 test/run_io.py 09_ 23_`
for a subset, or `--list` to see the cases without running them.

Every case runs twice in two fresh directories — once as stock OCaml
4.14.1 compiled by `ocamlc`, once as `./compile.sh` output — and the
comparison covers stdout, stderr and the exit code byte for byte, plus
the whole directory tree the program leaves behind: names, types,
permission bits and file bytes. Buffering timing only shows up in what a
child process can see or what survives an uncaught exception, and the
tree is where most of that evidence lands.

A case is a `.ml` file here, with an optional `.json` of the same name.
No JSON means one plain run. The JSON either holds the fields directly or
a `variants` list, and each variant becomes its own case that reuses the
one build — that's how the same program gets stdin through a pipe and
through a regular file, which matters because `pos_in` starts at -1 on
one and 0 on the other. The docstring at the top of `test/run_io.py`
documents every field: argv, environment, stdin modes, fixtures placed in
both directories before the run, ignore globs, timeouts and known
failures.

Two conventions are worth keeping when you add cases:

- **Print shapes for things that differ by construction.** The two
  binaries live in different directories, so `Sys.executable_name` and
  `argv.(0)` get shape questions (absolute, basename) while real
  arguments are printed exact. Random temp names get the same treatment,
  and the program then renames the file to a fixed name so the tree still
  checks its bytes and mode. The run directory's own path is the one
  exception: the harness rewrites it to `$WORK`, so `Sys.getcwd` answers
  compare exactly.
- **One bug per case.** A case that exposes a real compiler bug stays,
  marked `known_fail` with a sentence saying what's wrong, and it still
  runs and prints its diff every time. If it starts passing, the run
  fails and asks you to drop the marker. That only works if the buggy
  corner lives in its own case or variant, where the marker can't hide a
  new regression in the readings around it.

Things this corpus deliberately doesn't ask, because the answer isn't
one answer: chunk sizes from a pipe (the scheduler decides how much a
pipe read returns, so pipe cases check content and file cases check
chunking), `readdir` order (sorted before printing), the stale errno
stock raises for a `/dev/null` seek after an earlier failed syscall
(`12_seek_quirks` asks it in a fresh process instead, and says why), and
`Sys.backend_type`, which RESULT records as a deliberate deviation.
