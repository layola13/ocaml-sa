#!/usr/bin/env python3
"""Audit: the vendored-module dependency table covers the sources.

bin/main.ml's vendored_modules table is the only thing that decides
which stdlib/ and libraries/ units a program carries: the driver
closes over the declared dependencies and prepends those units, and
a reference to a vendored module outside the closure has nowhere to
land. That table is hand-maintained, and it has already been wrong
once in the recorded way (Set used List.length/List.sort_uniq
without declaring List; the comment in the table says so). On
2026-12-28 a static scan found the same shape again: Notty called
Option.get and Option.to_list without declaring Option, masked
because Notty_unix reaches Option through Unix, so only a program
mentioning Notty alone would have missed the unit.

Pinned, 2026-12-28:
- the table names exactly the .ml units on disk under stdlib/ and
  libraries/*/, each once;
- library_units names exactly the libraries/ units, with the
  subdirectory each actually lives in;
- every declared dependency is in the table, is not the module
  itself, is not repeated, and the graph is acyclic (the closure
  walk in vendored_closure recurses on dependencies, so a cycle
  would not terminate);
- every vendored module a vendored source references (comments and
  string literals stripped first, so a mention in prose or an
  error message does not count) is in that module's transitive
  dependency closure, unless the pair is registered below with a
  reason whose marker is verified in the tree:
  * Filename -> Unix is Filename's own internal SYSDEPS submodule,
    not the Unix unit;
  * Hashtbl -> Obj and In_channel/Out_channel -> Fun resolve
    through primitive-table rows in bin/main.ml (Obj.size/Obj.repr,
    Fun.protect), which the audit checks are still spelled there.
  A registered exception that stops being referenced, or whose
  marker disappears, goes red so the list cannot go stale.

Run: python3 scripts/vendored_deps_audit.py
"""
import glob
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
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def strip_ocaml(text):
    """Blank comments (nested) and string/quoted-string literals."""
    out = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("(*", i):
            depth = 1
            i += 2
            while i < n and depth:
                if text.startswith("(*", i):
                    depth += 1
                    i += 2
                elif text.startswith("*)", i):
                    depth -= 1
                    i += 2
                else:
                    i += 1
            out.append(" ")
        elif text[i] == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                elif text[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            out.append('""')
        else:
            m = re.match(r"\{([a-z_]*)\|", text[i:])
            if m:
                end = "|" + m.group(1) + "}"
                j = text.find(end, i)
                i = n if j < 0 else j + len(end)
                out.append('""')
            else:
                out.append(text[i])
                i += 1
    return "".join(out)


main_ml = read("bin/main.ml")

m = re.search(r"let vendored_modules =\n(.*?)\n\n\(\* Which vendored units live",
              main_ml, re.S)
check("vendored_modules table found in bin/main.ml", m is not None)
entries = re.findall(r'\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*,\s*\[([^\]]*)\]\s*\)',
                     m.group(1) if m else "")
table = {}
for name, deps in entries:
    table[name] = re.findall(r'"([^"]+)"', deps)
check("no vendored module is listed twice",
      len(entries) == len(table),
      "dupes=%s" % sorted({n for n, _ in entries
                            if [x for x, _ in entries].count(n) > 1}))

m2 = re.search(r"let library_units =\n(.*?)\n\n", main_ml, re.S)
check("library_units table found in bin/main.ml", m2 is not None)
library_units = dict(re.findall(r'\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*,\s*"([^"]+)"\s*\)',
                                m2.group(1) if m2 else ""))


def module_name(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem[0].upper() + stem[1:]


disk = {}
for path in sorted(glob.glob(os.path.join(ROOT, "stdlib", "*.ml"))):
    disk[module_name(path)] = os.path.relpath(path, ROOT)
lib_disk = {}
for path in sorted(glob.glob(os.path.join(ROOT, "libraries", "*", "*.ml"))):
    lib_disk[module_name(path)] = os.path.relpath(path, ROOT)
    disk[module_name(path)] = os.path.relpath(path, ROOT)

check("table names exactly the vendored units on disk",
      set(table) == set(disk),
      "table-only=%s disk-only=%s"
      % (sorted(set(table) - set(disk)), sorted(set(disk) - set(table))))
check("library_units names exactly the libraries/ units",
      set(library_units) == set(lib_disk),
      "table-only=%s disk-only=%s"
      % (sorted(set(library_units) - set(lib_disk)),
         sorted(set(lib_disk) - set(library_units))))
for name, sub in sorted(library_units.items()):
    check("library_units subdirectory for %s" % name,
          lib_disk.get(name, "").split("/")[1:2] == [sub],
          "table=%s disk=%s" % (sub, lib_disk.get(name)))

for name, deps in sorted(table.items()):
    check("dependencies of %s are in the table" % name,
          all(d in table for d in deps),
          "unknown=%s" % sorted({d for d in deps if d not in table}))
    check("dependencies of %s are sane" % name,
          name not in deps and len(deps) == len(set(deps)),
          "deps=%s" % deps)

# Acyclicity: DFS with an explicit stack state.
state = {}


def visit(name, trail):
    state[name] = 1
    for dep in table.get(name, []):
        if state.get(dep) == 1:
            return trail + [dep]
        if state.get(dep, 0) == 0:
            cycle = visit(dep, trail + [dep])
            if cycle:
                return cycle
    state[name] = 2
    return None


cycle = None
for name in sorted(table):
    if state.get(name, 0) == 0:
        cycle = visit(name, [name])
        if cycle:
            break
check("dependency graph is acyclic", cycle is None,
      "cycle=%s" % " -> ".join(cycle or []))


def closure(name):
    seen = set()
    stack = list(table.get(name, []))
    while stack:
        dep = stack.pop()
        if dep not in seen:
            seen.add(dep)
            stack.extend(table.get(dep, []))
    return seen


# Registered exceptions: (referrer, referenced) -> (marker file,
# marker text, why). The marker must still be in the tree.
EXCEPTIONS = {
    ("Filename", "Unix"): (
        "stdlib/filename.ml", "module Unix : SYSDEPS",
        "internal SYSDEPS submodule, not the Unix unit"),
    ("Hashtbl", "Obj"): (
        "bin/main.ml", '(("Obj", "size")',
        "Obj.size/Obj.repr are primitive-table rows"),
    ("In_channel", "Fun"): (
        "bin/main.ml", '("Fun", "protect")',
        "Fun.protect is a primitive-table row"),
    ("Out_channel", "Fun"): (
        "bin/main.ml", '("Fun", "protect")',
        "Fun.protect is a primitive-table row"),
}

referenced_pairs = set()
for name, rel in sorted(disk.items()):
    if name not in table:
        continue
    text = strip_ocaml(read(rel))
    refs = {mm.group(1) for mm in re.finditer(
        r"(?<![\w.\"'`])([A-Z][A-Za-z0-9_]*)\.[a-z_]", text)}
    covered = closure(name) | {name}
    for ref in sorted(refs & set(table)):
        referenced_pairs.add((name, ref))
        if ref in covered:
            continue
        check("%s reference to %s is declared or registered" % (name, ref),
              (name, ref) in EXCEPTIONS,
              "%s is not in %s's dependency closure" % (ref, name))

for pair, (marker_file, marker, why) in sorted(EXCEPTIONS.items()):
    check("exception %s -> %s is still referenced" % pair,
          pair in referenced_pairs,
          "stale exception (%s); remove it" % why)
    check("exception %s -> %s marker present" % pair,
          marker in read(marker_file),
          "%r not in %s (%s)" % (marker, marker_file, why))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
