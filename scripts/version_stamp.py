#!/usr/bin/env python3
"""The version stamp every linked binary carries.

One line -- frontend version, backend pin, heap arena size --
goes into the binary as an alloc .note.ocaml_sa section, so a
shipped artifact answers "what built you" after strip, when the
symbol table and .comment are gone: `readelf -n prog` shows the
note, `strings prog | grep ocaml-sa` finds the line whole. The
section costs about 80 bytes and one `as` run on an eight-line
file at link time; nothing at runtime reads it.

The frontend version is the VERSION file at the repository root
(the same number bin/main.ml prints for --version and writes in
the .sa header comment). The backend pin is read off the backend
path compile.sh resolved -- the pin lives in a directory named
ocaml-sci-<pin> beside this repository -- because the path is
what actually ran; a backend from anywhere else stamps its own
basename rather than a pin it may not be. heap_mb is the
SA_HEAP_MB the backend was invoked with, or its 256 default
spelled out, so the .bss arena size is on the artifact too.
A SA_HEAP_MB outside the documented 4..8192 MiB dies here
loudly instead of stamping a size no arena ever had -- or,
with a quote in it, breaking the note's .asciz at link time.

scripts/split_units.py links the note object in separate mode,
compile.sh in single-file mode, and both spell the stamp through
here. The build stamp's tail carries a digest of the line (see
split_units.py and frontend_cache.py, keep in step), so bumping
VERSION or swapping the backend relinks instead of serving the
previous stamp from the hot cutoff.
"""
import argparse
import os
import re
import sys


def frontend_version(here):
    try:
        with open(os.path.join(here, "VERSION")) as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"


def backend_pin(backend):
    parts = os.path.abspath(backend).split(os.sep)
    for part in reversed(parts):
        m = re.match(r"ocaml-sci-(.+)$", part)
        if m:
            return m.group(1)
    return os.path.basename(backend) or "unknown"


def stamp_string(here, backend):
    heap_mb = os.environ.get("SA_HEAP_MB") or "256"
    if not re.fullmatch(r"[0-9]+", heap_mb) \
            or not 4 <= int(heap_mb) <= 8192:
        sys.exit("version_stamp: SA_HEAP_MB %r is not a heap "
                 "size in MiB (4..8192)" % heap_mb)
    return "ocaml-sa %s backend=%s heap_mb=%s" % (
        frontend_version(here), backend_pin(backend),
        str(int(heap_mb)))


def note_asm(stamp):
    desc = stamp.encode() + b"\0"
    return (
        '\t.section .note.ocaml_sa,"a",@note\n'
        "\t.align 4\n"
        "\t.long 9\n"                # namesz: "ocaml-sa\0"
        "\t.long %d\n"               # descsz, NUL included
        "\t.long 1\n"                # NT_VERSION
        '\t.asciz "ocaml-sa"\n'
        "\t.align 4\n"
        '\t.asciz "%s"\n'
        "\t.align 4\n" % (len(desc), stamp))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--here", required=True)
    ap.add_argument("--backend", required=True)
    ap.add_argument("--emit-asm", action="store_true",
                    help="print the note section's assembly instead "
                         "of the stamp line")
    a = ap.parse_args()
    stamp = stamp_string(a.here, a.backend)
    sys.stdout.write(note_asm(stamp) if a.emit_asm else stamp + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
