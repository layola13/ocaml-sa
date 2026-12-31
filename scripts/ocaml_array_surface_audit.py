#!/usr/bin/env python3
"""Audit: the frontend's own Array surface stays known.

The collection audit pins the dotted Array. totals
and the make/length/iteri/of_list/iter/map/blit/
to_list/fill/fold_left/init/sort entries, with
unsafe_get/unsafe_set/set/concat/stable_sort, the
seq conversions and make_matrix zero (found
2026-12-29); the rest of the Array module surface
was unpinned.  Census: bare Array dce 320 (all
dotted), main 128 against dotted 77, spawn_plan 10
against dotted 9.  Main's 128 is exactly 74 plain
dotted entries, 43 quoted spellings (41 quoted unit
names plus two quoted "Array.make" entry names),
one Stdlib.Array spelling (the vendored-unit
resolution path) and ten comment mentions; the
dotted regex total of 77 already includes the two
quoted entry names and the sentence-final
Stdlib.Array.  Spawn_plan's surplus is its one quoted
unit name in a Stdlib path row.  The in-use dotted
entries the collection audit does not name are, in
dce, mapi 5, exists 2, fold_right 2 and
sub/append/copy/for_all 1 each, in main create 3
and get 3, and in spawn_plan for_all 1 and exists
1.  open Array and the mangled prefix are zero in
bin, and the vendored stdlib/array.ml is present.
The lowercase array seam is dce 59, main 98,
spawn_plan 2.  Tracked array-bearing paths are
exactly the vendored unit, the arrays example, the
bigarray audit script, seven corpus probes, two
negative probes and one uncaught probe, and exactly
96 tracked non-bin .ml files name Array, 546
mentions in all (stdlib/unix.ml heaviest at 47).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Array exactly as censused, per file;
- the quoted Array.make names and Stdlib.Array
  exactly as censused;
- the unnamed in-use dotted entries exactly as
  censused;
- open/mangled spellings appear nowhere in bin;
- vendored stdlib/array.ml present;
- lowercase array seam exactly as censused;
- tracked array-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Array exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_array_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
ARRAY_PATHS = ['examples/arrays.ml',
 'scripts/ocaml_bigarray_surface_audit.py',
 'stdlib/array.ml',
 'test/corpus/37_arrays_basic.ml',
 'test/corpus/38_array_ops.ml',
 'test/corpus/39_array_order.ml',
 'test/corpus/41_array_algos.ml',
 'test/corpus/42_array_poly.ml',
 'test/corpus/45_float_arrays.ml',
 'test/corpus/74_array_buffer.ml',
 'test/neg/n15_array_map.ml',
 'test/neg/n16_array_unsafe.ml',
 'test/uncaught/u14_array_oob.ml']
NON_BIN_ARRAY = {'examples/arrays.ml': 10,
 'examples/file_io.ml': 1,
 'examples/refs_and_loops.ml': 2,
 'examples/sys_info.ml': 1,
 'libraries/notty/notty.ml': 3,
 'libraries/notty/notty_uucp.ml': 7,
 'libraries/uutf/uutf.ml': 1,
 'stdlib/arg.ml': 11,
 'stdlib/array.ml': 11,
 'stdlib/ephemeron.ml': 33,
 'stdlib/hashtbl.ml': 27,
 'stdlib/list.ml': 3,
 'stdlib/printexc.ml': 4,
 'stdlib/random.ml': 5,
 'stdlib/unix.ml': 48,
 'stdlib/weak.ml': 19,
 'test/cli/tree.ml': 2,
 'test/cli/wc.ml': 1,
 'test/corpus/100_perf_paths.ml': 2,
 'test/corpus/101_sa_volume.ml': 2,
 'test/corpus/107_mirror_liveness.ml': 2,
 'test/corpus/109_alloc_cuts.ml': 10,
 'test/corpus/111_char_prims.ml': 2,
 'test/corpus/112_sized_unbox.ml': 5,
 'test/corpus/113_shadow_frames.ml': 2,
 'test/corpus/114_json_print_chain.ml': 6,
 'test/corpus/117_call_facts.ml': 1,
 'test/corpus/121_float_unbox.ml': 4,
 'test/corpus/37_arrays_basic.ml': 11,
 'test/corpus/38_array_ops.ml': 27,
 'test/corpus/39_array_order.ml': 19,
 'test/corpus/40_mutable.ml': 4,
 'test/corpus/41_array_algos.ml': 8,
 'test/corpus/42_array_poly.ml': 4,
 'test/corpus/45_float_arrays.ml': 16,
 'test/corpus/47_float_math.ml': 1,
 'test/corpus/59_lazy_basic.ml': 2,
 'test/corpus/74_array_buffer.ml': 16,
 'test/corpus/76_hashtbl.ml': 1,
 'test/corpus/77_random_digest.ml': 16,
 'test/corpus/84_marshal.ml': 2,
 'test/corpus/88_direct_prims.ml': 11,
 'test/corpus/90_cyclic_shapes.ml': 1,
 'test/corpus/98_scale_edges.ml': 4,
 'test/corpus/99_printexc.ml': 2,
 'test/gc/churn.ml': 2,
 'test/gc/closures.ml': 3,
 'test/gc/cycles.ml': 2,
 'test/gc/cyclic_values.ml': 2,
 'test/gc/finalisers.ml': 2,
 'test/gc/growth.ml': 3,
 'test/gc/pages.ml': 12,
 'test/gc/tables.ml': 7,
 'test/gc/weak_cache.ml': 5,
 'test/gc_pressure/fake_pointers.ml': 6,
 'test/gc_pressure/half_built.ml': 4,
 'test/gc_pressure/incremental.ml': 7,
 'test/gc_pressure/io_bounce.ml': 2,
 'test/gc_pressure/marshal_pressure.ml': 2,
 'test/gc_pressure/old_young.ml': 9,
 'test/gc_pressure/runtime_helpers.ml': 11,
 'test/io/36_sys_filesystem.ml': 1,
 'test/io/37_sys_chdir_getcwd.ml': 1,
 'test/io/38_sys_argv_env.ml': 2,
 'test/io/41_nul_paths.ml': 1,
 'test/io/45_many_channels.ml': 4,
 'test/marshal/prog.ml': 7,
 'test/signals/pty.ml': 1,
 'test/signals/real.ml': 1,
 'test/signals/signals.ml': 2,
 'test/snapshot/prog.ml': 2,
 'test/threads/01_create_join.ml': 7,
 'test/threads/02_mutex_counter.ml': 3,
 'test/threads/04_mutex_structure.ml': 1,
 'test/threads/05_condition_prodcons.ml': 10,
 'test/threads/06_condition_barrier.ml': 6,
 'test/threads/07_gc_pressure.ml': 5,
 'test/threads/08_gc_roots_blocked.ml': 1,
 'test/threads/09_trampoline_threads.ml': 6,
 'test/threads/13_socket_server.ml': 1,
 'test/threads/14_event.ml': 1,
 'test/threads/16_channels_concurrent.ml': 7,
 'test/threads/17_lazy_atomic.ml': 1,
 'test/threads/18_finaliser_weak.ml': 1,
 'test/threads/19_churn_stack.ml': 3,
 'test/threads/22_ococ_shape.ml': 3,
 'test/threads/23_concurrent_spawn_stdio.ml': 3,
 'test/threads/24_fork_threads.ml': 6,
 'test/threads/25_deep_thread_exit.ml': 2,
 'test/threads_smoke/smoke3.ml': 1,
 'test/unix/07_process_env.ml': 1,
 'test/unix/15_addresses_dns.ml': 1,
 'test/unix/18_ids_passwd.ml': 1,
 'test/unix/21_exec.ml': 1,
 'test/unix/22_fork_wait.ml': 2,
 'test/unix/25_execve_env.ml': 2}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bArray\b", texts[p])) for p in bin_ml}
check("bare Array exactly dce 320, main 128, spawn_plan 10",
      bare == {"bin/dce.ml": 320, "bin/main.ml": 128,
               "bin/spawn_plan.ml": 10}, str(bare))
quoted = {p: texts[p].count('"Array"') for p in bin_ml}
check("quoted Array exactly main 41, spawn_plan 1",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 41,
                 "bin/spawn_plan.ml": 1}, str(quoted))
quoted_make = {p: texts[p].count('"Array.make"') for p in bin_ml}
check("quoted Array.make exactly main 2",
      quoted_make == {"bin/dce.ml": 0, "bin/main.ml": 2,
                      "bin/spawn_plan.ml": 0}, str(quoted_make))
stdlib = {p: len(re.findall(r"\bStdlib\.Array\b", texts[p]))
          for p in bin_ml}
check("Stdlib.Array exactly main 1",
      stdlib == {"bin/dce.ml": 0, "bin/main.ml": 1,
                 "bin/spawn_plan.ml": 0}, str(stdlib))
unnamed = {}
for entry in ("mapi", "exists", "fold_right", "sub", "append",
              "copy", "for_all", "create", "get"):
    hits = {p: len(re.findall(r"\bArray\.%s\b" % entry, texts[p]))
            for p in bin_ml}
    unnamed[entry] = {p: n for p, n in hits.items() if n}
check("unnamed in-use dotted entries exactly as censused",
      unnamed == {
          "mapi": {"bin/dce.ml": 5},
          "exists": {"bin/dce.ml": 2, "bin/spawn_plan.ml": 1},
          "fold_right": {"bin/dce.ml": 2},
          "sub": {"bin/dce.ml": 1},
          "append": {"bin/dce.ml": 1},
          "copy": {"bin/dce.ml": 1},
          "for_all": {"bin/dce.ml": 1, "bin/spawn_plan.ml": 1},
          "create": {"bin/main.ml": 3},
          "get": {"bin/main.ml": 3},
      }, str(unnamed))
zero_hits = collections.Counter()
for pattern in (r"\bopen Array\b", r"\bArray__"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled Array spellings",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/array.ml present",
      "stdlib/array.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/array.ml")))
lower = {p: len(re.findall(r"\barray\b", texts[p])) for p in bin_ml}
check("lowercase array exactly dce 59, main 98, spawn_plan 2",
      lower == {"bin/dce.ml": 59, "bin/main.ml": 98,
                "bin/spawn_plan.ml": 2}, str(lower))
array_paths = sorted(
    p for p in tracked if "array" in p.lower()
    and p != "scripts/ocaml_array_surface_audit.py")
check("tracked array-bearing paths exactly as censused",
      array_paths == sorted(ARRAY_PATHS), str(array_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bArray\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Array mentions exactly as censused",
      non_bin == NON_BIN_ARRAY, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_array_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_array_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
