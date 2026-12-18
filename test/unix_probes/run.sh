#!/usr/bin/env bash
# Build and run the Unix backend probes. The backend binary is the
# only toolchain this needs, so the probes work even when the OCaml
# toolchain has been wiped again. Fixtures live in a fresh temp dir
# and the programs run as nobody, because this machine is root and
# root makes every permission reading a lie.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SA="${OCAML_SCI:-$HERE/../../../ocaml-sci-4f3/_build/default/bin/main.exe}"
cd "$HERE"
python3 gen.py || exit 1
for n in fs pipeproc misc sigpipe net spawn2; do
  "$SA" check "$n.sa" > "$n.check" 2>&1 || { echo "check $n failed"; cat "$n.check"; exit 1; }
  "$SA" build-asm "$n.sa" -o "$n.s" || exit 1
  as -o "$n.o" "$n.s" && ld -o "$n" "$n.o" || exit 1
done

run_one() {
  local n="$1"
  local d
  d="$(mktemp -d /tmp/unix-probe-XXXXXX)"
  (
    cd "$d"
    printf 'abcde' > f1; chmod 640 f1
    mkdir adir; printf 'in\n' > adir/inside
    ln -s f1 lnk
    ln -s adir dlnk
    ln -s nosuch broken
    ln -s "$(python3 -c 'print("x"*600)')" longlnk
    mkfifo fifo1; chmod 640 fifo1
  )
  cp "$HERE/$n" "$d/prog"; chmod 755 "$d/prog"
  chown -R nobody:nogroup "$d"
  chmod 755 "$d"
  echo "=== $n (as nobody, in $d)"
  ( cd "$d" && KOMODO_INH=from-shell setpriv --reuid=nobody --regid=nogroup --clear-groups \
      timeout 20 "$d/prog" ) > "$HERE/$n.out" 2>&1
  echo "exit=$?" >> "$HERE/$n.out"
  ls -la "$d" >> "$HERE/$n.out" 2>&1
  [ -f "$d/redir.txt" ] && { echo "--- redir.txt"; cat "$d/redir.txt"; } >> "$HERE/$n.out"
  cat "$HERE/$n.out"
  rm -rf "$d"
}

for n in fs pipeproc misc sigpipe net spawn2; do run_one "$n"; done
