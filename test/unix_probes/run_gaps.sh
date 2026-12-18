#!/usr/bin/env bash
# Build and run the gaps-line probes (gen_gaps.py) against a backend
# that has the SIGPIPE startup fix; 32c649e is the default because
# the SIGPIPE-after-exec reading means nothing on 4f3e917.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SA="${OCAML_SCI:-$HERE/../../../ocaml-sci-32c/_build/default/bin/main.exe}"
cd "$HERE"
python3 gen_gaps.py || exit 1
for n in exec1 exec2 exec3 pty pgrp; do
  "$SA" build-asm "$n.sa" -o "$n.s" || { echo "build $n failed"; exit 1; }
  as -o "$n.o" "$n.s" && ld -o "$n" "$n.o" || exit 1
done
d="$(mktemp -d /tmp/unix-gaps-XXXXXX)"
( cd "$d"; mkdir adir; echo hi > plain; printf 'echo shellscript\n' > s.sh; chmod +x s.sh
  printf '#!/nosuch/interp\necho x\n' > bad.sh; chmod +x bad.sh )
for n in exec1 exec2 exec3 pty pgrp; do
  echo "=== $n"
  ( cd "$d" && KOMODO_INH=from-shell timeout 15 "$HERE/$n" ) > "$HERE/$n.out" 2>&1
  echo "exit=$?" >> "$HERE/$n.out"
  if [ "$n" = pgrp ] && [ -f "$d/gc.pid" ]; then
    gc=$(cat "$d/gc.pid")
    if kill -0 "$gc" 2>/dev/null; then echo "grandchild $gc ALIVE" >> "$HERE/$n.out"; kill -9 "$gc";
    else echo "grandchild $gc dead" >> "$HERE/$n.out"; fi
  fi
  cat "$HERE/$n.out"
done
rm -rf "$d"
