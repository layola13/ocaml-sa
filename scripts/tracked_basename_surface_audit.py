#!/usr/bin/env python3
"""Audit: tracked basenames repeat only in the known groups.

The tracked tree's basename surface was unpinned (found
2026-12-28): 1084 tracked files hold 1055 unique basenames, and the
repeats are exactly 16 groups over 45 files -- main.ml ten times
(bin/, examples/project/, eight test/projects/), README.md six,
run.py three, and thirteen pairs (.gitignore, LICENSE.md,
entry.test.mjs in the two wasm harness trees, and the
.ml/.mli pairs closures, exceptions, geom, marshal, printexc,
printf, prog, scanf, weak_cache). tracked_path pins path spelling
and case-fold collisions, tracked_duplicate pins content identity,
but neither pins basename repeats: an OCaml module name is its
basename capitalised, so stdlib's marshal/printf/scanf/printexc
and the same-named examples shadow each other the moment one
build glob pulls both, a repeated basename under scripts/ collides
with the basename-keyed audit wiring, and a new repeat group
landing unreviewed surfaces only when a real build finally trips
over the shadow -- behind the memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 1084, unique basenames at
  least the current 1055 (index paths, so an untracked scratch
  file cannot pad or trip either count);
- the repeat groups are exactly the current 16, member for
  member, 45 files in all, no group larger than main.ml's ten;
- the .ml/.mli repeat groups are exactly the current eleven and
  the non-source groups exactly .gitignore, LICENSE.md,
  README.md, entry.test.mjs and run.py;
- bin/, stdlib/ and docs/ are each internally basename-unique
  (flat trees whose tooling keys on basename), and scripts/
  repeats exactly entry.test.mjs across its two wasm harness
  subtrees;
- stdlib source basenames repeated outside stdlib/ are exactly
  marshal.ml, printexc.ml, printf.ml and scanf.ml, each with
  its counterpart in examples/ and nowhere else (stdlib's
  README.md repeats as documentation, in the known group);
- main.ml sits exactly in bin/, examples/project/ and the eight
  test/projects/ -- one entry point per project, no stray;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_basename_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
KNOWN = {
    ".gitignore": [".gitignore", "test/signals/.gitignore"],
    "LICENSE.md": ["libraries/notty/LICENSE.md",
                   "libraries/uutf/LICENSE.md"],
    "README.md": ["README.md", "libraries/README.md",
                  "scripts/wasm-browser/README.md",
                  "stdlib/README.md", "test/cyclic_probes/README.md",
                  "test/io/README.md"],
    "entry.test.mjs": ["scripts/wasm-browser/entry.test.mjs",
                       "scripts/wasm-ci/entry.test.mjs"],
    "closures.ml": ["examples/closures.ml", "test/gc/closures.ml"],
    "exceptions.ml": ["examples/exceptions.ml",
                      "test/gc/exceptions.ml"],
    "geom.ml": ["examples/project/geom.ml",
                "test/projects/labels/geom.ml"],
    "geom.mli": ["examples/project/geom.mli",
                 "test/projects/labels/geom.mli"],
    "main.ml": ["bin/main.ml", "examples/project/main.ml",
                "test/projects/cyclic/main.ml",
                "test/projects/diamond/main.ml",
                "test/projects/direct_calls/main.ml",
                "test/projects/functors/main.ml",
                "test/projects/labels/main.ml",
                "test/projects/lazy/main.ml",
                "test/projects/scanf_config/main.ml",
                "test/projects/variants/main.ml"],
    "marshal.ml": ["examples/marshal.ml", "stdlib/marshal.ml"],
    "printexc.ml": ["examples/printexc.ml", "stdlib/printexc.ml"],
    "printf.ml": ["examples/printf.ml", "stdlib/printf.ml"],
    "prog.ml": ["test/marshal/prog.ml", "test/snapshot/prog.ml"],
    "run.py": ["test/printexc_notty/run.py", "test/signals/run.py",
               "test/threads/run.py"],
    "scanf.ml": ["examples/scanf.ml", "stdlib/scanf.ml"],
    "weak_cache.ml": ["examples/weak_cache.ml",
                      "test/gc/weak_cache.ml"],
}
FLAT_TREES = ("scripts", "bin", "stdlib", "docs")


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
by_base = collections.defaultdict(list)
for path in tracked:
    by_base[os.path.basename(path)].append(path)
repeats = dict((base, sorted(paths))
               for base, paths in by_base.items() if len(paths) > 1)

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("unique basenames at least 1055", len(by_base) >= 1055,
      "%d unique" % len(by_base))
check("repeat groups are exactly the known 16, member for member",
      repeats == dict((base, sorted(paths))
                      for base, paths in KNOWN.items()),
      "extra %s missing %s" % (
          sorted(set(repeats) - set(KNOWN)),
          sorted(set(KNOWN) - set(repeats))))
check("repeat members total exactly 45, largest group ten",
      sum(len(p) for p in repeats.values()) == 45
      and max(len(p) for p in repeats.values()) == 10,
      "%d members" % sum(len(p) for p in repeats.values()))
source_groups = sorted(base for base in repeats
                       if base.endswith((".ml", ".mli")))
check(".ml/.mli repeat groups are exactly the known eleven",
      source_groups == sorted(base for base in KNOWN
                              if base.endswith((".ml", ".mli"))),
      str(source_groups))
check("non-source repeat groups are exactly the known five",
      sorted(base for base in repeats
             if not base.endswith((".ml", ".mli")))
      == [".gitignore", "LICENSE.md", "README.md",
          "entry.test.mjs", "run.py"])
for tree in FLAT_TREES:
    names = [os.path.basename(p) for p in tracked
             if p.startswith(tree + "/")]
    if tree == "scripts":
        dup = sorted(base for base, n in
                     collections.Counter(names).items() if n > 1)
        check("scripts/ repeats exactly entry.test.mjs",
              dup == ["entry.test.mjs"], str(dup))
    else:
        check("%s/ is internally basename-unique" % tree,
              len(names) == len(set(names)),
              "%d files, %d unique" % (len(names), len(set(names))))
stdlib_out = dict(
    (base, [p for p in paths if not p.startswith("stdlib/")])
    for base, paths in repeats.items()
    if base.endswith((".ml", ".mli"))
    and any(p.startswith("stdlib/") for p in paths))
check("stdlib source repeats outside stdlib/ are exactly "
      "the four "
      "examples counterparts",
      stdlib_out == dict(
          (base, ["examples/" + base])
          for base in ("marshal.ml", "printexc.ml", "printf.ml",
                       "scanf.ml")),
      str(stdlib_out))
mains = repeats.get("main.ml", [])
check("main.ml is one per project: bin, examples/project, "
      "eight test/projects",
      len(mains) == 10
      and mains.count("bin/main.ml") == 1
      and mains.count("examples/project/main.ml") == 1
      and sum(1 for p in mains
              if p.startswith("test/projects/")) == 8,
      str(mains))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_basename_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_basename_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
