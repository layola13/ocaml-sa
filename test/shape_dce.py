#!/usr/bin/env python3
"""Shape-gated DCE reuse: a literal edit hits, a shape edit misses.

The projection in bin/dce.ml excludes text literals, so changing a
number in place must reuse the saved kept set and partition while
the new literal still lands in the product and in the chunk
identity. Changing which function is called moves the projection
and must fall back to the full pass, loudly. Both builds are
checked against the same build with the reuse switched off.
"""
import hashlib
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_shape_dce")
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


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    out = os.path.join(WORK, "prog")
    write(os.path.join(proj, "lib.ml"),
          "let helper x = x * 3 + 1\n"
          "let other x = x * 5 + 2\n"
          "let base = 40\n"
          "let label = \"v6\"\n")
    write(os.path.join(proj, "main.ml"),
          "let () =\n"
          "  print_int (Lib.helper Lib.base); print_string \" \";\n"
          "  print_string Lib.label; print_newline ()\n")

    def build(extra=None):
        # The whole-program frontend cache would serve a restored
        # program without running elimination at all.
        shutil.rmtree(os.path.join(proj, "_ocaml_sa_build",
                                   ".frontend-cache"), ignore_errors=True)
        for f in (".frontend-key", ".frontend-key.pending"):
            try:
                os.remove(os.path.join(proj, "_ocaml_sa_build", f))
            except OSError:
                pass
        env = {"OCAML_SA_SEPARATE_STATS": "1"}
        env.update(extra or {})
        return run([os.path.join(HERE, "compile.sh"), "--separate",
                    "--project", proj, "-o", out], env)

    r = build()
    check("cold build", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
    check("cold output", run([out]).stdout == "121 v6\n",
          repr(run([out]).stdout))
    check("cold saves state, no hit claimed",
          "dce shape: hit" not in r.stderr, r.stderr[-300:])

    # Same-length literal edits only: the projection must not move.
    write(os.path.join(proj, "lib.ml"),
          "let helper x = x * 3 + 1\n"
          "let other x = x * 5 + 2\n"
          "let base = 41\n"
          "let label = \"v7\"\n")
    r = build()
    check("literal edit build", r.returncode == 0,
          r.stderr[-300:] if r.returncode else "")
    check("literal edit hits segment splice",
          "dce splice: hit" in r.stderr, r.stderr[-400:])

    def chunk_hashes():
        units = out + ".units"
        return {
            f: hashlib.md5(open(os.path.join(units, f), "rb").read()).hexdigest()
            for f in sorted(os.listdir(units)) if f.endswith(".sa")
        }

    spliced = chunk_hashes()
    check("literal edit output is the new program",
          run([out]).stdout == "124 v7\n", repr(run([out]).stdout))

    r = build({"OCAML_SA_SHAPE_DCE": "0"})
    check("reuse off rebuilds the same program",
          r.returncode == 0 and run([out]).stdout == "124 v7\n",
          repr(run([out]).stdout))
    check("spliced chunks byte-identical to full emit",
          chunk_hashes() == spliced,
          "%s vs %s" % (chunk_hashes(), spliced))

    # A length-changing literal moves segment lengths: the splice
    # must miss loudly, the shape reuse still lands the program,
    # and the re-saved state lets the next same-length edit splice.
    write(os.path.join(proj, "lib.ml"),
          "let helper x = x * 3 + 1\n"
          "let other x = x * 5 + 2\n"
          "let base = 41\n"
          "let label = \"v77\"\n")
    r = build()
    check("length edit misses splice loudly",
          "dce splice: miss" in r.stderr, r.stderr[-400:])
    check("length edit output", run([out]).stdout == "124 v77\n",
          repr(run([out]).stdout))
    write(os.path.join(proj, "lib.ml"),
          "let helper x = x * 3 + 1\n"
          "let other x = x * 5 + 2\n"
          "let base = 42\n"
          "let label = \"v78\"\n")
    r = build()
    check("next literal edit splices again",
          "dce splice: hit" in r.stderr, r.stderr[-400:])
    check("next literal edit output", run([out]).stdout == "127 v78\n",
          repr(run([out]).stdout))

    # A different call target moves the projection: full pass, loud.
    write(os.path.join(proj, "main.ml"),
          "let () =\n"
          "  print_int (Lib.other Lib.base); print_string \" \";\n"
          "  print_string Lib.label; print_newline ()\n")
    r = build()
    check("shape edit build", r.returncode == 0,
          r.stderr[-300:] if r.returncode else "")
    check("shape edit misses loudly",
          "dce shape: miss" in r.stderr, r.stderr[-400:])
    check("shape edit output", run([out]).stdout == "212 v78\n",
          repr(run([out]).stdout))

    print("shape-dce: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
