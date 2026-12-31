#!/usr/bin/env python3
"""Audit: tracked files live only in the known directories.

The tracked tree's directory surface was unpinned (found
2026-12-28): 1084 tracked files sit in 41 direct directories
(counting the root, six files), 42 ancestor directories in all,
exactly two intermediate directories hold no file directly
(.github and test/projects), exactly three directories hold a
single file (libraries/ only its README, test/io/inputs only
utf8.txt, test/marshal only prog.ml), and no directory is deeper
than three segments -- the nine test/projects/ entries plus
test/io/inputs.
root_catalog pins the top-level entries and test_catalog the
test/ top level, but neither pins the whole directory set: a new
directory landing unreviewed (generated output parked in a fresh
subdirectory, a fourth single-file directory, a project losing
its main.ml) surfaces only at review or at a real build -- behind
the memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 1084 (index paths, so an
  untracked scratch file cannot pad or trip the counts);
- the direct directories are exactly the current 41, each at
  least its current census;
- ancestor directories are exactly the current 42, and the
  intermediates with no direct file are exactly .github and
  test/projects;
- single-file directories are exactly libraries (README.md),
  test/io/inputs (utf8.txt) and test/marshal (prog.ml);
- directory depth stays within three segments, and the
  depth-three directories are exactly the nine test/projects/
  entries plus test/io/inputs;
- each test/projects/ entry holds its entry point (main.ml,
  except interfaces whose entry is app.ml) and at least three
  files; libraries/ holds exactly the notty and uutf vendored
  subdirectories plus its README;
- the root holds exactly the current six files;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_directory_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
DIRECT = {
    ".": 6, ".github/workflows": 3, "bin": 4,
    "docs": 20, "examples": 31, "examples/project": 4,
    "libraries": 1, "libraries/notty": 12, "libraries/uutf": 3,
    "patches": 5, "scripts": 430, "scripts/wasm-browser": 26,
    "scripts/wasm-ci": 8, "stdlib": 42, "test": 36,
    "test/cli": 18, "test/corpus": 122, "test/cyclic_probes": 5,
    "test/gc": 13, "test/gc_pressure": 8, "test/io": 85,
    "test/io/inputs": 1, "test/marshal": 1, "test/neg": 22,
    "test/printexc_notty": 5, "test/projects/cyclic": 3, "test/projects/diamond": 4,
    "test/projects/direct_calls": 3, "test/projects/functors": 4, "test/projects/interfaces": 3,
    "test/projects/labels": 3, "test/projects/lazy": 5, "test/projects/scanf_config": 3,
    "test/projects/variants": 5, "test/signals": 9, "test/snapshot": 3,
    "test/threads": 26, "test/threads_smoke": 5, "test/uncaught": 32,
    "test/unix": 38, "test/unix_probes": 27,
}
PROJECTS = ["cyclic", "diamond", "direct_calls", "functors",
            "interfaces", "labels", "lazy", "scanf_config",
            "variants"]
SINGLE = {
    "libraries": ["libraries/README.md"],
    "test/io/inputs": ["test/io/inputs/utf8.txt"],
    "test/marshal": ["test/marshal/prog.ml"],
}
ROOT_FILES = [".gitignore", "CHANGELOG.md", "README.md",
              "VERSION", "compile.sh", "dune-project"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
by_dir = collections.defaultdict(list)
for path in tracked:
    by_dir[os.path.dirname(path) or "."].append(path)
ancestors = set()
for path in tracked:
    parent = os.path.dirname(path)
    while parent:
        ancestors.add(parent)
        parent = os.path.dirname(parent)

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("direct directories are exactly the known 41",
      sorted(by_dir) == sorted(DIRECT),
      "extra %s missing %s" % (sorted(set(by_dir) - set(DIRECT)),
                                sorted(set(DIRECT) - set(by_dir))))
check("every direct directory at least its census floor",
      all(len(by_dir[d]) >= floor for d, floor in DIRECT.items()
          if d in by_dir),
      str([(d, len(by_dir[d]), floor)
           for d, floor in sorted(DIRECT.items())
           if d in by_dir and len(by_dir[d]) < floor]))
check("ancestor directories are exactly the known 42",
      len(ancestors) == 42
      and ancestors == (set(DIRECT) - {"."}) | {".github",
                                                 "test/projects"},
      "%d ancestors" % len(ancestors))
check("intermediates with no direct file are exactly "
      ".github and test/projects",
      sorted(ancestors - set(by_dir)) == [".github",
                                           "test/projects"],
      str(sorted(ancestors - set(by_dir))))
single = dict((d, sorted(paths)) for d, paths in by_dir.items()
              if len(paths) == 1)
check("single-file directories are exactly the known three, "
      "member for member",
      single == SINGLE, str(single))
depth = dict((d, 0 if d == "." else d.count("/") + 1)
             for d in by_dir)
check("directory depth within three segments, depth-three "
      "exactly the test/projects entries",
      max(depth.values()) <= 3
      and sorted(d for d, n in depth.items() if n == 3)
      == sorted(["test/io/inputs"]
                + ["test/projects/" + p for p in PROJECTS]),
      str(sorted(d for d, n in depth.items() if n == 3)))
check("test/projects holds exactly the known nine entries",
      sorted(set(p.split("/")[2] for p in tracked
                 if p.startswith("test/projects/"))) == PROJECTS)
check("each test/projects entry holds its entry point and at "
      "least three files",
      all("test/projects/%s/%s" % (
              p, "app.ml" if p == "interfaces" else "main.ml")
          in tracked
          and len(by_dir["test/projects/" + p]) >= 3
          for p in PROJECTS))
check("libraries holds exactly notty and uutf below its README",
      sorted(set(p.split("/")[1] for p in tracked
                 if p.startswith("libraries/")
                 and p.count("/") >= 2)) == ["notty", "uutf"]
      and sorted(by_dir["libraries"]) == ["libraries/README.md"])
check("root holds exactly the known six files",
      sorted(by_dir["."]) == ROOT_FILES, str(sorted(by_dir["."])))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_directory_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_directory_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
