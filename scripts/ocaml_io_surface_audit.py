#!/usr/bin/env python3
"""Audit: the frontend's own standard-IO surface stays known.

The OCaml frontend's standard channel surface was
unpinned (found 2026-12-28): bin holds exactly three
.ml files, and the spelling census (strings, comments
and emitted runtime names included, as in the sibling
surface audits) has stdin 8, stdout 30, stderr 33,
flush 75, flush_all 6, input_line 15, output_string
32, output_char 22, with seek/pos/length/binary-mode
spellings in single digits. input_all is zero.
ocaml_file pins open/close descriptor surface and
ocaml_format pins Printf/Format, but the standard
channels and flush/input/output spellings themselves
were unpinned: one new stdin read or flush slipped
into bin would quietly add an input channel or change
diagnostic timing, surfacing only at review. Extended
2026-12-29 to the remaining IO spellings the first
pass left out: print_bytes, prerr_char/bytes/int/
float, output_substring, input_value/output_value
(Marshal channel seam), and the sa_io_* runtime names
(sa_io_write_all 84, all in main; no leading word
boundary, ocaml_-prefixed primitive names included) --
the exact seam the WASM/JS/C backends must each supply
or refuse loudly. Text-mode openers and out_channel
spellings are zero, joining input_all.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 740, bin .ml set exactly the
  known three;
- standard-IO counts exactly as censused, per file;
- input_all/open_in_text/open_out_text/out_channel
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_io_surface_audit.py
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

EXACT = {
    r"\bstdin\b": {'bin/main.ml': 6, 'bin/spawn_plan.ml': 2},
    r"\bstdout\b": {'bin/main.ml': 28, 'bin/spawn_plan.ml': 2},
    r"\bstderr\b": {'bin/dce.ml': 3, 'bin/main.ml': 26, 'bin/spawn_plan.ml': 4},
    r"\bprint_string\b": {'bin/main.ml': 2},
    r"\bprint_endline\b": {'bin/main.ml': 4},
    r"\bprerr_string\b": {'bin/main.ml': 2, 'bin/spawn_plan.ml': 3},
    r"\bprerr_endline\b": {'bin/main.ml': 4, 'bin/spawn_plan.ml': 3},
    r"\bprint_int\b": {'bin/main.ml': 2},
    r"\bprint_float\b": {'bin/main.ml': 2},
    r"\bprint_char\b": {'bin/main.ml': 2},
    r"\bprint_newline\b": {'bin/main.ml': 2},
    r"\bprerr_newline\b": {'bin/main.ml': 2},
    r"\bread_line\b": {'bin/main.ml': 8},
    r"\bread_int\b": {'bin/main.ml': 2},
    r"\bread_float\b": {'bin/main.ml': 2},
    r"\bflush\b": {'bin/dce.ml': 30, 'bin/main.ml': 44, 'bin/spawn_plan.ml': 1},
    r"\bflush_all\b": {'bin/main.ml': 6},
    r"\binput_line\b": {'bin/dce.ml': 1, 'bin/main.ml': 14},
    r"\binput_char\b": {'bin/main.ml': 3},
    r"\binput_byte\b": {'bin/main.ml': 6},
    r"\binput_binary_int\b": {'bin/main.ml': 2},
    r"\boutput_string\b": {'bin/dce.ml': 7, 'bin/main.ml': 25},
    r"\boutput_bytes\b": {'bin/dce.ml': 2, 'bin/main.ml': 6},
    r"\boutput_char\b": {'bin/dce.ml': 1, 'bin/main.ml': 21},
    r"\boutput_byte\b": {'bin/main.ml': 3},
    r"\boutput_binary_int\b": {'bin/main.ml': 3},
    r"\bseek_in\b": {'bin/dce.ml': 3, 'bin/main.ml': 5},
    r"\bseek_out\b": {'bin/main.ml': 5},
    r"\bpos_in\b": {'bin/dce.ml': 1, 'bin/main.ml': 5},
    r"\bpos_out\b": {'bin/main.ml': 6},
    r"\bin_channel_length\b": {'bin/main.ml': 6},
    r"\bout_channel_length\b": {'bin/main.ml': 3},
    r"\bset_binary_mode_in\b": {'bin/main.ml': 3},
    r"\bset_binary_mode_out\b": {'bin/main.ml': 3},
    r"\breally_input\b": {'bin/dce.ml': 1, 'bin/main.ml': 5},
    r"\breally_input_string\b": {'bin/dce.ml': 3, 'bin/main.ml': 7},
    r"\bIn_channel\b": {'bin/main.ml': 3},
    r"\bOut_channel\b": {'bin/main.ml': 4},
    r"\bprint_bytes\b": {'bin/main.ml': 2},
    r"\bprerr_char\b": {'bin/main.ml': 2},
    r"\bprerr_bytes\b": {'bin/main.ml': 2},
    r"\bprerr_int\b": {'bin/main.ml': 2},
    r"\bprerr_float\b": {'bin/main.ml': 2},
    r"\boutput_substring\b": {'bin/main.ml': 5},
    r"\binput_value\b": {'bin/main.ml': 11},
    r"\boutput_value\b": {'bin/main.ml': 8},
    r"sa_io_write_all\b": {'bin/main.ml': 84},
    r"sa_ioctl\b": {'bin/main.ml': 2},
    r"sa_ioctl_buf\b": {'bin/main.ml': 1},
    r"sa_ioctl_arg\b": {'bin/main.ml': 1},
}
ZERO = [r"\binput_all\b", r"\bopen_in_text\b",
        r"\bopen_out_text\b", r"\bout_channel\b"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 740", len(tracked) >= 740,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no unused IO entry points in bin", not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_io_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_io_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
