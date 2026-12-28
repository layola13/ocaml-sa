#!/usr/bin/env python3
"""Audit: the tracked probe .out readings keep their shape.

Eleven tracked .out files, all in test/unix_probes/ (found
2026-12-28). fixture_pair pins the sa/out pairing and generator
lists, tracked_text pins pty.out as the lone CRLF file, but the
readings' content shape was unpinned: 22,352 bytes over 422 lines,
every file carrying exactly one exit= line, the five sectioned
probes (fs/misc/net/pipeproc/spawn2) carrying 28 == headings
between them, and the whole set plainly historical readings rather
than reproducible goldens -- real pids (617xx), a bound port, Dec 18
ls listings, /tmp/unix-probe-* scratch paths. Nothing pinned any
of it, so a truncated reading, a NUL byte from a binary dump, a
twelfth .out landing unreviewed, or someone later diffing these
byte-for-byte as goldens would surface only when the probes next
run against a backend -- late, under the memory gate.

Pinned, 2026-12-28:
- the tracked .out set is exactly the eleven unix_probes readings,
  each beside its same-stem .sa;
- every reading is non-empty, at most 16 KiB, no NUL, decodes as
  UTF-8, and ends with a newline;
- CR appears only in pty.out (the pty line discipline), nowhere
  else;
- every reading carries exactly one exit= line;
- section headings: at least 28 == lines in total, and the five
  sectioned probes each carry at least two;
- the volatile-field census stays visible (pids, bound port,
  Dec 18 listings, scratch paths), so the historical-reading
  caliber cannot quietly turn into a golden claim;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/probe_output_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
KNOWN = [
    "test/unix_probes/exec1.out",
    "test/unix_probes/exec2.out",
    "test/unix_probes/exec3.out",
    "test/unix_probes/fs.out",
    "test/unix_probes/misc.out",
    "test/unix_probes/net.out",
    "test/unix_probes/pgrp.out",
    "test/unix_probes/pipeproc.out",
    "test/unix_probes/pty.out",
    "test/unix_probes/sigpipe.out",
    "test/unix_probes/spawn2.out",
]
SECTIONED = ["fs", "misc", "net", "pipeproc", "spawn2"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_bytes(rel):
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return fh.read()


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
outs = sorted(p for p in tracked if p.endswith(".out"))
check("tracked .out set is exactly the eleven probe readings",
      outs == sorted(KNOWN), str(outs))
check("every .out has its .sa tracked beside it",
      all(p[:-4] + ".sa" in tracked for p in KNOWN),
      str([p for p in KNOWN if p[:-4] + ".sa" not in tracked]))

raw = {rel: read_bytes(rel) for rel in KNOWN}
texts = {}
for rel in KNOWN:
    try:
        texts[rel] = raw[rel].decode("utf-8")
    except UnicodeDecodeError:
        texts[rel] = ""
check("every reading decodes as UTF-8",
      all(texts[rel] for rel in KNOWN),
      str([rel for rel in KNOWN if not texts[rel]]))
check("every reading is non-empty and at most 16 KiB",
      all(0 < len(raw[rel]) <= 16384 for rel in KNOWN),
      str([(rel, len(raw[rel])) for rel in KNOWN
           if not 0 < len(raw[rel]) <= 16384]))
check("total reading bytes at least 22352",
      sum(len(raw[rel]) for rel in KNOWN) >= 22352,
      str(sum(len(raw[rel]) for rel in KNOWN)))
check("no reading carries a NUL byte",
      all(b"\0" not in raw[rel] for rel in KNOWN),
      str([rel for rel in KNOWN if b"\0" in raw[rel]]))
check("every reading ends with a newline",
      all(raw[rel].endswith(b"\n") for rel in KNOWN),
      str([rel for rel in KNOWN if not raw[rel].endswith(b"\n")]))
cr = [rel for rel in KNOWN if b"\r" in raw[rel]]
check("CR appears only in pty.out",
      cr == ["test/unix_probes/pty.out"], str(cr))

bad_exit = [(rel, len(re.findall(r"^exit=", texts[rel], re.M)))
            for rel in KNOWN
            if len(re.findall(r"^exit=", texts[rel], re.M)) != 1]
check("every reading carries exactly one exit= line",
      not bad_exit, str(bad_exit))
headings = {rel: len(re.findall(r"^== ", texts[rel], re.M))
            for rel in KNOWN}
check("section headings at least 28 in total",
      sum(headings.values()) >= 28, str(sum(headings.values())))
thin = [s for s in SECTIONED
        if headings["test/unix_probes/%s.out" % s] < 2]
check("each sectioned probe carries at least two headings",
      not thin, str(thin))

joined = "\n".join(texts[rel] for rel in KNOWN)
for label, pat, floor in (
        ("real pids", r"617\d\d", 13),
        ("bound port", r"port=\d+", 5),
        ("Dec 18 ls listings", r"Dec 18", 66),
        ("scratch paths", r"/tmp/unix-probe-\w+", 5),
        ("errno readings", r"errno=", 139)):
    n = len(re.findall(pat, joined))
    check("volatile census: %s at least %d" % (label, floor),
          n >= floor, str(n))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/probe_output_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/probe_output_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
