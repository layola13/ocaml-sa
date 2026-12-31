#!/usr/bin/env python3
"""Audit: tracked tree stays small and typed (sizes, extensions).

The tracked tree's size/type surface was unpinned (found
2026-12-28): 1084 tracked files totalling about 12.6 MB, the two
largest being test/snapshot/prog.sa.expected (2,146,574) and
bin/main.ml, exactly four files over 256 KiB, exactly
18 extension classes (.py 471, .ml 443, .json 32, .mjs 31,
.md 29, .mli 16, .sa 12, .out 11, .sh 7, .cmi/.cmo 7 each,
extensionless 5, .yml 3, .txt 3, .c/.patch/.expected 2 each,
.html 1), and exactly 15 top-level entries.
tracked_text_surface_audit pins contents and
tracked_path_surface_audit pins path spelling, but neither pins
bulk: a generated artifact or binary blob committed by accident, a
new file type sneaking in, or one file quietly ballooning only
surfaces as a heavy clone -- the same shape as the 2026-12-23
evidence-dump disk-quota incident, one commit earlier.

Pinned, 2026-12-28:
- tracked census at least the current 1084, total within 16 MiB;
- files over 1 MiB are exactly the current two, files over
  256 KiB are exactly the current four, no file over 4 MiB;
- extension classes are exactly the current 18 (extensionless
  counted), each at least its current census floor;
- top-level entries are exactly the current 15;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_size_surface_audit.py
"""
import collections
import os
import subprocess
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
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
sizes = {p: os.path.getsize(os.path.join(ROOT, p)) for p in tracked}
total = sum(sizes.values())

check("tracked census at least 1084 (%d)" % len(tracked),
      len(tracked) >= 1084)
check("tracked total within 16 MiB (%d bytes)" % total,
      total <= 16 * 1024 * 1024)

over_1m = sorted(p for p, s in sizes.items() if s > 1024 * 1024)
check("files over 1 MiB are exactly the current two",
      over_1m == ["bin/main.ml", "test/snapshot/prog.sa.expected"],
      "found %s" % over_1m)
over_256k = sorted(p for p, s in sizes.items() if s > 256 * 1024)
check("files over 256 KiB are exactly the current four",
      over_256k == ["bin/dce.ml", "bin/main.ml",
                    "test/snapshot/prog.dce.sa.expected",
                    "test/snapshot/prog.sa.expected"],
      "found %s" % over_256k)
largest = max(sizes.values())
check("no tracked file over 4 MiB (largest %d)" % largest,
      largest <= 4 * 1024 * 1024)

ext = collections.Counter(
    os.path.splitext(p)[1] or "(none)" for p in tracked)
floors = {".py": 471, ".ml": 443, ".json": 32, ".mjs": 31,
          ".md": 29, ".mli": 16, ".sa": 12, ".out": 11, ".sh": 7,
          ".cmi": 7, ".cmo": 7, "(none)": 5, ".yml": 3, ".txt": 3,
          ".c": 2, ".patch": 2, ".expected": 2, ".html": 1}
check("extension classes are exactly the current 18",
      set(ext) == set(floors), "found %s" % sorted(ext))
check("each extension class at least its census floor",
      all(ext[k] >= v for k, v in floors.items()),
      "found %s" % dict(ext))

top = sorted(set(p.split("/")[0] for p in tracked))
check("top-level entries are exactly the current 15",
      top == [".github", ".gitignore", "CHANGELOG.md", "README.md",
              "VERSION", "bin", "compile.sh", "docs",
              "dune-project", "examples", "libraries", "patches",
              "scripts", "stdlib", "test"],
      "found %s" % top)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_size_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_size_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
