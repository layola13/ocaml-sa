#!/usr/bin/env python3
"""Audit: the frontend's own In/Out_channel surface stays known.

Only vendored_deps mentions In_channel/Out_channel
(found 2026-12-29, their Fun dependency rows), and
the file audit pins open/close plus the Unix
descriptor conversions; the channel units
themselves were unpinned.  Census: bare
In_channel 3 and Out_channel 4, all in main
(dce/spawn_plan zero) -- the dependency-table
comment naming both, the quoted dependency rows
"In_channel" -> Bytes and "Out_channel" -> [],
one Out_channel externals comment, and the cmi
preload probes In_channel.stdin and
Out_channel.stdout, the only dotted entries.
The frontend never calls the vendored
stdlib/in_channel.ml or out_channel.ml directly.
open and the mangled prefixes are zero; the
lowercase seam is exactly censused (in_channel
once as a dce record field type, out_channel
nowhere, the rest channel primitives and Event
channel names).  Drift -- a direct
In_channel.input_line call, a dependency row
change, a new channel seam -- would quietly
change channel semantics surfacing only at
review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/dotted In_channel and Out_channel
  exactly as censused, per file;
- open In_channel/Out_channel and mangled
  prefixes appear nowhere in bin;
- lowercase channel seam exactly as censused;
- tracked channel paths exactly the known set
  (this audit aside), vendored units present;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_channel_surface_audit.py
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
SEAM = {
    "bin/dce.ml": {"channel": 7, "descr_of_out_channel": 2,
                   "from_channel": 1, "in_channel": 1,
                   "to_channel": 1},
    "bin/main.ml": {"channel": 64, "channel_length": 3,
                    "channels": 13, "digest_channel": 3,
                    "from_channel": 8, "in_channel_length": 6,
                    "in_channel_of_descr": 1,
                    "marshal_from_channel": 3,
                    "marshal_to_channel": 3, "new_channel": 1,
                    "ocaml_sa_thr_event_new_channel": 1,
                    "out_channel_length": 3, "out_channels": 9,
                    "thr_ev_channel": 1,
                    "thr_event_new_channel": 2, "to_channel": 6},
}
CHANNEL_PATHS = [
    "stdlib/in_channel.ml",
    "stdlib/out_channel.ml",
    "test/io/44_in_out_channel.json",
    "test/io/44_in_out_channel.ml",
    "test/io/45_many_channels.ml",
    "test/io/50_buffer_channel.json",
    "test/io/50_buffer_channel.ml",
    "test/threads/16_channels_concurrent.ml",
    "test/unix/16_channels.ml",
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
for unit, want in (("In_channel", 3), ("Out_channel", 4)):
    bare = {p: len(re.findall(r"\b%s\b" % unit, texts[p]))
            for p in bin_ml}
    check("bare %s exactly main %d" % (unit, want),
          bare == {"bin/dce.ml": 0, "bin/main.ml": want,
                   "bin/spawn_plan.ml": 0}, str(bare))
    quoted = {p: texts[p].count('"%s"' % unit) for p in bin_ml}
    check("quoted %s exactly main 1" % unit,
          quoted == {"bin/dce.ml": 0, "bin/main.ml": 1,
                     "bin/spawn_plan.ml": 0}, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(re.findall(
        r"\b((?:In|Out)_channel\.[A-Za-z_][A-Za-z0-9_']*)",
        texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted entries exactly the stdin/stdout probes",
      dotted == {"bin/main.ml": {"In_channel.stdin": 1,
                                 "Out_channel.stdout": 1}},
      str(dotted))
zero_hits = collections.Counter()
for pattern in (r"\bopen In_channel\b", r"\bopen Out_channel\b",
                r"\bIn_channel__", r"\bOut_channel__"):
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled channel spellings",
      not zero_hits, str(dict(zero_hits)))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "channel" in name)
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase channel seam exactly as censused",
      seam == SEAM, str(seam))
channel_paths = sorted(
    p for p in tracked if "channel" in p.lower()
    and p != "scripts/ocaml_channel_surface_audit.py")
check("tracked channel paths exactly the known set",
      channel_paths == CHANNEL_PATHS, str(channel_paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_channel_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_channel_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
