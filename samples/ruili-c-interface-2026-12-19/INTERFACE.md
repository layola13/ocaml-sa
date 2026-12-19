# ocaml-sa -> SA -> C (ruili emit_c) interface, komodo 2026-12-19

Chain: ococ OCaml 4.14.1 source
  -> ocaml-sa frontend (komodo, official Typedtree typecheck)
  -> SA text (.sa, single file first; separate chunks later)
  -> emit_c (ruili, ocaml-sci ruili-c)
  -> C -> clang -> native binary

Interchange is SA text, not an in-memory AST: same artifact bear's ASM
backend consumes, diffable, versionable. Entry: ocaml-sa compile.sh
--project DIR (single .sa beside output) or --separate (chunked .units
for parallel backend + cache; C line starts single-file for correctness).

Generated SA is self-contained except @extern declarations: runtime,
vendored OCaml 4.14.1 stdlib and DCE are already inside. The real
interface work for emit_c is implementing the extern surface (sa_*
family: io, env, time, fd, fs, signal, thread TLS/mutex/cond, pty,
unix, plus libc-shaped memmove/memset/mmap/mprotect) with identical
semantics, or refusing loudly. Sample: hello.sa (11856 lines, 24
externs, hello-externs.txt). Full ococ 0.1.48 extern list to follow
from the deep-test build.

Pinned representation (do not reinterpret in C): OCaml 4.14.1 uniform
values, immediates 2n+1 (63-bit int), blocks 8-aligned with header at
-8, float bit patterns preserved. Generated functions <= 2000 lines
(frontend splits; sci warns 2000 / errors 5000 by design).

--clang semantics: build-variant selector, not runtime self-compile.
Binary built via SA->C->clang behaves identically to ASM build; a
runtime --clang flag, if kept, only identifies the variant (like
--version), never invokes a toolchain at startup.

Pin: interface freezes at SA text + extern list level, snapshot from
current pin54d (54dc542) generated SA. Bear pin queue
947c9d5+051aef8+504a75f+5ab3af2 stays queued behind correctness phase;
ruili rebases emit_c onto bear head when queue lands, extern diffs
reported per raise.
