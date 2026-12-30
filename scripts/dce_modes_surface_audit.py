#!/usr/bin/env python3
"""Audit: test/dce_modes.py's DCE tier contract is claimed.

test/dce_modes.py is the acceptance gate for the DCE tiers the
user set 2026-12-25: full is the default, std is item
reachability, no is off, and an unknown mode fails loud with
exit 2.  It proves default output byte-identical to full, the
line-count order full < std < no on a program with a dead
function, and that all three tiers compile through compile.sh
(via OCAML_SA_DCE) and run.  No audit referenced it.  Red
probe 2026-12-31: disabling the tier-order check, the
default=full byte equality and the unknown-mode loudness
check left gitignore, script_surface, python_source_surface,
gate_coverage and ci_audit_wiring all green -- the default
could silently stop being full, or a bogus mode could start
succeeding, and nothing would say so.

Pinned, 2026-12-31:
- shebang, docstring claim and import surface exactly;
- HERE/WORK/EXE paths and the dead-function fixture exact;
- run() clears OCAML_SA_DCE and OCAML_SA_NO_DCE from the
  inherited env, applies overrides, timeout 180;
- each of full/std/no runs with --dce=<mode> --dce-stats and
  must exit 0 with the dce[<mode>]: stats line on stderr;
- default (no flag) output byte-identical to full;
- line counts strictly full < std < no;
- each tier compiles via compile.sh with OCAML_SA_DCE=<mode>
  and the binary runs printing exactly hi;
- --dce=bogus exits exactly 2 with unknown DCE mode;
- EXPECTED_TOTAL 12 pinned (3 tier builds + default + tier
  order + 3 compiles + 3 runs + bogus), six checks+=1 sites,
  case-total mismatch recorded as a failure before the
  summary, so a dropped or unexecuted check fails instead
  of shrinking the tier claims (red probe 2026-12-31: the
  file had no counter at all; deleting the tier-order
  check left a compiling file whose success summary shape
  was unchanged);
- failure shape: dce-modes FAILED list and exit 1, success
  summary line with the check count and the line counts;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dce_modes_surface_audit.py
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


text = read("test/dce_modes.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""DCE tiers: full is the default, std '
                      'is item reachability, no is off."""')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os, subprocess, sys"])
check("HERE WORK EXE paths exact",
      "HERE=os.path.dirname(os.path.dirname("
      "os.path.abspath(__file__)))" in code
      and 'WORK=os.path.join(HERE,"test","_work","dce_modes"); '
          'os.makedirs(WORK,exist_ok=True)' in code
      and 'EXE=os.path.join(HERE,"_build","default","bin",'
          '"main.exe")' in code)
check("dead-function fixture exact",
      'src=os.path.join(WORK,"prog.ml")' in code
      and "open(src,\"w\").write('let dead x = x + 12345\\n"
          "let () = print_endline \"hi\"\\n')" in code)
check("run clears inherited DCE env exact",
      "def run(args,env=None):" in code
      and 'e=dict(os.environ); e.pop("OCAML_SA_DCE",None); '
          'e.pop("OCAML_SA_NO_DCE",None)' in code
      and "if env: e.update(env)" in code
      and "return subprocess.run(args,capture_output=True,"
          "env=e,timeout=180)" in code)
check("fails outs checks and EXPECTED_TOTAL exact",
      "fails=[]; outs={}; checks=0" in code
      and "EXPECTED_TOTAL=12 # 3 tier builds + default + "
          "tier order + 3 compiles + 3 runs + bogus" in code
      and code.count("checks+=1") == 6
      and "if checks!=EXPECTED_TOTAL:" in code
      and 'fails.append(f"case total {checks} != '
          '{EXPECTED_TOTAL}")' in code)
check("three tiers run with stats exact",
      'for mode in ("full","std","no"):' in code
      and code.count('for mode in ("full","std","no"):') == 2
      and 'out=os.path.join(WORK,mode+".sa"); outs[mode]=out'
          in code
      and 'p=run([EXE,f"--dce={mode}","--dce-stats",src,'
          '"-o",out])' in code
      and 'if p.returncode or f"dce[{mode}]:" not in '
          'p.stderr.decode():' in code)
check("tier failure recorded with rc and stderr tail exact",
      'fails.append(f"{mode}: rc={p.returncode} '
      '{p.stderr.decode()[-300:]}")' in code)
check("default byte-identical to full exact",
      'out=os.path.join(WORK,"default.sa")' in code
      and 'p=run([EXE,src,"-o",out])' in code
      and "if p.returncode or open(out,'rb').read()!=open("
          "outs['full'],'rb').read():" in code
      and 'fails.append("default is not byte-identical to '
          'full")' in code)
check("tier line order strictly increasing exact",
      "lines={m:sum(1 for _ in open(outs[m])) for m in outs}"
      in code
      and "if not (lines['full'] < lines['std'] < "
          "lines['no']):" in code
      and 'fails.append(f"tier order wrong: {lines}")' in code)
check("each tier compiles via compile.sh env exact",
      'exe=os.path.join(WORK,"prog_"+mode)' in code
      and 'p=run([os.path.join(HERE,"compile.sh"),src,"-o",'
          'exe],{"OCAML_SA_DCE":mode})' in code
      and 'fails.append(f"compile {mode}: '
          '{p.stderr.decode()[-300:]}"); continue' in code)
check("each tier binary runs printing hi exact",
      "q=subprocess.run([exe],capture_output=True,timeout=30)"
      in code
      and 'if q.returncode or q.stdout!=b"hi\\n":' in code
      and 'fails.append(f"run {mode}: rc={q.returncode} '
          'out={q.stdout!r}")' in code)
check("unknown mode loud exit 2 exact",
      'p=run([EXE,"--dce=bogus",src,"-o",os.path.join(WORK,'
      '"x.sa")])' in code
      and 'if p.returncode!=2 or b"unknown DCE mode" not in '
          'p.stderr:' in code
      and 'fails.append(f"unknown mode not loud: '
          'rc={p.returncode}")' in code)
check("failure shape exit 1 exact",
      "if fails:" in code
      and 'print("dce-modes FAILED:"); [print(" "+f) for f '
          'in fails]; sys.exit(1)' in code)
check("success summary exact",
      code[-1] == 'print(f"dce-modes: {checks} checks, '
                  'default=full, std/no run, lines {lines}")')
check("README scripts index lists this audit",
      "scripts/dce_modes_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/dce_modes_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
