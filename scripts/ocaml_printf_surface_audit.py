#!/usr/bin/env python3
"""Audit: the frontend's own Printf surface stays known.

The format audit pins the dotted Printf. totals
(dce 39, main 131, spawn_plan 5) and the six
in-use entries (sprintf/eprintf/bprintf/fprintf,
ksprintf main 2, printf main 3).  The rest of
the Printf module surface was unpinned (found
2026-12-29).  Census: bare Printf is dce 40
(dotted 39 plus one comment), main 147 (dotted
131, of which one is the quoted "Printf.sprintf"
in a name list, plus 8 quoted unit names and
8 comments), spawn_plan 5 (all dotted sprintf).
The 8 quoted unit names in main are the vendored
dependency row itself -- Printf rides the
official stdlib/printf.ml whole, depending on
CamlinternalFormat and Buffer -- plus Printf
named as a dependency of Arg, Scanf, Filename,
Unix, Printexc and Uutf, plus the fast-path
matcher that special-cases Printf sprintf /
printf / eprintf / fprintf / bprintf with a
literal format.  open Printf, the mangled
prefix, Stdlib.Printf, the Printf.t spelling
and the continuation/ignore entries ifprintf,
ikfprintf, kfprintf, kbprintf and ibprintf are
zero in bin.  The lowercase printf seam is
main 7: the quoted kind name in the fast-path
matcher, 3 glibc printf comments about float
rounding, and the 3 Printf.printf calls.
Tracked printf-bearing paths are exactly 9
(this audit aside), and exactly 180 tracked
non-bin .ml files name Printf, 1123 mentions
in all (the perf-paths corpus probe heaviest
at 37, the printf corpus probe and the sprintf
literal io probe 33 each).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/dotted/quoted Printf exactly as censused,
  per file;
- the dependency row, quoted dotted spelling and
  fast-path matcher exactly as censused;
- open/mangled/Stdlib.Printf/Printf.t and the
  continuation/ignore entries appear nowhere
  in bin;
- vendored stdlib/printf.ml present;
- lowercase printf seam exactly as censused;
- tracked printf-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Printf exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_printf_surface_audit.py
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
PRINTF_PATHS = ['examples/hello_printf.ml',
 'examples/printf.ml',
 'scripts/printf_matrix_surface_audit.py',
 'stdlib/printf.ml',
 'test/corpus/106_fast_float_printf.ml',
 'test/corpus/80_printf.ml',
 'test/io/46_sprintf_literal.ml',
 'test/io/48_sprintf_zero.json',
 'test/io/48_sprintf_zero.ml',
 'test/printf_matrix.py']
NON_BIN_PRINTF = {'examples/cli_csv.ml': 3,
 'examples/cli_wc.ml': 4,
 'examples/cyclic.ml': 7,
 'examples/expr.ml': 4,
 'examples/floats.ml': 9,
 'examples/format_boxes.ml': 1,
 'examples/hello_printf.ml': 4,
 'examples/marshal.ml': 5,
 'examples/printexc.ml': 5,
 'examples/printf.ml': 14,
 'examples/records.ml': 4,
 'examples/scanf.ml': 9,
 'examples/text_buffer.ml': 3,
 'examples/unix_server.ml': 7,
 'examples/unix_sqlite.ml': 5,
 'examples/weak_cache.ml': 6,
 'examples/word_count.ml': 4,
 'libraries/uutf/uutf.ml': 1,
 'stdlib/arg.ml': 1,
 'stdlib/camlinternalFormat.ml': 7,
 'stdlib/camlinternalFormatBasics.ml': 6,
 'stdlib/filename.ml': 1,
 'stdlib/format.ml': 2,
 'stdlib/printexc.ml': 1,
 'stdlib/scanf.ml': 11,
 'stdlib/unix.ml': 4,
 'test/cli/csv_sum.ml': 3,
 'test/cli/log_filter.ml': 3,
 'test/cli/replace.ml': 2,
 'test/cli/top_words.ml': 1,
 'test/cli/tree.ml': 5,
 'test/cli/wc.ml': 3,
 'test/corpus/100_perf_paths.ml': 37,
 'test/corpus/101_sa_volume.ml': 11,
 'test/corpus/102_wide_record_cases.ml': 1,
 'test/corpus/103_direct_calls.ml': 11,
 'test/corpus/104_settled_bounce.ml': 7,
 'test/corpus/105_entry_invariants.ml': 7,
 'test/corpus/106_fast_float_printf.ml': 5,
 'test/corpus/107_mirror_liveness.ml': 8,
 'test/corpus/108_exn_check.ml': 18,
 'test/corpus/109_alloc_cuts.ml': 10,
 'test/corpus/110_param_groups.ml': 19,
 'test/corpus/111_char_prims.ml': 7,
 'test/corpus/112_sized_unbox.ml': 20,
 'test/corpus/113_shadow_frames.ml': 7,
 'test/corpus/114_json_print_chain.ml': 14,
 'test/corpus/115_shadow_reuse.ml': 6,
 'test/corpus/116_shadow_entry.ml': 6,
 'test/corpus/117_call_facts.ml': 4,
 'test/corpus/118_copy_prop.ml': 4,
 'test/corpus/119_ret1_share.ml': 6,
 'test/corpus/120_backward_copy.ml': 5,
 'test/corpus/121_float_unbox.ml': 1,
 'test/corpus/122_literal_identity.ml': 1,
 'test/corpus/80_printf.ml': 33,
 'test/corpus/82_float_parse.ml': 5,
 'test/corpus/83_gc.ml': 3,
 'test/corpus/84_marshal.ml': 17,
 'test/corpus/85_weak.ml': 21,
 'test/corpus/86_finalise.ml': 14,
 'test/corpus/87_unix.ml': 6,
 'test/corpus/88_direct_prims.ml': 1,
 'test/corpus/89_cyclic_lists.ml': 9,
 'test/corpus/90_cyclic_shapes.ml': 14,
 'test/corpus/91_cyclic_mixed.ml': 11,
 'test/corpus/92_cyclic_compare_hash.ml': 8,
 'test/corpus/93_cyclic_marshal.ml': 3,
 'test/corpus/94_letop.ml': 7,
 'test/corpus/95_scanf.ml': 10,
 'test/corpus/96_scanf_buffers.ml': 19,
 'test/corpus/97_sized_of_string.ml': 6,
 'test/corpus/98_scale_edges.ml': 3,
 'test/corpus/99_printexc.ml': 12,
 'test/cyclic_probes/copy_identity.ml': 1,
 'test/cyclic_probes/nonterminating.ml': 1,
 'test/cyclic_probes/order.ml': 1,
 'test/gc/churn.ml': 2,
 'test/gc/closures.ml': 1,
 'test/gc/cycles.ml': 1,
 'test/gc/cyclic_values.ml': 4,
 'test/gc/exceptions.ml': 1,
 'test/gc/finalisers.ml': 4,
 'test/gc/growth.ml': 1,
 'test/gc/lazy_gc.ml': 2,
 'test/gc/pages.ml': 1,
 'test/gc/recursion.ml': 1,
 'test/gc/scanf_gc.ml': 2,
 'test/gc/tables.ml': 2,
 'test/gc/weak_cache.ml': 5,
 'test/gc_pressure/fake_pointers.ml': 2,
 'test/gc_pressure/half_built.ml': 7,
 'test/gc_pressure/handlers_closures.ml': 7,
 'test/gc_pressure/incremental.ml': 5,
 'test/gc_pressure/io_bounce.ml': 2,
 'test/gc_pressure/marshal_pressure.ml': 4,
 'test/gc_pressure/old_young.ml': 7,
 'test/gc_pressure/runtime_helpers.ml': 4,
 'test/io/45_many_channels.ml': 2,
 'test/io/46_sprintf_literal.ml': 33,
 'test/io/47_copy_transform.ml': 2,
 'test/io/48_sprintf_zero.ml': 15,
 'test/io/53_scanf_stdin.ml': 3,
 'test/io/54_scanf_file.ml': 5,
 'test/marshal/prog.ml': 1,
 'test/printexc_notty/core.ml': 19,
 'test/printexc_notty/deviations.ml': 2,
 'test/printexc_notty/tcattr.ml': 2,
 'test/printexc_notty/unix_io.ml': 5,
 'test/projects/cyclic/main.ml': 2,
 'test/projects/direct_calls/main.ml': 7,
 'test/projects/scanf_config/main.ml': 1,
 'test/signals/pty.ml': 3,
 'test/signals/real.ml': 9,
 'test/signals/refusals.ml': 2,
 'test/signals/signals.ml': 29,
 'test/signals/termios.ml': 7,
 'test/threads/01_create_join.ml': 5,
 'test/threads/02_mutex_counter.ml': 3,
 'test/threads/03_mutex_errors.ml': 6,
 'test/threads/04_mutex_structure.ml': 2,
 'test/threads/05_condition_prodcons.ml': 2,
 'test/threads/06_condition_barrier.ml': 2,
 'test/threads/07_gc_pressure.ml': 3,
 'test/threads/08_gc_roots_blocked.ml': 9,
 'test/threads/09_trampoline_threads.ml': 4,
 'test/threads/10_exceptions.ml': 7,
 'test/threads/11_liveness.ml': 6,
 'test/threads/12_blocking_io.ml': 8,
 'test/threads/13_socket_server.ml': 4,
 'test/threads/14_event.ml': 8,
 'test/threads/15_semaphore.ml': 7,
 'test/threads/16_channels_concurrent.ml': 6,
 'test/threads/17_lazy_atomic.ml': 4,
 'test/threads/18_finaliser_weak.ml': 4,
 'test/threads/19_churn_stack.ml': 5,
 'test/threads/20_init_threads.ml': 2,
 'test/threads/22_ococ_shape.ml': 4,
 'test/threads/23_concurrent_spawn_stdio.ml': 6,
 'test/threads/24_fork_threads.ml': 23,
 'test/threads_smoke/plain.ml': 1,
 'test/threads_smoke/smoke1.ml': 2,
 'test/threads_smoke/smoke2.ml': 7,
 'test/threads_smoke/smoke3.ml': 3,
 'test/uncaught/u24_type_mismatch.ml': 1,
 'test/uncaught/u28_printexc_handler.ml': 1,
 'test/unix/01_error_shapes.ml': 2,
 'test/unix/02_stat_links.ml': 8,
 'test/unix/03_fd_io.ml': 8,
 'test/unix/04_pipe_dup2.ml': 3,
 'test/unix/05_select.ml': 7,
 'test/unix/06_process_basic.ml': 9,
 'test/unix/07_process_env.ml': 4,
 'test/unix/08_process_signals.ml': 5,
 'test/unix/09_open_process.ml': 3,
 'test/unix/10_cloexec.ml': 3,
 'test/unix/11_time_zones.ml': 5,
 'test/unix/12_dirs_access.ml': 7,
 'test/unix/13_tcp_server.ml': 7,
 'test/unix/14_unix_socket.ml': 4,
 'test/unix/15_addresses_dns.ml': 7,
 'test/unix/16_channels.ml': 2,
 'test/unix/17_sqlite_shape.ml': 3,
 'test/unix/18_ids_passwd.ml': 8,
 'test/unix/19_labels.ml': 4,
 'test/unix/20_pipe_direction.ml': 2,
 'test/unix/21_exec.ml': 8,
 'test/unix/22_fork_wait.ml': 25,
 'test/unix/23_fork_groups.ml': 8,
 'test/unix/24_fork_sqlite.ml': 10,
 'test/unix/25_execve_env.ml': 8,
 'test/unix/26_lockf.ml': 3,
 'test/unix/27_descriptors.ml': 12,
 'test/unix/28_sigpipe.ml': 1,
 'test/unix/29_sigmask.ml': 3,
 'test/unix/30_spawn_stdio_edges.ml': 3,
 'test/unix/31_access_path.ml': 4,
 'test/unix/32_socket_cloexec.ml': 2,
 'test/unix/33_nonblock_write.ml': 3,
 'test/unix/34_select_many_waiters.ml': 8}

DEP_ROW = '    ("Printf", [ "CamlinternalFormat"; "Buffer" ]);'
FAST_PATH = ('      | Some ("Printf", (("sprintf" | "printf" | '
             '"eprintf" | "fprintf"\n'
             '                          | "bprintf") as kind)) ->')
ZERO = [
    r"\bopen Printf\b", r"\bPrintf__", r"\bStdlib\.Printf\b",
    r"\bPrintf\.t\b", r"\bPrintf\.ifprintf\b",
    r"\bPrintf\.ikfprintf\b", r"\bPrintf\.kfprintf\b",
    r"\bPrintf\.kbprintf\b", r"\bPrintf\.ibprintf\b",
]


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
bare = {p: len(re.findall(r"\bPrintf\b", texts[p]))
        for p in bin_ml}
check("bare Printf exactly dce 40, main 147, spawn_plan 5",
      bare == {"bin/dce.ml": 40, "bin/main.ml": 147,
               "bin/spawn_plan.ml": 5}, str(bare))
dotted = {p: len(re.findall(r"\bPrintf\.", texts[p]))
          for p in bin_ml}
check("dotted Printf exactly dce 39, main 131, spawn_plan 5",
      dotted == {"bin/dce.ml": 39, "bin/main.ml": 131,
                 "bin/spawn_plan.ml": 5}, str(dotted))
quoted = {p: texts[p].count('"Printf"') for p in bin_ml}
check("quoted Printf exactly main 8",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 8,
                 "bin/spawn_plan.ml": 0}, str(quoted))
check("Printf dependency row exactly as censused",
      texts["bin/main.ml"].count(DEP_ROW) == 1
      and all(DEP_ROW not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
quoted_dotted = {p: texts[p].count('"Printf.sprintf"')
                 for p in bin_ml}
check("quoted Printf.sprintf exactly main 1",
      quoted_dotted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                        "bin/spawn_plan.ml": 0},
      str(quoted_dotted))
check("Printf fast-path matcher exactly as censused",
      texts["bin/main.ml"].count(FAST_PATH) == 1
      and all(FAST_PATH not in texts[p]
              for p in bin_ml if p != "bin/main.ml"))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Printf/Printf.t/continuation "
      "entries in bin", not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/printf.ml present",
      "stdlib/printf.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/printf.ml")))
lower = {p: len(re.findall(r"\bprintf\b", texts[p]))
         for p in bin_ml}
check("lowercase printf exactly dce 0, main 7, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 7,
                "bin/spawn_plan.ml": 0}, str(lower))
glibc = {p: texts[p].count("glibc printf") for p in bin_ml}
check("glibc printf comments exactly main 3",
      glibc == {"bin/dce.ml": 0, "bin/main.ml": 3,
                "bin/spawn_plan.ml": 0}, str(glibc))
printf_paths = sorted(
    p for p in tracked if "printf" in p.lower()
    and p != "scripts/ocaml_printf_surface_audit.py")
check("tracked printf-bearing paths exactly as censused",
      printf_paths == sorted(PRINTF_PATHS), str(printf_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bPrintf\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Printf mentions exactly as censused",
      non_bin == NON_BIN_PRINTF, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_printf_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_printf_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
