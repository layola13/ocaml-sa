#!/usr/bin/env python3
"""Audit: the separate-link tuning/bisection knobs are documented.

compile.sh and scripts/split_units.py carry five environment
knobs for separate linking that README's usage block never
named: OCAML_SA_UNIT_LINES / OCAML_SA_UNIT_FUNCS set the chunk
budget (60000 lines / 800 functions by default, the same
defaults in the frontend's partition index and the splitter),
OCAML_SA_SEPARATE_STATS=1 prints the chunk summary,
OCAML_SA_DIRECT_O=0 falls back from direct .o emission to
object text plus as, OCAML_SA_LEGACY_STRIP=1 keeps the old
strip path (and dies loudly if OCAML_SA_DIRECT_O is also set
explicitly), and OCAML_SA_STOCK_CMI=1 restores the stock
ocamlc phase for bisection. A reader whose separate build is
slow, or who needs to bisect it, had no way to find them from
the README.

Pinned, 2026-12-28:
- frontend and splitter agree on the 60000/800 budget defaults;
- split_units parses SEPARATE_STATS / DIRECT_O / LEGACY_STRIP
  with the boolean spelling (unset, empty or 0 is off) and
  dies when LEGACY_STRIP meets an explicit DIRECT_O;
- compile.sh restores the stock cmi phase under STOCK_CMI;
- README's usage block names all five knobs, the defaults,
  and the LEGACY_STRIP/DIRECT_O conflict;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/separate_knob_claim_audit.py
"""
import os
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
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


readme = read("README.md")
flat = " ".join(readme.split())
compile_sh = read("compile.sh")
split_units = read("scripts/split_units.py")
main_ml = read("bin/main.ml")

check("frontend budget defaults are 60000 lines / 800 funcs",
      'budget "OCAML_SA_UNIT_LINES" 60000' in main_ml
      and 'budget "OCAML_SA_UNIT_FUNCS" 800' in main_ml)
check("splitter budget defaults match the frontend",
      'os.environ.get("OCAML_SA_UNIT_LINES", "60000")' in split_units
      and 'os.environ.get("OCAML_SA_UNIT_FUNCS", "800")' in split_units)
check("SEPARATE_STATS is a boolean-spelling stats switch",
      'os.environ.get("OCAML_SA_SEPARATE_STATS")' in split_units
      and 'not in (None, "", "0")' in split_units)
check("DIRECT_O defaults on, =0 or empty turns it off",
      'os.environ.get("OCAML_SA_DIRECT_O", "1") not in ("", "0")'
      in split_units)
check("LEGACY_STRIP with explicit DIRECT_O dies loudly",
      "OCAML_SA_LEGACY_STRIP and OCAML_SA_DIRECT_O are "
      in split_units and "pick one" in split_units)
check("compile.sh restores stock cmi phase under STOCK_CMI",
      '[ -n "${OCAML_SA_STOCK_CMI:-}" ] && '
      '[ "${OCAML_SA_STOCK_CMI}" != "0" ]' in compile_sh)

start = flat.find("常用环境变量")
end = flat.find("布尔开关统一拼写", start)
para = flat[start:end] if start != -1 and end != -1 else ""
check("README usage env paragraph found", bool(para))
check("README names the chunk budget knobs and defaults",
      "OCAML_SA_UNIT_LINES" in para
      and "OCAML_SA_UNIT_FUNCS" in para
      and "60000" in para and "800" in para)
check("README names SEPARATE_STATS",
      "OCAML_SA_SEPARATE_STATS=1" in para)
check("README names DIRECT_O=0 fallback",
      "OCAML_SA_DIRECT_O=0" in para)
check("README names LEGACY_STRIP and the DIRECT_O conflict",
      "OCAML_SA_LEGACY_STRIP=1" in para and "同设" in para)
check("README names STOCK_CMI bisection",
      "OCAML_SA_STOCK_CMI=1" in para)

check("README scripts index lists this audit",
      "scripts/separate_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/separate_knob_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
