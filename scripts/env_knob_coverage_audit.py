#!/usr/bin/env python3
"""Audit: every production OCAML_SA_* name is documented.

env_knob_audit.py checks the forward direction (every name the
README mentions is implemented).  Nothing checked the reverse, so
a new knob could land undocumented and nobody would notice --
that is how the diagnostic, shadow, cache, opt and pipeline
families each sat out of the README until 2026-12-28.

Pinned, 2026-12-28:
- production sources (bin/*.ml, compile.sh, scripts/*.py minus
  the audits themselves, libraries/**/*.ml) carry 92 distinct
  OCAML_SA_* names; every one appears in README.md except two
  non-environment markers;
- the marker allowlist is exactly OCAML_SA_FRAG1 (the fragment
  cache magic header line, written and parsed in bin/main.ml)
  and OCAML_SA_SHADOW_SLOTS (the generated-SA placeholder the
  frontend substitutes with main's shadow frame width);
- the thirteen getenv fixture names used by tests and examples
  (SWEEP trio, the seven in 38_sys_argv_env, TEST,
  DEFINITELY_UNSET, EXAMPLE_NOPE) appear only under test/ and
  examples/, never in production sources, and are not passed
  off as knobs in the README;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/env_knob_coverage_audit.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
NAME = re.compile(r"OCAML_SA_[A-Z0-9_]+")


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


readme = read("README.md")
ci = read(".github/workflows/ci.yml")
main_ml = read("bin/main.ml")

prod_files = sorted(
    [p for p in glob.glob(os.path.join(ROOT, "bin", "*.ml"))]
    + [os.path.join(ROOT, "compile.sh")]
    + [p for p in glob.glob(os.path.join(ROOT, "scripts", "*.py"))
       if "_audit" not in os.path.basename(p)]
    + glob.glob(os.path.join(ROOT, "libraries", "**", "*.ml"),
                recursive=True))
prod_names = {}
for path in prod_files:
    with open(path, encoding="utf-8", errors="ignore") as f:
        for name in NAME.findall(f.read()):
            prod_names.setdefault(name, set()).add(
                os.path.relpath(path, ROOT))

MARKERS = {"OCAML_SA_FRAG1", "OCAML_SA_SHADOW_SLOTS"}
undocumented = sorted(n for n in prod_names
                      if n not in readme and n not in MARKERS)
check("every production OCAML_SA_* name is in README or a marker",
      not undocumented, "undocumented: %s" % undocumented)
check("production name census is at least 90 (scan is not empty)",
      len(prod_names) >= 90, "only %d names" % len(prod_names))
check("both markers still occur in production sources",
      MARKERS <= set(prod_names),
      "missing: %s" % sorted(MARKERS - set(prod_names)))
check("markers occur only in bin/main.ml",
      all(prod_names[m] == {"bin/main.ml"} for m in MARKERS),
      str({m: sorted(prod_names.get(m, ())) for m in MARKERS}))
check("FRAG1 is the fragment magic header, written and parsed",
      'Printf.sprintf "OCAML_SA_FRAG1 %d\\n"' in main_ml
      and 'let magic = "OCAML_SA_FRAG1 " in' in main_ml)
check("SHADOW_SLOTS is the placeholder substituted with shadow_n",
      "ocaml_gc_shadow_push(OCAML_SA_SHADOW_SLOTS)" in main_ml
      and 'let needle = "OCAML_SA_SHADOW_SLOTS" in' in main_ml
      and "max 1 f.shadow_n" in main_ml)
check("markers are not documented as environment knobs",
      all(m not in readme for m in MARKERS))

FIXTURES = ("OCAML_SA_SWEEP", "OCAML_SA_SWEEP_EMPTY",
            "OCAML_SA_SWEEP_ABSENT", "OCAML_SA_A", "OCAML_SA_EMPTY",
            "OCAML_SA_EQUALS", "OCAML_SA_NL", "OCAML_SA_UNICODE",
            "OCAML_SA_SPACES", "OCAML_SA_MISSING", "OCAML_SA_TEST",
            "OCAML_SA_DEFINITELY_UNSET", "OCAML_SA_EXAMPLE_NOPE")
for name in FIXTURES:
    check("%s stays out of production sources" % name,
          name not in prod_names)
    check("%s is not passed off as a knob in README" % name,
          name not in readme)

check("README scripts index lists this audit",
      "scripts/env_knob_coverage_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/env_knob_coverage_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
