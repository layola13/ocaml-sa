#!/usr/bin/env python3
"""Audit: tracked extensions stay inside the known nineteen kinds.

The tracked tree's extension surface was unpinned (found
2026-12-28): 1084 tracked files over exactly nineteen extension
kinds -- py, ml, json, mjs, md, mli in bulk, then sa 12, out 11,
sh 7, cmi 7, cmo 7, txt 3, yml 3, gitignore 2, c 2, patch 2,
expected 2, html 1 and three extensionless files. tracked_size already pins the
sixteen splitext classes (the two .gitignore fold into
extensionless there) with census floors only, and each source
audit pins the inside of its own extension, but none pins the
rare kinds exactly or where they may live: the cmi/cmo binary
pair surface growing past seven, an .sa landing outside the
probe tree, a third dotfile, or a new multi-dot name would
surface only at review -- behind the memory gate, later still.

Pinned, 2026-12-28:
- tracked census at least the current 1084 (index entries, so an
  untracked scratch file cannot pad or trip the counts);
- the extension kind set is exactly the known nineteen;
- bulk kinds keep their floors: py 471, ml 443, json 32,
  mjs 31, md 29, mli 16;
- rare kinds keep exact counts: sa 12, out 11, sh 7, cmi 7,
  cmo 7, txt 3, yml 3, gitignore 2, c 2, patch 2, expected 2,
  html 1;
- extensionless is exactly VERSION, bin/dune, dune-project;
  multi-dot names exactly the fifteen wasm .test.mjs plus the
  golden txt and two snapshot .sa.expected; dotfiles exactly
  the two .gitignore;
- cmi and cmo stems pair up exactly, seven pairs; the eleven
  unix_probes .sa pair with eleven .out, examples/smoke.sa the
  only unpaired .sa;
- json lives only in test/io and test/unix, yml only in
  .github/workflows, patch only in patches, expected only in
  test/snapshot, c exactly the two known shims;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_extension_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
KINDS = {"ml", "py", "json", "mjs", "md", "mli", "sa", "out", "sh",
         "cmi", "cmo", "txt", "yml", "gitignore", "c", "patch",
         "expected", "html", "(none)"}
FLOORS = {"py": 471, "ml": 443, "json": 32, "mjs": 31, "md": 29,
          "mli": 16}
EXACT = {"sa": 12, "out": 11, "sh": 7, "cmi": 7, "cmo": 7, "txt": 3,
         "yml": 3, "gitignore": 2, "c": 2, "patch": 2, "expected": 2,
         "html": 1, "(none)": 3}
EXTENSIONLESS = ["VERSION", "bin/dune", "dune-project"]
MULTIDOT = ["scripts/wasm-browser/contract.test.mjs",
            "scripts/wasm-browser/entry.test.mjs",
            "scripts/wasm-browser/fetch.test.mjs",
            "scripts/wasm-browser/gate.test.mjs",
            "scripts/wasm-browser/host-glue.test.mjs",
            "scripts/wasm-browser/main.test.mjs",
            "scripts/wasm-browser/opfs-fs.test.mjs",
            "scripts/wasm-browser/opfs-probe.test.mjs",
            "scripts/wasm-browser/protocol.test.mjs",
            "scripts/wasm-browser/query.test.mjs",
            "scripts/wasm-browser/sleep.test.mjs",
            "scripts/wasm-browser/worker-run.test.mjs",
            "scripts/wasm-ci/entry.test.mjs",
            "scripts/wasm-ci/host.test.mjs",
            "scripts/wasm-ci/run-mem-lib.test.mjs",
            "test/reload_pass.golden.txt",
            "test/snapshot/prog.dce.sa.expected",
            "test/snapshot/prog.sa.expected"]
DOTFILES = [".gitignore", "test/signals/.gitignore"]
C_FILES = ["libraries/notty/winsize.c", "test/signals/exits_shim.c"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def ext_of(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[1] if "." in base else "(none)"


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
counts = collections.Counter(ext_of(p) for p in tracked)

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("extension kinds are exactly the known nineteen",
      set(counts) == KINDS,
      "extra %s missing %s" % (sorted(set(counts) - KINDS),
                               sorted(KINDS - set(counts))))
for kind in sorted(FLOORS):
    check(".%s keeps its floor of %d" % (kind, FLOORS[kind]),
          counts[kind] >= FLOORS[kind], "%d" % counts[kind])
for kind in sorted(EXACT):
    check(".%s is exactly %d" % (kind, EXACT[kind]),
          counts[kind] == EXACT[kind], "%d" % counts[kind])
check("extensionless is exactly VERSION, bin/dune, dune-project",
      sorted(p for p in tracked if ext_of(p) == "(none)")
      == sorted(EXTENSIONLESS),
      str([p for p in tracked if ext_of(p) == "(none)"]))
check("multi-dot names are exactly the known eighteen",
      sorted(p for p in tracked
             if os.path.basename(p).count(".") > 1)
      == sorted(MULTIDOT),
      str([p for p in tracked if os.path.basename(p).count(".") > 1]))
check("dotfiles are exactly the two .gitignore",
      sorted(p for p in tracked
             if os.path.basename(p).startswith(".")) == sorted(DOTFILES),
      str([p for p in tracked if os.path.basename(p).startswith(".")]))
cmi = sorted(p[:-4] for p in tracked if p.endswith(".cmi"))
cmo = sorted(p[:-4] for p in tracked if p.endswith(".cmo"))
check("cmi and cmo stems pair up exactly, seven pairs",
      cmi == cmo and len(cmi) == 7, "%s vs %s" % (cmi, cmo))
probe_sa = sorted(p[:-3] for p in tracked
                  if p.startswith("test/unix_probes/")
                  and p.endswith(".sa"))
probe_out = sorted(p[:-4] for p in tracked
                   if p.startswith("test/unix_probes/")
                   and p.endswith(".out"))
check("unix_probes .sa/.out pair up exactly, eleven pairs",
      probe_sa == probe_out and len(probe_sa) == 11,
      "%s vs %s" % (probe_sa, probe_out))
check("examples/smoke.sa is the only .sa outside unix_probes",
      [p for p in tracked if p.endswith(".sa")
       and not p.startswith("test/unix_probes/")]
      == ["examples/smoke.sa"])
check("json lives only in test/io and test/unix",
      all(os.path.dirname(p) in ("test/io", "test/unix")
          for p in tracked if p.endswith(".json")),
      str([p for p in tracked if p.endswith(".json")
           and os.path.dirname(p) not in ("test/io", "test/unix")]))
check("yml lives only in .github/workflows",
      all(os.path.dirname(p) == ".github/workflows"
          for p in tracked if p.endswith(".yml")))
check("patch lives only in patches, expected only in test/snapshot",
      all(os.path.dirname(p) == "patches"
          for p in tracked if p.endswith(".patch"))
      and all(os.path.dirname(p) == "test/snapshot"
              for p in tracked if p.endswith(".expected")))
check("c is exactly the two known shims",
      sorted(p for p in tracked if p.endswith(".c")) == sorted(C_FILES),
      str([p for p in tracked if p.endswith(".c")]))
check("this audit itself is tracked as .py",
      "scripts/tracked_extension_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_extension_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_extension_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
