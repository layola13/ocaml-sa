#!/usr/bin/env bash
# The toolchain this compiler is built and tested against:
# OCaml 4.14.1 (compiler-libs included, since the frontend uses the
# official type checker) and dune 3.14.0, as Ubuntu 24.04 packages
# them. The vendored standard library sources and the .cmi files
# user code type-checks against both come from that install, so the
# version is not a preference -- a different OCaml would change the
# language we're compiling.
#
# One local quirk is worth writing down. This machine's apt sources
# list both the Azure Ubuntu mirror and mirror.cogentco.com, and the
# cogentco mirror stalls, which looks exactly like a hung install.
# The script therefore uses a temporary source list pointing only at
# Azure, rather than editing the system's own configuration.
set -euo pipefail

# No arguments exist.  Silently swallowing one is worse than a typo
# here: an operator passing --dry-run would watch a real sudo apt
# install run and exit 0.  Refuse before mktemp and sudo alike.
if [ "$#" -ne 0 ]; then
  echo "usage: setup-toolchain.sh (no arguments; got: $*)" >&2
  exit 2
fi

SOURCES="$(mktemp)"
trap 'rm -f "$SOURCES"' EXIT
CODENAME="$(. /etc/os-release && echo "$VERSION_CODENAME")"
cat > "$SOURCES" <<EOF2
deb http://azure.archive.ubuntu.com/ubuntu $CODENAME main universe
deb http://azure.archive.ubuntu.com/ubuntu $CODENAME-updates main universe
deb http://azure.archive.ubuntu.com/ubuntu $CODENAME-security main universe
EOF2

sudo apt-get -o Dir::Etc::sourcelist="$SOURCES" -o Dir::Etc::sourceparts=- update
sudo apt-get -o Dir::Etc::sourcelist="$SOURCES" -o Dir::Etc::sourceparts=- \
  install -y ocaml libcompiler-libs-ocaml-dev libstdlib-ocaml-dev ocaml-dune

# Echoing the versions is not checking them: the codename above is
# read from the machine, so on anything but Ubuntu 24.04 apt happily
# installs a different OCaml/dune and the script used to exit 0 with
# the wrong toolchain in place.  The pin is the point of the script,
# so a mismatch dies here with the measured value.
OCAMLC_VERSION="$(ocamlc -version)"
echo "$OCAMLC_VERSION"
if [ "$OCAMLC_VERSION" != "4.14.1" ]; then
  echo "setup-toolchain: ocamlc is $OCAMLC_VERSION, need 4.14.1" >&2
  exit 1
fi
DUNE_VERSION="$(dune --version)"
echo "$DUNE_VERSION"
if [ "$DUNE_VERSION" != "3.14.0" ]; then
  echo "setup-toolchain: dune is $DUNE_VERSION, need 3.14.0" >&2
  exit 1
fi
