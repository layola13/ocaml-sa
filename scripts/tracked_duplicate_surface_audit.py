#!/usr/bin/env python3
"""Audit: tracked content is unique except three empty case specs.

The tracked tree's duplicate surface was unpinned (found
2026-12-28): 701 tracked files hold 699 unique blobs, and the one
duplicate group is three io case specs -- 22_binary_int_boundary,
33_command_shell_stderr and 48_sprintf_zero -- each exactly the
3-byte empty object "{}\\n", an intentional no-options spec beside
its same-stem case. tracked_size pins bulk and extension classes,
tracked_path pins path spelling, tracked_text and tracked_line pin
contents line by line, but none pins identity: a source file copied
whole under a second name, a vendored file silently becoming a copy
of an own file (or the reverse), or a fourth empty spec landing
unreviewed would each surface only in review, or never -- the copy
just drifts from its original from then on.

Pinned, 2026-12-28:
- tracked census at least the current 701, unique blobs at least
  the current 699 (index blob ids, so an untracked scratch copy
  cannot pad or trip either count);
- exactly one duplicate group, of exactly the three known empty
  io specs, each 3 bytes and exactly "{}\\n" on disk, each beside
  a tracked same-stem .ml case;
- no duplicate group holds a source, doc or fixture file: every
  duplicate member is a .json under test/io/;
- duplicated bytes beyond the first copy stay within 64 bytes
  (currently 6), so bulk cannot hide in copies;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_duplicate_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
KNOWN = ["test/io/22_binary_int_boundary.json",
         "test/io/33_command_shell_stderr.json",
         "test/io/48_sprintf_zero.json"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


out = subprocess.check_output(
    ["git", "ls-files", "-s"], cwd=ROOT, text=True)
groups = collections.defaultdict(list)
tracked = []
for line in out.splitlines():
    meta, path = line.split("\t", 1)
    _mode, sha, _stage = meta.split()
    groups[sha].append(path)
    tracked.append(path)
dups = [sorted(v) for v in groups.values() if len(v) > 1]

check("tracked census at least 701", len(tracked) >= 701,
      "%d tracked" % len(tracked))
check("unique blobs at least 699", len(groups) >= 699,
      "%d unique" % len(groups))
check("exactly one duplicate group", len(dups) == 1,
      "%d groups: %s" % (len(dups), dups[:3]))
check("duplicate group is exactly the three empty io specs",
      dups == [sorted(KNOWN)], str(dups))
check("each known spec is exactly the 3-byte empty object",
      all(open(os.path.join(ROOT, p), "rb").read() == b"{}\n"
          for p in KNOWN))
check("each known spec sits beside a tracked same-stem .ml",
      all(p[:-len(".json")] + ".ml" in tracked for p in KNOWN))
check("every duplicate member is a .json under test/io/",
      all(p.startswith("test/io/") and p.endswith(".json")
          for group in dups for p in group))
wasted = sum((len(group) - 1)
             * os.path.getsize(os.path.join(ROOT, group[0]))
             for group in dups)
check("duplicated bytes beyond first copy within 64",
      wasted <= 64, "%d bytes" % wasted)
check("no duplicate group larger than three",
      all(len(group) <= 3 for group in dups))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_duplicate_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_duplicate_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
