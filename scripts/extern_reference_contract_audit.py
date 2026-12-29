#!/usr/bin/env python3
"""Audit: the extern literal-reference census.

A host implementer (or a dead-code sweep) who greps
bin/main.ml for each declared extern name to see whether
the frontend ever calls it gets a misleading answer:

- Of the 150 @extern declarations, 15 have zero literal
  references outside their own declaration line, and all
  15 are math unary functions: sqrt, log10, expm1, log1p,
  cos, sin, tan, acos, asin, atan, cosh, sinh, tanh,
  ceil, floor. They are not dead. They are reached by
  string concatenation, "sa_math_" ^ name, at exactly 3
  sites, so the full name never appears in the source.
  Deleting them as unused breaks Float.sqrt and friends
  at link time, not at grep time.
- The other 5 math exits do appear literally: exp and
  log twice each, log2 once, and the two binary ones,
  atan2 and hypot, 3 times each. Math is the only family
  split between literal and concatenated reachability.
- Reference heat is extremely skewed: 328 literal
  references in total, 89 exits referenced exactly once
  (the single wrapper that owns them), 46 referenced at
  least twice, but sa_io_write_all alone has 83 (every
  diagnostic and runtime print path), then sa_last_errno
  24, sa_time_instant_ns 14, sa_time_cpu_ns 10. The top
  4 exits hold 131 of 328 references, 40 percent.
- Distribution: 0:15 1:89 2:26 3:12 4:2, then singletons
  at 5, 7, 10, 14, 24, 83. There is no middle class of
  moderately-shared exits between 4 and the hot four
  except sigprocmask 7 and thr_tls_set 5.

This audit pins the distribution, the zero-reference set
and the concatenation sites so a new exit that is only
reachable by construction, or a refactor that turns a
literal call into a constructed name, is a visible
decision instead of a silent trap for host registration
and dead-code review.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 328 literal
  references outside declaration lines;
- distribution 0:15 1:89 2:26 3:12 4:2 5:1 7:1 10:1
  14:1 24:1 83:1;
- zero-reference set exactly the 15 math unary names
  listed above, in declaration order;
- exactly 3 concatenation sites building sa_math_ names;
- hot four sa_io_write_all 83, sa_last_errno 24,
  sa_time_instant_ns 14, sa_time_cpu_ns 10;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/extern_reference_contract_audit.py
"""

import collections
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

names = [m.group(1) for m in re.finditer(
    r"^@extern (sa_[a-z0-9_]+)\(", main_ml, re.M)]
check("150 extern declarations", len(names) == 150, str(len(names)))

tokens = collections.Counter(re.findall(r"\b(sa_[a-z0-9_]+)\b", main_ml))
refs = {n: tokens[n] - 1 for n in names}
check("328 literal references outside declarations",
      sum(refs.values()) == 328, str(sum(refs.values())))

dist = collections.Counter(refs.values())
check("distribution 0:15 1:89 2:26 3:12 4:2 5/7/10/14/24/83:1",
      dist == collections.Counter(
          {0: 15, 1: 89, 2: 26, 3: 12, 4: 2, 5: 1, 7: 1,
           10: 1, 14: 1, 24: 1, 83: 1}),
      str(sorted(dist.items())))

zero = [n for n in names if refs[n] == 0]
check("zero-reference set is 15 math unary exits",
      zero == ["sa_math_sqrt", "sa_math_log10", "sa_math_expm1",
               "sa_math_log1p", "sa_math_cos", "sa_math_sin",
               "sa_math_tan", "sa_math_acos", "sa_math_asin",
               "sa_math_atan", "sa_math_cosh", "sa_math_sinh",
               "sa_math_tanh", "sa_math_ceil", "sa_math_floor"],
      str(zero))

check("3 concatenation sites build sa_math_ names",
      main_ml.count('"sa_math_" ^') == 3,
      str(main_ml.count('"sa_math_" ^')))

check("literal math exits exp2 log2 log2-1 atan2-3 hypot-3",
      (refs["sa_math_exp"], refs["sa_math_log"],
       refs["sa_math_log2"], refs["sa_math_atan2"],
       refs["sa_math_hypot"]) == (2, 2, 1, 3, 3))

check("hot four io_write_all83 last_errno24 instant14 cpu10",
      (refs["sa_io_write_all"], refs["sa_last_errno"],
       refs["sa_time_instant_ns"],
       refs["sa_time_cpu_ns"]) == (83, 24, 14, 10))

check("README index lists extern reference audit",
      "scripts/extern_reference_contract_audit.py" in readme)
check("ci.yml runs extern reference audit",
      "python3 scripts/extern_reference_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
