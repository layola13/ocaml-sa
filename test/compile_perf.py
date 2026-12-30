#!/usr/bin/env python3
"""The compile-time cuts, tested for the ways a cache can lie.

Speed is not asserted here -- a shared machine makes thresholds
flaky, and docs/COMPILE-PERF.md carries the readings. What is
asserted is that the fast paths produce the slow paths' answers:
stock ocamlc type-checks happily against the .cmi files the
frontend wrote in its one check of each unit (the bytes are not
ocamlc's -- the processes mint different identifier stamps before
they reach the unit -- and docs/SINGLE-TYPING.md says why that is
safe), a
comment-only edit recompiles one unit and nothing downstream, an
interface change does reach downstream, a warm rebuild is served
from cache and still runs, a separate project build writes no
whole .sa and its streamed chunks are byte-identical to the ones
cut from a kept .sa, an edit after a cache hit does not rewrite
the cached .sa through the hard link, and the local-label guard
in the splitter still refuses a missing label while ignoring one
spelled inside string data.
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_compile_perf")
passed, failed = 0, []
checks = [0]
# Success-path total: cold 3 + stock .cmi 1 + warm 5 + comment 4
# + keep-sa/streamed 3 + linker switch 2 + edit/restore 4 + .mli
# comment/interface 2 (=24), locs project 18 (cold/backend batch
# 3, equal-length 2, length-changing 2, reverted 2, deleted units
# 2, cold backend cache 3, new exported value 2, breaking change
# plus recovery 2), sharded graph 3, label guard 2 (each guard
# has two call sites but runs one).  Pinning it means a dropped
# check fails loudly instead of shrinking the cache-honesty
# claims while staying green.
EXPECTED_TOTAL = 47


def check(name, ok, detail=""):
    global passed
    checks[0] += 1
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

    def chunks():
        d = out + ".units"
        return {f: open(os.path.join(d, f), "rb").read()
                for f in sorted(os.listdir(d)) if f.endswith(".sa")}

    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("cold build", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
    r2 = run([out])
    check("cold output", r2.stdout == "42 43,44\n", repr(r2.stdout))
    # The splitter was the .sa's only reader, so no whole .sa was
    # written; the chunks are the artifact now.
    check("cold writes no whole .sa", not os.path.exists(out + ".sa"))
    chunks_cold = chunks()

    # The frontend's .cmi files, read by stock ocamlc. They are not
    # byte-identical to ocamlc's own and cannot be: a .cmi records
    # real identifier stamps, and the two processes mint different
    # ones before they reach the unit. What has to hold is that the
    # interfaces mean the same thing to the official checker, CRCs
    # included, and that the bytes are stable across our own builds
    # -- the comment and .mli cases below are where instability
    # would show up as downstream work.
    build = os.path.join(proj, "_ocaml_sa_build")
    ref = os.path.join(WORK, "ref")
    os.makedirs(ref)
    ok = True
    for f in ("mid.ml", "main.ml"):
        base = os.path.splitext(f)[0]
        rr = run(["ocamlc", "-c", "-no-keep-locs", "-I", build,
                  "-stop-after", "typing",
                  "-o", os.path.join(ref, base + ".cmo"),
                  "./" + f], cwd=proj)
        ok = ok and rr.returncode == 0
    check("stock ocamlc reads the frontend's .cmi files", ok)

    # Warm: nothing moved, so nothing should run.
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("warm build", r.returncode == 0)
    check("warm runs no frontend at all",
          "single typing" not in r.stderr and "cmi:" not in r.stderr,
          r.stderr[:200])
    check("warm frontend hit", "cache hit" in r.stderr)
    check("warm skips frontend and splitter",
          "frontend and splitter skipped" in r.stderr, r.stderr[-200:])
    check("warm output", run([out]).stdout == "42 43,44\n")

    # A comment in Base: its .cmi cannot move, so Mid and Main must
    # not recompile, and the chunks must come out identical, which
    # is what lets the backend and ld cut off too.
    with open(os.path.join(proj, "base.ml"), "a") as f:
        f.write("\n(* a comment *)\n")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("comment build", r.returncode == 0)
    check("comment recompiles one unit, no cmi",
          "1 compiled" in r.stderr and "0 .cmi written" in r.stderr,
          r.stderr[:200])
    check("comment chunks identical", chunks() == chunks_cold)
    check("comment backend and ld cutoff",
          "chunks unchanged" in r.stderr and "ld skipped" in r.stderr,
          r.stderr[-300:])

    # The kept-.sa path cuts the same chunks the stream did, and a
    # streamed build after it does not leave the stale .sa behind.
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out],
            dict(env, OCAML_SA_KEEP_SA="1"))
    check("keep-sa build", r.returncode == 0 and os.path.exists(out + ".sa"),
          r.stderr[-300:] if r.returncode else "")
    check("keep-sa chunks == streamed chunks", chunks() == chunks_cold)
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    check("streamed build removes stale .sa",
          r.returncode == 0 and not os.path.exists(out + ".sa")
          and run([out]).stdout == "42 43,44\n")

    # The linker is part of the build stamp: switching it relinks
    # with the named linker instead of serving the other linker's
    # binary from the hot cutoff, and switching back does too.
    import json as _json
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out],
            dict(env, OCAML_SA_LD="ld"))
    man = _json.load(open(out + ".units/manifest.json"))
    check("linker switch relinks with ld",
          r.returncode == 0 and man.get("linker") == "ld"
          and "ld skipped" not in r.stderr
          and run([out]).stdout == "42 43,44\n", r.stderr[-300:])
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    man = _json.load(open(out + ".units/manifest.json"))
    check("linker switch back relinks",
          r.returncode == 0
          and man.get("linker") == (shutil.which("ld.lld") or "ld")
          and run([out]).stdout == "42 43,44\n", r.stderr[-300:])

    # A real change after cache hits, then back. The restore has
    # to serve the restored program, not whichever cache layer
    # remembered the edited one.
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

    # Locations in an .mli, shifted by a comment at the top. The
    # interface didn't move, so only the .mli itself recompiles.
    write(os.path.join(proj, "base.mli"),
          "(* a long comment\n   over several lines *)\n\n"
          "val x : int\nval f : int -> int\n")
    # Through compile.sh, not project_cmi.py directly: the driver
    # passes the unix include flags, they're part of the cache
    # stamp, and a bare call recompiles everything for that reason
    # alone -- which is how the interface test below used to pass
    # without proving anything.
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    n = int(re.search(r"single typing: (\d+) \.cmi written", r.stderr).group(1))
    check("mli comment shifts no downstream cmi",
          r.returncode == 0 and n == 1, r.stderr[:200])

    # An interface change must reach downstream .cmi files.
    write(os.path.join(proj, "base.mli"),
          "val x : int\nval f : int -> int\nval z : int\n")
    write(os.path.join(proj, "base.ml"),
          "let x = 40\nlet f n = n + x\nlet z = 0\n")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", out], env)
    # base.mli, base.ml and mid.ml at least; main depends on Mid.
    n = int(re.search(r"single typing: (\d+) \.cmi written", r.stderr).group(1))
    check("interface change reaches downstream",
          r.returncode == 0 and n >= 3, r.stderr[:200])

    # A unit with no .mli, which is json.ml's shape. Main imports
    # both A and B on purpose: that's the program a stale B .cmi
    # would break.
    def cmi_compiled(stderr):
        m = re.search(r"single typing: (\d+) \.cmi written", stderr)
        return int(m.group(1)) if m else -1

    def batch(stderr):
        # The stats line grew a direct-o fallback count when
        # direct .o became the default; parse it rather than
        # letting the old shape silently read as no batch at all.
        m = re.search(r"backend batch [^\n]*?\((\d+) files, "
                      r"(\d+) cache hits, (\d+) misses, "
                      r"(\d+) direct-o fallbacks\)", stderr)
        return tuple(int(x) for x in m.groups()) if m else (-1, -1, -1, -1)

    proj2 = os.path.join(WORK, "locs")
    os.makedirs(proj2)
    write(os.path.join(proj2, "b.ml"), "let y = A.f 10\nlet z = A.g 2\n")
    write(os.path.join(proj2, "main.ml"),
          'let () = Printf.printf "%d %d %d\\n" B.y B.z (A.f 100)\n')
    out2 = os.path.join(WORK, "locs_prog")

    def build2():
        return run([os.path.join(HERE, "compile.sh"), "--separate",
                    "--project", proj2, "-o", out2], env)

    def a_src(body, extra=""):
        write(os.path.join(proj2, "a.ml"),
              "let f x = x + %s\nlet g x = x * 3\n%s" % (body, extra))

    a_src("1")
    r = build2()
    check("locs cold build", r.returncode == 0, r.stderr[-300:])
    check("locs cold output", run([out2]).stdout == "11 6 101\n")
    files, hits, misses, fallbacks = batch(r.stderr)
    check("backend batch ran cold", files > 0 and misses == files and fallbacks == 0,
          r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "")

    a_src("2")                      # same length: the old cache coped
    r = build2()
    check("equal-length body edit recompiles one cmi",
          r.returncode == 0 and cmi_compiled(r.stderr) == 1, r.stderr[:200])
    check("equal-length output", run([out2]).stdout == "12 6 102\n")

    a_src("20000")                  # longer: offsets after f all shift
    r = build2()
    check("length-changing body edit recompiles one cmi",
          r.returncode == 0 and cmi_compiled(r.stderr) == 1, r.stderr[:200])
    check("length-changing output (no stale downstream, no CRC clash)",
          run([out2]).stdout == "20010 6 20100\n", run([out2]).stdout)

    # Reverting returns A's chunk to a text the backend has already
    # emitted, while its .o stamp describes the edited version.
    # The backend cache is on by default again at the 5333edd pin
    # (bear's single-file fast path cut its cold key computation
    # from about 109s of CPU on ococ to about 1.2s), so the
    # default serves that one chunk from the cache; the output
    # must be the restored program either way.
    a_src("2")
    r = build2()
    files, hits, misses, fallbacks = batch(r.stderr)
    check("reverted chunk served by the default backend cache",
          r.returncode == 0 and files > 0 and hits == files
          and misses == 0 and fallbacks == 0,
          "files=%d hits=%d misses=%d fallbacks=%d"
          % (files, hits, misses, fallbacks))
    check("reverted output", run([out2]).stdout == "12 6 102\n")

    # Deleting the units directory throws away every .o and stamp,
    # and the project build directory's cache beside it serves
    # the whole rebuild by default.
    shutil.rmtree(out2 + ".units")
    r = build2()
    files, hits, misses, fallbacks = batch(r.stderr)
    check("deleted units served whole by the default backend cache",
          r.returncode == 0 and files > 0 and hits == files
          and misses == 0 and fallbacks == 0,
          "files=%d hits=%d misses=%d fallbacks=%d"
          % (files, hits, misses, fallbacks))
    check("rebuilt output", run([out2]).stdout == "12 6 102\n")

    # A genuinely cold cache still misses on every chunk, so the
    # hits above are a real comparison and not a counter that
    # always says hit: throw the backend cache away with the
    # units, rebuild cold, then delete the units once more and
    # watch the fresh cache serve them.
    shutil.rmtree(out2 + ".units")
    shutil.rmtree(os.path.join(proj2, "_ocaml_sa_build",
                               ".backend-cache"))
    r = build2()
    files, hits, misses, fallbacks = batch(r.stderr)
    check("cold backend cache misses every chunk",
          r.returncode == 0 and files > 0 and misses == files
          and hits == 0,
          "files=%d hits=%d misses=%d" % (files, hits, misses))
    shutil.rmtree(out2 + ".units")
    r = build2()
    files, hits, misses, fallbacks = batch(r.stderr)
    check("fresh backend cache serves deleted units",
          r.returncode == 0 and files > 0 and misses == 0
          and hits == files and fallbacks == 0,
          "files=%d hits=%d misses=%d fallbacks=%d"
          % (files, hits, misses, fallbacks))
    check("cold-cache rebuilt output", run([out2]).stdout == "12 6 102\n")

    # A real interface change: a new exported value. B and Main
    # both import A, so all three .cmi files have to move.
    a_src("2", "let h x = x - 1\n")
    r = build2()
    check("new exported value reaches downstream cmi",
          r.returncode == 0 and cmi_compiled(r.stderr) >= 3, r.stderr[:200])
    check("new value output", run([out2]).stdout == "12 6 102\n")

    # And a breaking one has to fail loudly rather than link the
    # program the cache remembers.
    write(os.path.join(proj2, "a.ml"),
          "let f x = string_of_int x\nlet g x = x * 3\nlet h x = x - 1\n")
    r = build2()
    check("breaking interface change is refused, not cached over",
          r.returncode != 0 and "string" in (r.stderr + r.stdout),
          (r.stderr + r.stdout)[-200:])
    a_src("2", "let h x = x - 1\n")
    r = build2()
    check("recovery after a refused build",
          r.returncode == 0 and run([out2]).stdout == "12 6 102\n",
          r.stderr[-200:])

    # Sharded ocamldep and critical-path scheduling, on a graph
    # wide and heavy enough to take both paths: a chain of small
    # units three large leaves wait for, plus large units nothing
    # waits for. The sharded graph must give the serial build's
    # program byte for byte in its chunks, and a syntax error in
    # one shard must still meet stock's diagnostic rather than a
    # shard's fragment of one. Padding is comment text, because
    # the shard threshold reads source size and a test should not
    # have to compile a quarter megabyte of real code to cross it.
    proj3 = os.path.join(WORK, "shards")
    os.makedirs(proj3)
    pad = "(* " + "x" * 12000 + " *)\n"
    write(os.path.join(proj3, "c0.ml"), pad + "let v = 1\n")
    for i in range(1, 10):
        write(os.path.join(proj3, "c%d.ml" % i),
              pad + "let v = C%d.v + 1\n" % (i - 1))
    for i in range(8):
        write(os.path.join(proj3, "w%d.ml" % i),
              pad * 2 + "let v = %d\n" % i)
    write(os.path.join(proj3, "main.ml"),
          'let () = Printf.printf "%d %d\\n" C9.v (W0.v + W7.v)\n')
    out3 = os.path.join(WORK, "shardprog")

    def build3(jobs):
        shutil.rmtree(os.path.join(proj3, "_ocaml_sa_build"),
                      ignore_errors=True)
        shutil.rmtree(out3 + ".units", ignore_errors=True)
        if os.path.exists(out3):
            os.remove(out3)
        e = dict(env)
        e["OCAML_SA_JOBS"] = str(jobs)
        return run([os.path.join(HERE, "compile.sh"), "--separate",
                    "--project", proj3, "-o", out3], env=e)

    r = build3(4)
    check("sharded graph builds", r.returncode == 0
          and run([out3]).stdout == "10 7\n", r.stderr[-300:])
    d = out3 + ".units"
    sharded = {f: open(os.path.join(d, f), "rb").read()
               for f in sorted(os.listdir(d)) if f.endswith(".sa")}
    r = build3(1)
    serial = {f: open(os.path.join(d, f), "rb").read()
              for f in sorted(os.listdir(d)) if f.endswith(".sa")}
    check("sharded and serial chunks agree byte for byte",
          r.returncode == 0 and sharded == serial)
    write(os.path.join(proj3, "c5.ml"), pad + "let v = C4.v +\n")
    r = build3(4)
    check("syntax error in a shard keeps the stock diagnostic",
          r.returncode != 0 and "Syntax error" in (r.stderr + r.stdout),
          (r.stderr + r.stdout)[-300:])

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

    if checks[0] != EXPECTED_TOTAL:
        failed.append("case total %d != %d" % (checks[0], EXPECTED_TOTAL))
    print("compile_perf: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
