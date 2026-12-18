#!/usr/bin/env python3
"""The whole-program frontend, cached on everything it reads.

Dead-code elimination still runs whole-program from main, so an
edit still reruns this layer even though the unit cache inside the
frontend (docs/UNIT-CACHE.md) keeps the rerun down to the edited
unit plus elimination. What this cache catches is the rebuild
where nothing the frontend reads has moved: relinking after a
backend change, rerunning a build to see whether it still passes,
the second half of a bisect. On ococ that is the difference between
about a minute and the time it takes to hash the sources.

The key carries the frontend binary's size and mtime, the flags and
the environment switches that change output, every input source,
every .cmi on the include path, and the vendored stdlib and library
sources, because the frontend reads those off disk at run time.
Anything it reads that is not in the key would be a stale hit, so
the list errs on the side of hashing a directory whole.

A comment-only edit misses here, correctly: the source moved. It
gets its cutoff one layer down, where split_units.py sees an
unchanged .sa digest and does not touch the backend.

usage: frontend_cache.py --here DIR --out OUT.sa --cache-dir DIR
                         --include DIR... -- CMD...
CMD runs as given on a miss and must write OUT.sa.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import time

ENV_KEYS = ["OCAML_SA_NO_DCE", "OCAML_SA_NO_DCE_CACHE", "OCAML_SA_FN_LIMIT", "OCAML_SA_EXITS",
            "OCAML_SA_STDLIB", "OCAML_SA_LIBRARIES",
            "OCAML_SA_LIBRARY_CMI"]


def digest_file(h, path):
    h.update(path.encode())
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--here", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache-dir", required=True)
    ap.add_argument("--include", action="append", default=[])
    ap.add_argument("--input", action="append", default=[])
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        sys.stderr.write("ocaml-sa: frontend cache: no command\n")
        return 2
    if os.environ.get("OCAML_SA_NO_CACHE"):
        return subprocess.run(cmd).returncode
    t0 = time.time()
    h = hashlib.sha256()
    st = os.stat(cmd[0])
    h.update(("%s %d %d %s" % (cmd[0], st.st_size, int(st.st_mtime),
                               " ".join(cmd[1:]))).encode())
    for k in ENV_KEYS:
        h.update(("%s=%s" % (k, os.environ.get(k, ""))).encode())
    for f in a.input:
        digest_file(h, f)
    for d in a.include:
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".cmi"):
                    digest_file(h, os.path.join(d, f))
    for sub in ("stdlib", "libraries"):
        root = os.path.join(a.here, sub)
        for dirpath, _, names in os.walk(root):
            for f in sorted(names):
                if f.endswith((".ml", ".mli")):
                    digest_file(h, os.path.join(dirpath, f))
    key = h.hexdigest()
    os.makedirs(a.cache_dir, exist_ok=True)
    cached = os.path.join(a.cache_dir, key + ".sa")
    timing = bool(os.environ.get("OCAML_SA_TIMING"))
    def place(src, dst):
        if os.path.exists(dst):
            os.remove(dst)
        try:
            os.link(src, dst)
        except OSError:
            import shutil
            shutil.copyfile(src, dst)

    if os.path.exists(cached):
        # Hard link when the filesystem allows it; the .sa is 150MB
        # on the big target and copying it is not free either. The
        # split index rides along, because it describes exactly these
        # bytes; a hit that restored one without the other would hand
        # the splitter last build's map, which its digest check would
        # refuse at the price of the slow path.
        place(cached, a.out)
        if os.path.exists(cached + ".idx"):
            place(cached + ".idx", a.out + ".idx")
        elif os.path.exists(a.out + ".idx"):
            os.remove(a.out + ".idx")
        if timing:
            sys.stderr.write("ocaml-sa: frontend: cache hit (%.2fs to "
                             "hash and link)\n" % (time.time() - t0))
        return 0
    # Unlink first: OUT may be a hard link into the cache from an
    # earlier hit, and the frontend truncating it in place would
    # rewrite that cache entry with this build's output. The index
    # has exactly the same hazard.
    for p in (a.out, a.out + ".idx"):
        if os.path.exists(p):
            os.remove(p)
    rc = subprocess.run(cmd).returncode
    if rc == 0 and os.path.exists(a.out):
        place(a.out, cached)
        if os.path.exists(a.out + ".idx"):
            place(a.out + ".idx", cached + ".idx")
        if timing:
            sys.stderr.write("ocaml-sa: frontend: cache miss, stored "
                             "(%.2fs total)\n" % (time.time() - t0))
    return rc


if __name__ == "__main__":
    sys.exit(main())
