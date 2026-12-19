#!/usr/bin/env python3
"""Build a smoke program against exits_shim.c.

The backend turns an unknown extern into a stub that exits 99, so
the shim can only join once those stubs are out of the assembly.
Stripping exactly the symbols the shim defines -- and refusing if
the stub shape has changed -- keeps this honest: the day bear lands
an exit, its stub disappears, the strip finds nothing, and the link
fails on a duplicate symbol rather than quietly testing the shim
forever.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCI = os.environ.get(
    "OCAML_SCI", os.path.join(ROOT, "../ocaml-sci-pin53-cf62ab5/_build/default/bin/main.exe"))
EXITS = "signals,sigmask,itimer,ioctl,pty_fd"
# This script calls the backend directly, so it carries the same
# defaults compile.sh sets: constprop off for compile time,
# depth-2 inlining off because it miscompiles exception paths at
# this pin (corpus 33 and 55).
os.environ.setdefault("SA_NO_CONSTPROP", "1")
os.environ.setdefault("SA_INLINE_DEPTH2", "0")
# Empty since the cab27bb pin: bear's ba8dd15 landed the itimer
# exits, so the smoke tests the real ones. The strip machinery
# stays for the next exit that needs a shim before it lands.
SHIM_SYMBOLS = []


def build(src, out, exits=EXITS, shim=True, sci=None):
    shim = shim and bool(SHIM_SYMBOLS)
    subprocess.run(
        [os.path.join(ROOT, "_build/default/bin/main.exe")]
        + (["--exits", exits] if exits is not None else [])
        + [src, "-o", out + ".sa"],
        check=True, cwd=ROOT)
    env = dict(os.environ)
    subprocess.run([sci or SCI, "build-asm", out + ".sa", "-o", out + ".s"],
                   check=True, env=env)
    asm = open(out + ".s").read()
    stripped = []
    if shim:
        for sym in SHIM_SYMBOLS:
            pat = re.compile(
                r"# ocaml-sci stub for extern " + sym + r":.*\n"
                + sym + r":\n(?:    .*\n)+?    ud2\n")
            asm, n = pat.subn("", asm)
            if n:
                stripped.append(sym)
            elif re.search(r"^" + sym + r":", asm, re.M):
                raise SystemExit(
                    f"{sym} is defined by the backend now, not a stub; "
                    "drop it from the shim and test the real exit")
        open(out + ".s", "w").write(asm)
    subprocess.run(["as", "-o", out + ".o", out + ".s"], check=True)
    objs = [out + ".o"]
    if shim:
        subprocess.run(
            ["gcc", "-nostdlib", "-fno-stack-protector", "-O1", "-c",
             os.path.join(HERE, "exits_shim.c"), "-o", out + ".shim.o"],
            check=True)
        objs.append(out + ".shim.o")
    subprocess.run(["ld", "-o", out] + objs, check=True)
    return stripped


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    print("shimmed:", ", ".join(build(src, out)))
