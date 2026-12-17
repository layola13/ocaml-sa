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
# Known deviations, locked rather than hidden. Bounds failures and
# functional-value comparison panic
# (exit 133) until the exception section; stock raises
# Invalid_argument and exits 2 uncaught. This check passes only while
# the deviation is exactly that shape, so real exceptions will make
# it fail loudly and force the update.
for src in "$HERE"/test/deviation/*.ml; do
  n="dev_$(basename "$src" .ml)"
  ocaml "$src" > "$WORK/$n.ref" 2> "$WORK/$n.ref.err"; ref_code=$?
  "$HERE/compile.sh" "$src" -o "$WORK/$n" > "$WORK/$n.build.log" 2>&1
  timeout 10 "$WORK/$n" > "$WORK/$n.out" 2> "$WORK/$n.err"; code=$?
  if cmp -s "$WORK/$n.ref" "$WORK/$n.out" && [ "$ref_code" = 2 ] && [ "$code" = 133 ] && grep -q Invalid_argument "$WORK/$n.ref.err"; then
    echo "ok   $n deviation locked (stock Invalid_argument exit 2, ours panic exit 133, same stdout)"; pass=$((pass+1))
  else
    echo "FAIL $n (deviation changed: ref=$ref_code got=$code)"; fail=$((fail+1)); failed="$failed $n"
  fi
done
echo
echo "$pass passed; $fail failed${failed:+; failed:$failed}"
[ "$fail" = 0 ]
