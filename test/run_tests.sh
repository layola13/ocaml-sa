#!/usr/bin/env bash
# Differential tests: reference is the stock OCaml 4.14.1 (the locked
# blueprint version), never our own
# compiler's output. Stdout compared byte for byte, exit codes too.
set -uo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$HERE/test/_work"; mkdir -p "$WORK"
# Roster counts, pinned: the five loops below glob their
# directories, so deleting a corpus, negative, uncaught,
# project or example case would otherwise shrink the gate
# silently and still pass.  Drift fails here, before the
# build, naming both counts; adding a case means updating
# its pin in the same change.
EXPECTED_CORPUS=122; EXPECTED_NEG=22; EXPECTED_UNCAUGHT=32
EXPECTED_PROJECTS=9; EXPECTED_EXAMPLES=30
shopt -s nullglob
roster_corpus=("$HERE"/test/corpus/*.ml)
roster_neg=("$HERE"/test/neg/*.ml)
roster_uncaught=("$HERE"/test/uncaught/*.ml)
roster_projects=("$HERE"/test/projects/*/)
roster_examples=("$HERE"/examples/*.ml)
shopt -u nullglob
roster_fail=0
check_roster() {
  if [ "$2" != "$3" ]; then
    echo "FAIL roster $1: $3 cases, expected $2"
    roster_fail=1
  fi
}
check_roster corpus "$EXPECTED_CORPUS" "${#roster_corpus[@]}"
check_roster neg "$EXPECTED_NEG" "${#roster_neg[@]}"
check_roster uncaught "$EXPECTED_UNCAUGHT" "${#roster_uncaught[@]}"
check_roster projects "$EXPECTED_PROJECTS" "${#roster_projects[@]}"
check_roster examples "$EXPECTED_EXAMPLES" "${#roster_examples[@]}"
[ "$roster_fail" = 0 ] || exit 1
(cd "$HERE" && dune build -j 2) || exit 1
pass=0; fail=0; failed=""
for src in "$HERE"/test/corpus/*.ml; do
  n="$(basename "$src" .ml)"
  # A corpus case that mentions Unix needs unix.cma on the stock
  # side; ours finds the unit itself, no package flag anywhere.
  if grep -q "Unix" "$src"; then REF=(ocaml unix.cma); else REF=(ocaml); fi
  "${REF[@]}" "$src" > "$WORK/$n.ref" 2>"$WORK/$n.ref.err"; ref_code=$?
  if ! "$HERE/compile.sh" "$src" -o "$WORK/$n" > "$WORK/$n.build.log" 2>&1; then
    echo "FAIL $n (build)"; sed 's/^/  /' "$WORK/$n.build.log"; fail=$((fail+1)); failed="$failed $n"; continue
  fi
  timeout 10 "$WORK/$n" > "$WORK/$n.out" 2>"$WORK/$n.err"; code=$?
  if cmp -s "$WORK/$n.ref" "$WORK/$n.out" && [ "$code" = "$ref_code" ]; then
    echo "ok   $n ($(wc -c < "$WORK/$n.out") bytes, exit $code)"; pass=$((pass+1))
  else
    echo "FAIL $n (exit ref=$ref_code got=$code)"; diff "$WORK/$n.ref" "$WORK/$n.out" | sed 's/^/  /'
    fail=$((fail+1)); failed="$failed $n"
  fi
done
# Negative cases: must be refused with a specific diagnostic. The legal
# controls are the corpus above (fib compiles, literals print, full
# application works), so a compiler that refuses everything still fails.
# Two families: our own unsupported diagnostics, and the official
# OCaml 4.14.1 type checker diagnostics, which keep their own format.
declare -A WANT=(
  [n1_cyclic]="not allowed as right-hand side of"
  [n27_cyclic_immediate]="recursive value x (it mentions the group"
  [n3_stdlib_string]="Stdlib.Complex.norm (not vendored"
  [n5_map]="Stdlib.Complex.exp (not vendored"
  [n6_type_error]="has type bool but an expression was expected of type"
  [n7_unbound]="Unbound value nosuch_name"
  [n8_string_closure]="Stdlib.Lexing.from_string (not vendored"
  [n15_array_map]="Stdlib.Callback.register (not vendored"
  [n16_array_unsafe]="Stdlib.Callback.register_exception (not vendored"
  [n11_unsafe]="Stdlib.Gc.get_minor_free (the smoothing buckets and credit are stock"
  [n12_global_in_func]="is required but not provided"
  [n13_hash_collision]="have the same hash value"
  [n17_float_of_string]="Stdlib.acosh (not in this slice"
  [n18_int64_of_string]="Stdlib.Int64.unsigned_to_int"
  [n23_sig_label_order]="is not compatible with the type"
  [n24_sys]="Stdlib.Gc.eventlog_pause (the smoothing buckets and credit are stock"
  [n25_missing_label]="has type b:int -> int"
  [n19_recmodule]="external primitive caml_f (no row in the primitive table"
  [n20_first_class]="invalid package type: only module type identifier"
  [n21_let_module]="classes"
  [n26_lazy]="Unbound value Lazy.from_exception"
  [n22_external_lib]="Unix.map_file (the Unix unit is in this compilation, but this value is not"
)
# The WANT table and the neg directory must name the same
# cases: an orphan entry is a stale audit nobody runs, and
# a neg case without an entry would grep for the empty
# string, which matches every diagnostic.
for n in "${!WANT[@]}"; do
  if [ ! -f "$HERE/test/neg/$n.ml" ]; then
    echo "FAIL roster want-orphan $n (no test/neg/$n.ml)"; exit 1
  fi
done
for src in "$HERE"/test/neg/*.ml; do
  n="$(basename "$src" .ml)"
  if [ -z "${WANT[$n]:-}" ]; then
    echo "FAIL roster want-missing $n (no WANT diagnostic)"; exit 1
  fi
done
for src in "$HERE"/test/neg/*.ml; do
  n="$(basename "$src" .ml)"
  if "$HERE/_build/default/bin/main.exe" "$src" -o "$WORK/$n.sa" 2> "$WORK/$n.diag"; then
    echo "FAIL $n (accepted, should refuse)"; fail=$((fail+1)); failed="$failed $n"
  elif grep -qF "${WANT[$n]}" "$WORK/$n.diag" && grep -qE "($n\.ml:[0-9]+:[0-9]+:|File \".*$n\.ml\", line [0-9]+)" "$WORK/$n.diag"; then
    echo "ok   $n refused: $(head -n 3 "$WORK/$n.diag" | tr '\n' ' ')"; pass=$((pass+1))
  else
    echo "FAIL $n (wrong diagnostic)"; sed 's/^/  /' "$WORK/$n.diag"; fail=$((fail+1)); failed="$failed $n"
  fi
done
# Uncaught exceptions. The referee here is ocamlc, not script mode,
# because stock prints a different shape in each: a compiled program
# says Fatal error: exception ..., and ours is a compiled program.
# Stdout, stderr and the exit code all compare byte for byte, which
# covers the exception name, the argument shapes and the file, line
# and column inside Match_failure and Assert_failure. The three old
# deviation locks live here now, promoted to real comparisons.
for src in "$HERE"/test/uncaught/*.ml; do
  n="$(basename "$src" .ml)"
  cp "$src" "$WORK/$n.ml"
  if grep -q "Unix" "$src"; then REFCMAS=(unix.cma); else REFCMAS=(); fi
  ocamlc -w -8 -o "$WORK/$n.refbin" "${REFCMAS[@]}" "$WORK/$n.ml" > "$WORK/$n.refbuild.log" 2>&1
  timeout 10 "$WORK/$n.refbin" > "$WORK/$n.ref" 2> "$WORK/$n.ref.err"; ref_code=$?
  if ! "$HERE/compile.sh" "$WORK/$n.ml" -o "$WORK/$n" > "$WORK/$n.build.log" 2>&1; then
    echo "FAIL $n (build)"; sed 's/^/  /' "$WORK/$n.build.log"; fail=$((fail+1)); failed="$failed $n"; continue
  fi
  timeout 10 "$WORK/$n" > "$WORK/$n.out" 2> "$WORK/$n.err"; code=$?
  if cmp -s "$WORK/$n.ref" "$WORK/$n.out" && cmp -s "$WORK/$n.ref.err" "$WORK/$n.err" && [ "$code" = "$ref_code" ]; then
    echo "ok   $n uncaught (exit $code, stderr: $(cat "$WORK/$n.err"))"; pass=$((pass+1))
  else
    echo "FAIL $n (exit ref=$ref_code got=$code)"
    diff "$WORK/$n.ref" "$WORK/$n.out" | sed 's/^/  stdout /'
    diff "$WORK/$n.ref.err" "$WORK/$n.err" | sed 's/^/  stderr /'
    fail=$((fail+1)); failed="$failed $n"
  fi
done

# Real multi-file projects. The referee is stock ocamlc compiling the
# same directory in the same ocamldep order our driver uses, so
# initialization effects, shared state and cross-module exceptions
# all compare byte for byte. A dependency cycle must fail with
# ocamldep's own diagnostic.
for proj in "$HERE"/test/projects/*/; do
  n="project_$(basename "$proj")"
  rm -rf "$WORK/$n" "$WORK/$n.refdir"
  cp -r "$proj" "$WORK/$n"; cp -r "$proj" "$WORK/$n.refdir"
  (cd "$WORK/$n.refdir" && shopt -s nullglob && files=(./*.ml ./*.mli) && ocamlc -o refbin $(ocamldep -sort "${files[@]}")) > "$WORK/$n.refbuild.log" 2>&1
  timeout 10 "$WORK/$n.refdir/refbin" > "$WORK/$n.ref" 2>"$WORK/$n.ref.err"; ref_code=$?
  if ! "$HERE/compile.sh" --project "$WORK/$n" -o "$WORK/$n.bin" > "$WORK/$n.build.log" 2>&1; then
    echo "FAIL $n (build)"; sed 's/^/  /' "$WORK/$n.build.log"; fail=$((fail+1)); failed="$failed $n"; continue
  fi
  timeout 10 "$WORK/$n.bin" > "$WORK/$n.out" 2>"$WORK/$n.err"; code=$?
  if cmp -s "$WORK/$n.ref" "$WORK/$n.out" && cmp -s "$WORK/$n.ref.err" "$WORK/$n.err" && [ "$code" = "$ref_code" ]; then
    echo "ok   $n ($(wc -c < "$WORK/$n.out") bytes, exit $code)"; pass=$((pass+1))
  else
    echo "FAIL $n (exit ref=$ref_code got=$code)"; diff "$WORK/$n.ref" "$WORK/$n.out" | sed 's/^/  /'
    fail=$((fail+1)); failed="$failed $n"
  fi
done
mkdir -p "$WORK/cycle"; printf 'let x=B.y\n' > "$WORK/cycle/a.ml"; printf 'let y=A.x\n' > "$WORK/cycle/b.ml"
if "$HERE/compile.sh" --project "$WORK/cycle" -o "$WORK/cycle.bin" > "$WORK/cycle.log" 2>&1; then
  echo "FAIL cycle (accepted)"; fail=$((fail+1)); failed="$failed cycle"
elif grep -q "cycle in dependencies" "$WORK/cycle.log"; then
  echo "ok   cycle refused by ocamldep"; pass=$((pass+1))
else
  echo "FAIL cycle (wrong diagnostic)"; sed 's/^/  /' "$WORK/cycle.log"; fail=$((fail+1)); failed="$failed cycle"
fi

# The examples, each compiled and compared against stock, so the
# programs a reader tries first cannot rot while the corpus stays
# green. Stock and ours run in separate fresh directories with the
# same arguments, which is what lets file_io do real file work and
# sys_info read its argv. examples/project goes through --project,
# with stock ocamlc over the same ocamldep order as the referee.
for src in "$HERE"/examples/*.ml; do
  n="example_$(basename "$src" .ml)"
  rm -rf "$WORK/$n.refdir" "$WORK/$n.rundir"
  mkdir -p "$WORK/$n.refdir" "$WORK/$n.rundir"
  if grep -q "Unix" "$src"; then REF=(ocaml unix.cma); else REF=(ocaml); fi
  (cd "$WORK/$n.refdir" && "${REF[@]}" "$src" a b > "$WORK/$n.ref" 2> "$WORK/$n.ref.err"); ref_code=$?
  if ! "$HERE/compile.sh" "$src" -o "$WORK/$n" > "$WORK/$n.build.log" 2>&1; then
    echo "FAIL $n (build)"; sed 's/^/  /' "$WORK/$n.build.log"; fail=$((fail+1)); failed="$failed $n"; continue
  fi
  (cd "$WORK/$n.rundir" && timeout 10 "$WORK/$n" a b > "$WORK/$n.out" 2> "$WORK/$n.err"); code=$?
  # unix_server prints its ephemeral port and the local time, which
  # differ by construction; normalise those two shapes on both
  # sides and compare everything else byte for byte.
  if [ "$n" = example_unix_server ]; then
    sed -i -E 's/127\.0\.0\.1:[0-9]+/127.0.0.1:PORT/; s/done at [0-9]{2}:[0-9]{2}/done at HH:MM/' "$WORK/$n.ref" "$WORK/$n.out"
  fi
  if cmp -s "$WORK/$n.ref" "$WORK/$n.out" && [ "$code" = "$ref_code" ] \
     && diff -r -q "$WORK/$n.refdir" "$WORK/$n.rundir" > /dev/null; then
    echo "ok   $n ($(wc -c < "$WORK/$n.out") bytes, matches stock)"; pass=$((pass+1))
  else
    echo "FAIL $n (exit ref=$ref_code got=$code)"; diff "$WORK/$n.ref" "$WORK/$n.out" | sed 's/^/  /'
    fail=$((fail+1)); failed="$failed $n"
  fi
done
n="example_project"
rm -rf "$WORK/$n" "$WORK/$n.refdir"
cp -r "$HERE/examples/project" "$WORK/$n"; cp -r "$HERE/examples/project" "$WORK/$n.refdir"
(cd "$WORK/$n.refdir" && shopt -s nullglob && files=(./*.ml ./*.mli) && ocamlc -o refbin $(ocamldep -sort "${files[@]}")) > "$WORK/$n.refbuild.log" 2>&1
timeout 10 "$WORK/$n.refdir/refbin" > "$WORK/$n.ref" 2>"$WORK/$n.ref.err"; ref_code=$?
if "$HERE/compile.sh" --project "$WORK/$n" -o "$WORK/$n.bin" > "$WORK/$n.build.log" 2>&1 \
   && timeout 10 "$WORK/$n.bin" > "$WORK/$n.out" 2>"$WORK/$n.err" \
   && cmp -s "$WORK/$n.ref" "$WORK/$n.out"; then
  echo "ok   $n ($(wc -c < "$WORK/$n.out") bytes, matches stock)"; pass=$((pass+1))
else
  echo "FAIL $n"; sed 's/^/  /' "$WORK/$n.build.log"; diff "$WORK/$n.ref" "$WORK/$n.out" 2>/dev/null | sed 's/^/  /'
  fail=$((fail+1)); failed="$failed $n"
fi
# .sa snapshot diffs, borrowed from the sa_plugin_sla equivalence
# gate. The differential corpus catches behaviour; these catch
# emission drift during a refactor that behaviour alone would let
# through. They are regression snapshots of our own output, never a
# semantic oracle. Update them deliberately with UPDATE_SNAPSHOTS=1
# when a section changes the runtime or the lowering on purpose, and
# say so in RESULT.
#
# There are two because dead-code elimination is the default now.
# prog.sa.expected is --no-dce, which keeps the original job: a
# runtime change in a helper this program never calls still shows up
# here, where elimination would have hidden it. prog.dce.sa.expected
# is what a user actually gets, and it is small enough to read in a
# diff. Both run from the repository root with relative paths, since
# Match_failure positions carry the file name the compiler was given.
(cd "$HERE" && ./_build/default/bin/main.exe --no-dce test/snapshot/prog.ml -o "$WORK/snapshot.sa") 2> "$WORK/snapshot.diag"
(cd "$HERE" && ./_build/default/bin/main.exe test/snapshot/prog.ml -o "$WORK/snapshot.dce.sa") 2>> "$WORK/snapshot.diag"
if [ "${UPDATE_SNAPSHOTS:-0}" = 1 ]; then
  cp "$WORK/snapshot.sa" "$HERE/test/snapshot/prog.sa.expected"
  cp "$WORK/snapshot.dce.sa" "$HERE/test/snapshot/prog.dce.sa.expected"
fi
for snap in "snapshot prog.sa.expected snapshot.sa" "snapshot-dce prog.dce.sa.expected snapshot.dce.sa"; do
  set -- $snap
  if cmp -s "$HERE/test/snapshot/$2" "$WORK/$3"; then
    echo "ok   $1 (.sa byte-identical, $(wc -l < "$WORK/$3") lines)"; pass=$((pass+1))
  else
    echo "FAIL $1 (.sa drift; rerun with UPDATE_SNAPSHOTS=1 if deliberate)"
    diff "$HERE/test/snapshot/$2" "$WORK/$3" | head -n 40 | sed 's/^/  /'
    fail=$((fail+1)); failed="$failed $1"
  fi
done
# The readable-names switch: short reserved spellings by default,
# long ones on --readable-names / OCAML_SA_READABLE_NAMES=1, expanded
# at the output boundary so caches keep one spelling. The test holds
# both forms, the string-literal exemption, the dropped split index
# and a readable separate build.
if python3 "$HERE/test/readable_names.py" > "$WORK/readable_names.log" 2>&1; then
  echo "ok   $(cat "$WORK/readable_names.log")"; pass=$((pass+1))
else
  echo "FAIL readable-names"; sed 's/^/  /' "$WORK/readable_names.log"
  fail=$((fail+1)); failed="$failed readable-names"
fi
# Dead-code elimination where it could be wrong: closures inside
# blocks, functors, first-class packages, exception identifiers,
# initialization effects, outlined data, Marshal closures, weak and
# finalised values, Unix externs, and the guard that turns slot
# elimination off when a runtime helper reaches into the global
# area. The corpus already runs with elimination on; this checks
# that the dead code is actually gone, too.
if python3 "$HERE/test/dce.py" > "$WORK/dce.log" 2>&1; then
  echo "ok   $(cat "$WORK/dce.log")"; pass=$((pass+1))
else
  echo "FAIL dce"; sed 's/^/  /' "$WORK/dce.log"
  fail=$((fail+1)); failed="$failed dce"
fi
if python3 "$HERE/test/dce_modes.py" > "$WORK/dce_modes.log" 2>&1; then
  echo "ok   $(cat "$WORK/dce_modes.log")"; pass=$((pass+1))
else
  echo "FAIL dce-modes"; sed 's/^/  /' "$WORK/dce_modes.log"
  fail=$((fail+1)); failed="$failed dce-modes"
fi
# The reload pass on its own: dce.py's checker replays may-stale
# over the emitted text, but no real program reaches the pass's
# fallback graph or its derived-address refusals, so synthetic
# bodies go through the extracted pass against golden output.
if python3 "$HERE/test/reload_pass.py" > "$WORK/reload_pass.log" 2>&1; then
  echo "ok   reload-pass: $(cat "$WORK/reload_pass.log")"; pass=$((pass+1))
else
  echo "FAIL reload-pass"; sed 's/^/  /' "$WORK/reload_pass.log"
  fail=$((fail+1)); failed="$failed reload-pass"
fi
# Printf matrix and the AI-style CLI programs. The matrix is the
# conversion evidence (bit patterns, not hand-picked decimals);
# the CLI harness runs whole small tools in sandboxes.
if python3 "$HERE/test/printf_matrix.py" > "$WORK/matrix.log" 2>&1; then
  echo "ok   $(cat "$WORK/matrix.log")"; pass=$((pass+1))
else
  echo "FAIL printf_matrix"; sed 's/^/  /' "$WORK/matrix.log"
  fail=$((fail+1)); failed="$failed printf_matrix"
fi
# The Scanf matrix, Printf's mirror: generated integer and float
# spellings through every conversion and width, the ones that have
# to fail included, plus float bit patterns printed and scanned
# back. The corpus locks the shapes a person writes; this is where
# the range rules in our parsers get checked at every edge.
if python3 "$HERE/test/scanf_matrix.py" > "$WORK/scanf_matrix.log" 2>&1; then
  echo "ok   $(cat "$WORK/scanf_matrix.log")"; pass=$((pass+1))
else
  echo "FAIL scanf_matrix"; sed 's/^/  /' "$WORK/scanf_matrix.log"
  fail=$((fail+1)); failed="$failed scanf_matrix"
fi
if python3 "$HERE/test/cli_harness.py" > "$WORK/cli.log" 2>&1; then
  echo "ok   $(cat "$WORK/cli.log")"; pass=$((pass+1))
else
  echo "FAIL cli"; sed 's/^/  /' "$WORK/cli.log"
  fail=$((fail+1)); failed="$failed cli"
fi
# Standard library sweep: every value the stock .mli files declare
# for the vendored modules, one sample expression each, stock 4.14.1
# against ours line by line. Coverage and pass rate print as
# readings, not just a green tick.
if python3 "$HERE/test/stdlib_sweep.py" > "$WORK/sweep.log" 2>&1; then
  echo "ok   $(cat "$WORK/sweep.log")"; pass=$((pass+1))
else
  echo "FAIL sweep"; sed 's/^/  /' "$WORK/sweep.log"
  fail=$((fail+1)); failed="$failed sweep"
fi
# IO and Sys differential harness: each case runs stock and ours in
# fresh directories and compares stdout, stderr, exit code and the
# whole resulting tree, with stdin fed by pipe and by redirection.
if python3 "$HERE/test/run_io.py" > "$WORK/io.log" 2>&1; then
  echo "ok   io: $(tail -n 1 "$WORK/io.log")"; pass=$((pass+1))
else
  echo "FAIL io"; sed 's/^/  /' "$WORK/io.log"
  fail=$((fail+1)); failed="$failed io"
fi
# The collector: stress programs in a capped heap with poisoned
# dead blocks, the old corpus shapes collecting on every
# allocation, and the mechanical root-discipline gate over the
# hand-written runtime.
if python3 "$HERE/test/gc_gate.py" > "$WORK/gc_gate.log" 2>&1; then
  echo "ok   $(cat "$WORK/gc_gate.log")"; pass=$((pass+1))
else
  echo "FAIL gc-gate"; sed 's/^/  /' "$WORK/gc_gate.log"; fail=$((fail+1)); failed="$failed gc-gate"
fi
# GC pressure, the light shape: the moving-hazard programs (old-to-
# young writes, half-built blocks, fake pointers, Marshal, blocking
# IO under a collecting thread) with a 64 KiB nursery trigger and
# poison, calibrated so a switch that stopped working fails instead
# of passing quietly. The merge-gate shape -- every allocation, the
# whole corpus, the generational modes -- is test/gc_pressure.py
# --full, which is long on purpose and not this gate's job.
if python3 "$HERE/test/gc_pressure.py" --mode tiny --suite pressure > "$WORK/gc_pressure.log" 2>&1; then
  echo "ok   gc-pressure: $(tail -n 2 "$WORK/gc_pressure.log" | head -n 1)"; pass=$((pass+1))
else
  echo "FAIL gc-pressure"; sed 's/^/  /' "$WORK/gc_pressure.log"
  fail=$((fail+1)); failed="$failed gc-pressure"
fi
# Marshal interop: stock and ours each write a stream of values, the
# files must be byte-identical, and each side reads the other's.
if python3 "$HERE/test/marshal_interop.py" > "$WORK/marshal.log" 2>&1; then
  echo "ok   $(cat "$WORK/marshal.log")"; pass=$((pass+1))
else
  echo "FAIL marshal-interop"; sed 's/^/  /' "$WORK/marshal.log"; fail=$((fail+1)); failed="$failed marshal-interop"
fi
# The collector's numeric contract: heap_words really shrinks at a
# compaction, space_overhead paces, max_overhead is a brake,
# major_slice makes bounded progress, stat collects nothing, and a
# user-sized allocation or a deep recursion is catchable.
if python3 "$HERE/test/gc_policy.py" > "$WORK/gc_policy.log" 2>&1; then
  echo "ok   gc-policy: $(tail -n 1 "$WORK/gc_policy.log")"; pass=$((pass+1))
else
  echo "FAIL gc-policy"; sed 's/^/  /' "$WORK/gc_policy.log"
  fail=$((fail+1)); failed="$failed gc-policy"
fi
if python3 "$HERE/test/run_gc.py" > "$WORK/gc.log" 2>&1; then
  echo "ok   $(cat "$WORK/gc.log")"; pass=$((pass+1))
else
  echo "FAIL gc"; sed 's/^/  /' "$WORK/gc.log"; fail=$((fail+1)); failed="$failed gc"
fi
# Unix differential harness: the cases in test/unix/ against stock
# with unix.cma, trees and permission bits included. A declared
# known failure is counted as known, never as passed, and an
# unexpected pass fails the gate; the fc548aa pin cleared the last
# one, the bidirectional socketpair pipe.
if python3 "$HERE/test/run_unix.py" > "$WORK/unix.log" 2>&1; then
  echo "ok   unix: $(tail -n 1 "$WORK/unix.log")"; pass=$((pass+1))
else
  echo "FAIL unix"; sed 's/^/  /' "$WORK/unix.log"
  fail=$((fail+1)); failed="$failed unix"
fi
# The scale shapes a large real program has: flat data tables too big
# for one function, snapshots as thousands of literals under
# String.concat, aliases to standard library modules, and enough
# initialization chunks and units that main has to segment its calls.
if python3 "$HERE/test/scale.py" > "$WORK/scale.log" 2>&1; then
  echo "ok   $(cat "$WORK/scale.log")"; pass=$((pass+1))
else
  echo "FAIL scale"; sed 's/^/  /' "$WORK/scale.log"
  fail=$((fail+1)); failed="$failed scale"
fi
# Separate assembly and linking, where an object boundary could
# show: cross-unit slots and exceptions, functors, the collector,
# fine budgets cutting inside units, --no-dce, segmented
# initialization with an uncaught exception inside a segment, the
# cache, and the guards that refuse a backend shape the splitter
# cannot carry. The single-file path above is the control.
if python3 "$HERE/test/seplink.py" > "$WORK/seplink.log" 2>&1; then
  echo "ok   seplink: $(tail -n 1 "$WORK/seplink.log")"; pass=$((pass+1))
else
  echo "FAIL seplink"; sed 's/^/  /' "$WORK/seplink.log"
  fail=$((fail+1)); failed="$failed seplink"
fi
# The compile-time cuts, for the ways a cache can lie: .cmi bytes
# against the serial compile, early cutoff in both directions, a
# warm rebuild, an edit after a hit not poisoning the cached .sa,
# and the splitter's label guard still refusing what it must.
if python3 "$HERE/test/compile_perf.py" > "$WORK/compile_perf.log" 2>&1; then
  echo "ok   compile-perf: $(tail -n 1 "$WORK/compile_perf.log")"; pass=$((pass+1))
else
  echo "FAIL compile-perf"; sed 's/^/  /' "$WORK/compile_perf.log"
  fail=$((fail+1)); failed="$failed compile-perf"
fi
# The forkservers' .cmi cache, held to byte reproducibility: the
# same project at one job and at four, cache on, pool off, and
# each hot layer deleted under the others writes the same .cmi
# bytes and the same SA, and an unrelated interface edit leaves a
# neighbour's .cmi alone.
if python3 "$HERE/test/cmi_repro.py" > "$WORK/cmi_repro.log" 2>&1; then
  echo "ok   cmi-repro: $(tail -n 1 "$WORK/cmi_repro.log")"; pass=$((pass+1))
else
  echo "FAIL cmi-repro"; sed 's/^/  /' "$WORK/cmi_repro.log"
  fail=$((fail+1)); failed="$failed cmi-repro"
fi
# The link order the graph script computes from ocamldep -modules,
# against stock ocamldep -sort: the sweep reversal a textbook
# topological sort would get wrong, interfaces and lone .mli files,
# cycles, and seeded random graphs. The order is observable, so a
# legal-but-different one would quietly throw every cache away.
if python3 "$HERE/test/dep_order.py" > "$WORK/dep_order.log" 2>&1; then
  echo "ok   dep-order: $(tail -n 1 "$WORK/dep_order.log")"; pass=$((pass+1))
else
  echo "FAIL dep-order"; sed 's/^/  /' "$WORK/dep_order.log"
  fail=$((fail+1)); failed="$failed dep-order"
fi
# The unit cache: a body edit recompiles one unit, a table edit
# reaches its consulters and no one else, an interface change under
# a hidden body still lands, and the cached parallel .sa matches
# the cacheless serial one byte for byte.
if python3 "$HERE/test/unit_cache.py" > "$WORK/unit_cache.log" 2>&1; then
  echo "ok   unit-cache: $(tail -n 1 "$WORK/unit_cache.log")"; pass=$((pass+1))
else
  echo "FAIL unit-cache"; sed 's/^/  /' "$WORK/unit_cache.log"
  fail=$((fail+1)); failed="$failed unit-cache"
fi
# Incremental DCE and the split index: dropping and restoring the
# last reference to a library moves the kept set in a unit whose
# summary hit, growth past a slot region prints the right offsets,
# every cached .sa matches the uncached one byte for byte, and the
# splitter's index chunks match its text chunks.
if python3 "$HERE/test/dce_cache.py" > "$WORK/dce_cache.log" 2>&1; then
  echo "ok   dce-cache: $(tail -n 1 "$WORK/dce_cache.log")"; pass=$((pass+1))
else
  echo "FAIL dce-cache"; sed 's/^/  /' "$WORK/dce_cache.log"
  fail=$((fail+1)); failed="$failed dce-cache"
fi
# Shape-gated DCE reuse: a literal edit reuses the saved kept set
# and partition while the new literal lands in the product, and a
# call-target edit moves the projection and falls back loudly.
if python3 "$HERE/test/shape_dce.py" > "$WORK/shape_dce.log" 2>&1; then
  echo "ok   shape-dce: $(tail -n 1 "$WORK/shape_dce.log")"; pass=$((pass+1))
else
  echo "FAIL shape-dce"; sed 's/^/  /' "$WORK/shape_dce.log"
  fail=$((fail+1)); failed="$failed shape-dce"
fi
# Shape projection audit at SA level: the init-removal literal,
# the preamble identity, bare call edges, comment references and
# the export shape, each seeded then edited against a fresh build.
if python3 "$HERE/test/shape_projection.py" > "$WORK/shape_projection.log" 2>&1; then
  echo "ok   shape-projection: $(tail -n 1 "$WORK/shape_projection.log")"; pass=$((pass+1))
else
  echo "FAIL shape-projection"; sed 's/^/  /' "$WORK/shape_projection.log"
  fail=$((fail+1)); failed="$failed shape-projection"
fi
# Chunk identity from kept digests (index v3): every input the
# identity might miss is a silent stale object, so the corpus walks
# them -- body and dead-line edits, kept-set moves, slot regions,
# SA_* toggles, a replaced backend, deleted chunk files, tampered
# stamps, budgets, the linker, v2 and malformed indexes, and the
# DCE extras through synthetic fragments.
if python3 "$HERE/test/chunk_identity.py" > "$WORK/chunk_identity.log" 2>&1; then
  echo "ok   chunk-identity: $(tail -n 1 "$WORK/chunk_identity.log")"; pass=$((pass+1))
else
  echo "FAIL chunk-identity"; sed 's/^/  /' "$WORK/chunk_identity.log"
  fail=$((fail+1)); failed="$failed chunk-identity"
fi
# The fast content digest that replaced MD5 for section and span
# identity: shape, determinism, byte and length sensitivity, and
# substring agreement, because a digest that misses an input is a
# silent stale cache entry.
if python3 "$HERE/test/content_digest.py" > "$WORK/content_digest.log" 2>&1; then
  echo "ok   content-digest: $(tail -n 1 "$WORK/content_digest.log")"; pass=$((pass+1))
else
  echo "FAIL content-digest"; sed 's/^/  /' "$WORK/content_digest.log"
  fail=$((fail+1)); failed="$failed content-digest"
fi
# notty and the Printexc deviations: the pure core and the Unix
# surface against stock building the same vendored sources, winsize
# and raw input on a real pty, Term.create working over the
# default-on signal exit, and the honest gap (no recorded
# backtrace) pinned as ours so landing it turns this red on purpose.
if python3 "$HERE/test/printexc_notty/run.py" > "$WORK/printexc_notty.log" 2>&1; then
  echo "ok   printexc-notty: $(tail -n 1 "$WORK/printexc_notty.log")"; pass=$((pass+1))
else
  echo "FAIL printexc-notty"; sed 's/^/  /' "$WORK/printexc_notty.log"
  fail=$((fail+1)); failed="$failed printexc-notty"
fi
# Signals, exact termios and the pty master against the real pinned
# backend; only the kernel mask and itimers still ride a C shim,
# because those exits do not exist yet and the shim refuses to
# outlive them. See test/signals/run.py.
if python3 "$HERE/test/signals/run.py" > "$WORK/signals.log" 2>&1; then
  echo "ok   signals: $(grep -c '^PASS' "$WORK/signals.log") passed"; pass=$((pass+1))
else
  echo "FAIL signals"; sed 's/^/  /' "$WORK/signals.log"
  fail=$((fail+1)); failed="$failed signals"
fi
# The thread corpus against stock, plus the smoke programs.
if python3 "$HERE/test/threads/run.py" > "$WORK/threads.log" 2>&1; then
  echo "ok   threads: $(tail -n 1 "$WORK/threads.log")"; pass=$((pass+1))
else
  echo "FAIL threads"; sed 's/^/  /' "$WORK/threads.log"
  fail=$((fail+1)); failed="$failed threads"
fi
# The spawn transform in its disabled state: the recognizer hits the
# whitelist shapes with the right plan and refuses every ruled-out
# shape by name, while the SA stays byte-identical with the census on
# or off and the program still runs as stock runs it.
if python3 "$HERE/test/spawn_disabled.py" > "$WORK/spawn_disabled.log" 2>&1; then
  echo "ok   spawn-disabled: $(tail -n 1 "$WORK/spawn_disabled.log")"; pass=$((pass+1))
else
  echo "FAIL spawn-disabled"; sed 's/^/  /' "$WORK/spawn_disabled.log"
  fail=$((fail+1)); failed="$failed spawn-disabled"
fi
# The .cmi scope: one build, one directory the parent creates before
# anything forks and removes on the way out, instead of the shared
# /tmp/ocaml_sa_<unit> names concurrent builds truncated for each
# other. Poison at the old names goes unread and untouched, and a
# kept scope's bytes do not depend on where it sits.
if python3 "$HERE/test/prefix_scope.py" > "$WORK/prefix_scope.log" 2>&1; then
  echo "ok   prefix-scope: $(tail -n 1 "$WORK/prefix_scope.log")"; pass=$((pass+1))
else
  echo "FAIL prefix-scope"; sed 's/^/  /' "$WORK/prefix_scope.log"
  fail=$((fail+1)); failed="$failed prefix-scope"
fi
# The bundle as a job: a miss keeps one slot while typing runs around
# it, waiters hand their slot back until the tables land, and the
# .cmi and SA bytes match the serial build of the same binary.
if python3 "$HERE/test/bundle_overlap.py" > "$WORK/bundle_overlap.log" 2>&1; then
  echo "ok   bundle-overlap: $(tail -n 1 "$WORK/bundle_overlap.log")"; pass=$((pass+1))
else
  echo "FAIL bundle-overlap"; sed 's/^/  /' "$WORK/bundle_overlap.log"
  fail=$((fail+1)); failed="$failed bundle-overlap"
fi
# ocaml_sa_aes_gcm in the mainline frontend: bear's exits behind the
# sqrequest seam, vectors and loud statuses held, inputs rooted
# across the output allocation under churn.
if python3 "$HERE/test/aes_gcm.py" > "$WORK/aes_gcm.log" 2>&1; then
  echo "ok   $(cat "$WORK/aes_gcm.log")"; pass=$((pass+1))
else
  echo "FAIL aes-gcm"; sed 's/^/  /' "$WORK/aes_gcm.log"
  fail=$((fail+1)); failed="$failed aes-gcm"
fi
# COMDAT guard: the separate-link object guard admits only the
# exact backend section shape. Landed 2026-12-26, wired into the
# gate 2026-12-28 after gate_coverage_audit found it unrun.
if python3 "$HERE/test/comdat_guard.py" > "$WORK/comdat_guard.log" 2>&1; then
  echo "ok   comdat-guard: $(tail -n 1 "$WORK/comdat_guard.log")"; pass=$((pass+1))
else
  echo "FAIL comdat-guard"; sed 's/^/  /' "$WORK/comdat_guard.log"
  fail=$((fail+1)); failed="$failed comdat-guard"
fi
# Single-function size gate: sci warns past 2000 lines and refuses
# past 5000, and the frontend splits rather than asking the backend
# to raise anything. Every .sa this run generated gets measured.
if python3 "$HERE/test/fn_size.py" > "$WORK/fn_size.log" 2>&1; then
  echo "ok   $(cat "$WORK/fn_size.log")"; pass=$((pass+1))
else
  echo "FAIL fn-size"; sed 's/^/  /' "$WORK/fn_size.log"
  fail=$((fail+1)); failed="$failed fn-size"
fi
echo
echo "$pass passed; $fail failed${failed:+; failed:$failed}"
[ "$fail" = 0 ]
