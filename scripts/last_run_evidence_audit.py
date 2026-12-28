#!/usr/bin/env python3
"""Audit: test/last-run.txt is labelled as the history it is.

The file was last written in the 0.1.2 era (e0667d5) and records
174 gate items over a corpus of 87 cases. The corpus on disk has
since grown well past that, yet README described the file as
"the previous gate run's itemised evidence" (found 2026-12-28):
a reader checking whether the current tree passed its gate would
be handed an old ledger that silently omits every newer case.
docs/RESULT.md cites the file throughout as the evidence of its
own era, which stays true, so the file keeps its name; what
changes is the label. README now calls it a 0.1.2-era historical
ledger, states both corpus counts, and says plainly it is not
the latest gate evidence.

Pinned, 2026-12-28:
- the ledger's own summary line agrees with its ok-line count;
- its corpus entries are exactly the pinned historical count,
  so quietly appending or trimming lines goes red;
- README's line for the file carries the historical label and
  the not-latest disclaimer, and never the old claim;
- the two corpus counts README states (ledger vs on disk) match
  reality, so the gap it warns about cannot itself go stale:
  adding a corpus case forces the README number to move.

Run: python3 scripts/last_run_evidence_audit.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


LEDGER_CORPUS = 87
LEDGER_OK = 174

ledger = read("test/last-run.txt")
lines = ledger.splitlines()
ok_lines = [l for l in lines if l.startswith("ok ")]
check("ledger ok lines are the pinned historical %d" % LEDGER_OK,
      len(ok_lines) == LEDGER_OK, "found %d" % len(ok_lines))
check("ledger summary agrees with its ok count",
      lines[-1] == "%d passed; 0 failed" % len(ok_lines),
      "last line: %r" % lines[-1])
corpus_entries = [l for l in ok_lines if re.match(r"ok\s+\d\d_", l)]
check("ledger corpus entries are the pinned historical %d"
      % LEDGER_CORPUS,
      len(corpus_entries) == LEDGER_CORPUS,
      "found %d" % len(corpus_entries))

disk_corpus = len([n for n in os.listdir(os.path.join(ROOT, "test/corpus"))
                   if n.endswith(".ml")])
check("disk corpus has outgrown the ledger (the drift this pins)",
      disk_corpus > LEDGER_CORPUS,
      "disk %d, ledger %d" % (disk_corpus, LEDGER_CORPUS))

readme = read("README.md")
check("README no longer claims the ledger is the previous gate run",
      "上一轮门禁的逐项证据账" not in readme)
m = re.search(r"^- test/last-run\.txt .*$", readme, re.M)
check("README indexes test/last-run.txt", m is not None)
if m:
    line = m.group(0)
    check("README labels it a historical ledger, not latest evidence",
          "历史账" in line and "不是最新" in line, line)
    counts = re.search(r"corpus (\d+) 件；现 corpus (\d+) 件", line)
    check("README states both corpus counts", counts is not None, line)
    if counts:
        check("README ledger corpus count matches the ledger",
              int(counts.group(1)) == LEDGER_CORPUS,
              "README %s, ledger %d" % (counts.group(1), LEDGER_CORPUS))
        check("README disk corpus count matches disk",
              int(counts.group(2)) == disk_corpus,
              "README %s, disk %d" % (counts.group(2), disk_corpus))
    check("README states the ledger item count",
          "%d 项" % LEDGER_OK in line, line)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
