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
import os
import re
import sys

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
        m = re.search(r'os\.environ\.get\("%s", "(\d+)"\)' % env, split)
        check("%s default in code" % env, m is not None)
        if m:
            check("doc quotes %s=%s" % (env, m.group(1)),
                  "%s=%s" % (env, m.group(1)) in doc)
        check("doc names %s" % flag, flag in doc)

    # Entry shapes compile.sh accepts.
    for shape in ("--separate --project DIR", "--separate prog.ml",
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

    # The splitter still demands a backend; the doc must not
    # promise a chunks-only mode that does not exist, and must say
    # so plainly enough that the consumer asks instead of assuming.
    check("splitter requires --backend",
          'ap.add_argument("--backend", required=True)' in split)
    check("doc states no chunks-only mode yet",
          "--chunks-only" in doc and "没有" in doc)

    print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
    return 1 if FAILS else 0


CHECKS = [0]
_orig = check


def check(name, ok, detail=""):
    CHECKS[0] += 1
    _orig(name, ok, detail)


if __name__ == "__main__":
    sys.exit(main())
