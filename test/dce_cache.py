#!/usr/bin/env python3
"""Incremental DCE and the split index, tested for the ways they can lie.

A summary cache for dead-code elimination has one failure mode that
matters: remembering an answer that belonged to another program.
Liveness is a property of the linked program, so the cases here move
the program around a unit nobody touched. Dropping the last reference
to a library function has to kill its whole subtree even though the
library's summary is a cache hit, and putting the reference back has
to revive it. Growing a unit past its slot region moves the region,
and summaries written before the move must still print the right
offsets, because they kept the slots symbolic. Every build is also
compared byte for byte against the same build directory with the
summary cache turned off, which is the comparison that cannot be
argued with: same units, same slot layout, same program, so any
difference is the cache.

The split index gets the same treatment. The splitter's chunks from
the index must be the chunks it cuts from the text, byte for byte,
and an index that no longer describes its .sa must be refused in
favour of the text rather than trusted.

Speed is not asserted here; docs/DCE-INCREMENTAL.md carries the
readings and a shared machine makes thresholds flaky.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_dce_cache")
passed, failed = 0, []
# Success-path check total, pinned so a check cannot silently
# vanish: cold 5 + dropped 5 + restored 2 + growth 2 + carry
# chains 1 + splitter 3 + packed widths 2 + torn summaries 3 +
# warmer 7 + cmi stamp 5 + meta index 6 (the cached-vs-uncached
# byte identity counts once per same_without_summary_cache call).
EXPECTED_TOTAL = 41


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


LIB = """\
let zzz_helper x = x * 3 + 1
let zzz_f x = zzz_helper x + 1
let zzz_data = [| %s |]
let zzz_use () = zzz_data.(3)
let x = 40
""" % "; ".join('"entry-%d-%s"' % (i, "x" * 20) for i in range(120))


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    write(os.path.join(proj, "lib.ml"), LIB)
    write(os.path.join(proj, "side.ml"), 'let s = "side"\n')
    out = os.path.join(WORK, "prog")

    def build(extra=None):
        # The whole-program frontend cache would happily serve a
        # restored program without running elimination at all, which
        # is exactly what this file needs to watch. The unit and
        # summary caches stay.
        shutil.rmtree(os.path.join(proj, "_ocaml_sa_build",
                                   ".frontend-cache"), ignore_errors=True)
        # KEEP_SA because this file's comparisons are over the whole
        # .sa bytes; the streamed default writes none, and
        # compile_perf.py is where streamed chunks are compared
        # against the ones cut from a kept file.
        env = {"OCAML_SA_DCE_STATS": "1", "OCAML_SA_SEPARATE_STATS": "1",
               "OCAML_SA_KEEP_SA": "1"}
        env.update(extra or {})
        return run([os.path.join(HERE, "compile.sh"), "--separate",
                    "--project", proj, "-o", out], env)

    def same_without_summary_cache(name):
        cached = open(out + ".sa", "rb").read()
        r = build({"OCAML_SA_NO_DCE_CACHE": "1", "OCAML_SA_JOBS": "1"})
        check(name + ": cached .sa == uncached serial .sa",
              r.returncode == 0 and open(out + ".sa", "rb").read() == cached,
              r.stderr[-300:] if r.returncode else "")

    write(os.path.join(proj, "main.ml"),
          'let () =\n'
          '  print_int (Lib.zzz_f Lib.x); print_string " ";\n'
          '  print_string (Lib.zzz_use ()); print_string " ";\n'
          '  print_string Side.s; print_newline ()\n')
    r = build()
    check("cold build", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
    check("cold output",
          run([out]).stdout.startswith("122 entry-3-")
          and run([out]).stdout.endswith(" side\n"), repr(run([out]).stdout))
    check("cold keeps the library", b"zzz_helper" in open(out + ".sa", "rb").read())
    check("split index written and used",
          os.path.exists(out + ".sa.idx") and "items from index" in r.stderr,
          r.stderr.strip().splitlines()[-1] if r.stderr else "")
    same_without_summary_cache("cold")

    # Drop every reference to Lib. Lib's own text has not moved, so its
    # summaries hit, and that is the point: the kept set has to shrink
    # in a unit nobody edited.
    write(os.path.join(proj, "main.ml"),
          'let () = print_string Side.s; print_newline ()\n')
    r = build()
    sa = open(out + ".sa", "rb").read()
    check("dropped reference build", r.returncode == 0,
          r.stderr[-300:] if r.returncode else "")
    check("dropped reference kills the subtree",
          b"zzz_helper" not in sa and b"zzz_data" not in sa
          and b"entry-3-" not in sa)
    check("dropped reference output", run([out]).stdout == "side\n")
    check("summaries really hit", " hit / " in r.stderr
          and not r.stderr.count("summaries 0 hit"), r.stderr[-400:])
    same_without_summary_cache("dropped")

    # And back again. A cache that remembered the dead answer would
    # link a program missing the functions main now calls.
    write(os.path.join(proj, "main.ml"),
          'let () =\n'
          '  print_int (Lib.zzz_f (Lib.x + 1)); print_string " ";\n'
          '  print_string (Lib.zzz_use ()); print_newline ()\n')
    r = build()
    check("restored reference revives it",
          r.returncode == 0 and b"zzz_helper" in open(out + ".sa", "rb").read()
          and run([out]).stdout.startswith("125 entry-3-"),
          repr(run([out]).stdout))
    same_without_summary_cache("restored")

    # Grow Lib far past its slot slack, so its region moves to the end
    # of the buffer. Every summary that names a Lib slot was written
    # before the move; symbolic slots are why they still print right.
    write(os.path.join(proj, "lib.ml"), LIB + "".join(
        "let grown_%d = %d\n" % (i, i * 11) for i in range(80)))
    write(os.path.join(proj, "main.ml"),
          'let () =\n'
          '  print_int (Lib.zzz_f Lib.x + Lib.grown_79); print_string " ";\n'
          '  print_string (Lib.zzz_use ()); print_newline ()\n')
    r = build()
    check("growth build", r.returncode == 0
          and run([out]).stdout.startswith("991 entry-3-"),
          repr(run([out]).stdout))
    same_without_summary_cache("growth")

    # A single file with many top-level values, so its init splits
    # into dozens of chunks chained through carry blocks and data hides
    # behind outlined helpers. The fragment path and the whole-file
    # path over a --no-dce file have to agree byte for byte; the
    # second one is the old pass's exact input.
    many = os.path.join(WORK, "many.ml")
    write(many, "".join(
        'let v%d = [%s]\n' % (i, "; ".join(
            '"w%d-%d"' % (i, j) for j in range(12))) for i in range(160))
        + 'let () = print_string (List.nth v7 3); print_string " ";\n'
          '  print_string (List.nth v150 1); print_newline ()\n')
    exe = os.path.join(HERE, "_build", "default", "bin", "main.exe")
    env = {}
    r1 = run([exe, many, "-o", os.path.join(WORK, "many.sa")], env)
    r2 = run([exe, "--no-dce", many, "-o", os.path.join(WORK, "many.full.sa")], env)
    r3 = run([exe, "--dce-only", os.path.join(WORK, "many.full.sa"),
              "-o", os.path.join(WORK, "many.whole.sa")], env)
    check("carry chains: fragments == whole file",
          r1.returncode == r2.returncode == r3.returncode == 0
          and open(os.path.join(WORK, "many.sa"), "rb").read()
          == open(os.path.join(WORK, "many.whole.sa"), "rb").read(),
          (r1.stderr + r3.stderr)[-300:])

    # The splitter, both ways over the same .sa.
    backend = os.environ.get(
        "OCAML_SCI",
        os.path.join(HERE, "..", "ocaml-sci-81e801c", "_build", "default",
                     "bin", "main.exe"))
    # Direct splitter calls bypass compile.sh, which is where the
    # backend switches normally live: constprop off for compile
    # time, depth-2 inlining off because it miscompiles
    # exception paths at this pin (corpus 33 and 55).
    os.environ.setdefault("SA_NO_CONSTPROP", "1")
    os.environ.setdefault("SA_INLINE_DEPTH2", "0")
    split = os.path.join(HERE, "scripts", "split_units.py")

    def do_split(label, sa, extra=None):
        d = os.path.join(WORK, label + ".units")
        r = run(["python3", split, sa, "--backend", backend,
                 "--out", os.path.join(WORK, label), "--dir", d,
                 "--stats"], extra)
        return r, d

    r_idx, d_idx = do_split("byindex", out + ".sa")
    r_txt, d_txt = do_split("bytext", out + ".sa",
                            {"OCAML_SA_NO_SPLIT_INDEX": "1"})
    names_idx = sorted(f for f in os.listdir(d_idx) if f.endswith(".sa"))
    names_txt = sorted(f for f in os.listdir(d_txt) if f.endswith(".sa"))
    check("index chunks == text chunks",
          r_idx.returncode == r_txt.returncode == 0
          and names_idx == names_txt
          and all(open(os.path.join(d_idx, n), "rb").read()
                  == open(os.path.join(d_txt, n), "rb").read()
                  for n in names_idx),
          "%d chunks" % len(names_idx))
    check("index binary runs",
          run([os.path.join(WORK, "byindex")]).stdout.startswith("991 "))

    # An index that no longer describes its .sa is refused, and the
    # text path still builds the program.
    stale = os.path.join(WORK, "stale.sa")
    shutil.copyfile(out + ".sa", stale)
    shutil.copyfile(out + ".sa.idx", stale + ".idx")
    with open(stale, "ab") as f:
        f.write(b"// touched after the index was written\n")
    r, d = do_split("stale", stale)
    man = json.load(open(os.path.join(d, "manifest.json")))
    check("stale index refused for the text",
          r.returncode == 0 and "does not describe" in r.stderr
          and man.get("items_from") == "text"
          and run([os.path.join(WORK, "stale")]).stdout.startswith("991 "),
          r.stderr[-300:])

    # Summary tables pack at the width their values need
    # (dce-summary-6): one byte for a small function's counts, two
    # or three where registers, references, operands or line
    # offsets outgrow it, sign-extended where the table is signed.
    # A width chosen or decoded wrong truncates a value the
    # worklist then trusts, so this program crosses the one-byte
    # boundary in every table it can reach -- 320 helpers called
    # from main, a 400-deep let chain in one function, 600 slots
    # of data -- and the cached build must match the uncached one
    # byte for byte and answer right.
    write(os.path.join(proj, "lib.ml"),
          "".join("let h%d x = x + %d\n" % (i, i) for i in range(320))
          + "let data = [| %s |]\n"
          % "; ".join(str(i * 7) for i in range(600))
          + "let chain x =\n"
          + "".join("  let a%d = a%d + 1 in\n" % (i, i - 1)
                    for i in range(1, 400)).replace("a0", "x", 1)
          + "  a399\n")
    write(os.path.join(proj, "main.ml"),
          "let () =\n  print_int ("
          + " + ".join("Lib.h%d 0" % i for i in range(320))
          + " + Lib.chain 0 + Lib.data.(599)); print_newline ()\n")
    r = build()
    want = str(sum(range(320)) + 399 + 599 * 7) + "\n"
    check("packed widths build and answer",
          r.returncode == 0 and run([out]).stdout == want,
          repr(run([out]).stdout) + " want " + repr(want))
    same_without_summary_cache("packed widths")

    # A torn summary is a miss, not a failure and not a wrong
    # answer: summaries are read whole and decoded from the bytes
    # (dce-summary-6), so a truncated file raises in the decoder,
    # the fragment is recomputed, and the output is the cached
    # build's output byte for byte. Truncate the largest few
    # summaries and empty one outright.
    dce_dir = os.path.join(proj, "_ocaml_sa_build", ".unit-cache", "dce")
    summaries = sorted(
        (os.path.join(dce_dir, f) for f in os.listdir(dce_dir)
         if f.endswith(".dce")),
        key=os.path.getsize, reverse=True)
    check("summaries on disk to tear", len(summaries) >= 4,
          "%d files" % len(summaries))
    for f in summaries[:3]:
        with open(f, "r+b") as fh:
            fh.truncate(10)
    with open(summaries[3], "wb"):
        pass
    r = build()
    check("torn summaries recompute and answer",
          r.returncode == 0 and run([out]).stdout == want,
          repr(run([out]).stdout) + " want " + repr(want)
          + r.stderr[-300:])
    same_without_summary_cache("torn summaries")

    # Summaries warmed while the units compile, in slots the graph
    # could not fill and for whatever is left at the end. The warmer
    # predicts each unit's carry chain -- a reset, then its init
    # chunks in order -- and writes under the content keys the pass
    # itself computes, so the ways this can lie are narrow and both
    # are checked here. If the predicted chain or the context
    # spelling drifted from the program's walk, the pass would miss
    # the warmed summaries and compute them itself, which the
    # summary counts below would show; and whatever the warmer
    # wrote, the .sa has to be the unwarmed build's byte for byte.
    # The project is a chain of units with data and several init
    # chunks apiece, because a graph with no depth never leaves a
    # slot idle and a unit with one chunk has no carry context to
    # get wrong.
    warm_proj = os.path.join(WORK, "warmproj")
    os.makedirs(warm_proj)
    for i in range(14):
        prev = "U%02d.total + " % (i - 1) if i else ""
        write(os.path.join(warm_proj, "u%02d.ml" % i),
              "".join('let v%d = [%s]\n' % (j, "; ".join(
                  '"u%d-%d-%d"' % (i, j, k) for k in range(10)))
                  for j in range(40))
              + "".join("let h%d x = x + %d + List.length v%d\n"
                        % (j, j, j % 40) for j in range(30))
              + "let total = %s%s\n" % (prev, " + ".join(
                  "h%d 0" % j for j in range(30))))
    write(os.path.join(warm_proj, "main.ml"),
          'let () = print_int U13.total; print_string " ";\n'
          '  print_string (List.nth U03.v7 3); print_newline ()\n')
    warm_out = os.path.join(WORK, "warmprog")

    def warm_build(extra):
        shutil.rmtree(os.path.join(warm_proj, "_ocaml_sa_build"),
                      ignore_errors=True)
        shutil.rmtree(warm_out + ".units", ignore_errors=True)
        env = {"OCAML_SA_DCE_STATS": "1", "OCAML_SA_KEEP_SA": "1",
               "OCAML_SA_TIMING": "1", "OCAML_SA_JOBS": "4"}
        env.update(extra)
        return run([os.path.join(HERE, "compile.sh"), "--separate",
                    "--project", warm_proj, "-o", warm_out], env)

    def summary_counts(stderr):
        import re
        m = re.search(r"summaries (\d+) hit / (\d+) computed", stderr)
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    # The warmer is off by default on muse's ruling -- this
    # machine's quota makes jobs=2 oversubscribed already -- so the
    # test opts in by number, the way a multicore machine would.
    r = warm_build({"OCAML_SA_DCE_WARM": "4"})
    warmed_sa = open(warm_out + ".sa", "rb").read() if r.returncode == 0 else b""
    hit, computed = summary_counts(r.stderr)
    check("warmed cold build runs",
          r.returncode == 0 and run([warm_out]).stdout.endswith(" u3-7-3\n"),
          repr(run([warm_out]).stdout) + r.stderr[-300:])
    check("warmer queued the bundle and the units",
          "dce warmer:" in r.stderr and "fragments queued" in r.stderr,
          [l for l in r.stderr.splitlines() if "warmer" in l][:1])
    # The runtime, main and main's own fragment are generated at
    # link time and are the pass's own; everything a fragment owns should already be on
    # disk. A predicted chain that drifted would show up here as
    # the init sections being computed again.
    check("warmed summaries are the ones the pass reads",
          hit > 100 and computed <= 10,
          "%d hit / %d computed" % (hit, computed))
    r = warm_build({"OCAML_SA_DCE_WARM": "0"})
    hit0, computed0 = summary_counts(r.stderr)
    check("unwarmed cold build computes them all",
          r.returncode == 0 and computed0 > 100,
          "%d hit / %d computed" % (hit0, computed0))
    check("warmed .sa == unwarmed .sa",
          open(warm_out + ".sa", "rb").read() == warmed_sa)
    r = warm_build({})
    check("the default stays unwarmed and still agrees",
          r.returncode == 0 and "dce warmer:" not in r.stderr
          and open(warm_out + ".sa", "rb").read() == warmed_sa,
          r.stderr[-300:] if r.returncode else "")
    r = warm_build({"OCAML_SA_JOBS": "1", "OCAML_SA_DCE_WARM": "4"})
    check("one job stays serial and still agrees",
          r.returncode == 0 and "dce warmer:" not in r.stderr
          and open(warm_out + ".sa", "rb").read() == warmed_sa,
          r.stderr[-300:] if r.returncode else "")

    # The .cmi index trusts a stat stamp (size, mtime, inode,
    # device) recorded beside the digest, and only hashes when
    # the stamp does not vouch for the file. A touched .cmi keeps
    # its hit through the hash; a torn or pruned one must not.
    def cmi_counts(stderr):
        import re
        m = re.search(r"single typing: (\d+) .cmi written, "
                      r"(\d+) .cmi cache hits", stderr)
        return (int(m.group(1)), int(m.group(2))) if m else (-1, -1)

    r = build({"OCAML_SA_TIMING": "1"})
    expected_out = run([out]).stdout
    written, hits = cmi_counts(r.stderr)
    check("cmi stamp: warm build writes no .cmi",
          r.returncode == 0 and written == 0 and hits >= 3,
          "%d written / %d hits" % (written, hits))
    lib_cmi = os.path.join(proj, "_ocaml_sa_build", "lib.cmi")
    st = os.stat(lib_cmi)
    os.utime(lib_cmi, (st.st_atime + 2, st.st_mtime + 2))
    r = build({"OCAML_SA_TIMING": "1"})
    written, hits = cmi_counts(r.stderr)
    check("cmi stamp: touched .cmi still hits by hash",
          r.returncode == 0 and written == 0 and hits >= 3
          and run([out]).stdout == expected_out,
          "%d written / %d hits" % (written, hits))
    data = bytearray(open(lib_cmi, "rb").read())
    data[len(data) // 2] ^= 0xFF
    with open(lib_cmi, "wb") as f:
        f.write(data)
    r = build({"OCAML_SA_TIMING": "1"})
    written, hits = cmi_counts(r.stderr)
    check("cmi stamp: same-size corrupted .cmi is rewritten",
          r.returncode == 0 and written >= 1
          and run([out]).stdout == expected_out,
          "%d written / %d hits" % (written, hits))
    side_cmi = os.path.join(proj, "_ocaml_sa_build", "side.cmi")
    with open(side_cmi, "r+b") as f:
        f.truncate(4)
    r = build({"OCAML_SA_TIMING": "1"})
    written, hits = cmi_counts(r.stderr)
    check("cmi stamp: truncated .cmi is rewritten",
          r.returncode == 0 and written >= 1
          and run([out]).stdout == expected_out,
          "%d written / %d hits" % (written, hits))
    os.remove(lib_cmi)
    r = build({"OCAML_SA_TIMING": "1"})
    written, hits = cmi_counts(r.stderr)
    check("cmi stamp: pruned .cmi is rewritten",
          r.returncode == 0 and written >= 1
          and run([out]).stdout == expected_out,
          "%d written / %d hits" % (written, hits))

    # The meta index holds every live entry's meta in one file,
    # vouched for by the same stat stamp. Anything the stamp does
    # not vouch for -- a touched, torn or pruned .unit, a corrupt
    # index -- must fall back to reading the entry itself and
    # still answer the same program.
    import glob
    unit_cache = os.path.join(proj, "_ocaml_sa_build", ".unit-cache")
    meta_index = os.path.join(unit_cache, ".meta-index")
    r = build()
    sa_before = open(out + ".sa", "rb").read()
    check("meta index: written beside the unit cache",
          r.returncode == 0 and os.path.isfile(meta_index)
          and run([out]).stdout == expected_out)
    units = sorted(glob.glob(os.path.join(unit_cache, "*.unit")))
    lib_units = [u for u in units
                 if os.path.basename(u).startswith("lib-")]
    victim = lib_units[0] if lib_units else units[0]
    st = os.stat(victim)
    os.utime(victim, (st.st_atime + 2, st.st_mtime + 2))
    r = build()
    check("meta index: touched .unit still answers",
          r.returncode == 0 and run([out]).stdout == expected_out
          and open(out + ".sa", "rb").read() == sa_before,
          r.stderr[-300:] if r.returncode else "")
    with open(meta_index, "wb") as f:
        f.write(b"not an index\n\n\x00\x01\x02")
    r = build()
    check("meta index: corrupt index falls back to the entries",
          r.returncode == 0 and run([out]).stdout == expected_out
          and open(out + ".sa", "rb").read() == sa_before,
          r.stderr[-300:] if r.returncode else "")
    data = bytearray(open(victim, "rb").read())
    nl = data.index(b"\n")
    for i in range(nl + 1, min(nl + 65, len(data))):
        data[i] ^= 0xFF
    with open(victim, "wb") as f:
        f.write(data)
    r = build()
    check("meta index: same-size corrupted meta recomputes",
          r.returncode == 0 and run([out]).stdout == expected_out
          and open(out + ".sa", "rb").read() == sa_before,
          r.stderr[-300:] if r.returncode else "")
    os.remove(victim)
    r = build()
    check("meta index: pruned .unit recomputes",
          r.returncode == 0 and run([out]).stdout == expected_out
          and open(out + ".sa", "rb").read() == sa_before,
          r.stderr[-300:] if r.returncode else "")
    r = build({"OCAML_SA_NO_META_INDEX": "1"})
    check("meta index: switched off answers the same",
          r.returncode == 0 and run([out]).stdout == expected_out
          and open(out + ".sa", "rb").read() == sa_before,
          r.stderr[-300:] if r.returncode else "")

    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("case total %d != %d"
                      % (passed + len(failed), EXPECTED_TOTAL))
    print("dce-cache: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
