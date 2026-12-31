#!/usr/bin/env python3
"""The whole-program frontend, cached on everything it reads.

Dead-code elimination still runs whole-program from main, so an
edit still reruns this layer even though the unit cache inside the
frontend (docs/UNIT-CACHE.md) keeps the rerun down to the edited
unit plus elimination. What this cache catches is the rebuild
where nothing the frontend reads has moved: relinking after a
backend change, rerunning a build to see whether it still passes,
the second half of a bisect.

The key carries the frontend binary's stat identity (dev, inode,
size, nanosecond mtime), the flags and the environment switches
that change output, every input source, every .cmi on the include
path, and the vendored stdlib and library sources -- including
the trees OCAML_SA_STDLIB / _LIBRARIES / _LIBRARY_CMI point at and
a cwd-relative stdlib/libraries, because the frontend reads those
off disk at run time. A named --digests file that cannot be read
dies loudly: its .mli digests and .cmi stamp have no other way
into the key.
Anything it reads that is not in the key would be a stale hit, so
the list errs on the side of hashing a directory whole. It does not
re-hash what the .cmi phase just hashed: project_cmi.py hands its
source and .cmi digests over (--digests), and this key is built
from those. Re-hashing 262 sources and 262 .cmi files in Python
cost about a second of CPU on every build, the hot one included,
to recompute answers the previous phase was holding. Anything the
digests file does not cover is hashed here as before, so a gap is
slow, never stale. The .cmi phase's stamp (ocamlc identity, flags,
library .cmi) rides in the key too, because a stock compiler swap
moves .cmi bytes without moving a source.

Two modes. The default wraps a command that writes a .sa and caches
the file, for the single-file and non-separate paths and for
OCAML_SA_KEEP_SA=1. --check is the separate project's hot cutoff:
the frontend streams straight to the splitter and there is no .sa
to cache, so the cache is the key itself, stored beside the build
once a build succeeds. A hit also requires the binary to exist and
the splitter's build stamp to name this backend, these budgets and
this constprop setting, because the key alone cannot see a backend
swap. Exit 0 is a hit, 3 is a miss with the key left in
KEYFILE.pending for the caller to promote after the build lands,
anything else is an error.

A comment-only edit misses here, correctly: the source moved. It
gets its cutoff one layer down, where split_units.py sees unchanged
chunk digests and skips the backend and ld.

The mode arguments come in sets and are refused loud when mixed
or incomplete (--check without --stamp/--backend, --cache-dir
beside --check, --stamp/--backend without --check, wrap mode
without --cache-dir), as are a --here or --include that is not a
directory, a missing or empty --input list, a command that does
not exist, and a digests file whose inner shape is wrong (stamp
not a string, src/cmi not string-to-string objects, unknown
keys): each of those used to traceback, or worse, silently drop
part of the key and serve a stale hit. The output side is guarded
the same way: --out (and, in wrap mode, --out.idx, which the
unlink-before-run removes) naming an --input or the --digests
file is refused before anything is unlinked, a wrapped command
that exits 0 without writing --out dies loudly instead of
reporting a .sa that does not exist, and an unwritable
KEYFILE.pending is a named refusal, not a traceback.

usage: frontend_cache.py --here DIR --out OUT.sa --cache-dir DIR
                         [--digests FILE] --include DIR...
                         --input FILE... -- CMD...
       frontend_cache.py --here DIR --out PROG --check KEYFILE
                         --stamp STAMP --backend PATH [--digests FILE]
                         --include DIR... --input FILE... -- CMD...
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import version_stamp

ENV_KEYS = ["OCAML_SA_DCE", "OCAML_SA_NO_DCE", "OCAML_SA_NO_DCE_CACHE", "OCAML_SA_FN_LIMIT", "OCAML_SA_EXITS",
            "OCAML_SA_NO_SHADOW_SHRINK", "OCAML_SA_NO_SHADOW_REUSE",
            "OCAML_SA_NO_SHADOW_INLINE", "OCAML_SA_SHADOW_INLINE_MAX",
            "OCAML_SA_NO_SHADOW_OUTLINE", "OCAML_SA_SHADOW_OUTLINE_MAX",
            "OCAML_SA_NO_SHADOW_LEAF", "OCAML_SA_NO_TICK_SLIM",
            "OCAML_SA_NO_SHADOW_ZERO_ELIDE", "OCAML_SA_NO_CALL_FACTS",
            "OCAML_SA_NO_COPY_PROP", "OCAML_SA_NO_BACKWARD_COPY",
            "OCAML_SA_NO_RET1_SHARE", "OCAML_SA_NO_ALLOC_HELPER",
            "OCAML_SA_NO_DEAD_SPILL_BLK", "OCAML_SA_NO_MODIFY_HELPER",
            "OCAML_SA_NO_VGC_RENAME", "OCAML_SA_NO_LIT_HDR",
            "OCAML_SA_NO_BLK_TAG_VARIANT",
            "OCAML_SA_NO_FLOAT_UNBOX", "OCAML_SA_NO_GEN_COND",
            "OCAML_SA_NO_CLOSURE_EXACT", "OCAML_SA_WASM_PROFILE",
            # audit 2026-12-26: threshold/readable/shape switches
            # change emitted .sa (or which saved answers are reused);
            # missing here, a hot build replayed the old setting.
            "OCAML_SA_SHADOW_ZERO_HELPER_MIN", "OCAML_SA_FIELD_COPY_MIN",
            "OCAML_SA_READABLE_NAMES", "OCAML_SA_SHAPE_DCE",
            "OCAML_SA_STDLIB", "OCAML_SA_LIBRARIES",
            "OCAML_SA_LIBRARY_CMI",
            # env-knob audit 2026-12-28: DCE/emission switches that
            # change the .sa (or its partition) and were missing, so
            # a hot build replayed the old setting.
            "OCAML_SA_NO_SPLIT_SPLICE", "OCAML_SA_NO_STATE_BLOBS",
            "OCAML_SA_NO_SPLICE_POSITIONAL", "OCAML_SA_NO_INDEX_STREAM"]


def refuse(msg):
    sys.stderr.write("ocaml-sa: frontend cache: %s\n" % msg)
    raise SystemExit(2)


def same_file(p, q):
    if os.path.realpath(p) == os.path.realpath(q):
        return True
    try:
        return os.path.samefile(p, q)
    except OSError:
        return False


def run_cmd(cmd):
    try:
        return subprocess.run(cmd).returncode
    except FileNotFoundError:
        sys.stderr.write(
            "ocaml-sa: frontend cache: command not found: %s\n"
            % cmd[0])
        return 127


def digest_file(h, path):
    h.update(path.encode())
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)


def hash_tree(h, root, suffixes):
    for dirpath, _, names in os.walk(root):
        for f in sorted(names):
            if f.endswith(suffixes):
                digest_file(h, os.path.join(dirpath, f))


def compute_key(a, cmd):
    # Every path the key claims to cover must exist: a --here or
    # --include that is not a directory hashed nothing and said
    # nothing, so the vendored trees or that include's .cmi fell
    # out of the key and a later edit there served a stale hit;
    # a missing --input keyed happily off its digests entry; an
    # empty input list keyed a build of nothing.  Refuse by name
    # instead of tracebacking or silently narrowing the key.
    if not os.path.isdir(a.here):
        refuse("--here %s is not a directory" % a.here)
    for d in a.include:
        if not os.path.isdir(d):
            refuse("--include %s is not a directory" % d)
    if not a.input:
        refuse("no --input files")
    for f in a.input:
        if not os.path.isfile(f):
            refuse("--input %s is not a file" % f)
    h = hashlib.sha256()
    try:
        st = os.stat(cmd[0])
    except OSError as e:
        refuse("command %s: %s" % (cmd[0], e.strerror or e))
    # Dev/ino/size/mtime_ns, the backend_identity spelling in
    # split_units.py. Size plus second-granularity mtime let a
    # same-size frontend rebuild inside one second -- or a cp -p
    # restore of an older binary -- hit the previous frontend's
    # cached .sa (audit 2026-12-28).
    h.update(("%s:%d:%d:%d:%d %s" % (
        cmd[0], st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns,
        " ".join(cmd[1:]))).encode())
    for k in ENV_KEYS:
        h.update(("%s=%s" % (k, os.environ.get(k, ""))).encode())
    digests = {}
    if a.digests:
        # Named but unreadable is a broken build, not a cache gap:
        # in single-typing mode the .mli digests and the .cmi stamp
        # live only in this file, so degrading to no digests made
        # an interface-only edit a stale hit. Die loudly; a caller
        # with no digests to hand over omits the flag.
        try:
            with open(a.digests) as f:
                digests = json.load(f)
        except (ValueError, OSError) as e:
            refuse("cannot read digests %s: %s" % (a.digests, e))
        if not isinstance(digests, dict):
            refuse("digests %s is not a JSON object" % a.digests)
        # The inner shape too: a non-string stamp/lib, src/cmi
        # that are not string-to-string objects, or an unknown
        # key (a typo'd field name) used to traceback here or
        # drop that part of the key silently.  project_cmi.py
        # writes exactly src/cmi/stamp/lib (lib is the library
        # .cmi digest, also folded into stamp); anything else is
        # a broken file.  This list once omitted lib and refused
        # every project build the producer itself had written
        # (CI probe round six, 2026-12-31).
        unknown = sorted(set(digests) - {"src", "cmi", "stamp", "lib"})
        if unknown:
            refuse("digests %s: unknown keys %s"
                   % (a.digests, ", ".join(unknown)))
        for field in ("stamp", "lib"):
            if not isinstance(digests.get(field, ""), str):
                refuse("digests %s: %s is not a string"
                       % (a.digests, field))
        for field in ("src", "cmi"):
            v = digests.get(field, {})
            if not isinstance(v, dict) or not all(
                    isinstance(k, str) and isinstance(d, str)
                    for k, d in v.items()):
                refuse("digests %s: %s is not a string-to-string "
                       "object" % (a.digests, field))
    if digests.get("stamp"):
        h.update(("cmi-stamp " + digests["stamp"]).encode())
    if digests.get("lib"):
        h.update(("lib-cmi " + digests["lib"]).encode())
    src = digests.get("src", {})
    # Every source the graph hashed, interfaces included. The inputs
    # are the .ml files, and an .mli edit used to reach this key only
    # through the .cmi the stock phase rebuilt from it; single typing
    # has no .cmi to show before the frontend runs, and the derived
    # .cmi directory is deliberately not an --include here any more,
    # because keying on last build's outputs would miss every hot
    # build that follows a cold one.
    for name in sorted(src):
        h.update(("src " + name + " " + src[name]).encode())
    for f in a.input:
        d = src.get(os.path.basename(f))
        if d:
            h.update((f + " " + d).encode())
        else:
            digest_file(h, f)
    # .cmi digests by module base. An .ml entry overwrites its .mli
    # sibling: the implementation is built after the interface and
    # its recorded digest is the one the final .cmi carries.
    cmi_by_base = {}
    for suffix in (".mli", ".ml"):
        for name, d in digests.get("cmi", {}).items():
            if name.endswith(suffix):
                cmi_by_base[os.path.splitext(os.path.basename(name))[0]] = d
    for d in a.include:
        for f in sorted(os.listdir(d)):
            if f.endswith(".cmi"):
                known = cmi_by_base.get(f[:-4])
                if known:
                    h.update((os.path.join(d, f) + " " + known).encode())
                else:
                    digest_file(h, os.path.join(d, f))
    for sub in ("stdlib", "libraries"):
        hash_tree(h, os.path.join(a.here, sub), (".ml", ".mli"))
    # The vendored trees the frontend may actually read instead of
    # (or beside) the ones above: OCAML_SA_STDLIB / _LIBRARIES /
    # _LIBRARY_CMI point elsewhere, and ./stdlib / ./libraries in
    # the working directory win over the exe-relative candidates.
    # ENV_KEYS carries the env values, but editing the pointed-at
    # tree moved nothing in the key (audit 2026-12-28). Hashing a
    # tree the frontend ends up not reading costs a miss, never a
    # stale hit, so every candidate that exists is hashed.
    for env, suffixes in (("OCAML_SA_STDLIB", (".ml", ".mli")),
                          ("OCAML_SA_LIBRARIES", (".ml", ".mli")),
                          ("OCAML_SA_LIBRARY_CMI", (".cmi",))):
        root = os.environ.get(env)
        if root and os.path.isdir(root):
            h.update(("env-tree " + env + " ").encode())
            hash_tree(h, root, suffixes)
    for sub, marker in (("stdlib", "list.ml"),
                        ("libraries", os.path.join("notty", "notty.ml"))):
        if os.path.exists(os.path.join(sub, marker)):
            h.update(("cwd-tree " + sub + " ").encode())
            hash_tree(h, sub, (".ml", ".mli"))
    if os.path.exists(os.path.join("_build", "ocaml-sa-libraries",
                                   "notty.cmi")):
        h.update(b"cwd-tree library-cmi ")
        hash_tree(h, os.path.join("_build", "ocaml-sa-libraries"),
                  (".cmi",))
    return h.hexdigest()


def check(a, cmd, t0):
    key = compute_key(a, cmd)
    try:
        with open(a.check + ".pending", "w") as f:
            f.write(key + "\n")
    except OSError as e:
        refuse("cannot write pending key %s: %s"
               % (a.check + ".pending", e.strerror or e))
    timing = os.environ.get("OCAML_SA_TIMING") not in (None, "", "0")
    if os.environ.get("OCAML_SA_NO_CACHE") not in (None, "", "0"):
        return 3
    stored = ""
    if os.path.exists(a.check):
        try:
            stored = open(a.check).read().strip()
        except OSError:
            return 3
    if stored != key or not os.path.exists(a.out):
        return 3
    # The splitter's stamp tail: the backend's stat identity, the
    # chunk budgets, constprop, every SA_* variable's digest, the
    # linker. The frontend key cannot see any of those move, and a
    # hot hit that skipped a backend swap or an emission switch
    # would serve the old setting's binary as the new one's. Each
    # piece spells split_units.py's version (backend_identity,
    # sa_env_items, choose_linker); keep them in step, or the hot
    # path misses and only the chunk cutoff saves the build.
    try:
        st = os.stat(a.backend)
        linker = (os.environ.get("OCAML_SA_LD")
                  or shutil.which("ld.lld") or "ld")
        backend_id = "%s:%d:%d:%d:%d" % (
            a.backend, st.st_dev, st.st_ino, st.st_size,
            st.st_mtime_ns)
        sa_env = hashlib.sha256(json.dumps(sorted(
            (k, v) for k, v in os.environ.items()
            if k.startswith("SA_"))).encode()).hexdigest()
        stamp_digest = hashlib.sha256(
            version_stamp.stamp_string(a.here, a.backend).encode()
        ).hexdigest()[:16]
        tail = ("%s %s %s constprop=%s saenv=%s ld=%s mode=%s "
                "stamp=%s") % (
            backend_id,
            os.environ.get("OCAML_SA_UNIT_LINES", "60000"),
            os.environ.get("OCAML_SA_UNIT_FUNCS", "800"),
            os.environ.get("SA_NO_CONSTPROP", ""), sa_env, linker,
            "legacy-strip" if os.environ.get("OCAML_SA_LEGACY_STRIP")
            not in (None, "", "0")
            else "object+direct-o"
            if os.environ.get("OCAML_SA_DIRECT_O", "1")
            not in ("", "0") else "object", stamp_digest)
        stamp = open(a.stamp).read().strip()
    except OSError:
        return 3
    if not stamp.endswith(" " + tail):
        return 3
    # The manifest describes the last build, so it says cached
    # rather than keeping the cold run's timings as if they just
    # happened again -- the same courtesy the splitter's old .sa
    # cutoff paid, now that the cutoff lives here.
    manifest_path = os.path.join(os.path.dirname(a.stamp), "manifest.json")
    if os.path.exists(manifest_path):
        # A manifest that is present but unreadable or the wrong
        # shape is not a hit with stale evidence: reporting cached
        # over a corrupt manifest leaves the corruption and the
        # cold run's timings in place for whoever reads it next.
        # Miss instead, like an unreadable stamp above -- the
        # rebuild reruns the splitter, which rewrites the manifest
        # whole, so the damage heals rather than being papered over.
        try:
            doc = json.load(open(manifest_path))
            if (not isinstance(doc, dict)
                    or not isinstance(doc.get("chunks", []), list)
                    or not all(isinstance(ch, dict)
                               for ch in doc.get("chunks", []))):
                return 3
            for ch in doc.get("chunks", []):
                ch["cached"] = True
            doc["split_s"] = 0.0
            doc["ld_s"] = 0.0
            doc["total_s"] = round(time.time() - t0, 3)
            json.dump(doc, open(manifest_path, "w"), indent=1)
        except (ValueError, OSError):
            return 3
    if timing:
        sys.stderr.write("ocaml-sa: frontend: cache hit (%.2fs to "
                         "key the build; frontend and splitter "
                         "skipped)\n" % (time.time() - t0))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--here", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache-dir")
    ap.add_argument("--check")
    ap.add_argument("--stamp")
    ap.add_argument("--backend")
    ap.add_argument("--digests")
    ap.add_argument("--include", action="append", default=[])
    ap.add_argument("--input", action="append", default=[])
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        sys.stderr.write("ocaml-sa: frontend cache: no command\n")
        return 2
    # The mode arguments come in sets: --check reads the stamp
    # tail, so it needs --stamp and --backend (without them a
    # would-be hit died in a TypeError traceback); --cache-dir
    # beside --check, or --stamp/--backend without it, was
    # silently ignored, so the operator's mode was not the mode
    # that ran.  Refuse the mix by name.
    if a.check:
        if a.cache_dir:
            refuse("--cache-dir with --check: pick one mode")
        if not a.stamp or not a.backend:
            refuse("--check needs --stamp and --backend")
    elif a.stamp or a.backend:
        refuse("--stamp/--backend need --check")
    # --out is written (wrap) or trusted as the built binary
    # (check), and wrap unlinks --out/--out.idx before running:
    # either naming an --input or the --digests file destroys a
    # source (or the key evidence) and still exits 0. Refuse by
    # name before anything is unlinked or trusted.
    protected = list(a.input) + ([a.digests] if a.digests else [])
    outputs = [a.out] if a.check else [a.out, a.out + ".idx"]
    for out_path in outputs:
        for src_path in protected:
            if same_file(out_path, src_path):
                refuse("--out %s is the same file as %s; refusing "
                       "to overwrite an input" % (out_path, src_path))
    t0 = time.time()
    if a.check:
        return check(a, cmd, t0)
    if os.environ.get("OCAML_SA_NO_CACHE") not in (None, "", "0"):
        rc = run_cmd(cmd)
        if rc == 0 and not os.path.isfile(a.out):
            refuse("command exited 0 but wrote no --out %s" % a.out)
        return rc
    if not a.cache_dir:
        refuse("wrap mode needs --cache-dir")
    key = compute_key(a, cmd)
    os.makedirs(a.cache_dir, exist_ok=True)
    cached = os.path.join(a.cache_dir, key + ".sa")
    timing = os.environ.get("OCAML_SA_TIMING") not in (None, "", "0")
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
        if not same_file(cached, a.out):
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
    rc = run_cmd(cmd)
    if rc == 0 and not os.path.isfile(a.out):
        refuse("command exited 0 but wrote no --out %s" % a.out)
    if rc == 0:
        place(a.out, cached)
        if os.path.exists(a.out + ".idx"):
            place(a.out + ".idx", cached + ".idx")
        if timing:
            sys.stderr.write("ocaml-sa: frontend: cache miss, stored "
                             "(%.2fs total)\n" % (time.time() - t0))
    return rc


if __name__ == "__main__":
    sys.exit(main())
