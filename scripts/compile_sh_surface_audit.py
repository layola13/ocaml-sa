#!/usr/bin/env python3
"""Audit: compile.sh's user-facing surface is the claimed one.

compile.sh is the README quick-start entry point, but only its
claims were audited (DCE default, backend pin, compile modes);
its load-bearing lines were not.  Red probe 2026-12-31:
ulimit -s 262144 cut to 8192 -- the stack raise that keeps the
backend from overflowing on programs past roughly 180k lines --
left script_surface, dce_env_claim, compile_mode_claim,
version_pin and env_knob_coverage all green.  The same hole
covers the set -euo pipefail line, the dune build guard, the
frontend/backend invocation lines and the exit-code inventory:
a swallowed failure or a drifted invocation would surface only
in a user's build.

Pinned, 2026-12-31:
- the usage header lines exactly;
- the set-line inventory exactly: set -euo pipefail, then the
  one set +e / set -e pair around the frontend-cache check
  that captures CHECK_RC itself;
- the ulimit, HERE and SA default lines exactly;
- the dune build guard line exactly;
- the exit-line inventory exactly, in order (usage errors exit
  2, help and finished modes exit 0, the check mode forwards
  its own rc);
- every code line naming main.exe or "$SA" exactly, in order,
  so frontend/backend invocation drift goes red here first;
- the output-overwrites-input guards (single-file before the dune
  build, project before project_cmi), so -o onto a source file
  keeps dying instead of linking the binary over it;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/compile_sh_surface_audit.py
"""
import os
import sys

USAGE = ['# OCaml -> SA -> ASM -> executable, one command.', '# usage: ./compile.sh prog.ml [-o prog]', '#        ./compile.sh --project DIR [-o prog]', '#        ./compile.sh --separate --project DIR [-o prog]', '#        ./compile.sh --separate prog.ml [-o prog]', '#        ./compile.sh --single --project DIR [-o prog]', '#        ./compile.sh --single prog.ml [-o prog]', '#        ./compile.sh --chunks-only --project DIR [-o prog]', '#        ./compile.sh --chunks-only prog.ml [-o prog]']
SA_LINE = 'SA="${OCAML_SCI:-$HERE/../ocaml-sci-81e801c/_build/default/bin/main.exe}"'
DUNE_GUARD = '[ -x "$HERE/_build/default/bin/main.exe" ] || (cd "$HERE" && dune build -j 2)'
EXIT_INV = ['*) echo "compile.sh: unknown OCAML_SA_DCE \'${OCAML_SA_DCE}\' (known: full, std, no)" >&2; exit 2 ;;', '*) echo "compile.sh: unknown OCAML_SA_TIER \'${OCAML_SA_TIER}\' (known: ococ, sqrequest, small)" >&2; exit 2 ;;', 'die() { echo "compile.sh: $*" >&2; usage >&2; exit 2; }', '-h|--help) usage; exit 0 ;;', 'exit 0', 'exit 0', 'exit "$CHECK_RC"', 'exit 0', 'exit 0']
INVOKE = ['SA="${OCAML_SCI:-$HERE/../ocaml-sci-81e801c/_build/default/bin/main.exe}"', '[ -x "$HERE/_build/default/bin/main.exe" ] || (cd "$HERE" && dune build -j 2)', 'FRONTEND_CMD=("$HERE/_build/default/bin/main.exe"', '--stamp "$OUT.units/.build-stamp" --backend "$SA" \\', '--backend "$SA" --out "$OUT" "${BACKEND_CACHE_ARGS[@]}"', '"$HERE/_build/default/bin/main.exe" --unit-cache "$BUILD/.unit-cache" --deps "$BUILD/.deps" --digests "$BUILD/.digests.tsv" "${CMI_DIR_ARGS[@]}" -I "$BUILD" "${MLS[@]}" -o "$OUT.sa"', '"$HERE/_build/default/bin/main.exe" "$IN" -o "$OUT.sa"', 'python3 "$HERE/scripts/split_units.py" "$OUT.sa" --backend "$SA" --out "$OUT" \\', '"$SA" build-asm "$OUT.sa" -o "$OUT.s"', '"$SA" build-asm --jobs 1 --cache-dir "$HERE/_build/backend-cache/saenv-$SA_ENV_DIGEST" "$OUT.sa"', '--backend "$SA" --emit-asm > "$OUT.stamp.s"']


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


text = read("compile.sh")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("usage header lines exact", lines[1:10] == USAGE,
      repr(lines[1:10]))
check("set-line inventory exact",
      [l for l in code if l.startswith("set ")]
      == ["set -euo pipefail", "set +e", "set -e"],
      repr([l for l in code if l.startswith("set ")]))
check("ulimit stack raise exact",
      code.count("ulimit -s 262144 || true") == 1)
check("HERE and SA default lines exact",
      'HERE="$(cd "$(dirname "$0")" && pwd)"' in code
      and SA_LINE in code)
check("dune build guard exact", DUNE_GUARD in code)
check("exit-line inventory exact",
      [l for l in code if "exit" in l] == EXIT_INV,
      repr([l for l in code if "exit" in l]))
check("frontend/backend invocation lines exact",
      [l for l in code if "main.exe" in l or '"$SA"' in l] == INVOKE,
      repr([l for l in code if "main.exe" in l or '"$SA"' in l]))
check("output-overwrites-input guards exact and before the build",
      code.count('die "output would overwrite input file: $OUT"') == 1
      and code.count(
          'die "output would overwrite project source file: $f"') == 1
      and '[ "$OUT" -ef "$IN" ]' in text
      and text.index('die "output would overwrite input file: $OUT"')
      < text.index(DUNE_GUARD)
      and text.index('die "output would overwrite project source file: $f"')
      < text.index("scripts/project_cmi.py"))
check("README scripts index lists this audit",
      "scripts/compile_sh_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/compile_sh_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
