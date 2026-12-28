#!/usr/bin/env python3
"""Audit: the examples catalog agrees with disk, README and gate.

README's examples section makes three claims a reader relies on:
every supported block has a small real program in examples/, all
of them are in the test/run_tests.sh gate compared byte for byte
against stock 4.14.1, and examples ship as .ml only (the .sa is
one command away, no stale copies stored). The user also accepts
work by pasting one-liner OCaml probes, and the good ones become
examples -- so an example that rots, or never reaches the table,
is an acceptance surface silently going stale.

None of it was pinned. The gate covers examples by glob
(examples/*.ml) plus a dedicated project section, so a new .ml
is gated automatically but can land without a README row; a
table row can name one file and compile another; a generated
.sa can be committed next to its .ml and quietly age; the gate
glob can be narrowed and the README claim stays green. The one
.sa on disk, examples/smoke.sa, is hand-written SA, not a
generated copy, and is the deliberate exception.

Pinned, 2026-12-28:
- examples/*.ml on disk and the README table rows are the same
  set, each exactly once, and every row's compile command names
  the row's own file;
- the project/ row exists, its command uses --project on
  examples/project, and that directory holds three .ml units
  and one .mli, as the row says;
- test/run_tests.sh still globs examples/*.ml, still compares
  against stock (refdir/rundir), and still has the
  example_project section running compile.sh --project;
- the only .sa under examples/ is smoke.sa and it carries its
  hand-written marker, so a generated .sa cannot sneak in
  under the .ml-only rule.

Run: python3 scripts/examples_catalog_audit.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


disk = sorted(os.path.basename(p)
              for p in glob.glob(os.path.join(ROOT, "examples", "*.ml")))
readme = read("README.md")

# Table rows: | name.ml | description | ./compile.sh examples/name.ml ... |
rows = re.findall(r"^\| ([a-z0-9_]+\.ml) \|[^|]*\| ([^|]+) \|$",
                  readme, re.M)
row_names = [name for name, _cmd in rows]
check("readme table rows are unique",
      len(row_names) == len(set(row_names)),
      "rows=%d unique=%d" % (len(row_names), len(set(row_names))))
check("disk examples == readme table rows",
      sorted(row_names) == disk,
      "only on disk: %s; only in table: %s" % (
          sorted(set(disk) - set(row_names)),
          sorted(set(row_names) - set(disk))))
for name, cmd in rows:
    check("row %s compiles itself" % name,
          ("./compile.sh examples/%s" % name) in cmd,
          "command: %s" % cmd.strip())

# The project row and the shape it claims.
proj_rows = re.findall(r"^\| project/ \|[^|]*\| ([^|]+) \|$", readme, re.M)
check("readme has exactly one project/ row", len(proj_rows) == 1,
      "found %d" % len(proj_rows))
if proj_rows:
    check("project row compiles with --project examples/project",
          "./compile.sh --project examples/project" in proj_rows[0],
          "command: %s" % proj_rows[0].strip())
proj_ml = sorted(os.path.basename(p) for p in
                 glob.glob(os.path.join(ROOT, "examples", "project", "*.ml")))
proj_mli = sorted(os.path.basename(p) for p in
                  glob.glob(os.path.join(ROOT, "examples", "project", "*.mli")))
check("examples/project is three units plus one .mli",
      len(proj_ml) == 3 and len(proj_mli) == 1,
      "ml=%s mli=%s" % (proj_ml, proj_mli))

# The gate really covers what README claims.
gate = read("test/run_tests.sh")
check("gate globs examples/*.ml",
      'for src in "$HERE"/examples/*.ml' in gate)
check("gate runs examples against stock in fresh dirs",
      ".refdir" in gate and ".rundir" in gate
      and "example_$(basename" in gate)
check("gate has the example_project section",
      'n="example_project"' in gate
      and 'compile.sh" --project' in gate)

# .ml only: smoke.sa is the sole, hand-written exception.
sa_files = sorted(os.path.relpath(p, ROOT) for p in
                  glob.glob(os.path.join(ROOT, "examples", "**", "*.sa"),
                            recursive=True))
check("only .sa under examples/ is smoke.sa",
      sa_files == ["examples/smoke.sa"], "found %s" % sa_files)
if sa_files == ["examples/smoke.sa"]:
    check("smoke.sa is hand-written, not a generated copy",
          "hand-written SA smoke" in read("examples/smoke.sa"))

print()
if FAILS:
    print("examples_catalog_audit: %d FAIL" % len(FAILS))
    sys.exit(1)
print("examples_catalog_audit: all checks pass "
      "(%d examples, project %s + %s)" % (len(disk), proj_ml, proj_mli))
