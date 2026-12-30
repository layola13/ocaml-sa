#!/usr/bin/env python3
"""Audit: test/readable_names.py's switch contract is claimed.

test/readable_names.py is the acceptance gate for the
readable-names switch: reserved registers and labels spell
short by default (v_sh, v_ab, L_XR and kin) and
--readable-names / OCAML_SA_READABLE_NAMES=1 expands them at
the output boundary (v_shadow, v_argbuf, L_EXNRET).  It proves
the default text carries no long spelling, the readable text
carries no short spelling outside string literals and
comments, both have the same lines, a string literal spelling
v_sh stays data, the readable .sa ships no split index, and a
readable separate build still compiles and runs.  The claim
audit pins the frontend and README side; no audit referenced
the test itself.  Red probe 2026-12-31: disabling the
long-in-default, short-in-readable, literal-intact and
no-split-index checks left gitignore, script_surface,
python_source_surface, gate_coverage and ci_audit_wiring all
green -- the default could silently start shipping long
spelling, or literals could be expanded as code, and nothing
would say so.

Pinned, 2026-12-31:
- shebang, docstring claim and import surface exactly;
- HERE/FRONTEND paths and SHORT/LONG spelling tables exact;
- strip_strings_comments removes string literals (with
  backslash escapes) and // comments, has_ident is
  identifier-boundary aware;
- fixture literal spells v_sh v_ab L_XR as data, prints 42;
- default and --readable-names frontend runs check=True;
- no LONG name in default code, no SHORT ident in readable
  code, no L_XO_ labels or v_b_ bounce parameters remain;
- every LONG name present in readable code;
- same line count, readable strictly larger;
- string literal intact, readable .sa has no .idx;
- env spelling through compile.sh --separate compiles and
  runs printing the literal then 42, exit 0;
- failure shape: readable-names FAIL list and exit 1,
  success summary with byte and line counts;
- check total pinned: EXPECTED_TOTAL = 31 (5 LONG absent
  + 14 SHORT absent + L_XO/v_b 2 + 5 LONG present + line
  count/larger/literal/no-idx 4 + separate build/run 1),
  counted at 10 sites, mismatch joins problems and exits 1
  (red probe 2026-12-31: shrinking the SHORT loop by one
  left the runtime itself with no count to trip; only this
  audit turned red);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/readable_names_surface_audit.py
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
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


text = read("test/readable_names.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The readable-names switch: short '
                      'spelling by default, long on ask.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import re", "import subprocess",
          "import sys", "import tempfile"])
check("HERE FRONTEND paths exact",
      "HERE = os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'FRONTEND = os.path.join(HERE, '
          '"_build/default/bin/main.exe")' in code)
check("SHORT table exact",
      'SHORT = ["v_sh", "v_shs", "v_sht", "v_shn", "v_she", '
      '"v_sho",' in code
      and '"v_ab", "v_gc", "L_SH_OVER", "L_SH_OK", '
          '"L_SH_DONE",' in code
      and '"L_SH_GO", "L_SH_RET", "L_XR"]' in code)
check("LONG table exact",
      'LONG = ["v_shadow", "v_argbuf", "v_gcstate", '
      '"L_EXNRET", "L_EXNOK_"]' in code)
check("strip strings and comments exact",
      "def strip_strings_comments(text):" in code
      and 'if text[i] == \'"\':' in code
      and 'if text[i] == "\\\\":' in code
      and 'elif text.startswith("//", i):' in code
      and "out.append('\"\"')" in code)
check("has_ident boundary aware exact",
      "def has_ident(text, name):" in code
      and 'return re.search(r"(?<![A-Za-z0-9_])" + '
          're.escape(name) +' in code
      and 'r"(?![A-Za-z0-9_])", text) is not None' in code)
check("fixture literal is data exact",
      'work = tempfile.mkdtemp(prefix="readable-names-")'
      in code
      and "'let () = print_endline \"v_sh v_ab L_XR\";\\n'"
          in code
      and "'  print_int (b + 1); print_newline ()\\n')"
          in code)
check("both frontend runs check exact",
      'subprocess.run([FRONTEND, prog, "-o", short_sa], '
      'check=True)' in code
      and 'subprocess.run([FRONTEND, "--readable-names", '
          'prog, "-o", read_sa],' in code)
check("code views stripped exact",
      "short_code = strip_strings_comments(short)" in code
      and "read_code = strip_strings_comments(readable)"
          in code)
check("no long spelling in default exact",
      "for name in LONG:" in code
      and code.count("for name in LONG:") == 2
      and "if name in short_code:" in code
      and 'problems.append("default text carries long '
          'spelling " + name)' in code)
check("no short spelling in readable exact",
      "for name in SHORT:" in code
      and "if has_ident(read_code, name):" in code
      and 'problems.append("readable text keeps short '
          'spelling " + name)' in code)
check("no L_XO or v_b bounce remains exact",
      'if re.search(r"(?<![A-Za-z0-9_])L_XO_[0-9]", '
      'read_code):' in code
      and 'problems.append("readable text keeps L_XO_ '
          'labels")' in code
      and 'if re.search(r"(?<![A-Za-z0-9_])v_b_[0-9]", '
          'read_code):' in code
      and 'problems.append("readable text keeps v_b_ '
          'bounce parameters")' in code)
check("every long name present exact",
      "if name not in read_code:" in code
      and 'problems.append("readable text lacks " + name)'
          in code)
check("same lines and readable larger exact",
      'if short.count("\\n") != readable.count("\\n"):'
      in code
      and "if len(readable) <= len(short):" in code
      and 'problems.append("readable text is not larger '
          'than short text")' in code)
check("literal intact exact",
      'if \'"v_sh v_ab L_XR"\' not in readable:' in code
      and 'problems.append("string literal was expanded '
          'as if it were code")' in code)
check("readable ships no split index exact",
      'if os.path.exists(read_sa + ".idx"):' in code
      and 'problems.append("readable .sa ships a split '
          'index for short text")' in code)
check("env separate build exact",
      'env = dict(os.environ, OCAML_SA_READABLE_NAMES="1")'
      in code
      and 'r = subprocess.run([os.path.join(HERE, '
          '"compile.sh"), "--separate",' in code
      and "if r.returncode != 0:" in code)
check("separate build runs exact output",
      'out = subprocess.run([exe], capture_output=True, '
      'text=True)' in code
      and 'if out.stdout != "v_sh v_ab L_XR\\n42\\n" or '
          'out.returncode != 0:' in code)
check("failure shape exit 1 exact",
      "if problems:" in code
      and 'print("readable-names FAIL:")' in code
      and "return 1" in code)
check("success summary exact",
      'print("readable-names: short %d bytes, readable '
      '%d bytes, "' in code
      and '"same %d lines, literal intact, separate '
          'build runs"' in code
      and "return 0" in code
      and code[-1] == "sys.exit(main())")
check("check total gate exact",
      "EXPECTED_TOTAL = 31" in code
      and code.count("checks += 1") == 10
      and "checks = 0" in code
      and "if checks != EXPECTED_TOTAL:" in code
      and 'problems.append("check total %d != %d"' in code)
check("README scripts index lists this audit",
      "scripts/readable_names_surface_audit.py"
      in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/readable_names_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
