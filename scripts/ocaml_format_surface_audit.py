#!/usr/bin/env python3
"""Audit: the frontend's own formatting/parsing surface stays known.

The OCaml frontend's Printf/Format/Scanf/Arg/Printexc
surface was unpinned (found 2026-12-28): bin holds
exactly three .ml files, and Printf appears dce 39,
main 131, spawn_plan 5 (sprintf/eprintf/bprintf in the
main, ksprintf main 2, printf main 3); Format appears
main 10 (err_formatter 4, stag 2, asprintf and fprintf
1 each, CamlinternalFormat spelling 2); Scanf appears
main 2 (sscanf and a Scan_failure table row, scanf /
bscanf / fscanf zero); Arg appears main 1 (parse);
Printexc appears dce 6, main 11 (to_string,
raw_backtrace, record_backtrace and kin).
Format.printf, Format.sprintf, Scanf.scanf,
Scanf.bscanf, Scanf.fscanf, Arg.usage, Arg.current,
Printexc.get_backtrace, Printexc.print_backtrace and
Printexc.register_printer are all zero.
ocaml_process/env/file/net_time/runtime pin the
external and runtime surfaces, but the formatting and
argument-parsing surface was unpinned: one casual
Scanf reading stdin or a new Format output path
slipped into bin would quietly give the compiler a
new input channel or change its diagnostic surface,
surfacing only at review -- later still behind the
memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 738, bin .ml set exactly the
  known three (index paths, so an untracked scratch
  file cannot pad or trip the counts);
- Printf/Format/Scanf/Arg/Printexc counts exactly as
  censused, per file;
- stdin-scan, Format-to-stdout, Arg usage/current and
  backtrace-print/register spellings appear nowhere
  in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_format_surface_audit.py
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
    r"Printf\.": {"bin/dce.ml": 39, "bin/main.ml": 131,
                  "bin/spawn_plan.ml": 5},
    r"Printf\.sprintf\b": {"bin/dce.ml": 22, "bin/main.ml": 33,
                           "bin/spawn_plan.ml": 5},
    r"Printf\.eprintf\b": {"bin/dce.ml": 13, "bin/main.ml": 50},
    r"Printf\.bprintf\b": {"bin/dce.ml": 3, "bin/main.ml": 37},
    r"Printf\.fprintf\b": {"bin/dce.ml": 1, "bin/main.ml": 6},
    r"Printf\.ksprintf\b": {"bin/main.ml": 2},
    r"Printf\.printf\b": {"bin/main.ml": 3},
    r"Format\.": {"bin/main.ml": 10},
    r"Format\.err_formatter\b": {"bin/main.ml": 4},
    r"Format\.stag\b": {"bin/main.ml": 2},
    r"Format\.asprintf\b": {"bin/main.ml": 1},
    r"Format\.fprintf\b": {"bin/main.ml": 1},
    r"Scanf\.": {"bin/main.ml": 2},
    r"Scanf\.sscanf\b": {"bin/main.ml": 1},
    r"Arg\.": {"bin/main.ml": 1},
    r"Arg\.parse\b": {"bin/main.ml": 1},
    r"Printexc\.": {"bin/dce.ml": 6, "bin/main.ml": 11},
    r"Printexc\.to_string\b": {"bin/dce.ml": 2, "bin/main.ml": 3},
    r"Printexc\.record_backtrace\b": {"bin/dce.ml": 1,
                                      "bin/main.ml": 1},
    r"Printexc\.raw_backtrace\b": {"bin/dce.ml": 1,
                                   "bin/main.ml": 1},
}
ZERO = [
    r"Format\.printf\b", r"Format\.sprintf\b",
    r"Format\.std_formatter\b", r"Format\.flush_str_formatter\b",
    r"Scanf\.scanf\b", r"Scanf\.bscanf\b", r"Scanf\.fscanf\b",
    r"Scanf\.kscanf\b",
    r"Arg\.usage\b", r"Arg\.current\b", r"Arg\.parse_argv\b",
    r"Arg\.parse_expand\b",
    r"Printexc\.get_backtrace\b",
    r"Printexc\.print_backtrace\b",
    r"Printexc\.register_printer\b",
    r"Printexc\.set_uncaught_exception_handler\b",
]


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
check("tracked census at least 738", len(tracked) >= 738,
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
check("no stdin-scan, Format-stdout, Arg usage or backtrace-print in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_format_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_format_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
