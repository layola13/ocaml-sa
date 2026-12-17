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

ocamlc -version   # 4.14.1
dune --version    # 3.14.0
