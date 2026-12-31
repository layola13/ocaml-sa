#!/usr/bin/env python3
"""Audit: the frontend cache key must see everything the frontend reads.

A stale hit here is silent wrong output, so the key's blind spots
are pinned functionally: build a tiny tree, move one input at a
time, and require the key to move (or the run to die loudly).

Pinned, 2026-12-28:
- the frontend binary's identity is dev/ino/size/mtime_ns, the
  spelling split_units.py already uses for the backend; size plus
  second-granularity mtime let a same-size rebuild inside one
  second (or a cp -p restore) hit the old frontend's .sa;
- a --digests file that is missing or corrupt dies loudly instead
  of degrading to no digests: in single-typing mode the .mli
  digests and the .cmi stamp live only there, so an interface-only
  edit under a corrupt digests file was a stale hit;
- OCAML_SA_STDLIB / OCAML_SA_LIBRARIES / OCAML_SA_LIBRARY_CMI
  contents are hashed, not just the env values: pointing them at
  another tree and editing that tree must miss;
- a cwd-relative stdlib/libraries tree (the frontend tries
  ./stdlib before the exe-relative one) is hashed when present.

Run: python3 scripts/frontend_cache_audit.py
"""
import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import frontend_cache

FAILS = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def main():
    root = tempfile.mkdtemp(prefix="frontend-cache-audit-")
    here = os.path.join(root, "here")
    write(os.path.join(here, "stdlib", "list.ml"), "let x = 1\n")
    write(os.path.join(here, "libraries", "notty", "notty.ml"),
          "let y = 1\n")
    exe = os.path.join(root, "main.exe")
    write(exe, "frontend-v1-padding")
    src = os.path.join(root, "main.ml")
    write(src, "let () = ()\n")
    digests = os.path.join(root, "digests.json")
    write(digests, json.dumps(
        {"stamp": "s1", "src": {"main.ml": "d1", "main.mli": "i1"},
         "cmi": {}}))

    def key(**kw):
        a = argparse.Namespace(
            here=here, digests=kw.get("digests", digests),
            input=[src], include=[])
        return frontend_cache.compute_key(a, [exe, "-o", "out.sa"])

    saved_env = {k: os.environ.get(k) for k in
                 ("OCAML_SA_STDLIB", "OCAML_SA_LIBRARIES",
                  "OCAML_SA_LIBRARY_CMI")}
    saved_cwd = os.getcwd()
    try:
        for k in saved_env:
            os.environ.pop(k, None)
        base = key()
        check("deterministic", key() == base)

        # Same size, same mtime second, different nanoseconds and
        # bytes: a rebuilt frontend must not hit the old entry.
        st = os.stat(exe)
        write(exe, "frontend-v2-padding")
        ns = st.st_mtime_ns + 500_000_000
        if ns // 10**9 != st.st_mtime_ns // 10**9:
            ns = st.st_mtime_ns - 500_000_000
        os.utime(exe, ns=(ns, ns))
        check("frontend identity sees ns mtime", key() != base)
        write(exe, "frontend-v1-padding")
        os.utime(exe, ns=(st.st_mtime_ns, st.st_mtime_ns))
        check("frontend restored hits again", key() == base)

        # Corrupt or missing digests: loud, never a silent key.
        bad = os.path.join(root, "bad.json")
        write(bad, "{not json")
        for name, path in (("corrupt digests dies", bad),
                           ("missing digests dies",
                            os.path.join(root, "absent.json"))):
            try:
                key(digests=path)
                check(name, False, "compute_key returned a key")
            except SystemExit as e:
                check(name, e.code not in (0, None),
                      "exit code %r" % (e.code,))

        # Env-pointed trees: contents, not just the path string.
        alt_std = os.path.join(root, "alt-stdlib")
        write(os.path.join(alt_std, "list.ml"), "let x = 1\n")
        os.environ["OCAML_SA_STDLIB"] = alt_std
        k1 = key()
        write(os.path.join(alt_std, "list.ml"), "let x = 2\n")
        check("OCAML_SA_STDLIB contents hashed", key() != k1)
        os.environ.pop("OCAML_SA_STDLIB")

        alt_lib = os.path.join(root, "alt-libraries")
        write(os.path.join(alt_lib, "notty", "notty.ml"), "let y = 1\n")
        os.environ["OCAML_SA_LIBRARIES"] = alt_lib
        k1 = key()
        write(os.path.join(alt_lib, "notty", "notty.ml"), "let y = 2\n")
        check("OCAML_SA_LIBRARIES contents hashed", key() != k1)
        os.environ.pop("OCAML_SA_LIBRARIES")

        alt_cmi = os.path.join(root, "alt-cmi")
        write(os.path.join(alt_cmi, "notty.cmi"), "cmi-v1")
        os.environ["OCAML_SA_LIBRARY_CMI"] = alt_cmi
        k1 = key()
        write(os.path.join(alt_cmi, "notty.cmi"), "cmi-v2")
        check("OCAML_SA_LIBRARY_CMI contents hashed", key() != k1)
        os.environ.pop("OCAML_SA_LIBRARY_CMI")

        # Cwd-relative vendored trees shadow the exe-relative ones
        # in the frontend's candidate order; hash them when present.
        work = os.path.join(root, "work")
        write(os.path.join(work, "stdlib", "list.ml"), "let x = 1\n")
        os.chdir(work)
        k1 = key()
        write(os.path.join(work, "stdlib", "list.ml"), "let x = 2\n")
        check("cwd stdlib contents hashed", key() != k1)
        os.chdir(saved_cwd)

        # The exact shape project_cmi.py writes, lib included:
        # accepted, and a lib move alone moves the key (lib is
        # also folded into stamp by the producer, but the key
        # must not depend on that folding).  A non-string lib
        # and a truly unknown key still die loudly.
        write(digests, json.dumps(
            {"stamp": "s1", "src": {"main.ml": "d1", "main.mli": "i1"},
             "cmi": {}, "lib": "lib1"}))
        k_lib = key()
        check("producer digests shape with lib accepted", k_lib != base)
        write(digests, json.dumps(
            {"stamp": "s1", "src": {"main.ml": "d1", "main.mli": "i1"},
             "cmi": {}, "lib": "lib2"}))
        check("lib digest move misses", key() != k_lib)
        for name, shape in (
                ("non-string lib dies",
                 {"stamp": "s1", "src": {}, "cmi": {}, "lib": 7}),
                ("unknown digests key dies",
                 {"stamp": "s1", "src": {}, "cmi": {}, "libs": "x"})):
            write(digests, json.dumps(shape))
            try:
                key()
                check(name, False, "compute_key returned a key")
            except SystemExit as e:
                check(name, e.code not in (0, None),
                      "exit code %r" % (e.code,))

        # Sanity: a source edit misses through the digest the .cmi
        # phase recomputes for it (the input bytes themselves are
        # deliberately not re-hashed when a digest is handed over).
        write(digests, json.dumps(
            {"stamp": "s1", "src": {"main.ml": "d2", "main.mli": "i1"},
             "cmi": {}}))
        check("source edit misses", key() != base)
    finally:
        os.chdir(saved_cwd)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    if FAILS:
        print("frontend_cache_audit: %d FAIL" % len(FAILS))
        return 1
    print("frontend_cache_audit: all PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
