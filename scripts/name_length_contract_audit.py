#!/usr/bin/env python3
"""Audit: the extern name-length census.

A host implementer registering the 150 @extern exits
(sunny's JS host, xiaohuoche's WASM host) sizes its
registration table, name buffer or fixed-width slot
from the names themselves. The lengths are:

- 6 to 37 bytes, 2,407 bytes in total. The shortest
  is sa_md5 at 6; the longest is
  sa_std_net_tcp_stream_set_nonblocking at 37, five
  bytes clear of the next tier (three names at 32).
  A 32-byte slot, the natural guess, truncates
  exactly that one exit.
- The bulk is short: 49 names are at most 12 bytes
  and the mode is 12 (19 names). Only 5 names reach
  30 bytes, and all 5 are in the std layer, whose
  names average 23.4 bytes against 12.1 for math and
  12.8 for pty. Long names are a std-layer property,
  not spread over the surface.
- The distribution has holes: no name is 27, 29, 31
  or 33-36 bytes. Length alone therefore separates
  the 37-byte outlier from everything else, and a
  host dispatching or bucketing by length must not
  assume the range is dense.
- Segment count (underscore parts, sa included)
  runs 2 to 7: 18 names have 2, 57 have 3, 41 have
  4, 25 have 5, 7 have 6 and 2 have 7. Length and
  segment count move together only loosely, since
  token widths vary (md5, x25519, nonblocking).

This audit pins the length distribution, the total,
the extremes, the std long tail and the holes so a
new exit longer than 37, or filling a hole, is a
visible decision for every host's buffer sizing.

Pinned, 2026-12-30:
- exactly 150 extern declarations, name lengths
  6..37, total 2,407 bytes, 49 at most 12 bytes,
  5 at least 30 bytes all in the std layer;
- length distribution 6:1 7:3 8:7 9:3 10:3 11:13
  12:19 13:13 14:9 15:10 16:8 17:9 18:7 19:7 20:5
  21:5 22:9 23:6 24:1 25:1 26:5 28:1 30:1 32:3
  37:1, holes at 27, 29, 31, 33-36;
- shortest sa_md5 (6), longest
  sa_std_net_tcp_stream_set_nonblocking (37);
- segment counts 2:18 3:57 4:41 5:25 6:7 7:2;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/name_length_contract_audit.py
"""

import collections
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

decls = re.findall(
    r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\)\s*->\s*([a-z0-9]+)",
    main_ml, re.M)
check("150 extern declarations", len(decls) == 150, str(len(decls)))

names = [n for n, p, r in decls]
lens = [len(n) for n in names]

check("name lengths 6..37, total 2407 bytes",
      min(lens) == 6 and max(lens) == 37 and sum(lens) == 2407,
      "%d..%d total %d" % (min(lens), max(lens), sum(lens)))
check("49 names at most 12 bytes, 5 at least 30",
      sum(1 for l in lens if l <= 12) == 49
      and sum(1 for l in lens if l >= 30) == 5,
      str(sorted(collections.Counter(lens).items())))

dist = collections.Counter(lens)
check("length distribution pinned",
      dict(dist) == {6: 1, 7: 3, 8: 7, 9: 3, 10: 3, 11: 13,
                     12: 19, 13: 13, 14: 9, 15: 10, 16: 8,
                     17: 9, 18: 7, 19: 7, 20: 5, 21: 5, 22: 9,
                     23: 6, 24: 1, 25: 1, 26: 5, 28: 1, 30: 1,
                     32: 3, 37: 1},
      str(sorted(dist.items())))
check("length holes at 27, 29, 31, 33-36",
      all(dist[h] == 0 for h in (27, 29, 31, 33, 34, 35, 36)),
      str([h for h in range(6, 38) if dist[h] == 0]))

check("shortest sa_md5, longest set_nonblocking 37",
      min(names, key=len) == "sa_md5"
      and max(names, key=len)
      == "sa_std_net_tcp_stream_set_nonblocking",
      "%s / %s" % (min(names, key=len), max(names, key=len)))
check("all 5 names >=30 bytes are std layer",
      all(n.startswith("sa_std_") for n in names if len(n) >= 30),
      str([n for n in names if len(n) >= 30]))

segs = collections.Counter(len(n.split("_")) for n in names)
check("segment counts 2:18 3:57 4:41 5:25 6:7 7:2",
      dict(segs) == {2: 18, 3: 57, 4: 41, 5: 25, 6: 7, 7: 2},
      str(sorted(segs.items())))

check("README index lists name length audit",
      "scripts/name_length_contract_audit.py" in readme)
check("ci.yml runs name length audit",
      "python3 scripts/name_length_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
