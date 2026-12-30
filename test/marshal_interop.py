#!/usr/bin/env python3
"""Marshal interop with stock 4.14.1, in both directions.

The same program writes a stream of values or reads one back. Stock
and ocaml-sa each write, the two files must be byte-identical, and
each side must read the other's file and print the same summary --
physical sharing and cycles included, because a format that quietly
copied a shared block would pass a content check and still be wrong.
A closure file is the one deliberate asymmetry: our program reads
its own closure back and calls it, while stock refuses it by name,
which is what stock does with a closure from any other program.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "marshal")
os.makedirs(WORK, exist_ok=True)
SRC = os.path.join(HERE, "test", "marshal", "prog.ml")

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, timeout=180, **kw)

EXPECTED_READ_LINES = 29

fails = []
build = run([os.path.join(HERE, "compile.sh"), SRC, "-o", os.path.join(WORK, "ours")])
if build.returncode != 0:
    print("marshal interop FAILED: build\n", build.stderr.decode()[-600:]); sys.exit(1)
stock = run(["ocamlc", "-o", os.path.join(WORK, "stock"), SRC])
if stock.returncode != 0:
    print("marshal interop FAILED: stock build\n", stock.stderr.decode()[-600:]); sys.exit(1)

for who in ("ours", "stock"):
    r = run([os.path.join(WORK, who), "write", os.path.join(WORK, who + ".bin")])
    if r.returncode != 0:
        fails.append(f"{who} write: exit {r.returncode} {r.stderr[-300:]!r}")

ours_bin = open(os.path.join(WORK, "ours.bin"), "rb").read()
stock_bin = open(os.path.join(WORK, "stock.bin"), "rb").read()
identical = ours_bin == stock_bin
if not identical:
    at = next((i for i, (a, b) in enumerate(zip(ours_bin, stock_bin)) if a != b),
              min(len(ours_bin), len(stock_bin)))
    fails.append(f"bytes differ at {at} (ours {len(ours_bin)}, stock {len(stock_bin)})")

reads = {}
for reader in ("ours", "stock"):
    for writer in ("ours", "stock"):
        r = run([os.path.join(WORK, reader), "read", os.path.join(WORK, writer + ".bin")])
        reads[(reader, writer)] = (r.returncode, r.stdout)
        if r.returncode != 0:
            fails.append(f"{reader} reading {writer}: exit {r.returncode} {r.stderr[-300:]!r}")
if len(set(reads.values())) != 1:
    fails.append("the four reads do not agree:\n" +
                 "\n".join(f"  {k}: {v[1][:400]!r}" for k, v in reads.items()))
lines = reads[("ours", "stock")][1].decode().count("\n")
if lines != EXPECTED_READ_LINES:
    fails.append(f"read line count {lines} != {EXPECTED_READ_LINES}")

# The closure asymmetry, checked rather than assumed.
clos = os.path.join(WORK, "closure.ml")
open(clos, "w").write(
    'let () = match Sys.argv with\n'
    '  | [| _; "write"; p |] ->\n'
    '      let oc = open_out_bin p in\n'
    '      let k = 40 in\n'
    '      Marshal.to_channel oc (fun x -> x + k) [ Marshal.Closures ];\n'
    '      close_out oc\n'
    '  | [| _; "read"; p |] ->\n'
    '      let ic = open_in_bin p in\n'
    '      let f : int -> int = Marshal.from_channel ic in\n'
    '      Printf.printf "%d\\n" (f 2)\n'
    '  | _ -> exit 2\n')
for label, cmd in (
        ("closure build", [os.path.join(HERE, "compile.sh"), clos,
                           "-o", os.path.join(WORK, "clos_ours")]),
        ("closure stock build", ["ocamlc", "-o",
                                 os.path.join(WORK, "clos_stock"), clos]),
        ("closure write", [os.path.join(WORK, "clos_ours"), "write",
                           os.path.join(WORK, "clos.bin")])):
    step = run(cmd)
    if step.returncode != 0:
        # Never judge stale clos_* artifacts from an earlier run.
        print(f"marshal interop FAILED: {label}\n",
              step.stderr.decode()[-600:])
        sys.exit(1)
own = run([os.path.join(WORK, "clos_ours"), "read", os.path.join(WORK, "clos.bin")])
other = run([os.path.join(WORK, "clos_stock"), "read", os.path.join(WORK, "clos.bin")])
if own.returncode != 0 or own.stdout != b"42\n":
    fails.append(f"our closure did not come back: {own.stdout!r} {own.stderr[-200:]!r}")
if b"unknown code module" not in other.stderr:
    fails.append(f"stock did not refuse our closure by name: {other.returncode} {other.stderr[-300:]!r}")

if fails:
    print("marshal interop FAILED:")
    for f in fails: print(" ", f)
    sys.exit(1)
print(f"marshal interop: {len(ours_bin)} bytes identical to stock 4.14.1, "
      f"all four reads agree ({lines} checks, sharing and cycles physical), "
      f"closure round-trips at home and stock refuses it by name")
