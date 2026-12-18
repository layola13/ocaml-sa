#!/usr/bin/env python3
"""GC stress against stock 4.14.1.

The programs in test/gc/ allocate far more than the heap they are
given, retain a working set they verify by content, and print
checksums, so a missed root shows up as a wrong number or a crash.
The poison mode makes that sharper: the sweep fills dead blocks
with 0x5a bytes, and a dangling pointer then reads an even word
that is not a heap address. Most programs run in a capped 1 MiB
heap, which forces collections throughout; growth.ml starts at
512 KiB without a cap, because its point is that the heap grows
instead of collecting itself to death.

Key old corpus binaries also rerun in the small heap when the main
gate has already built them: partial and over-application, tail
closures, the exception cases and the lazy cases, which are the
shapes a collector breaks first. The readings count collections
from the collector's own verbose line, so a pass that never
collected cannot masquerade as evidence.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "gc")
os.makedirs(WORK, exist_ok=True)
SMALL = dict(OCAML_SA_GC_HEAP_KB="1024", OCAML_SA_GC_MAX_KB="1024",
             OCAML_SA_GC_POISON="1", OCAML_SA_GC_VERBOSE="1")
ENVS = {"growth": dict(OCAML_SA_GC_HEAP_KB="512", OCAML_SA_GC_POISON="1",
                       OCAML_SA_GC_VERBOSE="1"),
        "recursion": dict(OCAML_SA_GC_HEAP_KB="2048", OCAML_SA_GC_MAX_KB="2048",
                          OCAML_SA_GC_POISON="1", OCAML_SA_GC_VERBOSE="1")}
OLD = ["28_partial_over", "29_tail_closures", "32_exn_basic", "33_exn_control",
       "34_exn_builtin", "35_exn_patterns", "36_exn_order", "59_lazy_basic",
       "60_lazy_exceptions", "61_lazy_patterns", "62_lazy_compare",
       "26_closures", "63_functor_map", "66_recmodules", "76_hashtbl"]

def run(cmd, env=None, timeout=120):
    e = dict(os.environ); e.update(env or {})
    return subprocess.run(cmd, capture_output=True, timeout=timeout, env=e)

fails = []
readings = []
for src in sorted(os.listdir(os.path.join(HERE, "test", "gc"))):
    if not src.endswith(".ml"):
        continue
    n = src[:-3]
    path = os.path.join(HERE, "test", "gc", src)
    ref = run(["ocaml", path])
    build = run([os.path.join(HERE, "compile.sh"), path, "-o", os.path.join(WORK, n)])
    if build.returncode != 0:
        fails.append(f"{n} build: {build.stderr.decode()[-400:]}"); continue
    got = run([os.path.join(WORK, n)], ENVS.get(n, SMALL))
    colls = got.stderr.decode().count("collect ")
    if got.stdout == ref.stdout and got.returncode == ref.returncode and colls > 0:
        readings.append(f"{n} {colls} collections")
    else:
        fails.append(f"{n}: exit {got.returncode} (stock {ref.returncode}), "
                     f"{colls} collections\n  stock {ref.stdout[:200]!r}\n"
                     f"  ours  {got.stdout[:200]!r}\n  {got.stderr.decode()[-300:]}")

# The collector switched off must still be correct, growing instead
# of collecting; and a bad environment value must refuse loudly.
got = run([os.path.join(WORK, "churn")],
          dict(OCAML_SA_GC_OFF="1", OCAML_SA_GC_HEAP_KB="512", OCAML_SA_GC_VERBOSE="1"))
ref = run(["ocaml", os.path.join(HERE, "test", "gc", "churn.ml")])
if got.stdout == ref.stdout and b"collect " not in got.stderr:
    readings.append("gc-off churn identical, no collections")
else:
    fails.append(f"gc-off churn: exit {got.returncode}, stderr {got.stderr[-200:]!r}")
bad = run([os.path.join(WORK, "churn")], dict(OCAML_SA_GC_HEAP_KB="12x3"))
if bad.returncode == 2 and b"OCAML_SA_GC_HEAP_KB" in bad.stderr:
    readings.append("bad env refused by name")
else:
    fails.append(f"bad env: exit {bad.returncode}, {bad.stderr[:200]!r}")
oom = run([os.path.join(WORK, "growth")],
          dict(OCAML_SA_GC_HEAP_KB="512", OCAML_SA_GC_MAX_KB="512"))
if oom.returncode == 2 and b"live words after collecting" in oom.stderr:
    readings.append("capped growth dies with readings, not 235")
else:
    fails.append(f"oom: exit {oom.returncode}, {oom.stderr[:200]!r}")

old_ok = old_colls = 0
for n in OLD:
    binp = os.path.join(HERE, "test", "_work", n)
    refp = binp + ".ref"
    if not (os.path.exists(binp) and os.path.exists(refp)):
        continue
    # Collecting on every allocation is the sharpest version of
    # this test: a root that is missing for even one allocation
    # window gets poisoned before its next use.
    got = run([binp], dict(OCAML_SA_GC_EVERY="1", OCAML_SA_GC_POISON="1"))
    if got.stdout == open(refp, "rb").read() and got.returncode == 0:
        old_ok += 1
    else:
        fails.append(f"old {n} collecting every allocation: exit {got.returncode}, {got.stderr.decode()[-200:]}")
readings.append(f"{old_ok} old corpus cases collecting on every allocation")

# The fd debt, ours only: stock's bytecode keeps the channels (or
# their buffers) reachable long enough that the count is not a
# differential fact, but for us an unclosed input channel must give
# its fd back once the collector finds it dead.
fd_src = os.path.join(WORK, "fd_finalise.ml")
open(fd_src, "w").write("""
let () =
  let path = Filename.temp_file "ocaml_sa_fin" ".txt" in
  let oc = open_out path in output_string oc "data"; close_out oc;
  let open_many () =
    for _ = 1 to 60 do
      let ic = open_in path in ignore (input_line ic)
    done
  in
  open_many ();
  Gc.full_major ();
  Printf.printf "%d\\n" (Array.length (Sys.readdir "/proc/self/fd"));
  Sys.remove path
""")
build = run([os.path.join(HERE, "compile.sh"), fd_src, "-o", os.path.join(WORK, "fd_finalise")])
if build.returncode != 0:
    fails.append(f"fd build: {build.stderr.decode()[-300:]}")
else:
    got = run([os.path.join(WORK, "fd_finalise")])
    n = int(got.stdout.decode().strip() or 999)
    if got.returncode == 0 and n < 20:
        readings.append(f"unclosed channels finalised ({n} fds after 60 opens)")
    else:
        fails.append(f"fd finalise: exit {got.returncode}, {n} fds")

if fails:
    print("gc stress FAILED:")
    for f in fails: print(" ", f)
    sys.exit(1)
print("gc stress: " + "; ".join(readings))
