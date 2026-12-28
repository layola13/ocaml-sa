#!/usr/bin/env python3
"""Audit: the dune surface matches what README and CI claim.

The whole frontend build is two small files -- dune-project
(lang dune 3.0, name ocaml-sa) and bin/dune (one executable,
main, linked against compiler-libs.common and unix).  README's
root catalog and quick start claim exactly that shape (lang
dune 3.0, dune 3.14.0, apt libcompiler-libs-ocaml-dev), and
compile.sh plus both workflows run _build/default/bin/main.exe.
Nothing pinned the dune files themselves, so a lang bump, an
executable rename away from main.ml, a dropped library, or a
new bin/*.ml nobody reviewed would only surface at the next
real build -- CI, or whenever the local memory gate lets a
build run.

Pinned, 2026-12-28:
- dune-project is exactly the two claimed stanzas, and README
  claims the same lang and name;
- bin/dune is the only tracked dune file, declares exactly one
  executable named main, and bin/main.ml exists for it;
- its libraries are exactly compiler-libs.common and unix, and
  README plus ci.yml both install libcompiler-libs-ocaml-dev
  (the apt package that provides compiler-libs);
- bin/ tracked .ml files are exactly main, dce and spawn_plan,
  so a new frontend module is a deliberate, reviewed addition;
- compile.sh and ci.yml both run _build/default/bin/main.exe,
  the path the executable name produces;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dune_surface_audit.py
"""
import os
import re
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
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


readme = read("README.md")
ci = read(".github/workflows/ci.yml")

project = read("dune-project")
check("dune-project is exactly lang dune 3.0 + name ocaml-sa",
      project.split() == ["(lang", "dune", "3.0)",
                          "(name", "ocaml-sa)"],
      repr(project))
check("README claims lang dune 3.0 and name ocaml-sa",
      "lang dune 3.0" in readme and "name ocaml-sa" in readme)
check("README claims dune 3.14.0", "dune 3.14.0" in readme)

out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
dune_files = [p for p in tracked
              if os.path.basename(p) == "dune"]
check("bin/dune is the only tracked dune file",
      dune_files == ["bin/dune"], str(dune_files))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin/ tracked .ml are exactly main, dce, spawn_plan",
      bin_ml == ["bin/dce.ml", "bin/main.ml",
                 "bin/spawn_plan.ml"],
      str(bin_ml))

stanza = read("bin/dune")
check("bin/dune declares exactly one executable",
      len(re.findall(r"\(executable\b", stanza)) == 1,
      repr(stanza))
name = re.search(r"\(name\s+(\S+)\)", stanza)
check("executable is named main and bin/main.ml exists",
      bool(name) and name.group(1) == "main"
      and os.path.isfile(os.path.join(ROOT, "bin", "main.ml")),
      repr(stanza))
libs = re.search(r"\(libraries\s+([^)]*)\)", stanza)
check("libraries are exactly compiler-libs.common and unix",
      bool(libs)
      and libs.group(1).split() == ["compiler-libs.common",
                                    "unix"],
      repr(stanza))
check("README and ci.yml install libcompiler-libs-ocaml-dev",
      "libcompiler-libs-ocaml-dev" in readme
      and "libcompiler-libs-ocaml-dev" in ci)

compile_sh = read("compile.sh")
check("compile.sh and ci.yml run _build/default/bin/main.exe",
      "_build/default/bin/main.exe" in compile_sh
      and "_build/default/bin/main.exe" in ci)

check("README scripts index lists this audit",
      "scripts/dune_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/dune_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
