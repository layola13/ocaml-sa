#!/usr/bin/env python3
"""Stock .cmi files for a project: parallel by dependency, cached
by content, and stopped after typing.

compile.sh used to walk ocamldep -sort output serially and run a
full `ocamlc -c` on every file, every time. On ococ 0.1.24 that is
262 implementations compiled to bytecode nobody reads -- the .cmo
files have no consumer, because our frontend re-type-checks each
unit itself for the Typedtree -- in an order that is legal but far
from necessary, since most units do not depend on the one before
them. Measured serially it was 31.5s of CPU.

Four changes. The first three don't change a .cmi byte against a
serial compile with the same flags; the fourth deliberately does,
and says why below.

- `-stop-after typing` on implementations. Stock 4.14.1 writes the
  .cmi and stops before lambda and bytecode. Verified byte-identical
  to the full compile's .cmi, and the smoke in
  test/compile_perf/ re-checks that on a real project.
- A ready-queue scheduler over the dependency graph ocamldep
  -modules reports, instead of the sorted list. ocamldep -sort
  still runs first, because its cycle diagnostic is the official
  one and its order is what the frontend links in; the graph only
  decides what may run at the same time.
- A content cache with early cutoff. A unit's key is its source,
  the flags, the compiler version, and the digests of the .cmi
  files it depends on. If an edited unit recompiles to the same
  .cmi -- a comment change, a body-only change behind an interface
  -- every downstream key is unchanged and downstream work stops
  there. That is the whole point of keying on dependency digests
  rather than timestamps.
- `-no-keep-locs`, stock's own switch, because the digest above
  was still lying about what an interface is. A .cmi records the
  absolute source offset of every interface item, so a body edit
  that changes a file's length shifts the offsets after it and
  the .cmi bytes move even though the interface didn't. Measured
  on ococ 0.1.24: adding one comma to a string in json.ml, which
  has no .mli, recompiled 191 downstream .cmi files for about
  53s of ocamlc work, while the frontend's unit cache and the
  backend's chunk cache quite rightly hit. Stripping locations
  out of the cache key alone wouldn't have been enough, and it's
  worth saying why: a downstream .cmi records the stock CRC of
  the Json .cmi it was compiled against, so leaving it stale
  makes any unit that imports both Json and that downstream unit
  fail with "inconsistent assumptions over interface Json" --
  we checked, on a three-unit case, before choosing this. With
  locations never written, the .cmi is byte-identical under a
  body edit of any length, the CRCs stay true, and a real
  interface change (a new value, a changed type, an added
  constructor) still moves the digest and still reaches every
  downstream unit. What we give up is the line number in a
  diagnostic that points into another unit's interface -- a
  signature mismatch names the value and both types, and no
  longer prints where the actual declaration sits. Errors in
  being compiled keep their exact positions, because those
  come from its own source.

What the cache does not pretend: library .cmi files (notty, uutf)
enter the key as one combined digest, because there are six of
them and they change together or not at all. The standard library
is pinned by the compiler version string. A user who swaps the
ocamlc binary without changing its version gets stale hits; the
stamp also carries the binary's size and mtime to make that hard
to do by accident.

usage: project_cmi.py DIR --build BUILD [--include DIR]...
                      [--unix-inc "-I +unix ..."] [--jobs N]
                      [--mls-out FILE] [--stats]
Prints the .ml files in ocamldep order to --mls-out (or stdout).
"""
import argparse
import concurrent.futures
import hashlib
import heapq
import json
import os
import shutil
import subprocess
import sys
import time


def die(msg):
    sys.stderr.write("ocaml-sa: cmi: %s\n" % msg)
    sys.exit(1)


def digest_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def module_of(filename):
    base = os.path.splitext(os.path.basename(filename))[0]
    return base[:1].upper() + base[1:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--build", required=True)
    ap.add_argument("--include", action="append", default=[])
    ap.add_argument("--unix-inc", default="")
    ap.add_argument("--jobs", type=int,
                    default=int(os.environ.get("OCAML_SA_JOBS", "0")) or None)
    ap.add_argument("--mls-out")
    ap.add_argument("--deps-out")
    ap.add_argument("--digests-out")
    ap.add_argument("--digests-tsv-out")
    ap.add_argument("--stats", action="store_true",
                    default=bool(os.environ.get("OCAML_SA_TIMING")))
    ap.add_argument("--graph-only", action="store_true",
                    help="dependency graph and source digests only; "
                         "the frontend type-checks each unit once "
                         "and writes its own .cmi")
    ap.add_argument("--no-cache", action="store_true",
                    default=bool(os.environ.get("OCAML_SA_NO_CACHE")))
    a = ap.parse_args()
    t0 = time.time()
    jobs = a.jobs or min(4, os.cpu_count() or 1)
    directory = os.path.abspath(a.dir)
    build = os.path.abspath(a.build)
    os.makedirs(build, exist_ok=True)
    unix_inc = a.unix_inc.split() if a.unix_inc else []
    inc_flags = []
    for d in a.include:
        inc_flags += ["-I", os.path.abspath(d)]

    files = sorted(f for f in os.listdir(directory)
                   if f.endswith((".ml", ".mli")))
    if not files:
        die("no .ml or .mli files in %s" % directory)
    rel = ["./" + f for f in files]

    # The dependency graph, cached per file on source digests.
    # ocamldep over 262 files cost about 5s of CPU for the pair of
    # runs, more than every cache hit it guarded, while one file is
    # milliseconds. So a changed file re-runs ocamldep -modules for
    # itself alone; if its modules did not move and the file set is
    # the same, the cached -sort order is still the order ocamldep
    # would print, and only a real graph change pays for the full
    # pair again (which is also where the official cycle diagnostic
    # lives).
    src_digest = {f: digest_file(os.path.join(directory, f)) for f in files}
    flags_key = json.dumps([unix_inc, inc_flags])
    graph_path = os.path.join(build, ".cmi-graph.json")
    graph = None
    if not a.no_cache and os.path.exists(graph_path):
        try:
            g = json.load(open(graph_path))
            if g.get("flags") == flags_key and set(g.get("digests", {})) == set(files):
                graph = g
        except (ValueError, OSError):
            graph = None
    if graph is not None:
        changed = [f for f in files if graph["digests"][f] != src_digest[f]]
        mod_deps = dict(graph["modules"])
        graph_moved = False
        for f in changed:
            r = subprocess.run(["ocamldep"] + unix_inc + inc_flags
                               + ["-modules", "./" + f],
                               cwd=directory, capture_output=True, text=True)
            if r.returncode != 0:
                sys.stderr.write(r.stdout + r.stderr)
                sys.exit(r.returncode)
            fresh = {}
            for line in r.stdout.splitlines():
                if ":" in line:
                    k, mods = line.split(":", 1)
                    fresh[k.strip()] = mods.split()
            for k, v in fresh.items():
                if mod_deps.get(k) != v:
                    graph_moved = True
                mod_deps[k] = v
        if graph_moved:
            graph = None
        else:
            sorted_files = graph["sorted"]
            t_dep_sort = time.time() - t0
            if changed:
                json.dump({"flags": flags_key, "digests": src_digest,
                           "sorted": sorted_files, "modules": mod_deps},
                          open(graph_path, "w"))
    if graph is None:
        # ocamldep -sort first: official cycle diagnostic, official
        # order.
        r = subprocess.run(["ocamldep"] + unix_inc + inc_flags
                           + ["-sort"] + rel,
                           cwd=directory, capture_output=True, text=True)
        if r.returncode != 0:
            sys.stderr.write(r.stdout + r.stderr)
            sys.exit(r.returncode)
        sorted_files = r.stdout.split()
        t_dep_sort = time.time() - t0
        r = subprocess.run(["ocamldep"] + unix_inc + inc_flags
                           + ["-modules"] + rel,
                           cwd=directory, capture_output=True, text=True)
        if r.returncode != 0:
            sys.stderr.write(r.stdout + r.stderr)
            sys.exit(r.returncode)
        mod_deps = {}
        for line in r.stdout.splitlines():
            if ":" not in line:
                continue
            f, mods = line.split(":", 1)
            mod_deps[f.strip()] = mods.split()
        json.dump({"flags": flags_key, "digests": src_digest,
                   "sorted": sorted_files, "modules": mod_deps},
                  open(graph_path, "w"))

    producer = {}
    for f in sorted_files:
        m = module_of(f)
        if f.endswith(".mli") or m not in producer:
            producer[m] = f
    deps = {}
    for f in sorted_files:
        d = set()
        for m in mod_deps.get(f, []):
            p = producer.get(m)
            if p and p != f:
                d.add(p)
        if f.endswith(".ml"):
            mli = f[:-3] + ".mli"
            if mli in sorted_files:
                d.add(mli)
        deps[f] = d

    # Cache stamp: compiler identity plus every library .cmi.
    ver = subprocess.run(["ocamlc", "-version"], capture_output=True,
                         text=True).stdout.strip()
    ocamlc_path = shutil.which("ocamlc") or ""
    st = os.stat(ocamlc_path) if ocamlc_path else None
    lib_digest = hashlib.sha256()
    for d in a.include:
        d = os.path.abspath(d)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".cmi"):
                    lib_digest.update(f.encode())
                    lib_digest.update(digest_file(os.path.join(d, f)).encode())
    # -no-keep-locs sits in the stamp, so a build directory from
    # before it existed recompiles its .cmi files once instead of
    # mixing located and unlocated interfaces, whose CRCs would
    # disagree with each other.
    stamp = "%s %s %d %d %s %s -no-keep-locs" % (
        ver, ocamlc_path, st.st_size if st else 0,
        int(st.st_mtime) if st else 0, " ".join(unix_inc),
        lib_digest.hexdigest())
    cmi_of = {f: os.path.join(build,
                              os.path.splitext(os.path.basename(f))[0] + ".cmi")
              for f in sorted_files}
    def write_outputs(digests, stats):
        if a.digests_out:
            # Every digest this phase already computed, for the frontend
            # cache key downstream. It used to re-hash all 262 sources
            # and .cmi files to build that key -- a second pass over
            # 15MB in Python, on every build including the hot one,
            # for answers this script was holding. Keys are basenames
            # for sources and the sorted-file spelling for .cmi
            # producers; the consumer falls back to hashing anything
            # missing rather than trusting a gap.
            json.dump({"src": src_digest, "cmi": digests, "stamp": stamp,
                       "lib": lib_digest.hexdigest()},
                      open(a.digests_out, "w"), sort_keys=True)
        if a.digests_tsv_out:
            # The same answers keyed by the absolute paths the frontend
            # asks about, one path and digest a line, so building the
            # unit specs does not re-read and re-hash every source and
            # .cmi this phase just hashed. Paths the frontend spells
            # differently simply miss and hash as before.
            with open(a.digests_tsv_out, "w") as out:
                for f in files:
                    out.write("%s\t%s\n" % (os.path.join(directory, f),
                                             src_digest[f]))
                for f, d in digests.items():
                    # One line per .cmi path: an .ml and its .mli name
                    # the same file, and the producer's digest is the
                    # one that describes it.
                    if producer.get(module_of(f)) == f:
                        out.write("%s\t%s\n" % (cmi_of[f], d))

        mls = [os.path.join(directory, f[2:] if f.startswith("./") else f)
               for f in sorted_files if f.endswith(".ml")]
        out = open(a.mls_out, "w") if a.mls_out else sys.stdout
        out.write("\n".join(mls) + "\n")
        if a.mls_out:
            out.close()
        if a.deps_out:
            # Implementation dependencies for the frontend's unit
            # scheduler. The .cmi imports are not enough here: a unit
            # with an interface records only what the interface loaded,
            # so Stream, whose body forces Config.answer, imports no
            # Config at all. ocamldep -modules sees the body, and this
            # script already paid for the graph.
            with open(a.deps_out, "w") as out:
                for f in sorted_files:
                    if not f.endswith(".ml"):
                        continue
                    mods = set(mod_deps.get(f, []))
                    mli = f[:-3] + ".mli"
                    mods |= set(mod_deps.get(mli, []))
                    mods.discard(module_of(f))
                    out.write("%s: %s\n" % (module_of(f),
                                             " ".join(sorted(mods))))
                # Each interface on its own line too, path included.
                # Single typing schedules interfaces as nodes, and a
                # lone .mli (module types other units share, no .ml
                # behind it) appears in no other line here. The old
                # frontend parser skips lines without a colon in the
                # name position it expects... it splits on the first
                # colon, so these lines carry tabs and no colon at all.
                for f in sorted_files:
                    if not f.endswith(".mli"):
                        continue
                    mods = set(mod_deps.get(f, []))
                    mods.discard(module_of(f))
                    out.write("@mli\t%s\t%s\t%s\n"
                              % (module_of(f),
                                 os.path.join(directory, f[2:] if f.startswith("./") else f),
                                 " ".join(sorted(mods))))
        if a.stats:
            layers = 0
            depth = {}
            for f in sorted_files:
                depth[f] = 1 + max([depth[d] for d in deps[f]], default=0)
                layers = max(layers, depth[f])
            if a.graph_only:
                sys.stderr.write(
                    "ocaml-sa: graph: %d files, graph depth %d, "
                    "ocamldep-sort %.2fs, wall %.2fs (no ocamlc phase; "
                    "the frontend checks each unit once)\n"
                    % (len(sorted_files), layers, t_dep_sort,
                       time.time() - t0))
            else:
                sys.stderr.write(
                    "ocaml-sa: cmi: %d files, graph depth %d, %d compiled, "
                    "%d cached, ocamldep-sort %.2fs, ocamlc %.2fs of work, "
                    "wall %.2fs on %d jobs\n"
                    % (len(sorted_files), layers, stats["compiled"],
                       stats["cached"], t_dep_sort, stats["cpu"],
                       time.time() - t0, jobs))

    if a.graph_only:
        # The graph is all the frontend cannot cheaply learn for
        # itself: ocamldep owns the cycle diagnostic and the link
        # order. Everything below this line is the old second
        # type-check, kept for comparison and for the day single
        # typing has to be bisected against it.
        write_outputs({}, {"compiled": 0, "cached": 0, "cpu": 0.0})
        return
    cache_path = os.path.join(build, ".cmi-cache.json")
    cache = {}
    if not a.no_cache and os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path))
        except (ValueError, OSError):
            cache = {}

    digests = {}      # file -> digest of the .cmi it produced
    stats = {"compiled": 0, "cached": 0, "cpu": 0.0}
    errors = []

    def key_for(f):
        h = hashlib.sha256()
        h.update(stamp.encode())
        h.update(src_digest[os.path.basename(f)].encode())
        for d in sorted(deps[f]):
            h.update(d.encode())
            h.update(digests[d].encode())
        return h.hexdigest()

    def cache_hit(f, key):
        entry = cache.get(f)
        cmi = cmi_of[f]
        if (not a.no_cache and entry and entry.get("key") == key
                and os.path.exists(cmi)
                and digest_file(cmi) == entry.get("cmi")):
            return entry["cmi"]
        return None

    def build_one(f, key):
        cmi = cmi_of[f]
        base = os.path.splitext(os.path.basename(f))[0]
        cmd = ["ocamlc", "-c", "-no-keep-locs"] + unix_inc + ["-I", build] + inc_flags
        if f.endswith(".mli"):
            cmd += ["-o", os.path.join(build, base + ".cmi")]
        else:
            # The .cmo has no consumer; stop where the .cmi is done.
            cmd += ["-stop-after", "typing",
                    "-o", os.path.join(build, base + ".cmo")]
        cmd.append(f)
        t = time.time()
        r = subprocess.run(cmd, cwd=directory, capture_output=True, text=True)
        dt = time.time() - t
        if r.returncode != 0:
            return f, (r.stdout + r.stderr), False, dt, None
        if r.stderr:
            sys.stderr.write(r.stderr)
        return f, digest_file(cmi), False, dt, key

    # Ready-queue scheduling: a file runs as soon as its dependencies
    # have .cmi files, largest source first among those ready, which
    # is a cheap proxy for longest-processing-time. The queue is an
    # adjacency walk, not a rescan: the old loop rebuilt the ready
    # list from every file on every completion, with a set
    # difference per file, which on the big target was 262 squared
    # set constructions of serial Python in front of a parallel
    # phase -- and on a hot build, where every file is a cache hit,
    # it was most of the phase. A hit is also answered inline now:
    # it is a key, a stat and a digest of a small file, and sending
    # 262 of those through a thread pool to learn they hit cost
    # more than asking.
    sizes = {f: os.path.getsize(os.path.join(directory, f)) for f in sorted_files}
    dependents = {f: [] for f in sorted_files}
    remaining = {}
    for f in sorted_files:
        remaining[f] = len(deps[f])
        for d in deps[f]:
            dependents[d].append(f)
    ready = [(-sizes[f], f) for f in sorted_files if remaining[f] == 0]
    heapq.heapify(ready)
    done = 0
    new_cache = dict(cache)

    def finish(f, result, cached, key):
        nonlocal done
        digests[f] = result
        new_cache[f] = {"key": key, "cmi": result}
        stats["cached" if cached else "compiled"] += 1
        done += 1
        for g in dependents[f]:
            remaining[g] -= 1
            if remaining[g] == 0:
                heapq.heappush(ready, (-sizes[g], g))

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        inflight = {}
        while done < len(sorted_files):
            while ready and not errors:
                _, f = heapq.heappop(ready)
                key = key_for(f)
                hit = cache_hit(f, key)
                if hit is not None:
                    finish(f, hit, True, key)
                elif len(inflight) < jobs:
                    inflight[pool.submit(build_one, f, key)] = f
                else:
                    heapq.heappush(ready, (-sizes[f], f))
                    break
            if not inflight:
                if errors or done >= len(sorted_files):
                    break
                die("dependency graph has no ready file and %d remain; "
                    "ocamldep -sort should have refused the cycle"
                    % (len(sorted_files) - done))
            fut = next(concurrent.futures.as_completed(inflight))
            f = inflight.pop(fut)
            f, result, cached, dt, key = fut.result()
            stats["cpu"] += dt
            if key is None:
                errors.append((f, result))
                done += 1   # let inflight drain; submit nothing new
                continue
            finish(f, result, cached, key)
    if errors:
        for f, msg in errors:
            sys.stderr.write(msg)
        sys.exit(1)
    json.dump(new_cache, open(cache_path, "w"), indent=0, sort_keys=True)
    write_outputs(digests, stats)

if __name__ == "__main__":
    main()
