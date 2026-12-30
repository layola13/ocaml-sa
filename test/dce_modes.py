#!/usr/bin/env python3
"""DCE tiers: full is the default, std is item reachability, no is off."""
import os, subprocess, sys
HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK=os.path.join(HERE,"test","_work","dce_modes"); os.makedirs(WORK,exist_ok=True)
EXE=os.path.join(HERE,"_build","default","bin","main.exe")
src=os.path.join(WORK,"prog.ml")
open(src,"w").write('let dead x = x + 12345\nlet () = print_endline "hi"\n')
def run(args,env=None):
    e=dict(os.environ); e.pop("OCAML_SA_DCE",None); e.pop("OCAML_SA_NO_DCE",None)
    if env: e.update(env)
    return subprocess.run(args,capture_output=True,env=e,timeout=180)
fails=[]; outs={}; checks=0
EXPECTED_TOTAL=12 # 3 tier builds + default + tier order + 3 compiles + 3 runs + bogus
for mode in ("full","std","no"):
    out=os.path.join(WORK,mode+".sa"); outs[mode]=out
    p=run([EXE,f"--dce={mode}","--dce-stats",src,"-o",out])
    checks+=1
    if p.returncode or f"dce[{mode}]:" not in p.stderr.decode():
        fails.append(f"{mode}: rc={p.returncode} {p.stderr.decode()[-300:]}")
out=os.path.join(WORK,"default.sa")
p=run([EXE,src,"-o",out])
checks+=1
if p.returncode or open(out,'rb').read()!=open(outs['full'],'rb').read():
    fails.append("default is not byte-identical to full")
lines={m:sum(1 for _ in open(outs[m])) for m in outs}
checks+=1
if not (lines['full'] < lines['std'] < lines['no']):
    fails.append(f"tier order wrong: {lines}")
for mode in ("full","std","no"):
    exe=os.path.join(WORK,"prog_"+mode)
    p=run([os.path.join(HERE,"compile.sh"),src,"-o",exe],{"OCAML_SA_DCE":mode})
    checks+=1
    if p.returncode:
        fails.append(f"compile {mode}: {p.stderr.decode()[-300:]}"); continue
    q=subprocess.run([exe],capture_output=True,timeout=30)
    checks+=1
    if q.returncode or q.stdout!=b"hi\n":
        fails.append(f"run {mode}: rc={q.returncode} out={q.stdout!r}")
p=run([EXE,"--dce=bogus",src,"-o",os.path.join(WORK,"x.sa")])
checks+=1
if p.returncode!=2 or b"unknown DCE mode" not in p.stderr:
    fails.append(f"unknown mode not loud: rc={p.returncode}")
if checks!=EXPECTED_TOTAL:
    fails.append(f"case total {checks} != {EXPECTED_TOTAL}")
if fails:
    print("dce-modes FAILED:"); [print(" "+f) for f in fails]; sys.exit(1)
print(f"dce-modes: {checks} checks, default=full, std/no run, lines {lines}")
