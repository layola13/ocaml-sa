#!/bin/bash
set -eu
cd "$(dirname "$0")"
RATTLE="${RATTLE:-$HOME/workspace/local-tools/rattle-3237c1496/rattle}"
LIB="${LIB:-$HOME/workspace/rattle-src/rattle/library}"
LC="--library-crates core,os,global,access,alloc,heap,std"

CRATES="core: os:core global:core access:core,os alloc:core,global heap:core,access,os std:core,access,alloc,global,heap,os"

all_deps() {
  case "$1" in
    core) echo "" ;;
    os) echo "core" ;;
    global) echo "core" ;;
    access) echo "core os" ;;
    alloc) echo "core global" ;;
    heap) echo "core os access" ;;
    std) echo "core os global access alloc heap" ;;
  esac
}

for entry in $CRATES; do
  name="${entry%%:*}"
  root="$LIB/$name/src/lib.rt"
  iface_flags=""; cg_flags=""; export_args=""
  for d in $(all_deps "$name"); do
    iface_flags="$iface_flags --interface $d.rti"
    cg_flags="$cg_flags --codegen-interface $d.rtc"
    export_args="$export_args $d.rtg"
  done
  echo "== $name"
  "$RATTLE" interface         --crate-name "$name" $LC $iface_flags $cg_flags --output "$name.rti"    "$root"
  "$RATTLE" codegen-interface --crate-name "$name" $LC $iface_flags $cg_flags --output "$name.rtc"    "$root"
  "$RATTLE" bodies            --crate-name "$name" $LC $iface_flags $cg_flags --output "$name.bodies" "$root"
  "$RATTLE" export            --crate-name "$name" --output "$name.rtg" "$name.bodies"
  "$RATTLE" object            --crate-name "$name" --output "$name.rts" "$name.bodies" $export_args
done
rm -f ./*.bodies
ls -la ./*.rti ./*.rtc ./*.rtg ./*.rts
