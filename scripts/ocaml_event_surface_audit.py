#!/usr/bin/env python3
"""Audit: the frontend's own Event surface stays known.

The thread audit pins bare Event 7 in main and the
choose/sync/new_channel spellings once each, plus a
zero list for send/receive/wrap/guard/poll/always.
The rest of the Event module surface was unpinned
(found 2026-12-29).  Census: bare Event is main 7,
dce and spawn_plan zero; the 7 are exactly the quoted
unit name three times (the dependency table "Event"
with no dependencies, the stdlib unit list, and the
thread-family module match), the dotted spellings
three times (Event.choose once inside a stock
invalid_arg message string, Event.sync once inside a
failwith message string, and the quoted
"Event.new_channel" dispatch name once), and a
comment residual of one, with no plain code call:
the frontend never syncs on an event itself, it only
names the unit and reproduces stock error text.
open Event, the mangled prefix and Stdlib.Event are
zero, as are the channel/event/select/wrap_abort
entry spellings the thread audit's zero list does
not name: rendezvous stays inside the vendored
module and the sa_thr_event_* primitives the thread
audit already pins.  There is a vendored
stdlib/event.ml (22 lines; the rendezvous core lives
in the runtime unit, this file is its external
face).  The lowercase event seam is main 2 (both
comments, epoll records and fd masks), dce and
spawn_plan zero.  Tracked paths carrying event as a
whole token are exactly stdlib/event.ml and
test/threads/14_event.ml (this audit aside), and
exactly 3 tracked non-bin .ml files name Event, 62
mentions in all (14_event 52, threads_smoke/smoke2
9, stdlib/event.ml itself 1 in its header comment).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Event exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly choose/sync/
  new_channel once each in main, the new_channel
  quoted;
- open/mangled/Stdlib.Event and the unused dotted
  entries appear nowhere in bin;
- vendored stdlib/event.ml present;
- lowercase event seam exactly as censused;
- tracked event-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Event exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_event_surface_audit.py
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
NON_BIN_EVENT = {'stdlib/event.ml': 1,
 'test/threads/14_event.ml': 52,
 'test/threads_smoke/smoke2.ml': 9}
ZERO = [
    r"\bEvent__", r"\bStdlib\.Event\b",
    r"\bEvent\.channel\b",
    r"\bEvent\.event\b",
    r"\bEvent\.select\b",
    r"\bEvent\.wrap_abort\b",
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
bare = {p: len(re.findall(r"\bEvent\b", texts[p]))
        for p in bin_ml}
check("bare Event exactly dce 0, main 7, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 7,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Event"') for p in bin_ml}
check("quoted Event exactly main 3",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 3,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bEvent\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 1",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Event\b", texts[p]))
         for p in bin_ml}
check("open Event exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bEvent\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Event entries exactly choose/sync/new_channel 1 in main",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"choose": 1, "sync": 1,
                                  "new_channel": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
dispatch = {p: texts[p].count('"Event.new_channel"')
            for p in bin_ml}
check("quoted Event.new_channel exactly main 1",
      dispatch == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(dispatch))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Event/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/event.ml present",
      "stdlib/event.ml" in tracked)
lower = {p: len(re.findall(r"\bevent\b", texts[p]))
         for p in bin_ml}
check("lowercase event exactly dce 0, main 2, spawn_plan 0",
      lower == {"bin/dce.ml": 0, "bin/main.ml": 2,
                "bin/spawn_plan.ml": 0}, str(lower))
event_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])event(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_event_surface_audit.py")
check("tracked event-token paths exactly as censused",
      event_paths == ["stdlib/event.ml",
                      "test/threads/14_event.ml"],
      str(event_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bEvent\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Event mentions exactly as censused",
      non_bin == NON_BIN_EVENT, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_event_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_event_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
