#!/usr/bin/env bash
# OCaml -> SA -> ASM -> executable, one command.
# usage: ./compile.sh prog.ml [-o prog]
#        ./compile.sh --project DIR [-o prog]
#        ./compile.sh --separate --project DIR [-o prog]
#        ./compile.sh --separate prog.ml [-o prog]
#        ./compile.sh --single --project DIR [-o prog]
#        ./compile.sh --single prog.ml [-o prog]
#        ./compile.sh --chunks-only --project DIR [-o prog]
#        ./compile.sh --chunks-only prog.ml [-o prog]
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
# The backend pin is bear-ocaml-asm 81e801c, raised from e81e0c6
# for the TLS handshake exits (sa_x25519, sa_ecdsa_p384_verify
# and its prehashed form) plus the mulmod first cut behind
# P-384; e81e0c6 stays an ancestor, so the epoll root fix
# rides along. Below that, e81e0c6 was raised from fa494bc
# for the epoll root fix (fd-encoded epoll handles, the 16-slot
# table dropped): with it the frontend select gate that kept the
# backend below its blindness threshold comes out, muse ruled in
# relay 83765 after light and MCP20 A/B readings. Below that,
# fa494bc was raised from 15c5217
# for the dual-alias extern contract: cross-unit declarations are
# colon-less @export and name the sa_f_ symbol, ordinary definitions
# no longer emit bare aliases, and the backend's synthesized
# ocaml_modify_slow call names sa_f_ocaml_modify_slow even when the
# chunk never declares it. muse ruled the raise in relay 79333.
# Below that, 15c5217 was raised from cf62ab5
# after the candidate chain past cf62ab5 was read segment by
# segment (gate plus listening three rounds each): every segment
# 231 passed / 1 failed with the one red the expected sweep red,
# listening medians inside noise, and the tail segment 15c5217
# itself 232/0 with the sweep green -- its read_artifact_opt
# drops the source cap on cache-hit and store read-back, which
# is what the sweep red was. No startup gain is claimed for the
# chain; muse ruled the pin landed in relay 76491 on the
# correctness reading. Below that, cf62ab5 was raised from 6dfa456
# after pin seg46-53 were each cold-compiled against pristine
# ococ 0.1.48 (ab1e441) and recovered cold_rc=0 with smoke ok
# (seg53 cf62ab5 itself: build 32s, wall 143.68s under load,
# user 101.35 sys 32.13, bin 94704368B); muse ruled the pin
# landed in relay 69923, with this default and CI in sync --
# CI had lagged at f4454a7 while this default sat at 6dfa456.
# Below that, 6dfa456 was raised from 54dc542
# for the pty retest (bear 67809): sa_pty_spawn and
# sa_pty_spawn_cwd stage argv in an mmap sized to the vector
# (4096 entries, 1MiB one string, 4MiB total, ERR_NOMEM past
# that) instead of the unchecked 7.9KB area an ordinary server
# environment overflowed, and stdlib/unix.ml's spawn budget now
# mirrors those caps. The chain from 54dc542 also brings the
# store ^reg move (947c9d5), the atomic_store ^reg move
# (051aef8) and the direct-.o encoder cuts (504a75f, 5ab3af2,
# d7068cf); those were queued pin raises, so this raise carries
# them together and the acceptance readings say so. Below that,
# 54dc542 made a view Assign a move in the referee, rejecting
# mut-view aliasing; the frontend only emits i64/ptr, and a scan
# of the 336 .sa files from the ococ 0.1.48 build found view
# only in string literals, so generated code has no view-copy
# pattern for that change to bite on.
# The f4454a7-to-5333edd chain brings the cache_key single-file
# fast path (5333edd), the double-take slot fix (7ea9b79), the
# term_restore and unsetenv exits (a9b027e), the depth-2 frame
# fix (26feb8c) and the http buffer work, on top of what the
# f4454a7 raise brought: the srem-by-a-power-of-two fix
# (5dd6ed3), direct
# .o emission (7fc4ec6) with the movsx m32 shape (0c78d59) and
# the encoder cuts after it, on top of everything f8a20a0 had:
# batch build-asm with its content cache (9449e68), leaf inlining,
# constant propagation and the template data. Batch mode is
# load-bearing below, so an older backend fails loudly in the
# splitter rather than quietly taking a slower path.
SA="${OCAML_SCI:-$HERE/../ocaml-sci-81e801c/_build/default/bin/main.exe}"
# Constant propagation stays off, now for compile time rather than
# correctness. It was off because the backend's strength
# reduction for a signed remainder by a power of two (6f6596c)
# was wrong and constprop turned our register divisors into the
# immediates that reach it; bear fixed that in 5dd6ed3, and the
# raise retested with the switch actually removed -- the srem
# corpus, an extended srem/sdiv sweep and the arithmetic corpus
# cases match stock 4.14.1 with constprop on, in single, object
# and direct-.o mode. But on the ococ cold build constprop costs
# about 12s of backend work for an 81KB smaller binary, and
# compile time is the priority, so the default stays off. The
# cache keys carry the variable either way; set
# SA_NO_CONSTPROP=0 to opt back in.
export SA_NO_CONSTPROP="${SA_NO_CONSTPROP:-1}"
# Depth-2 transitive inlining (623d977) miscompiles exception
# paths: corpus 33_exn_control and 55_polyvariant_basic segfault
# (exit 139) at the f4454a7 pin, bisect puts 55's first bad at
# 623d977 and 33's at b30fa90 (body 128 / multi 8 widening the
# same shape), and SA_INLINE_DEPTH2=0 alone makes both match
# stock again. Bear's frame fix 26feb8c is in the 5333edd pin;
# the switch stays off until corpus 33/55 retest green with it
# removed at this pin, because the raise itself is this
# section's variable. The backend cache key carries it.
export SA_INLINE_DEPTH2="${SA_INLINE_DEPTH2:-0}"
# Density switches (bear's hark selective port, in the e81e0c6 pin,
# all opt-in upstream) are on by default here. Measured whole on
# ococ 0.1.187 (374 chunks, jobs=1, no backend cache, strip):
# base 111,170,288B; SA_SLOT_SHARE+SA_IMM32_MOV 103,235,216B
# (-7.14%); adding SA_NO_INLINE 88,695,016B (-20.22%) with the
# backend faster too (55.3s against 79.1s, load noted in the
# report) and frame CPU level (keys_steady 4.84 against 4.92
# ms/frame, paced_30ms 4.05 both). Each switch opts out on its
# own: SA_SLOT_SHARE=0, SA_IMM32_MOV=0, SA_NO_INLINE=0.
# Cache safety: the splitter's stamp and the frontend hot cutoff
# carry every SA_* variable, but bear's backend cache key at this
# pin names SA_NO_INLINE and not SA_SLOT_SHARE/SA_IMM32_MOV, so a
# stamp change alone could still be served the other setting's
# object from the backend cache. scripts/split_units.py therefore
# namespaces the backend cache directory by the SA_* digest, and
# the single-file path below does the same; calling the backend
# directly with --cache-dir outside this script is not covered
# until bear adds the two switches to his cache tag.
export SA_SLOT_SHARE="${SA_SLOT_SHARE:-1}"
export SA_IMM32_MOV="${SA_IMM32_MOV:-1}"
export SA_NO_INLINE="${SA_NO_INLINE:-1}"
# DCE mode (user, 2026-12-25): full by default -- unreachable
# items plus intra-function/shadow elimination in the frontend.
# OCAML_SA_DCE=std keeps standard item reachability only (a live
# item whole), =no (or OCAML_SA_NO_DCE=1) turns elimination off.
# Unknown values die here and in the frontend, never silently
# build another tier. The frontend cache key carries the mode.
if [ -z "${OCAML_SA_DCE:-}" ] && [ -n "${OCAML_SA_NO_DCE:-}" ] && [ "${OCAML_SA_NO_DCE}" != "0" ]; then
  OCAML_SA_DCE=no
fi
case "${OCAML_SA_DCE:-full}" in
  full|std|no) export OCAML_SA_DCE="${OCAML_SA_DCE:-full}" ;;
  *) echo "compile.sh: unknown OCAML_SA_DCE '${OCAML_SA_DCE}' (known: full, std, no)" >&2; exit 2 ;;
esac
# Heap arena tier. The backend's SA-level heap is a static .bss
# arena sized by SA_HEAP_MB (MiB, 4..8192, default 256 at the
# pin above), so the default binary reserves about 275MiB of
# virtual address space before main runs -- free on disk (.bss
# is not in the file) but real VA, and the meta beside the arena
# scales with it. The OCaml GC heap is not in this arena (it
# mmaps its own segments), so the tier does not cap OCaml live
# data; what it caps is backend/sa_std allocation, and running
# out is the backend's loud fatal, never a silent truncation.
# ococ keeps the default anyway: its peak is the one that must
# not move. The small tiers cut the reservation where it is
# never grown into -- sqrequest, the TLS helper that ships
# beside ococ, at 64MiB, and small at 32MiB for examples and
# tools (hello measures .bss 288.09MB default, 74.18MB at the
# sqrequest tier, 38.53MB at small, same file size and output). OCAML_SA_TIER picks the tier; an explicit
# SA_HEAP_MB always wins over it, and an unknown tier dies here
# rather than silently building the default. Cache safety needs
# no new work: every stamp and cache key in the pipeline already
# carries each SA_* variable (split_units.py's stamp and backend
# cache namespace, frontend_cache.py's hot cutoff, the digest
# below), and bear's batch cache tag carries SA_HEAP_MB itself,
# which matters because object units bake the numeric bound in
# and must be built with the same value as their runtime object.
case "${OCAML_SA_TIER:-}" in
  ""|ococ) ;;
  sqrequest) export SA_HEAP_MB="${SA_HEAP_MB:-64}" ;;
  small) export SA_HEAP_MB="${SA_HEAP_MB:-32}" ;;
  *) echo "compile.sh: unknown OCAML_SA_TIER '${OCAML_SA_TIER}' (known: ococ, sqrequest, small)" >&2; exit 2 ;;
esac
# Arguments are parsed and validated before the dune build below
# (cli-flag audit 2026-12-28): --help used to be read as an input
# file name, an unknown flag likewise, extra arguments were
# silently ignored, and a missing -o/--project value died on
# set -u -- all after a fresh tree had already paid for a build.
# The shapes in the header are the whole surface.
usage() {
  echo "usage: ./compile.sh [--separate|--single|--chunks-only] prog.ml [-o prog]"
  echo "       ./compile.sh [--separate|--single|--chunks-only] --project DIR [-o prog]"
  echo "       --chunks-only cuts prog.chunks/ (chunk .sa files plus"
  echo "       manifest.json) for a non-asm backend and links nothing"
}
die() { echo "compile.sh: $*" >&2; usage >&2; exit 2; }
SEPARATE="${OCAML_SA_SEPARATE:-}"
CHUNKS_ONLY=""
# Boolean knobs: unset, empty, or 0 is off (env-knob audit 2026-12-28).
if [ "$SEPARATE" = "0" ]; then SEPARATE=""; fi
# Mode flags are last-wins, as --separate/--single already were:
# --chunks-only is separate cutting without the asm backend or
# the link (supply for a non-asm backend, docs/SEPARATE-SUPPLY.md),
# so it sets SEPARATE too, and a later --separate or --single
# takes the supply shape back off.
while [ "${1:-}" = "--separate" ] || [ "${1:-}" = "--single" ] \
   || [ "${1:-}" = "--chunks-only" ]; do
  case "$1" in
    --separate) SEPARATE=1; CHUNKS_ONLY="" ;;
    --single) SEPARATE=""; CHUNKS_ONLY="" ;;
    --chunks-only) SEPARATE=1; CHUNKS_ONLY=1 ;;
  esac
  shift
done
MODE=""; IN=""; DIR=""; OUT=""
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  --project)
    [ $# -ge 2 ] || die "--project needs a directory"
    MODE=project
    DIR="$(cd "$2" 2>/dev/null && pwd)" || die "--project: no such directory: $2"
    shift 2; OUT="$DIR/main" ;;
  "") die "no input file" ;;
  -*) die "unknown option: $1" ;;
  *.ml) MODE=single; IN="$1"; OUT="${IN%.ml}"; shift ;;
  *) die "input must be a .ml file: $1" ;;
esac
if [ "${1:-}" = "-o" ]; then
  [ $# -ge 2 ] || die "-o needs an output path"
  OUT="$2"; shift 2
fi
[ -n "$OUT" ] || die "empty output path"
[ $# -eq 0 ] || die "unexpected argument: $1"
# The output must not be the input file: -o prog.ml used to read
# the source, then let ld (or the splitter, in separate mode)
# write the binary back over it and exit 0, destroying the source
# it just compiled. -ef compares inodes, so a symlink or hardlink
# spelling of the same file is refused too. Chunks-only is exempt:
# there OUT is only a prefix for the .chunks directory and nothing
# is written at OUT itself. The project spelling of this guard
# sits below, where the source list is known.
if [ "$MODE" = single ] && [ -z "$CHUNKS_ONLY" ] && [ "$OUT" -ef "$IN" ]; then
  die "output would overwrite input file: $OUT"
fi
[ -x "$HERE/_build/default/bin/main.exe" ] || (cd "$HERE" && dune build -j 2)
# Separate assembly: the frontend and DCE still see the whole
# program, and the cut lands where the scale probe found the wall,
# between DCE and the backend. scripts/split_units.py explains the
# symbol convention and docs/SEPLINK.md carries the readings.
# OCAML_SA_JOBS sets the parallelism, OCAML_SA_UNIT_LINES and
# OCAML_SA_UNIT_FUNCS the chunk budget, OCAML_SA_SEPARATE_STATS=1
# prints the summary. The backend writes each chunk's .o itself
# by default (--emit-obj, bear 7fc4ec6, in the pin above), with
# a whole-unit fallback to as for a shape its encoder does not
# know; OCAML_SA_DIRECT_O=0 goes back to object text plus as,
# and OCAML_SA_LEGACY_STRIP=1 keeps the old strip path, both for
# bisection. The runtime prelude goes through as in every mode.
# SEPARATE and the mode/input/output are settled by the argument
# parse above the dune build.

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
if [ "$MODE" = project ]; then
  BUILD="$DIR/_ocaml_sa_build"; mkdir -p "$BUILD"
  # bear's batch content cache lives with the project's other
  # caches, so deleting the units directory beside the binary
  # doesn't throw it away. It was opt-in while its cold key
  # computation cost about 109s of CPU on ococ's 321 chunks;
  # bear's 5333edd single-file fast path cut that to about
  # 1.2s (cold cache 31.50s wall against 31.50s no cache on
  # the same 320 chunks, hot 3.18s all hits), so at this pin
  # the cache is back on by default. OCAML_SA_NO_CACHE=1
  # turns it off; scripts/split_units.py carries the detail.
  BACKEND_CACHE_ARGS=(--backend-cache-dir "$BUILD/.backend-cache")
  cd "$DIR"
  shopt -s nullglob
  FILES=(./*.ml ./*.mli)
  # Same guard as the single-file one above, against every project
  # source: --project DIR -o DIR/foo.ml would otherwise link the
  # binary over foo.ml. Checked here, after the cd, so a relative
  # -o is judged where the link will actually write it, and before
  # project_cmi spends anything.
  if [ -z "$CHUNKS_ONLY" ]; then
    for f in "${FILES[@]}"; do
      if [ "$OUT" -ef "$f" ]; then
        die "output would overwrite project source file: $f"
      fi
    done
  fi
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
  # now. scripts/project_cmi.py reads the graph from one ocamldep
  # -modules run, computes -sort's order from it and keeps -sort
  # itself for cycle diagnostics, then schedules stock ocamlc by the real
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
  # Single typing is the default: project_cmi.py stops after the
  # graph, and the frontend worker that checks a unit for its
  # Typedtree writes the unit's .cmi too, so no unit is checked
  # twice and no ocamlc process starts per file. The build directory
  # leaves the frontend cache's includes in this mode, because its
  # .cmi files are this build's outputs, not its inputs.
  # OCAML_SA_STOCK_CMI=1 restores the stock ocamlc phase whole, for
  # bisection and for comparing the two in one tree.
  # docs/SINGLE-TYPING.md has the design and the readings.
  CMI_DIR_ARGS=()
  INC_ARGS=()
  if [ -n "${OCAML_SA_STOCK_CMI:-}" ] && [ "${OCAML_SA_STOCK_CMI}" != "0" ]; then
    INC_ARGS=(--include "$BUILD")
  else
    CMI_ARGS+=(--graph-only)
    CMI_DIR_ARGS=(--cmi-dir "$BUILD")
  fi
  if [ "${#LIB_INC[@]}" -gt 0 ]; then
    CMI_ARGS+=(--include "${LIB_INC[1]}")
    INC_ARGS+=(--include "${LIB_INC[1]}")
  fi
  "${CMI_ARGS[@]}"
  mapfile -t MLS < "$BUILD/.mls"
  INPUT_ARGS=()
  for f in "${MLS[@]}"; do INPUT_ARGS+=(--input "$f"); done
  if [ -n "$SEPARATE" ] && { [ -z "${OCAML_SA_KEEP_SA:-}" ] || [ "${OCAML_SA_KEEP_SA}" = "0" ]; }; then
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
                  --digests "$BUILD/.digests.tsv" "${CMI_DIR_ARGS[@]}"
                  -I "$BUILD" "${MLS[@]}" --split-stream)
    if [ -n "$CHUNKS_ONLY" ]; then
      # Supply run: stream the partition straight into the
      # splitter's chunks-only cut. No backend is named (the
      # consumer's machine may not have one), no hot cutoff is
      # consulted -- that cutoff answers "is the binary current",
      # and this run's product is the chunk directory, which it
      # must actually write -- and no frontend key is promoted,
      # so a later linked build still validates its own cutoff.
      "${FRONTEND_CMD[@]}" | python3 "$HERE/scripts/split_units.py" - \
        --chunks-only --out "$OUT"
      echo "$OUT.chunks"
      exit 0
    fi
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
    "$HERE/_build/default/bin/main.exe" --unit-cache "$BUILD/.unit-cache" --deps "$BUILD/.deps" --digests "$BUILD/.digests.tsv" "${CMI_DIR_ARGS[@]}" -I "$BUILD" "${MLS[@]}" -o "$OUT.sa"
else
  prepare_libraries "$IN"
  "$HERE/_build/default/bin/main.exe" "$IN" -o "$OUT.sa"
fi
if [ -n "$CHUNKS_ONLY" ]; then
  # Single file, or a project under OCAML_SA_KEEP_SA=1: the whole
  # .sa is already beside the output, cut it supply-style and
  # link nothing. The .sa stays -- it is the index's pair and
  # the consumer may want the whole file as well as the chunks.
  python3 "$HERE/scripts/split_units.py" "$OUT.sa" \
    --chunks-only --out "$OUT"
  echo "$OUT.chunks"
  exit 0
elif [ -n "$SEPARATE" ]; then
  python3 "$HERE/scripts/split_units.py" "$OUT.sa" --backend "$SA" --out "$OUT" \
    "${BACKEND_CACHE_ARGS[@]}"
else
  if [ -n "${OCAML_SA_NO_CACHE:-}" ] && [ "${OCAML_SA_NO_CACHE}" != "0" ]; then
    "$SA" build-asm "$OUT.sa" -o "$OUT.s"
  else
    # One file goes through bear's batch cache by default at
    # the 5333edd pin, for the measured reason on the project
    # path above: the key
    # digests the .sa and its dependency manifest plus the
    # backend's own fingerprint, so recompiling an unchanged
    # program copies the .s instead of re-emitting it. Batch
    # mode names the output after the input, which is $OUT.s by
    # construction, and refuses -o for that reason. The cache
    # directory is namespaced by every SA_* variable, spelled the
    # same as scripts/split_units.py's sa_env_digest, because
    # bear's cache key at this pin does not name
    # SA_SLOT_SHARE/SA_IMM32_MOV and this path has no stamp.
    SA_ENV_DIGEST="$(python3 -c 'import hashlib, json, os; print(hashlib.sha256(json.dumps(sorted((k, v) for k, v in os.environ.items() if k.startswith("SA_"))).encode()).hexdigest()[:16])')"
    mkdir -p "$HERE/_build/backend-cache/saenv-$SA_ENV_DIGEST"
    "$SA" build-asm --jobs 1 --cache-dir "$HERE/_build/backend-cache/saenv-$SA_ENV_DIGEST" "$OUT.sa"
  fi
  as -o "$OUT.o" "$OUT.s"
  # The version stamp rides the link as a .note.ocaml_sa section
  # (scripts/version_stamp.py): frontend VERSION, backend pin and
  # heap tier, readable with readelf -n after strip for about 80
  # bytes. Separate mode links the same note from split_units.py.
  python3 "$HERE/scripts/version_stamp.py" --here "$HERE" \
    --backend "$SA" --emit-asm > "$OUT.stamp.s"
  as -o "$OUT.stamp.o" "$OUT.stamp.s"
  ld -o "$OUT" "$OUT.o" "$OUT.stamp.o"
fi
echo "$OUT"
