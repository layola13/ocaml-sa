#!/usr/bin/env bash
# OCaml -> SA -> ASM -> executable, one command.
# usage: ./compile.sh prog.ml [-o prog]
#        ./compile.sh --project DIR [-o prog]
#        ./compile.sh --separate --project DIR [-o prog]
#
# A project is the .ml and .mli files at the top of DIR. ocamldep
# decides the order and reports dependency cycles with the official
# diagnostic, then stock ocamlc writes the .cmi files, so interface
# mismatches are the official ones too. Our compiler type-checks each
# implementation itself through compiler-libs, because code
# generation needs the Typedtree, and links every unit into one .sa
# in that same dependency order.
set -euo pipefail
# The backend recurses over the whole .sa file and overflows the
# default 8MiB stack once a program passes roughly 180k lines,
# which the GC's mirror stores made ordinary (the Printf matrix
# found it). A bigger stack is the workaround until bear makes
# that walk tail-recursive; the gap went to the relay.
ulimit -s 262144 || true
HERE="$(cd "$(dirname "$0")" && pwd)"
SA="${OCAML_SCI:-$HERE/../ocaml-sci-cab/_build/default/bin/main.exe}"
[ -x "$HERE/_build/default/bin/main.exe" ] || (cd "$HERE" && dune build -j 2)
# Separate assembly: the frontend and DCE still see the whole
# program, and the cut lands where the scale probe found the wall,
# between DCE and the backend. scripts/split_units.py explains the
# symbol convention and docs/SEPLINK.md carries the readings.
# OCAML_SA_JOBS sets the parallelism, OCAML_SA_UNIT_LINES and
# OCAML_SA_UNIT_FUNCS the chunk budget, OCAML_SA_SEPARATE_STATS=1
# prints the summary.
SEPARATE="${OCAML_SA_SEPARATE:-}"
while [ "${1:-}" = "--separate" ] || [ "${1:-}" = "--single" ]; do
  if [ "$1" = "--separate" ]; then SEPARATE=1; else SEPARATE=""; fi
  shift
done

# Vendored libraries (notty and uutf today, under libraries/) have no
# stock .cmi to type-check against, so this script builds theirs
# from the vendored .mli files with stock ocamlc, exactly as it
# builds a project's. The grep only decides whether to bother: a
# false positive from a string or a comment costs a few .cmi files,
# while the compiler itself decides what a program actually uses by
# scanning Typedtree paths. Units go in dependency order, and a
# stamp file keeps a warm cache from rebuilding them on every run;
# touching any vendored .mli rebuilds the set.
LIB_CMI="$HERE/_build/ocaml-sa-libraries"
LIB_INC=()
prepare_libraries() {
  if grep -qwE 'Notty|Notty_unix|Uutf' "$@" 2>/dev/null; then
    mkdir -p "$LIB_CMI"
    local stamp="$LIB_CMI/.stamp"
    local need=0
    [ -f "$stamp" ] || need=1
    if [ "$need" = 0 ]; then
      local f
      for f in "$HERE"/libraries/*/*.mli; do
        [ "$f" -nt "$stamp" ] && need=1
      done
    fi
    if [ "$need" = 1 ]; then
      local unix_inc=()
      if [ -d "$(ocamlc -where)/unix" ]; then unix_inc=(-I +unix); fi
      local m
      for m in uutf/uutf notty/notty_uucp_data notty/notty_uucp \
               notty/notty_grapheme_cluster notty/notty notty/notty_unix; do
        ocamlc -c "${unix_inc[@]}" -I "$LIB_CMI" \
          -o "$LIB_CMI/$(basename "$m").cmi" "$HERE/libraries/$m.mli"
      done
      touch "$stamp"
    fi
    LIB_INC=(-I "$LIB_CMI")
    export OCAML_SA_LIBRARY_CMI="$LIB_CMI"
  fi
}

if [ "${1:-}" = "--project" ]; then
  DIR="$(cd "$2" && pwd)"; shift 2
  OUT="$DIR/main"
  if [ "${1:-}" = "-o" ]; then OUT="$2"; fi
  BUILD="$DIR/_ocaml_sa_build"; mkdir -p "$BUILD"
  cd "$DIR"
  shopt -s nullglob
  FILES=(./*.ml ./*.mli)
  # Unix lives in the standard library's unix subdirectory on some
  # installs, and the stock tools in this pipeline need telling so,
  # or a project that mentions Unix or Thread fails here before our compiler
  # ever sees it. Debian's layout is flat (unix.cmi sits in the
  # standard library directory itself) and there -I +unix is a hard
  # error, so the flag goes on only when the directory exists. Our
  # own driver finds the directory itself either way.
  UNIX_INC=()
  if [ -d "$(ocamlc -where)/unix" ]; then UNIX_INC=(-I +unix); fi
  if [ -d "$(ocamlc -where)/threads" ]; then UNIX_INC+=(-I +threads); fi
  prepare_libraries "${FILES[@]}"
  # The .cmi phase and the frontend both go through their drivers
  # now. scripts/project_cmi.py keeps ocamldep -sort as the authority
  # on order and cycles, then schedules stock ocamlc by the real
  # dependency graph, stops implementations after typing (the .cmo
  # had no consumer), and caches each unit on its source plus its
  # dependencies' .cmi digests, which is what makes a comment-only
  # edit stop at the edited file. scripts/frontend_cache.py caches
  # the whole-program frontend on everything it reads; an edit still
  # reruns it, because global counters renumber downstream units,
  # and split_units.py supplies the cutoff when the .sa does not
  # move. OCAML_SA_TIMING=1 prints every phase, OCAML_SA_NO_CACHE=1
  # turns both caches off, OCAML_SA_JOBS sets the width.
  # docs/COMPILE-PERF.md has the readings.
  CMI_ARGS=(python3 "$HERE/scripts/project_cmi.py" "$DIR" --build "$BUILD"
            --unix-inc "${UNIX_INC[*]:-}" --mls-out "$BUILD/.mls" --deps-out "$BUILD/.deps")
  INC_ARGS=(--include "$BUILD")
  if [ "${#LIB_INC[@]}" -gt 0 ]; then
    CMI_ARGS+=(--include "${LIB_INC[1]}")
    INC_ARGS+=(--include "${LIB_INC[1]}")
  fi
  "${CMI_ARGS[@]}"
  mapfile -t MLS < "$BUILD/.mls"
  INPUT_ARGS=()
  for f in "${MLS[@]}"; do INPUT_ARGS+=(--input "$f"); done
  python3 "$HERE/scripts/frontend_cache.py" --here "$HERE" \
    --out "$OUT.sa" --cache-dir "$BUILD/.frontend-cache" \
    "${INC_ARGS[@]}" "${INPUT_ARGS[@]}" -- \
    "$HERE/_build/default/bin/main.exe" --unit-cache "$BUILD/.unit-cache" --deps "$BUILD/.deps" -I "$BUILD" "${MLS[@]}" -o "$OUT.sa"
else
  IN="$1"; shift || true
  OUT="${IN%.ml}"
  if [ "${1:-}" = "-o" ]; then OUT="$2"; fi
  prepare_libraries "$IN"
  "$HERE/_build/default/bin/main.exe" "$IN" -o "$OUT.sa"
fi
if [ -n "$SEPARATE" ]; then
  python3 "$HERE/scripts/split_units.py" "$OUT.sa" --backend "$SA" --out "$OUT"
else
  "$SA" build-asm "$OUT.sa" -o "$OUT.s"
  as -o "$OUT.o" "$OUT.s"
  ld -o "$OUT" "$OUT.o"
fi
echo "$OUT"
