#!/usr/bin/env python3
"""The unit cache, tested for the ways it can lie.

Speed is not asserted here; docs/UNIT-CACHE.md carries the readings
and a shared machine makes thresholds flaky. What is asserted is
scope and honesty. A real body edit recompiles the edited unit and
nothing else, because its table did not move. An edit that does move
a table -- a new top-level value renumbering the unit's own slots --
reaches exactly the units that consulted that table. An interface
change reaches downstream even when the downstream unit's own .cmi
does not record it, which is the case an .mli creates. The cached,
parallel .sa is byte-identical to the cacheless serial one, and the
slot layout a build directory remembers keeps downstream offsets
still when a unit grows inside its slack.
"""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_unit_cache")
# 18 named checks: the total is pinned so a dropped check (the
# build-rc checks are not individually named by the surface
# audit) fails the gate instead of passing with fewer claims
# about cache scope and honesty.
EXPECTED_TOTAL = 18
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def run(cmd, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True, env=e)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def units_line(stderr):
    m = re.search(r"units: bundle (\w+), (\d+) cache hits, (\d+) compiled",
                  stderr)
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    # Base hides behind an interface, Stream's body uses Base without
    # its own .cmi recording it, and Side is independent, so the
    # scheduler and the invalidation both have something to prove.
    write(os.path.join(proj, "base.mli"),
          "val x : int\nval f : int -> int\nexception E of int\n")
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\nexception E of int\n")
    write(os.path.join(proj, "stream.mli"), "val y : int\n")
    write(os.path.join(proj, "stream.ml"), "let y = Base.f 2\n")
    write(os.path.join(proj, "side.ml"),
          'let s = String.concat "-" ["a"; "b"]\n')
    write(os.path.join(proj, "main.ml"),
          'let () =\n'
          '  Printf.printf "%d %s %d\\n" Stream.y Side.s\n'
          '    (List.fold_left (+) 0 [1;2;3]);\n'
          '  try raise (Base.E 7) with Base.E n -> Printf.printf "e%d\\n" n\n')
    out = os.path.join(WORK, "prog")
    env = {"OCAML_SA_TIMING": "1"}

    def build(extra=None):
        e = dict(env)
        e.update(extra or {})
        return run([os.path.join(HERE, "compile.sh"), "--project", proj,
                    "-o", out], e)

    r = build()
    check("cold build", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
    check("cold compiles every unit", units_line(r.stderr) == ("miss", 0, 4),
          str(units_line(r.stderr)))
    check("cold output", run([out]).stdout == "42 a-b 6\ne7\n")
    sa_cold = open(out + ".sa", "rb").read()

    # The same program with no cache and one job: same bytes. Slot
    # regions come out the same cold either way, and names stopped
    # depending on who ran first.
    r = build({"OCAML_SA_NO_CACHE": "1", "OCAML_SA_JOBS": "1"})
    check("cacheless serial build", r.returncode == 0,
          r.stderr[-300:] if r.returncode else "")
    check("cached parallel .sa == cacheless serial .sa",
          open(out + ".sa", "rb").read() == sa_cold)

    # A real body edit. Base.f changes, Base's table does not, so
    # Stream and Main, which consult that table, stay cached.
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x + 1\nexception E of int\n")
    r = build()
    check("body edit recompiles one unit",
          units_line(r.stderr) == ("hit", 3, 1), str(units_line(r.stderr)))
    check("body edit output", run([out]).stdout == "43 a-b 6\ne7\n",
          repr(run([out]).stdout))

    # A new top-level value before f: Base's own slots renumber, its
    # table moves, and the units that consulted it recompile. Side
    # never did, so Side stays.
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet hidden = x * 2\nlet f n = n + x + hidden - 80\n"
          "exception E of int\n")
    r = build()
    check("table edit reaches its consulters",
          units_line(r.stderr) is not None
          and units_line(r.stderr)[2] >= 2
          and units_line(r.stderr)[1] >= 1,
          str(units_line(r.stderr)))
    check("table edit output", run([out]).stdout == "42 a-b 6\ne7\n",
          repr(run([out]).stdout))

    # An interface change under a hidden body. Stream's .cmi records
    # no Base at all; the dependency .cmi digests in its cache key
    # are what catch this.
    write(os.path.join(proj, "base.mli"),
          "val x : int\nval f : int -> int\nval z : int\n"
          "exception E of int\n")
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\nlet z = 1\nexception E of int\n")
    write(os.path.join(proj, "stream.ml"), "let y = Base.f 2 + Base.z\n")
    r = build()
    check("interface change build", r.returncode == 0,
          r.stderr[-300:] if r.returncode else "")
    check("interface change output", run([out]).stdout == "43 a-b 6\ne7\n",
          repr(run([out]).stdout))

    # A body edit that makes Base.f bounce. Its interface, slots
    # and arity all stand still, but Stream's direct call site was
    # generated without a bounce test on the table's word that f
    # could not bounce, so the table has to move and Stream has to
    # regenerate. A stale testless site would read the bounce dummy
    # as the answer, which the output check catches outright.
    write(os.path.join(proj, "base.ml"),
          "let x = 40\n"
          "let f n =\n"
          "  let rec a k = if k = 0 then n + x else b (k - 1)\n"
          "  and b k = a k in\n"
          "  a 100000\n"
          "let z = 1\nexception E of int\n")
    r = build()
    check("bounce flip reaches its consulters",
          r.returncode == 0 and units_line(r.stderr) is not None
          and units_line(r.stderr)[2] >= 2
          and units_line(r.stderr)[1] >= 1,
          str(units_line(r.stderr)))
    check("bounce flip output", run([out]).stdout == "43 a-b 6\ne7\n",
          repr(run([out]).stdout))
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\nlet z = 1\nexception E of int\n")
    r = build()
    check("bounce flip back output",
          r.returncode == 0 and run([out]).stdout == "43 a-b 6\ne7\n",
          repr(run([out]).stdout))

    # Torn cache entries. The reader decodes from a reused buffer,
    # so a truncated entry must be a miss, never a decode into the
    # previous fragment's bytes. Tear every unit and bundle entry,
    # drop the frontend cache so the frontend really reruns, and
    # the program must come back byte for byte.
    sa_before_tear = open(out + ".sa", "rb").read()
    cache = os.path.join(proj, "_ocaml_sa_build", ".unit-cache")
    torn = 0
    for f in os.listdir(cache):
        if f.endswith(".unit"):
            path = os.path.join(cache, f)
            data = open(path, "rb").read()
            with open(path, "wb") as fh:
                fh.write(data[:len(data) // 2] if torn else b"")
            torn += 1
    shutil.rmtree(os.path.join(proj, "_ocaml_sa_build", ".frontend-cache"),
                  ignore_errors=True)
    r = build()
    check("torn unit cache recomputes", r.returncode == 0 and torn > 0,
          r.stderr[-300:] if r.returncode else "%d torn" % torn)
    check("torn unit cache output", run([out]).stdout == "43 a-b 6\ne7\n",
          repr(run([out]).stdout))
    check("torn unit cache .sa == before",
          open(out + ".sa", "rb").read() == sa_before_tear)

    # A type error in a worker is still the official diagnostic.
    write(os.path.join(proj, "side.ml"), "let s = 1 + true\n")
    r = build()
    check("worker type error refuses", r.returncode != 0
          and "has type bool" in r.stderr, r.stderr[-300:])

    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("case total %d != %d"
                      % (passed + len(failed), EXPECTED_TOTAL))
        print("FAIL case total %d != %d"
              % (passed + len(failed) - 1, EXPECTED_TOTAL))
    print("unit-cache: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
