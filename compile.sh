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
# The backend pin is bear-ocaml-asm f4454a7, raised segment by
# segment from f8a20a0 (65 segments: the 43-segment queue plus the
# extension through direct .o and the movsx fix; relay 66255 and
# the 0.1.31 changelog carry the readings). It brings the verify
# row-direct chain, transitive and wider leaf inlining, the emit
# and classify fusions, child-side cache keying for cold parallel
# batches, and the direct .o encoder behind --emit-obj (the
# splitter still takes the .s path until object mode lands).
# Batch mode is load-bearing below, so an older backend fails
# loudly in the splitter rather than quietly taking a slower path.
SA="${OCAML_SCI:-$HERE/../ocaml-sci-f44/_build/default/bin/main.exe}"
# Constant propagation stays off, now for compile time rather than
# correctness. The signed-remainder-by-power-of-two strength
# reduction that constprop exposed is fixed (5dd6ed3; the srem
# corpus matches stock with constprop on and off), but on the
# ococ 0.1.24 cold build constprop costs about 12s of backend
# work (91.3s against 79.3s at segment 1) for an 81KB smaller
# binary, and compile time is the priority. The cache key carries
# the variable, so no stale .s survives flipping it; set
# SA_NO_CONSTPROP=0 to opt back in.
export SA_NO_CONSTPROP="${SA_NO_CONSTPROP:-1}"
# Depth-2 transitive inlining (623d977) miscompiles exception
# paths: corpus 33_exn_control and 55_polyvariant_basic segfault
# at the f4454a7 pin, bisect puts 55's first bad at 623d977 and
# 33's at b30fa90 (body 128 / multi 8 widening the same shape),
# and SA_INLINE_DEPTH2=0 alone makes both match stock again.
# The gate at the pin is 213 passed / 3 failed with it on. Off
# until bear fixes it; the backend cache key carries the switch.
# Dispatched to bear with the bisect on the relay.
export SA_INLINE_DEPTH2="${SA_INLINE_DEPTH2:-0}"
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
    # The stamp carries the flags, not just its mtime, so adding
    # -no-keep-locs rebuilds a warm cache once instead of mixing
    # located library interfaces with unlocated project ones.
    [ "$(cat "$stamp" 2>/dev/null)" = "-no-keep-locs" ] || need=1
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
        ocamlc -c -no-keep-locs "${unix_inc[@]}" -I "$LIB_CMI" \
          -o "$LIB_CMI/$(basename "$m").cmi" "$HERE/libraries/$m.mli"
      done
      echo "-no-keep-locs" > "$stamp"
    fi
    LIB_INC=(-I "$LIB_CMI")
    export OCAML_SA_LIBRARY_CMI="$LIB_CMI"
  fi
}

BACKEND_CACHE_ARGS=()
if [ "${1:-}" = "--project" ]; then
  DIR="$(cd "$2" && pwd)"; shift 2
  OUT="$DIR/main"
  if [ "${1:-}" = "-o" ]; then OUT="$2"; fi
  BUILD="$DIR/_ocaml_sa_build"; mkdir -p "$BUILD"
  # bear's batch content cache lives with the project's other
  # caches, so deleting the units directory beside the binary
  # doesn't throw it away. scripts/split_units.py says what it
  # catches that the .o stamp can't.
  BACKEND_CACHE_ARGS=(--backend-cache-dir "$BUILD/.backend-cache")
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
  # edit stop at the edited file. scripts/frontend_cache.py keys
  # the whole-program frontend on everything it reads, from the
  # digests the .cmi phase already computed; an edit still reruns
  # it, and split_units.py supplies the cutoff when the chunks do
  # not move. OCAML_SA_TIMING=1 prints every phase,
  # OCAML_SA_NO_CACHE=1 turns both caches off, OCAML_SA_JOBS sets
  # the width. docs/COMPILE-PERF.md has the readings.
  CMI_ARGS=(python3 "$HERE/scripts/project_cmi.py" "$DIR" --build "$BUILD"
            --unix-inc "${UNIX_INC[*]:-}" --mls-out "$BUILD/.mls" --deps-out "$BUILD/.deps"
            --digests-out "$BUILD/.digests.json" --digests-tsv-out "$BUILD/.digests.tsv")
  INC_ARGS=(--include "$BUILD")
  if [ "${#LIB_INC[@]}" -gt 0 ]; then
    CMI_ARGS+=(--include "${LIB_INC[1]}")
    INC_ARGS+=(--include "${LIB_INC[1]}")
  fi
  "${CMI_ARGS[@]}"
  mapfile -t MLS < "$BUILD/.mls"
  INPUT_ARGS=()
  for f in "${MLS[@]}"; do INPUT_ARGS+=(--input "$f"); done
  if [ -n "$SEPARATE" ] && [ -z "${OCAML_SA_KEEP_SA:-}" ]; then
    # Separate linking is the one path where the splitter is the
    # .sa's only reader, so the whole file is never written: the
    # frontend streams DCE's partition index (version 4: the
    # chunks already cut, under OCAML_SA_UNIT_LINES/FUNCS) and the
    # SA straight into the splitter, which compares chunk stamps
    # without a whole-program hash on either side. On the big target that file was 150MB
    # written, read back and hashed twice before the chunk hashes.
    # The hot cutoff is the frontend key plus the splitter's stamp
    # (scripts/frontend_cache.py --check); a comment-only edit
    # misses the key, streams the same chunks, and the splitter
    # skips the backend and ld. OCAML_SA_KEEP_SA=1 keeps the old
    # shape, whole .sa and index beside the binary, for bisection
    # and for handing bear a file.
    # A stale .sa from a KEEP_SA build would sit beside the binary
    # describing an older program; this build does not write one,
    # so it does not leave one either, hot hit included.
    rm -f "$OUT.sa" "$OUT.sa.idx"
    FRONTEND_CMD=("$HERE/_build/default/bin/main.exe"
                  --unit-cache "$BUILD/.unit-cache" --deps "$BUILD/.deps"
                  --digests "$BUILD/.digests.tsv"
                  -I "$BUILD" "${MLS[@]}" --split-stream)
    set +e
    python3 "$HERE/scripts/frontend_cache.py" --here "$HERE" \
      --out "$OUT" --check "$BUILD/.frontend-key" \
      --stamp "$OUT.units/.build-stamp" --backend "$SA" \
      --digests "$BUILD/.digests.json" \
      "${INC_ARGS[@]}" "${INPUT_ARGS[@]}" -- "${FRONTEND_CMD[@]}"
    CHECK_RC=$?
    set -e
    if [ "$CHECK_RC" = 0 ]; then
      echo "$OUT"
      exit 0
    elif [ "$CHECK_RC" != 3 ]; then
      exit "$CHECK_RC"
    fi
    "${FRONTEND_CMD[@]}" | python3 "$HERE/scripts/split_units.py" - \
      --backend "$SA" --out "$OUT" "${BACKEND_CACHE_ARGS[@]}"
    mv "$BUILD/.frontend-key.pending" "$BUILD/.frontend-key"
    echo "$OUT"
    exit 0
  fi
  python3 "$HERE/scripts/frontend_cache.py" --here "$HERE" \
    --out "$OUT.sa" --cache-dir "$BUILD/.frontend-cache" \
    --digests "$BUILD/.digests.json" \
    "${INC_ARGS[@]}" "${INPUT_ARGS[@]}" -- \
    "$HERE/_build/default/bin/main.exe" --unit-cache "$BUILD/.unit-cache" --deps "$BUILD/.deps" --digests "$BUILD/.digests.tsv" -I "$BUILD" "${MLS[@]}" -o "$OUT.sa"
else
  IN="$1"; shift || true
  OUT="${IN%.ml}"
  if [ "${1:-}" = "-o" ]; then OUT="$2"; fi
  prepare_libraries "$IN"
  "$HERE/_build/default/bin/main.exe" "$IN" -o "$OUT.sa"
fi
if [ -n "$SEPARATE" ]; then
  python3 "$HERE/scripts/split_units.py" "$OUT.sa" --backend "$SA" --out "$OUT" \
    "${BACKEND_CACHE_ARGS[@]}"
else
  if [ -n "${OCAML_SA_NO_CACHE:-}" ]; then
    "$SA" build-asm "$OUT.sa" -o "$OUT.s"
  else
    # One file, still through bear's batch cache: the key digests
    # the .sa and its dependency manifest plus the backend's own
    # fingerprint, so recompiling an unchanged program (the gate
    # does this constantly) copies the .s instead of re-emitting
    # it. Batch mode names the output after the input, which is
    # $OUT.s by construction, and refuses -o for that reason.
    "$SA" build-asm --jobs 1 --cache-dir "$HERE/_build/backend-cache" "$OUT.sa"
  fi
  as -o "$OUT.o" "$OUT.s"
  ld -o "$OUT" "$OUT.o"
fi
echo "$OUT"
