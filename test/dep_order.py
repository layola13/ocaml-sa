#!/usr/bin/env python3
"""ocamldep_order against stock ocamldep -sort.

scripts/project_cmi.py computes the link order from -modules output
instead of parsing every file a second time, which is only safe
while its algorithm is stock's, sweep for sweep.  The reversal of
the leftover files between sweeps is the part a textbook topological
sort would get wrong, so the cases below pin it directly and then
let random graphs -- interfaces, lone .mli files, capitalised
filenames, cycles and shuffled input included -- argue with stock
at length.  A toolchain bump is the moment to run this first.
"""
import importlib.util
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "project_cmi", os.path.join(HERE, "scripts", "project_cmi.py"))
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)
WORK = tempfile.mkdtemp(prefix="dep-order-")
# 4 named cases plus 120 random graphs: the total is pinned so a
# dropped case or a shrunken random sweep fails the gate instead
# of passing it with fewer comparisons against stock.
EXPECTED_TOTAL = 124
passed, failed = 0, []


def check(name, files, order=None):
    global passed
    d = os.path.join(WORK, "case")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for f, c in files.items():
        with open(os.path.join(d, f), "w") as fh:
            fh.write(c)
    rel = order or ["./" + f for f in sorted(files)]
    s = subprocess.run(["ocamldep", "-sort"] + rel, cwd=d,
                       capture_output=True, text=True)
    m = subprocess.run(["ocamldep", "-modules"] + rel, cwd=d,
                       capture_output=True, text=True)
    mod_deps = {}
    for line in m.stdout.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            mod_deps[k.strip()] = v.split()
    got = pc.ocamldep_order(rel, mod_deps)
    want = None if s.returncode else s.stdout.split()
    if got == want:
        passed += 1
    else:
        failed.append(name)
        print("FAIL %s\n  input %s\n  stock %s\n  ours  %s"
              % (name, rel, want, got))


check("sweep reversal",
      {"a.mli": "val a:B.t\n", "b.mli": "type t=int\nval b:t\n",
       "b.ml": "type t=int\nlet b=1\n", "c.ml": "let c=B.b\n"})
check("a body waits for both files",
      {"a.ml": "let a=B.b\n", "b.ml": "let b=1\n",
       "b.mli": "val b:int\n", "c.ml": "let c=1\n"})
check("cycle behind interfaces",
      {"a.mli": "val x:int\n", "a.ml": "let x=B.y\n",
       "b.mli": "val y:int\n", "b.ml": "let y=A.x\n"})
check("self reference",
      {"a.ml": "let a=1\nmodule X=struct let y=A.a end\n",
       "b.ml": "let b=1\n"})

rng = random.Random(20261219)
for trial in range(120):
    cyclic = trial >= 80
    mods = ["M%d" % i for i in range(rng.randint(1, 12))]
    rng.shuffle(mods)
    files = {}
    for rank, mod in enumerate(mods):
        pool = mods if cyclic else mods[:rank]
        for kind, has in (("ml", rng.random() < 0.9),
                          ("mli", rng.random() < 0.4)):
            if not has and (kind == "mli" or files):
                continue
            deps = [x for x in pool if rng.random() < 0.3]
            if rng.random() < 0.3:
                deps.append(rng.choice(["List", "Nope", "Stdlib"]))
            rng.shuffle(deps)
            stem = mod if rng.random() < 0.3 else mod.lower()
            if kind == "ml":
                body = "".join("let v%d = %s.x\n" % (i, x)
                               for i, x in enumerate(deps))
                files[stem + ".ml"] = body + "let x=1\ntype t=int\n"
            else:
                body = "".join("val v%d : %s.t\n" % (i, x)
                               for i, x in enumerate(deps))
                files[stem + ".mli"] = body + "val x:int\ntype t\n"
    rel = ["./" + f for f in sorted(files)]
    if trial % 2:
        rng.shuffle(rel)
    check("random %d%s" % (trial, " (cycles allowed)" if cyclic else ""),
          files, rel)

shutil.rmtree(WORK, ignore_errors=True)
if passed + len(failed) != EXPECTED_TOTAL:
    failed.append("case total %d != %d"
                  % (passed + len(failed), EXPECTED_TOTAL))
    print("FAIL case total %d != %d"
          % (passed + len(failed) - 1, EXPECTED_TOTAL))
print("dep_order: %d passed, %d failed" % (passed, len(failed)))
sys.exit(1 if failed else 0)
