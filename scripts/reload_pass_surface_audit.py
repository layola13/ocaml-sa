#!/usr/bin/env python3
"""Audit: test/reload_pass.py's golden gate is claimed.

test/reload_pass.py extracts the reload pass verbatim from
bin/main.ml (reload_stats through insert_reloads_inner) and
runs 31 synthetic bodies against a reviewed golden.  No audit
referenced the file beyond listing it, and the gate had rotted
unnoticed: the extracted region grew copy_prop/backward_copy
(env_flag switches) and the func record grew bounce/const_regs,
so the harness no longer compiled and the gate exited 1 with
"no longer extracts cleanly" -- while its case total was read
off the golden itself, so cases and golden shrinking together
stayed green (1 of 31 exited 0, red probe 2026-12-31).  Fixed
in the same change: env_flag stubbed with the exact spelling,
bounce/const_regs added to the stub record (golden unchanged,
31/31), EXPECTED_CASES = 31 pinned.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- EXPECTED_CASES exact (the shrink guard) and its check;
- extraction anchors exact (reload_stats to insert_reloads);
- harness stub shape: env_flag spelling, func record fields,
  mk defaults;
- the 31 case names present, in order, in the harness, and
  the golden's 31 section headers identical in order;
- runner shape: ocamlopt-or-ocamlc build, extraction failure
  counted and returns 1, byte comparison against the golden;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/reload_pass_surface_audit.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

CASES = ["empty", "no-regs", "basic-lazy", "no-trailing-newline",
         "blank-lines", "fallback-missing-label", "fallback-br-one",
         "fallback-br-three", "derived-ok",
         "derived-zero-not-derived", "derived-stale",
         "derived-fallback", "derived-redefined", "carry",
         "carry-fallback", "explicit-clear",
         "explicit-apply-control", "now-in-name-only",
         "exempt-calls", "indirect-collects", "loop-back-edge",
         "handler-edge", "duplicate-label", "symbolic-slot-skip",
         "undeclared-def", "no-slot", "redefinition",
         "entry-stale-ignored", "wide-150", "return-only",
         "call-in-store"]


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


text = read("test/reload_pass.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The reload pass on its own, against '
      'golden output.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os, shutil, subprocess, sys, tempfile",
          "import difflib"])
check("expected cases exact",
      "EXPECTED_CASES = 31" in code)
check("shrink guard exact",
      "if n != EXPECTED_CASES:" in code
      and 'print(f"FAIL case total {n} != {EXPECTED_CASES}")'
      in code)
check("extraction anchors exact",
      'a = src.index("let reload_stats")' in code
      and 'b = src.index("\\nlet insert_reloads f text", a)'
      in code
      and "pass_code = src[a:b]" in code)
check("env_flag stub spelling exact",
      "let env_flag name =" in code
      and 'match Sys.getenv_opt name with Some ("" | "0") '
      "| None -> false | Some _ -> true" in code)
check("func stub fields exact",
      "type func = { bounce : string;" in code
      and "const_regs : (int64, string) Hashtbl.t;" in code
      and "mutable reload_n : int }" in code)
check("mk defaults exact",
      '{ bounce = "v_bounce"; shadow_slots; reg_kind; '
      "carry_fields;" in code
      and "const_regs = Hashtbl.create 8; reload_n = 0 }"
      in code)
check("harness cases exact in order",
      re.findall(r'(?m)^\s*(?:\[\s*)?\(\s*"([a-z0-9-]+)",\s*(?:mk|fst)\b', text) == CASES,
      str(re.findall(r'(?m)^\s*(?:\[\s*)?\(\s*"([a-z0-9-]+)",\s*(?:mk|fst)\b', text)))
golden = read("test/reload_pass.golden.txt")
check("golden sections exact in order",
      re.findall(r"(?m)^=== (.+)$", golden) == CASES)
check("runner build exact",
      'compiler = shutil.which("ocamlopt") or '
      'shutil.which("ocamlc")' in code
      and 'print("reload pass no longer extracts cleanly:\\n"'
      " + r.stdout + r.stderr)" in code)
check("byte comparison exact",
      "if got.returncode or got.stdout != golden:" in code
      and 'n = golden.count("=== ")' in code)
check("summary and exit exact",
      'print(f"{n} synthetic bodies match the golden, '
      'fallback and refusals included")' in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/reload_pass_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/reload_pass_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
