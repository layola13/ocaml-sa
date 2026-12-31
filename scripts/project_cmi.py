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
  used to run first, because its cycle diagnostic is the official
  one and its order is what the frontend links in; the link order
  now comes from the -modules graph itself (ocamldep_order below
  reproduces -sort's algorithm, sweep for sweep), and -sort runs
  only when that graph has a cycle to diagnose, which is the one
  case where its text is the point. The pair of full parses cost
  3.7s of serial CPU on ococ 0.1.24, in front of everything else,
  and the second parse never learned anything the first had not.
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


def env_count(name, default):
    # OCAML_SA_JOBS arrives as an argparse default, so a bare int()
    # here died with a ValueError traceback that never named the
    # knob -- while the frontend and the splitter spell the same
    # misspelling loud at exit 2. Name the knob and the bad value,
    # same exit.
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        sys.stderr.write("ocaml-sa: cmi: %s is not a count: %r\n"
                         % (name, raw))
        sys.exit(2)


def digest_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def module_of(filename):
    base = os.path.splitext(os.path.basename(filename))[0]
    return base[:1].upper() + base[1:]


def module_list_ok(mods):
    # A cached -modules list is only reusable element by element:
    # ocamldep prints capitalised module names, so anything else
    # (a number, a lowercase name, an empty string) is a torn
    # cache, and reusing it drops the dependency silently -- or
    # crashes sorted() in the deps output when types mix. The
    # caller treats a bad list as a cache miss for that file and
    # re-runs ocamldep, the same self-heal corrupt JSON gets.
    return (isinstance(mods, list)
            and all(isinstance(m, str) and m and m.isascii()
                    and "A" <= m[0] <= "Z"
                    and all(c.isalnum() or c in "_'" for c in m)
                    for m in mods))


def ocamldep_order(rel, mod_deps):
    """The order ocamldep -sort prints, from ocamldep -modules output.

    This reproduces stock's algorithm rather than inventing a legal
    topological order, because the order is observable: it is the
    link order, so module initialisation runs in it, and the .sa
    lays units out in it. Any legal order would be correct OCaml
    and a different program text, which would also throw away every
    cache keyed on the old one for nothing.

    Nodes are files, keyed by module and kind, and the edges are
    stock's, which are not the .cmi scheduler's edges below. An
    implementation that names X waits for both of X's files, because
    linking needs X initialised and not just described; an interface
    that names X waits for X's .mli if there is one and its .ml
    otherwise; every implementation also waits for its own .mli.
    The distinction is what makes a cycle through two bodies behind
    two interfaces a cycle here, exactly as -sort reports it, even
    though type-checking those four files would have been fine. A
    file that names its own module waits for itself, which -sort
    likewise refuses.

    The walk is repeated sweeps. A sweep goes down the list emitting
    any file whose dependencies are all emitted, files emitted
    earlier in the same sweep included, and the files left over come
    back in reverse order for the next sweep -- that reversal is
    visible in the output (an .mli and a neighbour's .ml freed by
    the same sweep swap places), so a plain layered Kahn or a
    restart-on-progress scan both disagree with stock on ordinary
    projects. Verified against stock 4.14.1 on hundreds of random
    graphs, .mli files, lone interfaces, capitalised filenames and
    shuffled input included, and on ococ whole.

    Returns None when a sweep makes no progress, and also when two
    files claim the same module and kind (a.ml beside A.ml), where
    the keying above has no honest answer. The caller runs the real
    -sort in both cases: its cycle diagnostic is the official one,
    and if this function and stock ever disagree about a cycle,
    stock wins and its order is used.
    """
    by = {}
    for f in rel:
        key = (module_of(f), f.endswith(".mli"))
        if key in by:
            return None
        by[key] = f
    deps = {}
    for f in rel:
        d = set()
        if f.endswith(".mli"):
            for m in mod_deps.get(f, []):
                t = by.get((m, True)) or by.get((m, False))
                if t:
                    d.add(t)
        else:
            for m in mod_deps.get(f, []):
                for mli in (True, False):
                    t = by.get((m, mli))
                    if t:
                        d.add(t)
            own = by.get((module_of(f), True))
            if own:
                d.add(own)
        deps[f] = d
    order = []
    done = set()
    remaining = list(rel)
    while remaining:
        leftover = []
        for f in remaining:
            if deps[f] <= done:
                order.append(f)
                done.add(f)
            else:
                leftover.append(f)
        if len(leftover) == len(remaining):
            return None
        remaining = leftover[::-1]
    return order


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--build", required=True)
    ap.add_argument("--include", action="append", default=[])
    ap.add_argument("--unix-inc", default="")
    ap.add_argument("--jobs", type=int,
                    default=env_count("OCAML_SA_JOBS", 0) or None)
    ap.add_argument("--mls-out")
    ap.add_argument("--deps-out")
    ap.add_argument("--digests-out")
    ap.add_argument("--digests-tsv-out")
    ap.add_argument("--stats", action="store_true",
                    default=os.environ.get("OCAML_SA_TIMING") not in (None, "", "0"))
    ap.add_argument("--graph-only", action="store_true",
                    help="dependency graph and source digests only; "
                         "the frontend type-checks each unit once "
                         "and writes its own .cmi")
    ap.add_argument("--no-cache", action="store_true",
                    default=os.environ.get("OCAML_SA_NO_CACHE") not in (None, "", "0"))
    a = ap.parse_args()
    # A negative job count used to ride through to the thread pool
    # and die there as a ValueError traceback; refuse it where it
    # was spelled, whichever spelling supplied it. Jobs 0 stays
    # auto, matching the frontend and the splitter.
    if a.jobs is not None and a.jobs < 0:
        ap.error("--jobs / OCAML_SA_JOBS must not be negative, "
                 "got %d" % a.jobs)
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

    # The four outputs are written at the very end, after the
    # graph and any ocamlc work, so an output path that names a
    # source file used to compile the project and then overwrite
    # the source with the mls/deps/digests text, exit 0; two
    # outputs on one path likewise let the later write silently
    # replace the earlier. Refuse both spellings up front --
    # realpath for symlink spellings, samefile for hardlinks --
    # before ocamldep runs or anything is written.
    seen_outputs = {}
    for name, path in (("--mls-out", a.mls_out),
                       ("--deps-out", a.deps_out),
                       ("--digests-out", a.digests_out),
                       ("--digests-tsv-out", a.digests_tsv_out)):
        if not path:
            continue
        real = os.path.realpath(path)
        for f in files:
            src = os.path.join(directory, f)
            if real == os.path.realpath(src) or (
                    os.path.exists(path)
                    and os.path.samefile(path, src)):
                ap.error("%s %s is the source file %s; refusing "
                         "to overwrite the input" % (name, path, f))
        for other_name, other_path in seen_outputs.values():
            if real == os.path.realpath(other_path) or (
                    os.path.exists(path)
                    and os.path.exists(other_path)
                    and os.path.samefile(path, other_path)):
                ap.error("%s and %s name the same file %s; the "
                         "later write would replace the earlier"
                         % (name, other_name, path))
        seen_outputs[real] = (name, path)

    # The dependency graph, cached per file on source digests, and
    # the link order computed from it rather than parsed for again.
    # ocamldep used to run twice over every file here -- -sort for
    # the order and the cycle diagnostic, -modules for the graph --
    # which on ococ 0.1.24 was 1.93s plus 1.77s of serial CPU in
    # front of a parallel build, two full parses of 11.8MB for one
    # answer. -modules alone carries everything: ocamldep_order
    # above reproduces -sort's order from it, and the real -sort
    # still runs whenever the graph has a cycle, because then its
    # diagnostic is the point and a second parse is cheap next to
    # an error the user has to act on.
    #
    # The cache is per file now in the strong sense. A file whose
    # digest has not moved keeps its cached module list whatever
    # else happened -- an edit that really moves the graph, a file
    # added or removed -- because -modules reports raw names for one
    # file without consulting its neighbours, which the old code
    # already relied on when it re-ran changed files alone. What it
    # could not do was trust the result: a moved graph meant the
    # cached -sort order was stale, so it threw the whole cache away
    # and paid for the full pair again. With the order computed
    # here, a graph-changing edit and an added file cost the parse
    # of the files that actually changed, in one ocamldep process.
    src_digest = {f: digest_file(os.path.join(directory, f)) for f in files}
    flags_key = json.dumps([unix_inc, inc_flags])
    graph_path = os.path.join(build, ".cmi-graph.json")
    mod_deps = {}
    cached_sorted = None
    graph_dirty = True
    if not a.no_cache and os.path.exists(graph_path):
        try:
            g = json.load(open(graph_path))
            if g.get("flags") == flags_key:
                cached_digests = g.get("digests", {})
                cached_modules = g.get("modules", {})
                for f in files:
                    if (cached_digests.get(f) == src_digest[f]
                            and module_list_ok(
                                cached_modules.get("./" + f))):
                        mod_deps["./" + f] = cached_modules["./" + f]
                graph_dirty = set(cached_digests) != set(files)
                # The cached order must be exactly the file set:
                # set equality alone let a duplicated entry ride
                # through (and an unhashable entry crashed set()),
                # so length and element type are checked first.
                if (not graph_dirty
                        and isinstance(g.get("sorted"), list)
                        and len(g["sorted"]) == len(rel)
                        and all(isinstance(f, str)
                                for f in g["sorted"])
                        and set(g["sorted"]) == set(rel)):
                    cached_sorted = g["sorted"]
        except (ValueError, OSError, AttributeError):
            mod_deps, cached_sorted = {}, None

    def stock_sort():
        """ocamldep -sort itself: its order, or its diagnostic.

        The relay is what the old code did with a failing -sort --
        stdout and stderr together, exit with ocamldep's code -- so
        a cycle reads exactly as it always has, partial list
        included.
        """
        r = subprocess.run(["ocamldep"] + unix_inc + inc_flags
                           + ["-sort"] + rel,
                           cwd=directory, capture_output=True, text=True)
        if r.returncode != 0:
            sys.stderr.write(r.stdout + r.stderr)
            sys.exit(r.returncode)
        return r.stdout.split()

    need = [f for f in files if "./" + f not in mod_deps]
    if need:
        graph_dirty = True
        # One ocamldep over every file is a full serial parse in
        # front of a parallel build -- about 2.3s of wall on ococ,
        # before the first worker can start, and the workers then
        # parse the same files again for their Typedtrees. The
        # -modules answer for a file does not consult its
        # neighbours, which the per-file cache above already relies
        # on, so the files shard across the jobs the build was
        # given anyway. Shards balance by source size, largest
        # first into the lightest shard, because ococ's files span
        # three orders of magnitude and a round-robin by name puts
        # the tail wherever the alphabet says. A handful of files
        # stays one process: an edit build re-runs ocamldep for the
        # files that moved, and process startup is the whole cost
        # there. A failing shard still meets stock -sort below, so
        # the diagnostic is the official one however the files were
        # divided.
        def dep_shard(shard):
            return subprocess.run(["ocamldep"] + unix_inc + inc_flags
                                  + ["-modules"] + ["./" + f for f in shard],
                                  cwd=directory, capture_output=True,
                                  text=True)
        sizes = {}
        for f in need:
            try:
                sizes[f] = os.path.getsize(os.path.join(directory, f))
            except OSError:
                sizes[f] = 0
        if jobs > 1 and len(need) >= 16 and sum(sizes.values()) >= 262144:
            shards = [[] for _ in range(min(jobs, len(need)))]
            loads = [0] * len(shards)
            for f in sorted(need, key=lambda f: -sizes[f]):
                i = loads.index(min(loads))
                shards[i].append(f)
                loads[i] += sizes[f] + 8192
            with concurrent.futures.ThreadPoolExecutor(
                    max_workers=len(shards)) as pool:
                results = list(pool.map(dep_shard,
                                        [sh for sh in shards if sh]))
        else:
            results = [dep_shard(need)]
        r = next((x for x in results if x.returncode != 0), results[0])
        if r.returncode != 0:
            # A syntax error, usually. The old pipeline met it in
            # -sort on a cold build and in a one-file -modules on a
            # warm one, so the same broken file read differently
            # depending on the cache. Asking -sort here makes it the
            # cold text always, which is the official one; if -sort
            # somehow succeeds where -modules failed, the -modules
            # failure is still the one to report.
            stock_sort()
            sys.stderr.write(r.stdout + r.stderr)
            sys.exit(r.returncode)
        for res in results:
            for line in res.stdout.splitlines():
                if ":" in line:
                    f, mods = line.split(":", 1)
                    mod_deps[f.strip()] = mods.split()
        missing = [f for f in need if "./" + f not in mod_deps]
        if missing:
            die("ocamldep -modules said nothing about %s"
                % ", ".join(missing))
    sorted_files = ocamldep_order(rel, mod_deps)
    if sorted_files is None:
        if not need and cached_sorted is not None:
            # Nothing moved since a build that did get an order, so
            # this is the two-files-one-module case stock already
            # answered, not a cycle; a cycle never writes a cache.
            sorted_files = cached_sorted
        else:
            # A cycle (or two files claiming one module): stock
            # decides, and its diagnostic goes out unedited.
            sorted_files = stock_sort()
    t_dep = time.time() - t0
    if graph_dirty:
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
                    "ocamldep %.2fs, wall %.2fs (no ocamlc phase; "
                    "the frontend checks each unit once)\n"
                    % (len(sorted_files), layers, t_dep,
                       time.time() - t0))
            else:
                sys.stderr.write(
                    "ocaml-sa: cmi: %d files, graph depth %d, %d compiled, "
                    "%d cached, ocamldep %.2fs, ocamlc %.2fs of work, "
                    "wall %.2fs on %d jobs\n"
                    % (len(sorted_files), layers, stats["compiled"],
                       stats["cached"], t_dep, stats["cpu"],
                       time.time() - t0, jobs))

    if a.graph_only:
        # The graph is all the frontend cannot cheaply learn for
        # itself: ocamldep -modules owns the names, ocamldep_order
        # turns them into -sort's link order, and -sort itself still
        # owns the cycle diagnostic. Everything below this line is the old second
        # type-check, kept for comparison and for the day single
        # typing has to be bisected against it.
        write_outputs({}, {"compiled": 0, "cached": 0, "cpu": 0.0})
        return
    cache_path = os.path.join(build, ".cmi-cache.json")
    cache = {}
    if not a.no_cache and os.path.exists(cache_path):
        try:
            loaded = json.load(open(cache_path))
        except (ValueError, OSError):
            loaded = {}
        # A cache that parses but is the wrong shape -- a list, a
        # string, an entry that is not an object -- is the same
        # damage as one that does not parse, and gets the same
        # answer: treat it as empty and let the rebuild rewrite it
        # whole. Without this the wrong shape survived the load
        # only to crash in cache_hit or dict(cache) with a
        # traceback, where corrupt JSON self-healed.
        cache = ({f: entry for f, entry in loaded.items()
                  if isinstance(entry, dict)}
                 if isinstance(loaded, dict) else {})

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
                    "the graph order should have refused the cycle"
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
