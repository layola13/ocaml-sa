#!/usr/bin/env python3
"""Audit: the frontend's own Bytes surface stays known.

The string audit pins the dotted Bytes. totals
(dce 323, main 25) and the unsafe_get/get/length/
unsafe_set/create/set/unsafe_to_string/
unsafe_of_string entries, with to_string (the safe
copy), the seq conversions, escaped and unsafe_blit
zero; the rest of the Bytes module surface was
unpinned (found 2026-12-29).  Census: bare Bytes
dce 323 (all dotted), main 68 against dotted 25,
spawn_plan 0.  Main's 68 is exactly 22 plain dotted
entries, 40 quoted spellings (37 quoted unit names
plus three quoted "Bytes.create" entry names) and
six comment mentions; the dotted regex total of 25
already includes the three quoted entry names.  The
in-use dotted entries the string audit does not name
are, in dce, make 15, get_int32_le 8, get_int64_le
7, fill 6, blit_string 5, sub 4, sub_string 4,
blit 3, init 3, set_int32_le 2, get_uint16_le 2,
of_string 2, empty 1 and set_int64_le 1, and in
main blit_string 2 and make/get_int64/set_int32_be/
get_int32_be/empty 1 each -- the endian accessors
and blit family are the frontend's own byte-layout
work, not vendored-unit calls.  open Bytes, the
mangled prefix and Stdlib.Bytes are zero in bin,
compare/equal/cat/extend/map/mapi/iter/iteri/
fold_left/fold_right/index/rindex/contains and the
ascii case forms are zero, and the vendored
stdlib/bytes.ml is present.  The lowercase bytes
seam is dce 100, main 164, spawn_plan 2.  Tracked
bytes-bearing paths are exactly the vendored unit,
two corpus probes and the stdin-bytes io probe pair,
and exactly 73 tracked non-bin .ml files name
Bytes, 430 mentions in all (test/corpus/24_bytes.ml
heaviest at 60).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Bytes exactly as censused, per file;
- the quoted Bytes.create names exactly as censused;
- the unnamed in-use dotted entries exactly as
  censused;
- open/mangled/Stdlib.Bytes and the zero entry
  spellings appear nowhere in bin;
- vendored stdlib/bytes.ml present;
- lowercase bytes seam exactly as censused;
- tracked bytes-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Bytes exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_bytes_surface_audit.py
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
BYTES_PATHS = ['stdlib/bytes.ml',
 'test/corpus/24_bytes.ml',
 'test/corpus/73_string_bytes.ml',
 'test/io/03_stdin_bytes.json',
 'test/io/03_stdin_bytes.ml']
NON_BIN_BYTES = {'examples/marshal.ml': 1,
 'examples/strings.ml': 4,
 'examples/unix_server.ml': 3,
 'libraries/notty/notty.ml': 3,
 'libraries/notty/notty_unix.ml': 1,
 'libraries/uutf/uutf.ml': 29,
 'stdlib/buffer.ml': 22,
 'stdlib/bytes.ml': 13,
 'stdlib/camlinternalFormat.ml': 31,
 'stdlib/format.ml': 2,
 'stdlib/in_channel.ml': 9,
 'stdlib/marshal.ml': 6,
 'stdlib/scanf.ml': 3,
 'stdlib/string.ml': 7,
 'stdlib/unix.ml': 27,
 'test/corpus/109_alloc_cuts.ml': 3,
 'test/corpus/111_char_prims.ml': 6,
 'test/corpus/114_json_print_chain.ml': 13,
 'test/corpus/115_shadow_reuse.ml': 2,
 'test/corpus/24_bytes.ml': 60,
 'test/corpus/25_string_func.ml': 3,
 'test/corpus/34_exn_builtin.ml': 10,
 'test/corpus/53_fun_protect.ml': 1,
 'test/corpus/73_string_bytes.ml': 19,
 'test/corpus/77_random_digest.ml': 10,
 'test/corpus/84_marshal.ml': 11,
 'test/corpus/87_unix.ml': 2,
 'test/corpus/88_direct_prims.ml': 6,
 'test/gc/pages.ml': 7,
 'test/gc_pressure/io_bounce.ml': 15,
 'test/gc_pressure/marshal_pressure.ml': 2,
 'test/gc_pressure/runtime_helpers.ml': 2,
 'test/io/01_stdin_lines.ml': 1,
 'test/io/02_stdin_empty.ml': 4,
 'test/io/03_stdin_bytes.ml': 4,
 'test/io/04_stdin_large_file.ml': 3,
 'test/io/08_print_family.ml': 3,
 'test/io/09_output_buffering.ml': 6,
 'test/io/10_input_buffering.ml': 4,
 'test/io/14_close_closed_ops.ml': 4,
 'test/io/17_dev_full.ml': 1,
 'test/io/18_fifo_nonblock.ml': 2,
 'test/io/23_closed_out_writes.ml': 1,
 'test/io/26_command_stdin.ml': 1,
 'test/io/28_uncaught_io_exn.ml': 1,
 'test/io/44_in_out_channel.ml': 5,
 'test/io/47_copy_transform.ml': 1,
 'test/marshal/prog.ml': 3,
 'test/printexc_notty/core.ml': 2,
 'test/printexc_notty/tcattr.ml': 2,
 'test/signals/pty.ml': 5,
 'test/signals/real.ml': 1,
 'test/signals/signals.ml': 2,
 'test/threads/08_gc_roots_blocked.ml': 1,
 'test/threads/12_blocking_io.ml': 5,
 'test/threads/23_concurrent_spawn_stdio.ml': 2,
 'test/threads/24_fork_threads.ml': 1,
 'test/uncaught/u12_neg_create.ml': 1,
 'test/unix/01_error_shapes.ml': 1,
 'test/unix/03_fd_io.ml': 3,
 'test/unix/04_pipe_dup2.ml': 2,
 'test/unix/13_tcp_server.ml': 4,
 'test/unix/14_unix_socket.ml': 3,
 'test/unix/17_sqlite_shape.ml': 1,
 'test/unix/19_labels.ml': 2,
 'test/unix/22_fork_wait.ml': 1,
 'test/unix/23_fork_groups.ml': 3,
 'test/unix/24_fork_sqlite.ml': 1,
 'test/unix/25_execve_env.ml': 1,
 'test/unix/27_descriptors.ml': 5,
 'test/unix/30_spawn_stdio_edges.ml': 1,
 'test/unix/33_nonblock_write.ml': 2,
 'test/unix/34_select_many_waiters.ml': 1}

UNNAMED = {
    "make": {"bin/dce.ml": 15, "bin/main.ml": 1},
    "get_int32_le": {"bin/dce.ml": 8},
    "get_int64_le": {"bin/dce.ml": 7},
    "fill": {"bin/dce.ml": 6},
    "blit_string": {"bin/dce.ml": 5, "bin/main.ml": 2},
    "sub": {"bin/dce.ml": 4},
    "sub_string": {"bin/dce.ml": 4},
    "blit": {"bin/dce.ml": 3},
    "init": {"bin/dce.ml": 3},
    "set_int32_le": {"bin/dce.ml": 2},
    "get_uint16_le": {"bin/dce.ml": 2},
    "of_string": {"bin/dce.ml": 2},
    "empty": {"bin/dce.ml": 1, "bin/main.ml": 1},
    "set_int64_le": {"bin/dce.ml": 1},
    "get_int64": {"bin/main.ml": 1},
    "set_int32_be": {"bin/main.ml": 1},
    "get_int32_be": {"bin/main.ml": 1},
}
ZERO = [
    r"\bopen Bytes\b", r"\bBytes__", r"\bStdlib\.Bytes\b",
    r"\bBytes\.compare\b", r"\bBytes\.equal\b",
    r"\bBytes\.cat\b", r"\bBytes\.extend\b",
    r"\bBytes\.map\b", r"\bBytes\.mapi\b",
    r"\bBytes\.iter\b", r"\bBytes\.iteri\b",
    r"\bBytes\.fold_left\b", r"\bBytes\.fold_right\b",
    r"\bBytes\.index\b", r"\bBytes\.rindex\b",
    r"\bBytes\.contains\b", r"\bBytes\.uppercase_ascii\b",
    r"\bBytes\.lowercase_ascii\b",
    r"\bBytes\.capitalize_ascii\b",
    r"\bBytes\.uncapitalize_ascii\b",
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
bare = {p: len(re.findall(r"\bBytes\b", texts[p])) for p in bin_ml}
check("bare Bytes exactly dce 323, main 68, spawn_plan 0",
      bare == {"bin/dce.ml": 323, "bin/main.ml": 68,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Bytes"') for p in bin_ml}
check("quoted Bytes exactly main 37",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 37,
                 "bin/spawn_plan.ml": 0}, str(quoted))
quoted_create = {p: texts[p].count('"Bytes.create"')
                 for p in bin_ml}
check("quoted Bytes.create exactly main 3",
      quoted_create == {"bin/dce.ml": 0, "bin/main.ml": 3,
                        "bin/spawn_plan.ml": 0},
      str(quoted_create))
unnamed = {}
for entry in UNNAMED:
    hits = {p: len(re.findall(r"\bBytes\.%s\b" % entry,
                              texts[p])) for p in bin_ml}
    unnamed[entry] = {p: n for p, n in hits.items() if n}
check("unnamed in-use dotted entries exactly as censused",
      unnamed == UNNAMED, str(unnamed))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Bytes or zero-entry spellings",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/bytes.ml present",
      "stdlib/bytes.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/bytes.ml")))
lower = {p: len(re.findall(r"\bbytes\b", texts[p]))
         for p in bin_ml}
check("lowercase bytes exactly dce 100, main 164, spawn_plan 2",
      lower == {"bin/dce.ml": 100, "bin/main.ml": 164,
                "bin/spawn_plan.ml": 2}, str(lower))
bytes_paths = sorted(
    p for p in tracked if "bytes" in p.lower()
    and p != "scripts/ocaml_bytes_surface_audit.py")
check("tracked bytes-bearing paths exactly as censused",
      bytes_paths == sorted(BYTES_PATHS), str(bytes_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bBytes\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Bytes mentions exactly as censused",
      non_bin == NON_BIN_BYTES, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_bytes_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_bytes_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
