#!/usr/bin/env python3
"""The bundle as a job: typing runs around it, bytes do not move.

On a bundle miss the vendored bundle's child keeps one job slot
while the scheduler spends the rest on user type-checking. A worker
that finishes typing before the bundle lands marks itself typed and
hands its CPU slot back; the scheduler releases waiters to generate,
in critical order, once the bundle's tables are on disk. Units with
a cache entry defer their planning until then, because validation
consults those tables.

What is asserted is the property, not the speed (the section's
acceptance ran the same comparison on cold ococ): the overlapped
build, the serial build of the same binary
(OCAML_SA_NO_BUNDLE_OVERLAP=1), one job, and the pool off all write
the same .cmi bytes and the same SA; deleting only the bundle's
cache entry still takes the unit hits after the bundle lands; a type
error in a gated unit fails loudly instead of hanging a waiter; and
the timing line proves units really typed before the bundle landed,
so a silent fall back to serial cannot pass this file.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(HERE, "_build", "default", "bin", "main.exe")
WORK = os.path.join(HERE, "test", "_work_bundle_overlap")
passed, failed = 0, []
# Success-path check total, pinned so a check cannot silently
# vanish: overlap build 1 + typed-before-landing 1 + variant
# byte-equality 4 (serial/jobs1/jobs4/pool-off) + bundle entry
# 1 + bundle-miss bytes 1 + hits taken 1 + narrow retry 1 +
# narrow bytes 1 + gated type error 1.
EXPECTED_TOTAL = 12


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# Many leaves with real typing work, a diamond over them, and enough
# vendored surface (Format, Hashtbl, Unix, Scanf) that the bundle
# takes long enough for typing to get in front of it.
shutil.rmtree(WORK, ignore_errors=True)
proj = os.path.join(WORK, "proj")
os.makedirs(proj)
LEAVES = 14
for i in range(LEAVES):
    body = "\n".join(
        "let v%d_%d = List.map (fun x -> x * %d + %d) (List.init 40 (fun x -> x))"
        % (i, j, j + 2, i) for j in range(30))
    write(os.path.join(proj, "leaf%02d.ml" % i),
          "type t = A of int | B of string list\n%s\n"
          "let total = List.fold_left (+) %d v%d_29\n"
          "let name = Printf.sprintf \"leaf-%d-%%d\" total\n" % (body, i, i, i))
write(os.path.join(proj, "mid.ml"),
      "let tbl = Hashtbl.create 16\n"
      + "".join("let () = Hashtbl.replace tbl %d Leaf%02d.total\n" % (i, i)
                for i in range(LEAVES))
      + "let sum = Hashtbl.fold (fun _ v a -> a + v) tbl 0\n")
write(os.path.join(proj, "main.ml"),
      "let () =\n"
      "  let s = Format.asprintf \"%d %s %f\" Mid.sum Leaf00.name "
      "(Unix.gettimeofday () *. 0.) in\n"
      "  print_endline s;\n"
      "  Scanf.sscanf \"3 4\" \"%d %d\" (fun a b -> print_int (a + b))\n")

build = os.path.join(proj, "_ocaml_sa_build")
out = os.path.join(WORK, "out.sa")


def build_it(label, env, cold=True, timeout=300):
    if cold:
        shutil.rmtree(build, ignore_errors=True)
    os.makedirs(build, exist_ok=True)
    e = dict(os.environ)
    e.update(env)
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, "scripts", "project_cmi.py"),
         proj, "--build", build, "--graph-only",
         "--mls-out", os.path.join(build, ".mls"),
         "--deps-out", os.path.join(build, ".deps"),
         "--digests-out", os.path.join(build, ".digests.json"),
         "--digests-tsv-out", os.path.join(build, ".digests.tsv")],
        capture_output=True, text=True, env=e)
    if r.returncode:
        check(label + " graph", False, r.stderr[-300:])
        return None, ""
    mls = open(os.path.join(build, ".mls")).read().split()
    r = subprocess.run(
        [FRONTEND, "--unit-cache", os.path.join(build, ".unit-cache"),
         "--deps", os.path.join(build, ".deps"),
         "--digests", os.path.join(build, ".digests.tsv"),
         "--cmi-dir", build, "-I", build] + mls + ["-o", out],
        capture_output=True, text=True, env=e, cwd=HERE, timeout=timeout)
    if r.returncode:
        return None, r.stderr
    cmis = {f: digest(os.path.join(build, f))
            for f in sorted(os.listdir(build)) if f.endswith(".cmi")}
    return (cmis, digest(out)), r.stderr


base, err = build_it("overlap", {"OCAML_SA_JOBS": "2", "OCAML_SA_TIMING": "1"})
check("overlap build", base is not None, err[-300:] if base is None else "")
m = re.search(r"bundle overlap: child ([\d.]+)s wall holding one of 2 slots, "
              r"(\d+) units typed before it landed, (\d+) waited", err)
check("units typed before the bundle landed",
      bool(m) and int(m.group(2)) > 0,
      m.group(0) if m else "no timing line: " + err[-300:])
if base is None:
    print("bundle-overlap: %d passed, %d failed" % (passed, len(failed)))
    sys.exit(1)

for label, env in [
        ("serial", {"OCAML_SA_JOBS": "2", "OCAML_SA_NO_BUNDLE_OVERLAP": "1"}),
        ("jobs1", {"OCAML_SA_JOBS": "1"}),
        ("jobs4", {"OCAML_SA_JOBS": "4"}),
        ("pool-off", {"OCAML_SA_JOBS": "2", "OCAML_SA_NO_WORKER_POOL": "1"})]:
    got, err = build_it(label, env)
    check(label + " .cmi and SA bytes", got == base,
          err[-300:] if got is None else "")

# Only the bundle's entry goes: every unit has a cache entry the
# bundle's tables have to validate, so planning defers wholesale and
# the scheduler has to wait for the child with nothing running.
cache = os.path.join(build, ".unit-cache")
bundles = [f for f in os.listdir(cache) if f.startswith("bundle-")]
check("one bundle entry to delete", len(bundles) == 1, ",".join(bundles))
for f in bundles:
    os.remove(os.path.join(cache, f))
got, err = build_it("bundle-miss-unit-hits",
                    {"OCAML_SA_JOBS": "2", "OCAML_SA_TIMING": "1"}, cold=False)
check("bundle miss with unit hits: same bytes", got == base,
      err[-300:] if got is None else "")
check("the hits were taken, not recompiled",
      bool(re.search(r"bundle miss, \d+ cache hits, 0 compiled", err)),
      [l for l in err.splitlines() if "units" in l or "bundle" in l][-2:])

# A name ocamldep cannot see (Stdlib.Queue) makes the first bundle
# too narrow while a gated worker is the one that finds out. The
# pass must collect the bundle child before the wider retry, and
# the retry overlaps again; the SA matches the serial build.
narrow = os.path.join(WORK, "narrow")
os.makedirs(narrow)
write(os.path.join(narrow, "a.ml"),
      "let q = Stdlib.Queue.create ()\n"
      "let () = Stdlib.Queue.push 3 q\nlet v = Stdlib.Queue.pop q\n")
write(os.path.join(narrow, "b.ml"),
      "let w = List.fold_left (+) 0 (List.init 100 (fun x -> x))\n")
write(os.path.join(narrow, "main.ml"),
      "let () = Printf.printf \"%d %d\\n\" A.v B.w\n")
saved = (proj, build)
proj = narrow
build = os.path.join(narrow, "_ocaml_sa_build")
got, err = build_it("narrow-overlap", {"OCAML_SA_JOBS": "2",
                                       "OCAML_SA_TIMING": "1"})
check("narrow bundle retries under overlap",
      got is not None and "too narrow" in err, err[-300:])
serial, _ = build_it("narrow-serial", {"OCAML_SA_JOBS": "2",
                                        "OCAML_SA_NO_BUNDLE_OVERLAP": "1"})
check("narrow retry bytes match serial", got == serial)
proj, build = saved

# A type error in a unit that types while the bundle runs: the build
# fails with the diagnostic and leaves no waiter or bundle child
# hanging, which the timeout would otherwise catch.
write(os.path.join(proj, "leaf00.ml"),
      "let total : string = 3\nlet name = \"x\"\n")
got, err = build_it("type-error", {"OCAML_SA_JOBS": "2"}, timeout=120)
check("gated type error fails loudly",
      got is None and "leaf00" in err, err[-300:])

if passed + len(failed) != EXPECTED_TOTAL:
    failed.append("case total %d != %d"
                  % (passed + len(failed), EXPECTED_TOTAL))
print("bundle-overlap: %d passed, %d failed" % (passed, len(failed)))
sys.exit(1 if failed else 0)
