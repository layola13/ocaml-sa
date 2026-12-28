#!/usr/bin/env python3
"""Audit: the tracked SA source surface keeps its shape.

Twelve tracked .sa files (found 2026-12-28): the hand-written
examples/smoke.sa and eleven generated probes under
test/unix_probes. fixture_pair pins the sa/out pairing and the
generator/run lists, but the SA content shape itself was
unpinned. All eleven probes share one scaffold -- first line
exactly a probe-plus-stem comment, eight function definitions
(p_i64/p_nl/p_hex/p_buf/strlen/fill/burn/main) -- while smoke
carries three (print_i64/fib/main). Every file has exactly one
main and it is the last definition. Function spans: fs.sa's
main runs 2006 lines, already past sci's deliberate 2000-line
warning (the 5000 error line is untouched), and the next
largest is net.sa's main at 803. Nothing pinned any of this,
so a probe growing past the warning line, a scaffold drift, or
a thirteenth .sa would surface only at the next real compile
-- later still under the memory gate.

Pinned, 2026-12-28:
- the tracked .sa set is exactly smoke plus the eleven probes;
- each probe's first line is exactly its probe-plus-stem
  comment; smoke's first line names it hand-written;
- probes share the eight-definition scaffold in order; smoke
  is print_i64/fib/main; every file has exactly one main, last;
- every function span is under sci's 5000 error line, and the
  set of spans past the 2000 warning line is exactly fs main;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/sa_source_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
PROBES = ["exec1", "exec2", "exec3", "fs", "misc", "net", "pgrp",
          "pipeproc", "pty", "sigpipe", "spawn2"]
KNOWN = ["examples/smoke.sa"] + \
    ["test/unix_probes/%s.sa" % s for s in PROBES]
SCAFFOLD = ["p_i64", "p_nl", "p_hex", "p_buf", "strlen", "fill",
            "burn", "main"]
DEF = re.compile(r"^@(\w+)\(")


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
sa = sorted(p for p in tracked if p.endswith(".sa"))
check("tracked .sa set is exactly smoke plus eleven probes",
      sa == sorted(KNOWN), str(sa))

bodies = {rel: read(rel).splitlines() for rel in KNOWN}
for stem in PROBES:
    rel = "test/unix_probes/%s.sa" % stem
    check("%s first line is its probe header" % rel,
          bodies[rel][0] == "// probe %s" % stem, bodies[rel][0])
check("smoke first line names it hand-written",
      bodies["examples/smoke.sa"][0].startswith(
          "// hand-written SA smoke"),
      bodies["examples/smoke.sa"][0])

defs = {}
spans = {}
for rel in KNOWN:
    lines = bodies[rel]
    found = [(i, DEF.match(l).group(1)) for i, l in enumerate(lines)
             if DEF.match(l)]
    defs[rel] = [name for _, name in found]
    tops = [i for i, l in enumerate(lines) if l.startswith("@")]
    spans[rel] = [(min([t for t in tops if t > i],
                        default=len(lines)) - i, name)
                  for i, name in found]

for stem in PROBES:
    rel = "test/unix_probes/%s.sa" % stem
    check("%s carries the eight-definition scaffold" % rel,
          defs[rel] == SCAFFOLD, str(defs[rel]))
check("smoke is print_i64/fib/main",
      defs["examples/smoke.sa"] == ["print_i64", "fib", "main"],
      str(defs["examples/smoke.sa"]))
check("every .sa has exactly one main, last",
      all(d.count("main") == 1 and d[-1] == "main"
          for d in defs.values()),
      str({r: d for r, d in defs.items()
           if d.count("main") != 1 or d[-1] != "main"}))

over_error = [(rel, name, n) for rel in KNOWN
              for n, name in spans[rel] if n >= 5000]
check("every function span is under the 5000 error line",
      not over_error, str(over_error))
over_warn = [(rel, name, n) for rel in KNOWN
             for n, name in spans[rel] if n > 2000]
check("spans past the 2000 warning line are exactly fs main",
      [(r, nm) for r, nm, _ in over_warn] ==
      [("test/unix_probes/fs.sa", "main")], str(over_warn))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/sa_source_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/sa_source_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
