#!/usr/bin/env bash
# OCaml -> SA -> ASM -> executable, one command.
# usage: ./compile.sh prog.ml [-o prog]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SA="${OCAML_SCI:-$HERE/../ocaml-sci-bear/_build/default/bin/main.exe}"
IN="$1"; shift || true
OUT="${IN%.ml}"
if [ "${1:-}" = "-o" ]; then OUT="$2"; fi
[ -x "$HERE/_build/default/bin/main.exe" ] || (cd "$HERE" && dune build -j 2)
"$HERE/_build/default/bin/main.exe" "$IN" -o "$OUT.sa"
"$SA" build-asm "$OUT.sa" -o "$OUT.s"
as -o "$OUT.o" "$OUT.s"
ld -o "$OUT" "$OUT.o"
echo "$OUT"
