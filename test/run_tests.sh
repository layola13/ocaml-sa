#!/usr/bin/env bash
# Differential tests: reference is the stock OCaml 4.14.1 (the locked
# blueprint version), never our own
# compiler's output. Stdout compared byte for byte, exit codes too.
set -uo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$HERE/test/_work"; mkdir -p "$WORK"
(cd "$HERE" && dune build -j 2) || exit 1
pass=0; fail=0; failed=""
for src in "$HERE"/test/corpus/*.ml; do
  n="$(basename "$src" .ml)"
  ocaml "$src" > "$WORK/$n.ref" 2>"$WORK/$n.ref.err"; ref_code=$?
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
  [n1_cyclic]="recursive value xs"
  [n2_closure]="labelled or optional parameter (not in this slice)"
  [n3_stdlib_string]="Stdlib.String.uppercase_ascii (the standard library comes after basic syntax"
  [n4_partial]="labelled or optional parameter (not in this slice)"
  [n5_list]="Stdlib.List.length (modules and the standard library come after basic syntax)"
  [n6_type_error]="has type bool but an expression was expected of type"
  [n7_unbound]="Unbound value nosuch_name"
  [n8_string_closure]="Stdlib.String.uppercase_ascii (the standard library comes after basic syntax"
  [n9_array]="array (arrays come with the mutable-state section)"
  [n11_unsafe]="Stdlib.Bytes.unsafe_get"
  [n12_global_in_func]="modules (not in this slice)"
  [n13_polyvariant]="polymorphic variant"
  [n10_float]="float in parameter x of f"
  [n14_fun_protect]="labelled or optional argument (not in this slice)"
)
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
  ocamlc -w -8 -o "$WORK/$n.refbin" "$WORK/$n.ml" > "$WORK/$n.refbuild.log" 2>&1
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
echo
echo "$pass passed; $fail failed${failed:+; failed:$failed}"
[ "$fail" = 0 ]
