#!/usr/bin/env python3
"""Audit: the frontend's own Printexc surface stays known.

format_surface_audit pins the Printexc. total plus
to_string/record_backtrace/raw_backtrace and the zero
get_backtrace/print_backtrace/register_printer/
set_uncaught_exception_handler spellings, and
exception_surface_audit pins the raising/exit surface;
neither pinned the rest of the Printexc face (found
2026-12-29).  Bare Printexc is dce 6, main 27: the
frontend's own profiling callstack capture, the
vendored-unit dependency rows (Printexc whole from
official source, Fun pulling it in), the uncaught
handler wiring comments, and the probe string.  The
entry set adds exn_slot_id and get_raw_backtrace_slot
(main only, the slot-identity and empty-trace refusal
seams) and get_callstack/raw_backtrace_to_string in
both files.  The backtrace external seam is exactly
nine caml_* names, one spelling each, all in main:
caml_get_exception_raw_backtrace,
caml_get_current_callstack, caml_convert_raw_backtrace,
caml_raw_backtrace_slot, caml_convert_raw_backtrace_slot,
caml_raw_backtrace_next_slot, caml_record_backtrace,
caml_backtrace_status, caml_ml_debug_info_status,
plus %raise_with_backtrace once.  This compiler records
no call stack at a raise, so the seam answers empty
traces and a false status rather than inventing frames;
one new caml_*backtrace* name, or a Printexc entry the
frontend starts calling, widens what every backend
(asm, C, WASM, JS) must supply and would surface only
at integration.  Printexc.print, backtrace_slots,
raw_backtrace_length, default_uncaught_exception_handler
and open Printexc are zero, and there is no
ocaml_printexc_*/sa_printexc_*/sa_backtrace_* second
namespace.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Printexc and Printexc.<entry> counts exactly as
  censused, per file;
- quoted "Printexc" unit-name spellings exactly five,
  all in main;
- the nine-name caml backtrace seam and
  %raise_with_backtrace exactly as censused;
- open Printexc, Printexc.print/backtrace_slots/
  raw_backtrace_length/default_uncaught_exception_handler
  and ocaml_printexc_*/sa_printexc_*/sa_backtrace_*
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_printexc_surface_audit.py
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

BARE = {'bin/dce.ml': 6, 'bin/main.ml': 27}
ENTRY = {'bin/dce.ml': {'get_callstack': 1, 'raw_backtrace': 1,
                        'raw_backtrace_to_string': 1,
                        'record_backtrace': 1, 'to_string': 2},
         'bin/main.ml': {'exn_slot_id': 2, 'get_callstack': 1,
                         'get_raw_backtrace_slot': 1,
                         'raw_backtrace': 1,
                         'raw_backtrace_to_string': 1,
                         'record_backtrace': 1, 'to_string': 3}}
SEAM = {'caml_backtrace_status': 1,
        'caml_convert_raw_backtrace': 1,
        'caml_convert_raw_backtrace_slot': 1,
        'caml_get_current_callstack': 1,
        'caml_get_exception_raw_backtrace': 1,
        'caml_ml_debug_info_status': 1,
        'caml_raw_backtrace_next_slot': 1,
        'caml_raw_backtrace_slot': 1,
        'caml_record_backtrace': 1}
ZERO = [
    r"open Printexc\b", r"Printexc\.print\b",
    r"Printexc\.backtrace_slots\b",
    r"Printexc\.raw_backtrace_length\b",
    r"Printexc\.default_uncaught_exception_handler\b",
    r"Printexc\.use_printers\b",
    r"\bocaml_printexc_\w*", r"\bsa_printexc_\w*",
    r"\bsa_backtrace_\w*",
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
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bPrintexc\b", texts[p])) for p in bin_ml}
bare = {p: n for p, n in bare.items() if n}
check("bare Printexc counts exactly as censused",
      bare == BARE, str(bare))
entry = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\bPrintexc\.([a-z_][a-zA-Z0-9_]*)",
                   texts[p])).items()))
    if c:
        entry[p] = c
check("Printexc.<entry> counts exactly as censused",
      entry == ENTRY, str(entry))
quoted = {p: texts[p].count('"Printexc"') for p in bin_ml}
quoted = {p: n for p, n in quoted.items() if n}
check("quoted Printexc unit name exactly five in main",
      quoted == {'bin/main.ml': 5}, str(quoted))
seam = collections.Counter()
for p in bin_ml:
    for name in re.findall(r"\b(caml_[a-z0-9_]+)\b", texts[p]):
        if ("backtrace" in name or "callstack" in name
                or "debug_info" in name):
            seam[name] += 1
check("caml backtrace seam exactly the known nine",
      dict(sorted(seam.items())) == SEAM, str(dict(seam)))
raise_bt = sum(len(re.findall(r"%raise_with_backtrace\b", texts[p]))
               for p in bin_ml)
check("%raise_with_backtrace exactly once", raise_bt == 1,
      str(raise_bt))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no print/slots/second-namespace spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_printexc_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_printexc_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
