#!/usr/bin/env python3
"""Audit: the frontend's own Buffer surface stays known.

The string audit pins the dotted Buffer. totals
(dce 209, main 116, spawn_plan 9) and the
add_string/add_char/create/contents entries, with
truncate/reset/add_seq/add_utf_8_uchar zero; the
rest of the Buffer module surface was unpinned
(found 2026-12-29).  Census: bare Buffer dce 209
(all dotted), main 145 against dotted 116,
spawn_plan 9 (all dotted).  Main's 145 is exactly
115 plain dotted entries, 19 quoted spellings (18
quoted unit names plus one quoted "Buffer.create"
entry name) and 11 comment mentions; the dotted
regex total of 116 already includes the quoted
entry name.  The in-use dotted entries the string
audit does not name are, in dce, length 31,
add_substring 11, sub 6, add_subbytes 5, to_bytes
4, add_bytes 3, clear 3, t 2, output_buffer 1,
add_int32_le 1 and add_buffer 1, and in main
add_substring 11, length 2 and t 1 -- length and
add_substring are the emission accumulator's own
work, not vendored-unit calls.  open Buffer, the
mangled prefix and Stdlib.Buffer are zero in bin,
nth/blit/add_channel/add_substitute/to_seq/to_seqi/
of_seq, the utf_16 uchar forms and the remaining
endian add forms are zero, and the vendored
stdlib/buffer.ml is present.  The lowercase buffer
seam is dce 49, main 126, spawn_plan 0.  Tracked
buffer-bearing paths are exactly the vendored unit,
the text_buffer example, two corpus probes and the
io buffering probe set, and exactly 36 tracked
non-bin .ml files name Buffer, 338 mentions in all
(test/corpus/114_json_print_chain.ml heaviest at
79).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Buffer exactly as censused, per file;
- the quoted Buffer.create name exactly as censused;
- the unnamed in-use dotted entries exactly as
  censused;
- open/mangled/Stdlib.Buffer and the zero entry
  spellings appear nowhere in bin;
- vendored stdlib/buffer.ml present;
- lowercase buffer seam exactly as censused;
- tracked buffer-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Buffer exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_buffer_surface_audit.py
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
BUFFER_PATHS = ['examples/text_buffer.ml',
 'stdlib/buffer.ml',
 'test/corpus/74_array_buffer.ml',
 'test/corpus/96_scanf_buffers.ml',
 'test/io/09_output_buffering.ml',
 'test/io/10_input_buffering.ml',
 'test/io/20_flush_all_buffered.ml',
 'test/io/50_buffer_channel.json',
 'test/io/50_buffer_channel.ml']
NON_BIN_BUFFER = {'examples/format_boxes.ml': 6,
 'examples/printf.ml': 3,
 'examples/text_buffer.ml': 15,
 'libraries/notty/notty.ml': 19,
 'libraries/notty/notty_unix.ml': 9,
 'libraries/uutf/uutf.ml': 10,
 'stdlib/arg.ml': 10,
 'stdlib/buffer.ml': 8,
 'stdlib/camlinternalFormat.ml': 13,
 'stdlib/filename.ml': 19,
 'stdlib/format.ml': 9,
 'stdlib/printexc.ml': 2,
 'stdlib/printf.ml': 2,
 'stdlib/scanf.ml': 6,
 'stdlib/unix.ml': 11,
 'test/cli/replace.ml': 4,
 'test/corpus/100_perf_paths.ml': 3,
 'test/corpus/103_direct_calls.ml': 4,
 'test/corpus/106_fast_float_printf.ml': 2,
 'test/corpus/109_alloc_cuts.ml': 4,
 'test/corpus/114_json_print_chain.ml': 79,
 'test/corpus/74_array_buffer.ml': 19,
 'test/corpus/80_printf.ml': 6,
 'test/corpus/81_format.ml': 3,
 'test/corpus/84_marshal.ml': 2,
 'test/io/04_stdin_large_file.ml': 4,
 'test/io/45_many_channels.ml': 3,
 'test/io/50_buffer_channel.ml': 21,
 'test/printexc_notty/core.ml': 12,
 'test/threads/23_concurrent_spawn_stdio.ml': 3,
 'test/unix/17_sqlite_shape.ml': 5,
 'test/unix/23_fork_groups.ml': 3,
 'test/unix/24_fork_sqlite.ml': 8,
 'test/unix/25_execve_env.ml': 3,
 'test/unix/30_spawn_stdio_edges.ml': 3,
 'test/unix/33_nonblock_write.ml': 5}

UNNAMED = {
    "length": {"bin/dce.ml": 31, "bin/main.ml": 2},
    "add_substring": {"bin/dce.ml": 11, "bin/main.ml": 11},
    "sub": {"bin/dce.ml": 6},
    "add_subbytes": {"bin/dce.ml": 5},
    "to_bytes": {"bin/dce.ml": 4},
    "add_bytes": {"bin/dce.ml": 3},
    "clear": {"bin/dce.ml": 3},
    "t": {"bin/dce.ml": 2, "bin/main.ml": 1},
    "output_buffer": {"bin/dce.ml": 1},
    "add_int32_le": {"bin/dce.ml": 1},
    "add_buffer": {"bin/dce.ml": 1},
}
ZERO = [
    r"\bopen Buffer\b", r"\bBuffer__", r"\bStdlib\.Buffer\b",
    r"\bBuffer\.nth\b", r"\bBuffer\.blit\b",
    r"\bBuffer\.add_channel\b",
    r"\bBuffer\.add_substitute\b",
    r"\bBuffer\.to_seq\b", r"\bBuffer\.to_seqi\b",
    r"\bBuffer\.of_seq\b",
    r"\bBuffer\.add_utf_16be_uchar\b",
    r"\bBuffer\.add_utf_16le_uchar\b",
    r"\bBuffer\.add_int8\b", r"\bBuffer\.add_int16_le\b",
    r"\bBuffer\.add_int16_be\b", r"\bBuffer\.add_int32_be\b",
    r"\bBuffer\.add_int64_le\b", r"\bBuffer\.add_int64_be\b",
    r"\bBuffer\.add_uint8\b", r"\bBuffer\.add_uint16_le\b",
    r"\bBuffer\.add_uint16_be\b",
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
bare = {p: len(re.findall(r"\bBuffer\b", texts[p])) for p in bin_ml}
check("bare Buffer exactly dce 209, main 145, spawn_plan 9",
      bare == {"bin/dce.ml": 209, "bin/main.ml": 145,
               "bin/spawn_plan.ml": 9}, str(bare))
quoted = {p: texts[p].count('"Buffer"') for p in bin_ml}
check("quoted Buffer exactly main 18",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 18,
                 "bin/spawn_plan.ml": 0}, str(quoted))
quoted_create = {p: texts[p].count('"Buffer.create"')
                 for p in bin_ml}
check("quoted Buffer.create exactly main 1",
      quoted_create == {"bin/dce.ml": 0, "bin/main.ml": 1,
                        "bin/spawn_plan.ml": 0},
      str(quoted_create))
unnamed = {}
for entry in UNNAMED:
    hits = {p: len(re.findall(r"\bBuffer\.%s\b" % entry,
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
check("no open/mangled/Stdlib.Buffer or zero-entry spellings",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/buffer.ml present",
      "stdlib/buffer.ml" in tracked
      and os.path.exists(os.path.join(ROOT, "stdlib/buffer.ml")))
lower = {p: len(re.findall(r"\bbuffer\b", texts[p]))
         for p in bin_ml}
check("lowercase buffer exactly dce 49, main 126, spawn_plan 0",
      lower == {"bin/dce.ml": 49, "bin/main.ml": 126,
                "bin/spawn_plan.ml": 0}, str(lower))
buffer_paths = sorted(
    p for p in tracked if "buffer" in p.lower()
    and p != "scripts/ocaml_buffer_surface_audit.py")
check("tracked buffer-bearing paths exactly as censused",
      buffer_paths == sorted(BUFFER_PATHS), str(buffer_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bBuffer\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Buffer mentions exactly as censused",
      non_bin == NON_BIN_BUFFER, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_buffer_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_buffer_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
