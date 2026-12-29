#!/usr/bin/env python3
"""Audit: the frontend's own Gc surface stays known.

gc_claim_audit pins the README claim (generational plus
incremental, usable Gc.get/set, stock smoothing internals
refused) and gc_runtime_knob_claim_audit pins the thirteen
OCAML_SA_GC_* knobs; neither pinned the frontend's own Gc
spellings (found 2026-12-29).  The frontend itself calls
Gc.allocated_bytes/quick_stat in dce and quick_stat/get/set/
compact in main for pacing and timing, reads stat fields
(minor_words, major_collections, heap_words and friends)
off quick_stat, and mentions finalise/major_slice/
print_stat only in comments, probe strings and the section
banner.  spawn_plan has no Gc spelling at all.  The user
surface is the eleven ("Gc", name) primitive rows in main
(allocated_bytes, counters, create_alarm, delete_alarm,
finalise_release, get, major_slice, minor, minor_words,
print_stat, set); Gc.finalise itself appears only as a
loud-refusal string and a comment, never a call, and
full_major, major, Memprof, eventlog and the
get_bucket/get_credit/get_minor_free smoothing
internals have no Gc. spelling in bin, so nothing
quietly promises them.  The runtime
seam is 79 ocaml_gc_* names (650 spellings, dce 23 of
them) plus ocaml_sa_gc_stat_word/ocaml_sa_gc_finalise
(main 2 each); bare sa_gc_*/caml_gc_* are zero, so every backend
(asm, C, WASM, JS) supplies exactly this seam and no
second GC namespace.  One new Gc entry in bin, or one new
ocaml_gc_* name, widens what all four backends must
supply and would surface only at integration.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Gc and Gc.<entry> counts exactly as censused,
  per file;
- the ("Gc", name) primitive rows are exactly the known
  eleven;
- ocaml_gc_* names and counts exactly as censused (all
  bin, and the dce subset), ocaml_sa_gc_* exactly the
  known two;
- open Gc, Memprof, Gc.finalise_last/full_major/major/
  eventlog/counters/get_bucket/get_credit/get_minor_free
  and sa_gc_*/caml_gc_* spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_gc_surface_audit.py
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

BARE_GC = {'bin/dce.ml': 9, 'bin/main.ml': 85}
GC_ENTRY = {'bin/dce.ml': {'allocated_bytes': 3, 'major_collections': 2, 'quick_stat': 2},
 'bin/main.ml': {'compact': 1,
                 'finalise': 2,
                 'get': 7,
                 'heap_words': 3,
                 'major_collections': 4,
                 'major_slice': 1,
                 'major_words': 2,
                 'minor': 2,
                 'minor_collections': 2,
                 'minor_heap_size': 1,
                 'minor_words': 2,
                 'print_stat': 1,
                 'promoted_words': 2,
                 'quick_stat': 8,
                 'set': 10,
                 'space_overhead': 5,
                 'stat': 3,
                 'top_heap_words': 2}}
GC_ROWS = ['allocated_bytes',
 'counters',
 'create_alarm',
 'delete_alarm',
 'finalise_release',
 'get',
 'major_slice',
 'minor',
 'minor_words',
 'print_stat',
 'set']
OCAML_GC_ALL = {'ocaml_gc_alarm_create': 3,
 'ocaml_gc_alarm_delete': 3,
 'ocaml_gc_allowance': 3,
 'ocaml_gc_apply_control': 4,
 'ocaml_gc_bit': 7,
 'ocaml_gc_bit_set': 4,
 'ocaml_gc_collect': 4,
 'ocaml_gc_collect_now': 3,
 'ocaml_gc_compact': 3,
 'ocaml_gc_compact_target': 3,
 'ocaml_gc_control_word': 6,
 'ocaml_gc_copy_range': 14,
 'ocaml_gc_copy_slot': 18,
 'ocaml_gc_cycle_end': 3,
 'ocaml_gc_cycle_start': 7,
 'ocaml_gc_drain': 6,
 'ocaml_gc_env': 15,
 'ocaml_gc_ephe_clean': 2,
 'ocaml_gc_ephe_dirty': 4,
 'ocaml_gc_ephe_fixpoint': 3,
 'ocaml_gc_fatal': 12,
 'ocaml_gc_fatal_num': 15,
 'ocaml_gc_fin_scan': 3,
 'ocaml_gc_finalise_register': 4,
 'ocaml_gc_finish_cycle': 5,
 'ocaml_gc_grow': 6,
 'ocaml_gc_init': 2,
 'ocaml_gc_is_nursery_obj': 4,
 'ocaml_gc_is_obj': 8,
 'ocaml_gc_is_obj_any': 3,
 'ocaml_gc_key_state': 4,
 'ocaml_gc_major_collect': 4,
 'ocaml_gc_major_now': 4,
 'ocaml_gc_major_slice_now': 4,
 'ocaml_gc_mark_bounce': 3,
 'ocaml_gc_mark_marshal': 2,
 'ocaml_gc_mark_nursery': 3,
 'ocaml_gc_mark_range': 14,
 'ocaml_gc_mark_registry': 3,
 'ocaml_gc_mark_roots': 3,
 'ocaml_gc_mark_value': 18,
 'ocaml_gc_minor': 13,
 'ocaml_gc_minor_bounce': 4,
 'ocaml_gc_minor_drain': 5,
 'ocaml_gc_minor_ephe': 2,
 'ocaml_gc_minor_key_state': 4,
 'ocaml_gc_minor_marshal': 3,
 'ocaml_gc_minor_now': 4,
 'ocaml_gc_minor_registry': 3,
 'ocaml_gc_minor_scan_block': 3,
 'ocaml_gc_minor_scan_major': 3,
 'ocaml_gc_minor_threads': 3,
 'ocaml_gc_mmap': 52,
 'ocaml_gc_oom': 3,
 'ocaml_gc_pace': 3,
 'ocaml_gc_pressure': 2,
 'ocaml_gc_push_free': 4,
 'ocaml_gc_queue': 5,
 'ocaml_gc_queue_alarms': 2,
 'ocaml_gc_raise_builtin': 3,
 'ocaml_gc_remember_block': 15,
 'ocaml_gc_remember_block0': 6,
 'ocaml_gc_remember_range': 10,
 'ocaml_gc_return_span': 7,
 'ocaml_gc_run_pending': 10,
 'ocaml_gc_scan': 3,
 'ocaml_gc_set_minor': 3,
 'ocaml_gc_shadow_push': 55,
 'ocaml_gc_shadow_push_st': 19,
 'ocaml_gc_shadow_restore': 64,
 'ocaml_gc_shadow_top': 4,
 'ocaml_gc_slice': 6,
 'ocaml_gc_stat_walk': 3,
 'ocaml_gc_stat_word': 9,
 'ocaml_gc_state': 59,
 'ocaml_gc_sweep_finish': 2,
 'ocaml_gc_sweep_init': 2,
 'ocaml_gc_sweep_slice': 2,
 'ocaml_gc_try': 11}
OCAML_GC_DCE = {'ocaml_gc_mark_bounce': 1,
 'ocaml_gc_minor_bounce': 1,
 'ocaml_gc_remember_block': 3,
 'ocaml_gc_remember_range': 1,
 'ocaml_gc_shadow_push': 6,
 'ocaml_gc_shadow_push_st': 11}

ZERO = [
    r"open Gc\b", r"\bMemprof\b", r"Gc\.finalise_last\b",
    r"Gc\.full_major\b", r"Gc\.major\b", r"Gc\.eventlog\b",
    r"Gc\.counters\b", r"Gc\.get_bucket\b",
    r"Gc\.get_credit\b", r"Gc\.get_minor_free\b",
    r"Gc\.set_bucket\b", r"Gc\.create_alarm\b",
    r"Gc\.delete_alarm\b", r"Gc\.finalise_release\b",
    r"\bsa_gc_\w*", r"\bcaml_gc_\w*",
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
bare = {p: len(re.findall(r"\bGc\b", texts[p])) for p in bin_ml}
bare = {p: n for p, n in bare.items() if n}
check("bare Gc counts exactly as censused",
      bare == BARE_GC, str(bare))
entry = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\bGc\.([a-z_][a-zA-Z0-9_]*)",
                   texts[p])).items()))
    if c:
        entry[p] = c
check("Gc.<entry> counts exactly as censused",
      entry == GC_ENTRY, str(entry))
rows = sorted(set(re.findall(
    r'\(\s*"Gc"\s*,\s*"([a-z_]+)"\s*\)', texts["bin/main.ml"])))
check("Gc primitive rows exactly the known eleven",
      rows == GC_ROWS, str(rows))
gc_all = collections.Counter()
for p in bin_ml:
    gc_all.update(re.findall(r"\b(ocaml_gc_[a-z0-9_]+)\b",
                             texts[p]))
check("ocaml_gc_* names and counts exactly as censused",
      dict(sorted(gc_all.items())) == OCAML_GC_ALL,
      "%d names %d spellings" % (len(gc_all), sum(gc_all.values())))
gc_dce = dict(sorted(collections.Counter(re.findall(
    r"\b(ocaml_gc_[a-z0-9_]+)\b", texts["bin/dce.ml"])).items()))
check("dce ocaml_gc_* subset exactly as censused",
      gc_dce == OCAML_GC_DCE, str(gc_dce))
sa_gc = collections.Counter()
for p in bin_ml:
    sa_gc.update(re.findall(r"\b(ocaml_sa_gc_[a-z0-9_]+)\b",
                            texts[p]))
check("ocaml_sa_gc_* exactly the known two",
      dict(sorted(sa_gc.items())) == {
          "ocaml_sa_gc_finalise": 2,
          "ocaml_sa_gc_stat_word": 2}, str(dict(sa_gc)))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no Memprof/full_major/smoothing/second-namespace spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_gc_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_gc_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
