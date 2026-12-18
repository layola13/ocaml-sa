#!/usr/bin/env python3
"""The compile-time cuts, tested for the ways a cache can lie.

Speed is not asserted here -- a shared machine makes thresholds
flaky, and docs/COMPILE-PERF.md carries the readings. What is
asserted is that the fast paths produce the slow paths' answers:
the .cmi files are byte-identical to a serial full ocamlc run, a
comment-only edit recompiles one unit and nothing downstream, an
interface change does reach downstream, a warm rebuild is served
from cache and still runs, an edit after a cache hit does not
rewrite the cached .sa through the hard link, and the local-label
guard in the splitter still refuses a missing label while ignoring
one spelled inside string data.
"""
import importlib.util
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_compile_perf")
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def run(cmd, env=None, cwd=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    write(os.path.join(proj, "base.mli"),
          "val x : int\nval f : int -> int\n")
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\n")
    write(os.path.join(proj, "mid.ml"),
          "let y = Base.f 2\nlet g s = List.map (fun n -> n + y) s\n")
    write(os.path.join(proj, "main.ml"),
          'let () = Printf.printf "%d %s\\n" Mid.y\n'
          '  (String.concat "," (List.map string_of_int (Mid.g [1;2])))\n')
    out = os.path.join(WORK, "prog")
    env = {"OCAML_SA_TIMING": "1", "OCAML_SA_SEPARATE_STATS": "1"}

    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("cold build", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
    r2 = run([out])
    check("cold output", r2.stdout == "42 43,44\n", repr(r2.stdout))
    sa_cold = open(out + ".sa", "rb").read()

    # The .cmi bytes against the old serial full compile.
    ref = os.path.join(WORK, "ref")
    os.makedirs(ref)
    ok = True
    for f in ("base.mli", "base.ml", "mid.ml", "main.ml"):
        base = os.path.splitext(f)[0]
        target = base + (".cmi" if f.endswith(".mli") else ".cmo")
        rr = run(["ocamlc", "-c", "-I", ref, "-o", os.path.join(ref, target),
                  "./" + f], cwd=proj)
        ok = ok and rr.returncode == 0
    build = os.path.join(proj, "_ocaml_sa_build")
    same = ok and all(
        open(os.path.join(ref, n + ".cmi"), "rb").read()
        == open(os.path.join(build, n + ".cmi"), "rb").read()
        for n in ("base", "mid", "main"))
    check("cmi byte-identical to serial ocamlc -c", same)

    # Warm: nothing moved, so nothing should run.
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("warm build", r.returncode == 0)
    check("warm cmi all cached", "0 compiled" in r.stderr, r.stderr[:200])
    check("warm frontend hit", "cache hit" in r.stderr)
    check("warm backend cutoff", "digest unchanged" in r.stderr)
    check("warm output", run([out]).stdout == "42 43,44\n")

    # A comment in Base: its .cmi cannot move, so Mid and Main must
    # not recompile, and the .sa must come out identical, which is
    # what lets the backend cut off too.
    with open(os.path.join(proj, "base.ml"), "a") as f:
        f.write("\n(* a comment *)\n")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("comment build", r.returncode == 0)
    check("comment recompiles one cmi", "1 compiled" in r.stderr, r.stderr[:200])
    check("comment sa identical", open(out + ".sa", "rb").read() == sa_cold)
    check("comment backend cutoff", "digest unchanged" in r.stderr)

    # A real change after cache hits. This is also the hard-link
    # test: if the frontend truncated the linked cache entry, the
    # restore below would serve the edited program.
    write(os.path.join(proj, "base.ml"),
          "let x = 1\nlet f n = n + x\n")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("edit build", r.returncode == 0)
    check("edit output", run([out]).stdout == "3 4,5\n", run([out]).stdout)
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\n\n(* a comment *)\n")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("restore build", r.returncode == 0)
    check("restore output (cache not poisoned)",
          run([out]).stdout == "42 43,44\n", run([out]).stdout)

    # An interface change must reach downstream .cmi files.
    write(os.path.join(proj, "base.mli"),
          "val x : int\nval f : int -> int\nval z : int\n")
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\nlet z = 0\n")
    r = run(["python3", os.path.join(HERE, "scripts", "project_cmi.py"),
             proj, "--build", build, "--mls-out",
             os.path.join(WORK, "mls"), "--stats"])
    # base.mli, base.ml and mid.ml at least; main depends on Mid.
    n = int(r.stderr.split(" compiled")[0].rsplit(" ", 1)[-1])
    check("interface change reaches downstream", n >= 3, r.stderr.strip())

    # The splitter's label guard, both directions.
    spec = importlib.util.spec_from_file_location(
        "split_units", os.path.join(HERE, "scripts", "split_units.py"))
    su = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(su)
    try:
        su.check_local_refs("t", ["    jmp .L_missing"])
        check("label guard refuses missing", False)
    except SystemExit:
        check("label guard refuses missing", True)
    try:
        su.check_local_refs("t", ['    .ascii "Deep.Lost"',
                                  ".L_here:", "    jmp .L_here"])
        check("label guard ignores string data", True)
    except SystemExit:
        check("label guard ignores string data", False)

    print("compile_perf: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
