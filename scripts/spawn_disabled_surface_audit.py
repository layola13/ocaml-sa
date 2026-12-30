#!/usr/bin/env python3
"""Audit: test/spawn_disabled.py's disabled claim is claimed.

test/spawn_disabled.py holds the spawn transform in its
disabled state to both halves: the rule-v2 recognizer hits
the whitelist shapes with the right plan and refuses every
refused shape by exact reason name, and disabled means the
SA does not move byte for byte, no sa_unix_spawn extern
appears, and the program runs exactly as stock.  No audit
referenced the harness.  Red probe 2026-12-31: replacing
the exact-reasons comparison, the SA byte-identity, the
no-spawn-extern check and the stock differential with True
left scripts_catalog, ci_audit_wiring, gate_coverage,
python_source_surface, gitignore, script_surface,
test_catalog and workflow_surface all green -- the harness
could stop refusing, stop being disabled and stop
comparing and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- check/run harness shape and work dir exact;
- CASES table: 35 cases, hit shapes first then refusal
  shapes, every expected reason list exact (not contains);
- census run: OCAML_SA_SPAWN_CENSUS env, sites filtered to
  the cases file, sorted by line, enabled False and
  rule 2 on every site;
- per-case site is first fork at or after its start line,
  reasons exact and hit iff reasons empty;
- plans behind hits: stdio encodings, close order, flags
  16|2 (setsid adds 1, p-form adds 8), guards, cwd/pgid,
  devnull/closed stdio codes, empty-env execve shape;
- cfg_size 64 on every site;
- disabled output byte-identical census on vs off, and
  no sa_unix_spawn extern in the SA;
- runtime differential vs stock ocaml unix.cma: stdout,
  stderr and exit code all equal, silent 127 included in
  the runtime program shape;
- EXPECTED_TOTAL = 51 count gate (2 census + 35 CASES +
  9 plan + cfg-size/sa-identical/no-spawn/runtime pair)
  so a dropped check fails the total at runtime;
- summary shape and failure exit exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/spawn_disabled_surface_audit.py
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


text = read("test/spawn_disabled.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""The spawn transform in its disabled '
                      'state, held to both halves.')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import json", "import os", "import shutil",
          "import subprocess", "import sys"])
check("work dir and harness shape exact",
      'WORK = os.path.join(HERE, "test", "_work_spawn")' in code
      and "passed, failed = 0, []" in code
      and 'print("FAIL %s %s" % (name, detail))' in code)
check("hit cases exact",
      text.count('""", []),') == 9
      and '("pure_execv", """' in text
      and '("dup2_close_chdir_execve", """' in text
      and '("devnull_and_closed", """' in text
      and '("setsid", """' in text
      and '("empty_env_argv0_alias", """' in text
      and '("empty_cwd", """' in text
      and '("swap_stdio", """' in text
      and '("fork_exception_case", """' in text
      and '("exit_in_handler", """' in text)
check("refusal reasons exact",
      '""", ["silent-127"]),' in text
      and text.count('["r1-sh-fallback"]') == 2
      and '""", ["chdir-first"]),' in text
      and text.count('["exit-form"]') == 2
      and '""", ["child-write"]),' in text
      and '""", ["dup2-nonstd"]),' in text
      and '""", ["dup2-cloexec"]),' in text
      and '""", ["close-before-dup2"]),' in text
      and '""", ["devnull-not-closed"]),' in text
      and '""", ["chdir-ignored"]),' in text
      and '""", ["setsid-ignored"]),' in text
      and '""", ["failure-unprotected"]),' in text
      and '""", ["handler-narrow"]),' in text
      and text.count('["shared-state"]') == 2
      and '""", ["putenv"]),' in text
      and '""", ["signal-statement"]),' in text
      and '""", ["conditional-statement"]),' in text
      and '""", ["nul-or-empty-literal"]),' in text
      and '""", ["continues-ocaml"]),' in text
      and '""", ["continues-ocaml", "double-fork"]),' in text
      and '""", ["fork-shape"]),' in text
      and '""", ["duplicate-stdio"]),' in text
      and '""", ["child-openfile"]),' in text)
check("case count exact",
      text.count('", """') == 35)
check("runtime program shape exact",
      'Unix.execve "/bin/sh" [| "/bin/sh"; "-c"; '
      '"echo hit; echo err >&2" |]' in text
      and 'Printf.printf "silent=%d\\n" (wait pid);' in text
      and 'print_endline "child still runs OCaml"; '
          'Unix._exit 3' in text
      and 'Printf.printf "chdir-ignored=%d\\n" (wait pid)'
          in text)
check("cases module wrapping exact",
      'starts[name] = len(lines) + 1' in code
      and 'lines.append("module Case_%s = struct" % name)'
          in code
      and 'shutil.rmtree(WORK, ignore_errors=True)' in code)
check("census run exact",
      'main_exe = os.path.join(HERE, '
      '"_build/default/bin/main.exe")' in code
      and 'env={"OCAML_SA_SPAWN_CENSUS": census})' in code
      and 'check("cases-compile", r.returncode == 0, '
          'r.stderr[-400:])' in code)
check("census sites filtered and sorted exact",
      'sites = [s for s in sites if s["file"] == src]' in code
      and 'sites.sort(key=lambda s: s["line"])' in code)
check("census disabled rule exact",
      'check("census-disabled", all(s["enabled"] is False '
      'for s in sites)' in code
      and 'and all(s["rule"] == 2 for s in sites),' in code)
check("per-case site and exact reasons exact",
      'later = [s for s in sites if s["line"] >= starts[name]]'
          in code
      and 'check(name, s is not None and s["reasons"] == want'
          in code
      and 'and s["hit"] is (want == []),' in code)
check("plan stdio close flags exact",
      'check("plan-stdio", p["stdio"] == '
      '["from:r", "from:w", "from:w"], str(p["stdio"]))' in code
      and 'check("plan-close-order", p["close"] == ["r", "w"], '
          'str(p["close"]))' in code
      and 'check("plan-flags", p["flags"] == 16 | 2, '
          'str(p["flags"]))' in code)
check("plan guards cwd pgid exact",
      'check("plan-guards", p["guards"].count("fd>=3") == 2'
          in code
      and 'and "cwd-no-nul" in p["guards"] and '
          '"env-no-nul" in p["guards"],' in code
      and 'check("plan-cwd", p["cwd"] == "cwd" and '
          'p["pgid"] == 0)' in code)
check("plan devnull closed exact",
      'check("plan-devnull-closed", p["stdio_codes"] == '
      '[-2, -3, -1]' in code
      and 'and p["close"] == [], str(p["stdio_codes"]))' in code)
check("plan setsid and empty env exact",
      'check("plan-setsid-flags", p["flags"] == 16 | 2 | 1 '
      'and p["setsid"] is True)' in code
      and 'check("plan-empty-env", p["exec"]["kind"] == '
          '"execve"' in code
      and 'and p["exec"]["env"] != "inherit", str(p["exec"]))'
          in code)
check("plan p-form flags exact",
      'check("plan-p-flags", p["flags"] == 16 | 2 | 8,' in code)
check("cfg size exact",
      'check("cfg-size", all(s["cfg_size"] == 64 '
      'for s in sites))' in code)
check("sa identical disabled exact",
      'on = open(os.path.join(WORK, "cases.sa"), "rb").read()'
          in code
      and 'off = open(os.path.join(WORK, "cases-off.sa"), '
          '"rb").read()' in code
      and 'check("sa-identical", r.returncode == 0 '
          'and on == off,' in code)
check("no spawn extern exact",
      'check("no-spawn-extern", b"sa_unix_spawn" not in on)'
          in code)
check("runtime stock differential exact",
      'ref = run(["ocaml", "unix.cma", rt])' in code
      and 'check("runtime-build", r.returncode == 0, '
          '(r.stdout + r.stderr)[-400:])' in code
      and 'got.stdout == ref.stdout and got.stderr == '
          'ref.stderr' in code
      and 'and got.returncode == ref.returncode,' in code)
check("count gate total exact",
      "EXPECTED_TOTAL = 51" in code
      and "if passed + len(failed) != EXPECTED_TOTAL:" in code
      and 'failed.append("check-total-%d" % '
          '(passed + len(failed)))' in code)
check("summary and exit exact",
      'print("spawn-disabled: %d passed, %d failed%s"' in code
      and "return 1 if failed else 0" in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/spawn_disabled_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/spawn_disabled_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
