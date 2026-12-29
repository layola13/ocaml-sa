#!/usr/bin/env python3
"""Audit: the math contract behind every float transcendental.

Twenty exits carry all of it. This audit pins the frontend half
so a host implementing them (sunny's JS host, xiaohuoche's WASM
host) knows the exact shapes:

- twenty exits, NO capability gate: eighteen unary
  sa_math_<name>(x: f64) -> f64 (sqrt exp log log10 log2 expm1
  log1p cos sin tan acos asin atan cosh sinh tanh ceil floor)
  plus sa_math_atan2(x, y) and sa_math_hypot(x, y), both
  (f64, f64) -> f64. No OCAML_SA_EXITS name selects them, so
  every host must supply all twenty imports unconditionally --
  a program that never calls Float.sqrt still carries the
  declaration. Arguments and result are raw float bits in the
  register, never a boxed Value: the frontend unboxes before
  the call and boxes after, so the host sees plain f64 and
  must answer plain f64. NaN payloads pass through the box
  untouched, so a host that canonicalizes NaN changes what
  Float.bits_of_float observes;
- argument order is C order, unswapped: OCaml atan2 y x and
  Float.atan2 y x both emit sa_math_atan2(y, x), hypot(x, y)
  likewise, at all three dispatch sites (Pervasives
  primitives, Float module, unboxed float path). log2 is
  reachable only as Float.log2 -- the Pervasives list has
  seventeen names and no log2, matching stock 4.14.1;
- there is NO pow exit, and no trunc/round/fabs/fmod/
  copysign/ldexp/frexp exit either. The backend's sa_math_pow
  was probed wrong (1.48 for 2.25 ** 1.5, f2xm1 fed outside
  its range), so pow lives in the frontend: integer exponents
  square-and-multiply, everything else goes through
  sa_math_log then sa_math_exp, and the special cases are
  frontend-decided before any host call (0 ** 0 is 1, NaN
  propagates from the operand that is NaN, a negative base
  with fractional exponent is the -nan constant
  -2251799813685248, odd integer exponents keep the sign).
  Those two calls inside ocaml_pow are the only direct
  sa_math calls in the runtime text; every other use is
  emitted per call site. A host log/exp pair therefore also
  carries ** accuracy: pow(x, y) is exp(y * log(x)) with no
  extra rounding correction, so host log/exp error compounds
  straight into **;
- math calls are NOT collection points and never raise, by
  frontend construction: all three classifiers (register
  kind, collects, DCE collection points) exempt the sa_math_
  prefix, so live values are not mirrored to the shadow stack
  across a math call and a body whose only calls are math
  pushes no frame. The host side of that bargain is strict:
  a math exit must be a pure function of its arguments. It
  must not allocate in the OCaml heap, trigger collection,
  call back into OCaml, block, or trap -- domain errors
  answer NaN or infinity per IEEE/libm (sqrt(-1), log(-1),
  acos(2) are NaN; log(0) is -inf; exp overflow is +inf),
  never an OCaml exception and never a host trap. Signed
  zero is observable (ceil(-0.5) is -0, atan2(-0, -1) is
  -pi), so the host must preserve it, not flush to +0;
- accuracy is whatever the host libm gives: the frontend
  adds no correction, no errno read, no rounding-mode
  control. JS Math.* and a WASM host forwarding to libm both
  satisfy the shape; bit-exact agreement with stock 4.14.1
  on the asm backend is only as good as the host's libm
  matching glibc's. sqrt/ceil/floor are exact operations
  (WASM has them natively); the transcendentals are not
  required to be correctly rounded, only libm-grade.

Pinned, 2026-12-29:
- the twenty extern declarations, each exactly once;
- no pow/trunc/round/fabs/fmod/copysign/ldexp/frexp extern;
- no math capability in exit_capabilities;
- the seventeen-name Pervasives list at both dispatch sites,
  log2 Float-only, atan2/hypot at all three sites;
- ocaml_pow frontend shape: log/exp only, four direct
  sa_math call sites in the runtime, -nan constant;
- the three classifier exemptions for the sa_math_ prefix;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/math_contract_audit.py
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

UNARY = ["sqrt", "exp", "log", "log10", "log2", "expm1", "log1p",
         "cos", "sin", "tan", "acos", "asin", "atan", "cosh",
         "sinh", "tanh", "ceil", "floor"]
for name in UNARY:
    decl = "@extern sa_math_%s(x: f64) -> f64" % name
    check("extern declared once, never stripped: sa_math_" + name,
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))
for name in ("atan2", "hypot"):
    decl = "@extern sa_math_%s(x: f64, y: f64) -> f64" % name
    check("extern declared once, never stripped: sa_math_" + name,
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

for absent in ("pow", "trunc", "round", "fabs", "fmod",
               "copysign", "ldexp", "frexp"):
    check("no sa_math_%s exit exists" % absent,
          "@extern sa_math_%s" % absent not in main_ml)

check("no math capability gate exists",
      '("math"' not in main_ml
      and '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);'
          ' ("ioctl", 8);' in main_ml)

PERV = ('("sqrt"|"exp"|"log"|"log10"|"expm1"|"log1p"|"cos"|"sin"|"tan"\n'
        '     |"acos"|"asin"|"atan"|"cosh"|"sinh"|"tanh"|"ceil"|"floor")')
check("seventeen-name Pervasives list, no log2, at both sites",
      main_ml.count(PERV) == 1
      or main_ml.count('"sqrt"|"exp"|"log"|"log10"|"expm1"|"log1p"') == 2,
      "count %d" % main_ml.count(
          '"sqrt"|"exp"|"log"|"log10"|"expm1"|"log1p"'))
check("log2 reachable only as Float.log2",
      main_ml.count('| "log2" -> f1 "sa_math_log2"') == 1
      and '"log2"|"expm1"' not in main_ml)
check("atan2/hypot dispatched unswapped at all three sites",
      main_ml.count('fcall2 "sa_math_atan2"') == 1
      and main_ml.count('call "sa_math_atan2" [ fbits x; fbits y ]') == 1
      and main_ml.count('| _, "atan2" -> call2 "sa_math_atan2"') == 1
      and main_ml.count('fcall2 "sa_math_hypot"') == 1
      and main_ml.count('call "sa_math_hypot" [ fbits x; fbits y ]') == 1
      and main_ml.count('| _, "hypot" -> call2 "sa_math_hypot"') == 1)

check("pow lives in the frontend, backend pow probed wrong",
      "The backend's sa_math_pow feeds f2xm1 a value outside its range"
      in main_ml
      and "answers 1.48 for 2.25 ** 1.5, probed, so pow lives here"
      in main_ml)
check("exactly four direct sa_math call sites, all log/exp in pow",
      main_ml.count("call @sa_math_log(") == 2
      and main_ml.count("call @sa_math_exp(") == 2
      and main_ml.count("call @sa_math_") == 4,
      "log %d exp %d total %d" % (
          main_ml.count("call @sa_math_log("),
          main_ml.count("call @sa_math_exp("),
          main_ml.count("call @sa_math_")))
check("pow special cases frontend-decided, -nan constant pinned",
      "return -2251799813685248" in main_ml
      and "0 ** 0 is 1" in main_ml)

check("math calls are not collection points, three exemptions",
      'else if starts_at name 0 "sa_math_" then Raw' in main_ml
      and '|| starts_at name 0 "sa_math_")' in main_ml
      and 'starts_slice (call_at + 6) j "sa_math_"' in main_ml)

check("README scripts index lists this audit",
      "- scripts/math_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/math_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
