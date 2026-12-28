#!/usr/bin/env python3
"""Audit: the tracked .txt files keep their three distinct shapes.

Exactly three tracked .txt files (found 2026-12-28), each a different
kind of fixture: test/io/inputs/utf8.txt (113 bytes, five lines, no
trailing newline -- its last line says so -- 32 non-ASCII characters,
fed to 49_utf8_stdin both as the file variant and, byte for byte, as
the pipe variant's inline utf8 string), test/last-run.txt (14,816
bytes, the 0.1.2-era gate ledger: 174 ok lines closing on
"174 passed; 0 failed", whose age and coverage labelling
last_run_evidence_audit already pins), and
test/reload_pass.golden.txt (13,401 bytes, reload_pass.py's golden:
31 === cases, 26 OK verdicts and 5 FAILURE verdicts, each case closed
by a <<< line). tracked_size pins the .txt count, tracked_text pins
utf8.txt as a no-trailing-newline exception, but no audit pinned the
content shapes: the utf8 input drifting from the json spec's inline
copy, a golden case losing its terminator or its verdict line, or the
ledger's ok count parting from its closing tally would surface only
when run_tests.sh next ran -- which needs a build, behind the memory
gate.

Pinned, 2026-12-28:
- the tracked .txt set is exactly the three known fixtures;
- all three are non-empty UTF-8 with no NUL and no CR; last-run and
  the golden end with a newline, utf8.txt deliberately does not;
- utf8.txt is five lines with at least 30 non-ASCII characters, its
  text equals 49_utf8_stdin.json's pipe-variant utf8 string exactly,
  and that spec's file variant names inputs/utf8.txt;
- the golden has at least 30 cases with unique names, every case
  closed by exactly one <<< line, every case carrying exactly one
  verdict line (OK reload_n=<n> stats=<a,b,c> or FAILURE ...), with
  both verdict kinds present and wide-150 among the cases;
- last-run has no FAIL lines, its ok-line count equals the passed
  count in its closing tally, and that tally reports 0 failed;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/txt_surface_audit.py
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
UTF8 = "test/io/inputs/utf8.txt"
LAST = "test/last-run.txt"
GOLD = "test/reload_pass.golden.txt"
KNOWN = sorted([UTF8, LAST, GOLD])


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
txts = sorted(p for p in tracked if p.endswith(".txt"))
check("tracked .txt set is exactly the three known fixtures",
      txts == KNOWN, str(txts))

raw = {rel: read_bytes(rel) for rel in KNOWN}
texts = {}
for rel in KNOWN:
    try:
        texts[rel] = raw[rel].decode("utf-8")
    except UnicodeDecodeError:
        texts[rel] = ""
check("all three are non-empty UTF-8 with no NUL or CR",
      all(raw[rel] and texts[rel] and b"\0" not in raw[rel]
          and b"\r" not in raw[rel] for rel in KNOWN))
check("last-run and golden end with a newline, utf8.txt does not",
      raw[LAST].endswith(b"\n") and raw[GOLD].endswith(b"\n")
      and not raw[UTF8].endswith(b"\n"))

utf8 = texts[UTF8]
check("utf8.txt is five lines with >=30 non-ASCII characters",
      len(utf8.split("\n")) == 5
      and sum(1 for c in utf8 if ord(c) > 127) >= 30,
      "%d lines, %d non-ascii" % (
          len(utf8.split("\n")),
          sum(1 for c in utf8 if ord(c) > 127)))
spec = json.loads(read("test/io/49_utf8_stdin.json"))
variants = {v.get("name"): v.get("stdin", {})
            for v in spec.get("variants", [])}
check("utf8.txt equals the spec's pipe-variant utf8 string exactly",
      variants.get("pipe", {}).get("utf8") == utf8)
check("the spec's file variant names inputs/utf8.txt",
      variants.get("file", {}).get("file") == "inputs/utf8.txt",
      str(variants.get("file")))

gold = texts[GOLD]
blocks = re.split(r"^=== ", gold, flags=re.M)[1:]
names = [b.splitlines()[0].strip() if b.splitlines() else ""
         for b in blocks]
check("golden has >=30 cases with unique names",
      len(blocks) >= 30 and len(set(names)) == len(names)
      and all(names), "%d cases" % len(blocks))
check("every golden case is closed by exactly one <<< line",
      all(len(re.findall(r"^<<<$", b, flags=re.M)) == 1
          for b in blocks))
verdicts = []
for b in blocks:
    lines = b.splitlines()
    verdicts.append(lines[1] if len(lines) > 1 else "")
ok_re = re.compile(r"^OK reload_n=\d+ stats=\d+,\d+,\d+$")
check("every golden case carries exactly one verdict line",
      all(ok_re.match(v) or v.startswith("FAILURE ")
          for v in verdicts),
      str([v for v in verdicts
           if not (ok_re.match(v) or v.startswith("FAILURE "))][:3]))
check("golden has both OK and FAILURE verdicts, wide-150 present",
      any(ok_re.match(v) for v in verdicts)
      and any(v.startswith("FAILURE ") for v in verdicts)
      and "wide-150" in names)

last = texts[LAST]
ok_count = len(re.findall(r"^ok ", last, flags=re.M))
tally = re.search(r"^(\d+) passed; (\d+) failed$", last, flags=re.M)
check("last-run has no FAIL lines", not re.search(r"^FAIL", last,
                                                  flags=re.M))
check("last-run ok count equals its closing tally, 0 failed",
      tally is not None and int(tally.group(1)) == ok_count
      and int(tally.group(2)) == 0,
      "ok=%d tally=%s" % (ok_count, tally.groups() if tally else None))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/txt_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/txt_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
