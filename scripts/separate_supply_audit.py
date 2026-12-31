#!/usr/bin/env python3
"""Audit: docs/SEPARATE-SUPPLY.md must describe the separate shape
the code actually emits.

The doc is the supply contract a non-asm backend (ruili's emit_c,
muse's ruling in relay 103538) codes against: how to get chunks,
the chunk file's segment order, manifest.json's fields, and the
index formats. A stale contract is worse than none -- the consumer
builds against numbers and field names that moved. So every claim
that can be read out of the code is read out of the code here and
required to appear in the doc: budget defaults and their env
names, the stream/index magics and versions, chunk naming, the
@export foreign spelling, and every manifest key write_manifest
emits (top level and per chunk).

Run: python3 scripts/separate_supply_audit.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as f:
        return f.read()


def main():
    doc = read("docs", "SEPARATE-SUPPLY.md")
    split = read("scripts", "split_units.py")
    compile_sh = read("compile.sh")
    dce = read("bin", "dce.ml")
    main_ml = read("bin", "main.ml")

    # Budgets: defaults and env names come from the splitter's
    # argparse; the doc must quote the same numbers.
    for env, flag in (("OCAML_SA_UNIT_LINES", "--budget-lines"),
                      ("OCAML_SA_UNIT_FUNCS", "--budget-funcs")):
        m = re.search(r'env_count\("%s", (\d+)\)' % env, split)
        check("%s default in code" % env, m is not None)
        if m:
            check("doc quotes %s=%s" % (env, m.group(1)),
                  "%s=%s" % (env, m.group(1)) in doc)
        check("doc names %s" % flag, flag in doc)

    # Entry shapes compile.sh accepts.
    for shape in ("--separate --project DIR", "--separate prog.ml",
                  "--chunks-only --project DIR",
                  "--chunks-only prog.ml",
                  "OCAML_SA_SEPARATE=1", "OCAML_SA_KEEP_SA=1",
                  "OCAML_SA_SEPARATE_STATS=1"):
        check("compile.sh has %s" % shape.split("=")[0],
              shape.split("=")[0] in compile_sh)
        check("doc names %s" % shape, shape in doc)

    # Chunk naming and the foreign spelling.
    for token, src in (("Ocaml_sa_shared", split),
                       (".part%d", split), ("@export ", split),
                       ('"runtime"', split)):
        check("code spells %s" % token, token in src)
    for token in ("Ocaml_sa_shared", ".part1", "@export", "runtime",
                  "manifest.json", ".units"):
        check("doc names %s" % token, token in doc)
    check("chunk comment line in code and doc",
          "split from the whole-program .sa after DCE" in split
          and "split from the whole-program .sa after DCE" in doc)

    # Manifest keys: every key write_manifest emits, top level and
    # per chunk, must be named in the doc. Keys are read out of the
    # two dict literals, not restated here.
    wm = split[split.index("def write_manifest"):]
    wm = wm[:wm.index("\ndef main")]
    keys = set(re.findall(r'"([a-z_]+)":', wm))
    check("manifest keys found", len(keys) >= 20, str(sorted(keys)))
    for key in sorted(keys):
        check("doc names manifest key %s" % key,
              "`%s`" % key in doc or '"%s"' % key in doc)

    # Index and stream magics/versions.
    check("file index v3 emitted by dce.ml",
          "ocaml-sa-split-index 3" in dce)
    check("partition index v4 emitted by dce.ml",
          "ocaml-sa-split-index 4" in dce)
    check("splitter reads index versions 1/2/3",
          'head[1] not in (b"1", b"2", b"3")' in split)
    check("splitter reads partition version 4",
          'head[1] != b"4"' in split)
    check("stream v1 emitted by main.ml",
          "ocaml-sa-split-stream 1" in main_ml)
    check("stream v2 emitted by dce.ml",
          "ocaml-sa-split-stream 2" in dce)
    check("splitter reads stream versions 1/2",
          'head[1] not in (b"1", b"2")' in split)
    for token in ("ocaml-sa-split-index", "ocaml-sa-split-stream",
                  "preamble", "kept digest", "content digest"):
        check("doc names %s" % token, token in doc)

    # Chunks-only supply (2026-12-28): the mode the doc used to
    # say did not exist. Pin the agreements a consumer codes
    # against -- no backend needed, its own .chunks directory,
    # no build stamp, the manifest marker -- and then run it.
    check("splitter accepts --chunks-only",
          '"--chunks-only"' in split and "chunks_only" in split)
    check("backend required only without --chunks-only",
          "--backend is required unless --chunks-only" in split)
    check("chunks-only defaults to <out>.chunks",
          '".chunks" if a.chunks_only' in split
          and "prog.chunks" in doc)
    check("compile.sh streams chunks-only without a backend",
          '--chunks-only --out "$OUT"' in compile_sh)
    check("doc names the supply shapes",
          "--chunks-only --project DIR" in doc
          and "split_units.py PROG.sa --chunks-only" in doc)

    # Functional: a two-unit synthetic SA cut supply-style. The
    # audit runs the splitter on text it writes itself, in a
    # temp dir, with no backend on the command line -- exactly
    # the consumer's shape.
    fixture = (
        "// synthetic supply fixture\n"
        "@extern sa_print_bytes(&msg: ptr, len: u64) -> void\n"
        "@const VT_a = vtable { call = @ocaml_fn_alpha_1 }\n"
        "@const VT_b = vtable { call = @ocaml_fn_beta_1 }\n"
        "\n"
        "@ocaml_fn_alpha_1(c, a):\nL_ENTRY:\n    return a\n"
        "\n"
        "@ocaml_init_Alpha_1(bounce, carry):\nL_ENTRY:\n"
        "    v = &VT_a\n    return v\n"
        "\n"
        "@ocaml_fn_beta_1(c, a):\nL_ENTRY:\n    return a\n"
        "\n"
        "@ocaml_init_Beta_2(bounce, carry):\nL_ENTRY:\n"
        "    v = &VT_b\n    return v\n"
        "\n"
        "@main() -> i32:\nL_ENTRY:\n"
        "    a = call @ocaml_init_Alpha_1(0, 1)\n"
        "    b = call @ocaml_init_Beta_2(0, 1)\n"
        "    return 0\n")
    splitter = os.path.join(HERE, "scripts", "split_units.py")
    with tempfile.TemporaryDirectory() as td:
        sa = os.path.join(td, "prog.sa")
        out = os.path.join(td, "prog")
        with open(sa, "w") as f:
            f.write(fixture)
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out, "--budget-funcs", "1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        check("chunks-only run exits 0 without a backend",
              proc.returncode == 0, proc.stderr[:200])
        chunks_dir = out + ".chunks"
        names = sorted(os.listdir(chunks_dir)) \
            if os.path.isdir(chunks_dir) else []
        check("chunks land in <out>.chunks, part-split by budget",
              names == ["Alpha.part1.sa", "Alpha.part2.sa",
                        "Beta.part1.sa", "Beta.part2.sa",
                        "manifest.json", "runtime.sa"], str(names))
        check("no binary, no units dir, no build stamp",
              not os.path.exists(out)
              and not os.path.exists(out + ".units")
              and not os.path.exists(
                  os.path.join(chunks_dir, ".build-stamp")))
        doc_json = {}
        if "manifest.json" in names:
            with open(os.path.join(chunks_dir, "manifest.json")) as f:
                doc_json = json.load(f)
        check("manifest marks chunks_only, linker null",
              doc_json.get("chunks_only") is True
              and doc_json.get("linker") is None)
        foreign = {c["name"]: c["foreign"]
                   for c in doc_json.get("chunks", [])}
        check("manifest foreign lists name the cross-chunk calls",
              foreign.get("runtime") == ["ocaml_init_Alpha_1",
                                         "ocaml_init_Beta_2"]
              and foreign.get("Alpha.part2") == ["ocaml_fn_alpha_1"],
              str(foreign))
        # Re-cut at the default budget: the part files the first
        # run claimed are stale supply and must be gone, or a
        # globbing consumer feeds units the program no longer has.
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        names = sorted(os.listdir(chunks_dir))
        check("re-cut removes stale part chunks",
              proc.returncode == 0
              and names == ["Alpha.sa", "Beta.sa", "manifest.json",
                            "runtime.sa"], str(names))
        # A corrupt previous manifest names no stale set: treating
        # it as empty left the last run's part chunks beside the
        # whole ones, exit 0 (red probe 2026-12-31). It must die
        # loudly and leave the corrupt manifest in place as the
        # evidence; removing it by hand is the operator's call,
        # after which the same run lands clean.
        manifest_path = os.path.join(chunks_dir, "manifest.json")
        with open(manifest_path, "w") as f:
            f.write("{corrupt")
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        with open(manifest_path) as f:
            manifest_now = f.read()
        check("corrupt previous manifest dies loudly, not stale-blind",
              proc.returncode == 1
              and "stale supply" in proc.stderr
              and manifest_now == "{corrupt",
              "rc=%d err=%r manifest=%r"
              % (proc.returncode, proc.stderr[:200], manifest_now))
        os.remove(manifest_path)
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        check("manifest removed by hand, supply run lands clean",
              proc.returncode == 0
              and sorted(os.listdir(chunks_dir)) == [
                  "Alpha.sa", "Beta.sa", "manifest.json",
                  "runtime.sa"],
              "rc=%d err=%r" % (proc.returncode, proc.stderr[:200]))
        # A claimed name goes straight into a path this run
        # deletes, so a torn or crossed manifest must not be
        # able to aim the deletion outside the supply directory
        # (red probe 2026-12-31: ../victim and an absolute path
        # both deleted, then a non-string name tracebacked).
        # Every name is validated before any file is removed:
        # the escape spellings die by name with both victims
        # alive, and a bad entry after a legal stale claim
        # leaves even that legal file in place.
        victims = [os.path.join(td, "victim.sa"),
                   os.path.join(td, "victim2.sa")]
        for v in victims:
            with open(v, "w") as f:
                f.write("keep me")
        with open(manifest_path, "w") as f:
            json.dump({"chunks": [{"name": "../victim"},
                                  {"name": victims[1][:-3]},
                                  {"name": 123}]}, f)
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        check("escaping manifest names die, nothing deleted",
              proc.returncode == 1
              and "not a bare chunk name" in proc.stderr
              and all(os.path.exists(v) for v in victims),
              "rc=%d err=%r victims=%r"
              % (proc.returncode, proc.stderr[:200],
                 [os.path.exists(v) for v in victims]))
        ghost = os.path.join(chunks_dir, "Ghost.sa")
        with open(ghost, "w") as f:
            f.write("stale but unvalidated")
        with open(manifest_path, "w") as f:
            json.dump({"chunks": [{"name": "Ghost"},
                                  {"name": 123}]}, f)
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        check("bad name after legal stale claim deletes nothing",
              proc.returncode == 1
              and "not a bare chunk name" in proc.stderr
              and "Traceback" not in proc.stderr
              and os.path.exists(ghost),
              "rc=%d err=%r ghost=%r"
              % (proc.returncode, proc.stderr[:200],
                 os.path.exists(ghost)))
        os.remove(manifest_path)
        os.remove(ghost)
        proc = subprocess.run(
            [sys.executable, splitter, sa, "--chunks-only",
             "--out", out],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        check("escape manifest removed by hand, run lands clean",
              proc.returncode == 0
              and sorted(os.listdir(chunks_dir)) == [
                  "Alpha.sa", "Beta.sa", "manifest.json",
                  "runtime.sa"]
              and all(os.path.exists(v) for v in victims),
              "rc=%d err=%r" % (proc.returncode, proc.stderr[:200]))
        # Streamed input, the compile.sh project shape: a v1
        # stream header with an empty index falls back to reading
        # the text, and the supply cut still lands. (The version 4
        # partition path shares the chunk loop; it needs a real
        # frontend stream to exercise and is not claimed here.)
        stream = (b"ocaml-sa-split-stream 1 0 %d\n"
                  % len(fixture.encode())) + fixture.encode()
        streamed_out = os.path.join(td, "streamed")
        proc = subprocess.run(
            [sys.executable, splitter, "-", "--chunks-only",
             "--out", streamed_out],
            input=stream, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE)
        sdir = streamed_out + ".chunks"
        snames = sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []
        check("streamed chunks-only lands the same chunks",
              proc.returncode == 0
              and snames == ["Alpha.sa", "Beta.sa", "manifest.json",
                             "runtime.sa"],
              "rc=%d %s %r" % (proc.returncode, snames,
                               proc.stderr[:200]))
        # The loud arms: no backend without --chunks-only, and a
        # backend cache dir where no backend runs.
        for extra, want in (([], "--backend is required"),
                            (["--chunks-only", "--backend-cache-dir",
                              td], "has no meaning")):
            proc = subprocess.run(
                [sys.executable, splitter, sa, "--out", out] + extra,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            check("splitter %s dies loudly" % (extra or "no-backend"),
                  proc.returncode == 2 and want in proc.stderr,
                  "rc=%d err=%r" % (proc.returncode,
                                    proc.stderr[:200]))

    print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
    return 1 if FAILS else 0


CHECKS = [0]
_orig = check


def check(name, ok, detail=""):
    CHECKS[0] += 1
    _orig(name, ok, detail)


if __name__ == "__main__":
    sys.exit(main())
