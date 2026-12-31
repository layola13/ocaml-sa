#!/usr/bin/env python3
"""Audit: setup-toolchain.sh's load-bearing lines are the claimed ones.

scripts/setup-toolchain.sh is the documented way to install the
pinned toolchain (OCaml 4.14.1 with compiler-libs, dune 3.14.0,
Azure-only temporary apt sources).  Only generic tracked-file
surface audits mentioned it.  Red probe 2026-12-31: deleting the
EXIT trap, swapping azure.archive.ubuntu.com for the stalling
mirror.cogentco.com, dropping libcompiler-libs-ocaml-dev from
the install list, or rewriting the 4.14.1 version echo comment
each left shell_source_surface, scripts_catalog and version_pin
all green (only weakening set -euo pipefail was caught, by
shell_source_surface).  A drifted package list or source would
surface only as a broken or hanging install on a fresh machine.

Pinned, 2026-12-31:
- shebang and the toolchain claim header lines exactly;
- every code line exactly, in order (set line, the no-arguments
  guard -- a swallowed --dry-run ran a real sudo apt install and
  exited 0, red probe 2026-12-31 with stubbed sudo/ocamlc/dune --
  mktemp plus EXIT
  trap, codename read, the three Azure deb lines, both apt-get
  invocations with the temporary source list, the package list,
  and the ocamlc/dune version asserts -- echoing the versions was
  not checking them: the codename is read from the machine, so a
  non-24.04 box installed a different toolchain and exited 0,
  red probe 2026-12-31 with stubbed sudo/ocamlc/dune);
- no other mirror host appears anywhere in the file;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/setup_toolchain_sh_surface_audit.py
"""
import os
import sys

CODE = ['set -euo pipefail', 'if [ "$#" -ne 0 ]; then', '  echo "usage: setup-toolchain.sh (no arguments; got: $*)" >&2', '  exit 2', 'fi', 'SOURCES="$(mktemp)"', 'trap \'rm -f "$SOURCES"\' EXIT', 'CODENAME="$(. /etc/os-release && echo "$VERSION_CODENAME")"', 'cat > "$SOURCES" <<EOF2', 'deb http://azure.archive.ubuntu.com/ubuntu $CODENAME main universe', 'deb http://azure.archive.ubuntu.com/ubuntu $CODENAME-updates main universe', 'deb http://azure.archive.ubuntu.com/ubuntu $CODENAME-security main universe', 'EOF2', 'sudo apt-get -o Dir::Etc::sourcelist="$SOURCES" -o Dir::Etc::sourceparts=- update', 'sudo apt-get -o Dir::Etc::sourcelist="$SOURCES" -o Dir::Etc::sourceparts=- \\', '  install -y ocaml libcompiler-libs-ocaml-dev libstdlib-ocaml-dev ocaml-dune', 'OCAMLC_VERSION="$(ocamlc -version)"', 'echo "$OCAMLC_VERSION"', 'if [ "$OCAMLC_VERSION" != "4.14.1" ]; then', '  echo "setup-toolchain: ocamlc is $OCAMLC_VERSION, need 4.14.1" >&2', '  exit 1', 'fi', 'DUNE_VERSION="$(dune --version)"', 'echo "$DUNE_VERSION"', 'if [ "$DUNE_VERSION" != "3.14.0" ]; then', '  echo "setup-toolchain: dune is $DUNE_VERSION, need 3.14.0" >&2', '  exit 1', 'fi']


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


text = read("scripts/setup-toolchain.sh")
lines = text.splitlines()
code = [l for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang exact", lines[0] == "#!/usr/bin/env bash")
check("toolchain claim header exact",
      "# OCaml 4.14.1 (compiler-libs included, since the frontend uses the"
      in lines
      and "# official type checker) and dune 3.14.0, as Ubuntu 24.04 packages"
      in lines)
check("code-line inventory exact, in order", code == CODE, repr(code))
check("set line exact", code[0] == "set -euo pipefail")
check("no-arguments guard before mktemp and sudo",
      code[1:5] == CODE[1:5]
      and code.index('if [ "$#" -ne 0 ]; then')
      < code.index('SOURCES="$(mktemp)"'))
check("EXIT trap cleans the temp source list",
      "trap 'rm -f \"$SOURCES\"' EXIT" in code)
check("three Azure deb lines, no other deb host",
      [l for l in code if l.startswith("deb ")]
      == [l for l in CODE if l.startswith("deb ")])
check("package list exact",
      "  install -y ocaml libcompiler-libs-ocaml-dev"
      " libstdlib-ocaml-dev ocaml-dune" in code)
check("version asserts exact, mismatch dies loud",
      code[-12:] == CODE[-12:]
      and 'if [ "$OCAMLC_VERSION" != "4.14.1" ]; then' in code
      and 'if [ "$DUNE_VERSION" != "3.14.0" ]; then' in code,
      repr(code[-12:]))
check("README scripts index lists this audit",
      "scripts/setup_toolchain_sh_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/setup_toolchain_sh_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
