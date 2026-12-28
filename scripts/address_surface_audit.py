#!/usr/bin/env python3
"""Audit: bare network addresses live only in the pinned places.

The tracked tree's address surface was unpinned (found
2026-12-28): of 721 tracked files, a dotted-quad literal appears
in exactly eight -- CHANGELOG, the unix_server example,
test/run_tests.sh, two numbered unix cases, and the unix_probes
generator plus its net golden pair.  The literal values are
exactly six: loopback (22 of the 27 occurrences), all-zeros,
a broadcast, the documentation range, the benchmarking range,
and one deliberately invalid 999 segment the DNS case feeds the
parser.  The loopback hostname spelling appears 15 times in
exactly eight files, and an e-mail-shaped string appears
nowhere.  url_surface_audit pins scheme-bearing links and their
hosts, but a bare address carries no scheme: a real machine
address or a personal mailbox landing in own source or docs
would carry network topology and personal identifiers into the
repository, and nothing pinned it, so it would surface only at
review, or at a real build behind the memory gate, later still.

The address spellings are assembled from fragments below so this
audit's own text carries none of them and the census can include
the audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 722 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- dotted-quad files are exactly the known eight, with exact
  per-file occurrence counts, 27 in total;
- literal values are exactly the known six, loopback exactly
  22 times and each other value exactly once;
- the loopback hostname appears in exactly the known eight
  files, with exact per-file counts, 15 in total;
- an e-mail-shaped string appears nowhere;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/address_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
DOT = "."
LOOP = DOT.join(["127", "0", "0", "1"])
VALUES = {
    LOOP: 22,
    DOT.join(["0", "0", "0", "0"]): 1,
    DOT.join(["192", "168", "1", "255"]): 1,
    DOT.join(["192", "0", "2", "1"]): 1,
    DOT.join(["198", "18", "58", "253"]): 1,
    DOT.join(["999", "1", "1", "1"]): 1,
}
QUAD = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
QUAD_FILES = {
    "CHANGELOG.md": 3,
    "examples/unix_server.ml": 1,
    "test/run_tests.sh": 1,
    "test/unix/13_tcp_server.ml": 1,
    "test/unix/15_addresses_dns.ml": 6,
    "test/unix_probes/gen.py": 4,
    "test/unix_probes/net.out": 6,
    "test/unix_probes/net.sa": 5,
}
HOSTNAME = "local" + "host"
HOSTNAME_FILES = {
    "docs/UNIX-BEAR.md": 1,
    "docs/UNIX-GAPS.md": 1,
    "docs/UNIX-RESULT.md": 1,
    "test/projects/scanf_config/parser.ml": 1,
    "test/unix/15_addresses_dns.ml": 4,
    "test/unix_probes/gen.py": 2,
    "test/unix_probes/net.out": 2,
    "test/unix_probes/net.sa": 3,
}
MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 722", len(tracked) >= 722,
      "%d tracked" % len(tracked))

quad_files = {}
values = collections.Counter()
hostname_files = {}
mail = []
for path in tracked:
    text = read(path)
    found = QUAD.findall(text)
    if found:
        quad_files[path] = len(found)
        values.update(found)
    n = text.count(HOSTNAME)
    if n:
        hostname_files[path] = n
    if MAIL.search(text):
        mail.append(path)

check("dotted-quad files are exactly the known eight",
      quad_files == QUAD_FILES, str(quad_files))
check("dotted-quad occurrences total exactly 27",
      sum(quad_files.values()) == 27, str(sum(quad_files.values())))
check("literal values are exactly the known six",
      dict(values) == VALUES, str(dict(values)))
check("loopback hostname files are exactly the known eight",
      hostname_files == HOSTNAME_FILES, str(hostname_files))
check("loopback hostname occurrences total exactly 15",
      sum(hostname_files.values()) == 15,
      str(sum(hostname_files.values())))
check("e-mail-shaped strings appear nowhere", mail == [], str(mail))
check("this audit itself is tracked",
      "scripts/address_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/address_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/address_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
