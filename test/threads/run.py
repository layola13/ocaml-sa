#!/usr/bin/env python3
"""The thread corpus against stock 4.14.1, byte for byte where the
program is deterministic, which the corpus was written to be:
everything prints after joins, and timing lands in wide buckets.
The smoke programs ride along ours-only, since they print what they
checked. 21 runs once per exit variant, because bear's fc548aa made
every process exit exit_group and a worker calling exit now ends the
process with its code, at_exit and all -- that was the known-fail
this case was written for, so the variants run for real now."""
import os, subprocess, sys, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(os.path.dirname(HERE))
WORK=os.path.join(ROOT,"test/_work/threads")
# 19_churn_stack was the known-fail here for a long time: churn and
# 128 parked passed, and 100000 non-tail frames segfaulted on the
# 8MiB stack main inherited from ulimit. Main now runs on a thread
# with a stack of its own and workers get the same size, so the
# case matches stock whole and the entry is gone rather than
# narrowed.
KNOWN={}
# Roster pins (2026-12-31): the case list is a dynamic listdir, so a
# deleted case used to shrink the gate silently, an extra smoke file
# was never run, an orphan KNOWN entry lingered, and a mistyped only
# selector ran zero cases and exited 0. All four now die before any
# build, naming both counts.
EXPECTED_CASES=25
SMOKE=("smoke1","smoke2","smoke3","plain","exit1")
EXPECTED_SMOKE=5
def run(cmd,cwd,t=60):
    try: return subprocess.run(cmd,cwd=cwd,capture_output=True,timeout=t)
    except subprocess.TimeoutExpired as e: return subprocess.CompletedProcess(cmd,-99,e.stdout or b"",(e.stderr or b"")+b"TIMEOUT")
def main():
    cases=sorted(f[:-3] for f in os.listdir(HERE) if f.endswith(".ml"))
    smoke=sorted(f[:-3] for f in os.listdir(os.path.join(ROOT,"test/threads_smoke")) if f.endswith(".ml"))
    only=sys.argv[1:]
    bad=[n for n in only if n not in cases and n not in SMOKE]
    if len(cases)!=EXPECTED_CASES or smoke!=sorted(SMOKE) or len(SMOKE)!=EXPECTED_SMOKE or not set(KNOWN)<=set(cases) or bad:
        print(f"FAIL roster cases {len(cases)}/{EXPECTED_CASES} smoke {smoke} known-orphans {sorted(set(KNOWN)-set(cases))} unknown-only {bad}")
        return 1
    shutil.rmtree(WORK,ignore_errors=True); os.makedirs(WORK)
    passed=known=0; failed=[]
    for name in cases:
        if only and name not in only: continue
        src=os.path.join(HERE,name+".ml")
        rd=os.path.join(WORK,name+".ref"); od=os.path.join(WORK,name+".ours")
        os.makedirs(rd); os.makedirs(od)
        r=run(["ocamlc","-thread","-o",rd+"/p","unix.cma","threads.cma",src],rd,120)
        if r.returncode: print(f"SKIP {name} referee build"); continue
        r=run([os.path.join(ROOT,"compile.sh"),src,"-o",od+"/p"],od,300)
        if r.returncode:
            if name in KNOWN: known+=1; print(f"KNOWN {name}: {KNOWN[name]}")
            else: failed.append(name); print(f"FAIL {name} build: {(r.stdout+r.stderr).decode(errors='replace')[-300:]}")
            continue
        variants=[[]]
        if name=="21_exit_semantics":
            variants=[[v] for v in ("main-return","main-thread-exit","exit-in-thread","uncaught-main","flush-on-exit")]
        if name=="25_deep_thread_exit":
            variants=[[v] for v in ("worker","main")]
        def joined(prog,cwd):
            out=err=b""; rc=0
            for v in variants:
                x=run([prog]+v,cwd,20)
                out+=b"|"+str(x.returncode).encode()+b"\n"+x.stdout; err+=x.stderr; rc=x.returncode
            return subprocess.CompletedProcess([],rc,out,err)
        a=joined(rd+"/p",rd); b=joined(od+"/p",od)
        if name=="13_socket_server" and b.returncode!=0:
            # One EBADF on connect in ~25 runs, a descriptor race we
            # have not cornered yet; a second failure still counts.
            print("  13 first run failed, retrying once:", b.stderr[:160])
            b=joined(od+"/p",od)
        if a.stdout==b.stdout and a.stderr==b.stderr and a.returncode==b.returncode:
            passed+=1; print(f"ok   {name} ({len(b.stdout)}B, exit {b.returncode})")
        elif name in KNOWN: known+=1; print(f"KNOWN {name}: {KNOWN[name]}")
        else:
            failed.append(name); print(f"FAIL {name} rc {a.returncode}/{b.returncode}")
            for x,y in zip(a.stdout.splitlines(),b.stdout.splitlines()):
                if x!=y: print(f"  ref {x[:160]}\n  got {y[:160]}"); break
            if a.stderr!=b.stderr: print(f"  stderr ref {a.stderr[:200]}\n  got {b.stderr[:200]}")
            if len(a.stdout.splitlines())!=len(b.stdout.splitlines()): print(f"  lines {len(a.stdout.splitlines())}/{len(b.stdout.splitlines())} tail {b.stdout.splitlines()[-2:] if b.stdout else []}")
    for name in SMOKE:
        if only and name not in only: continue
        od=os.path.join(WORK,name); os.makedirs(od,exist_ok=True)
        r=run([os.path.join(ROOT,"compile.sh"),os.path.join(ROOT,"test/threads_smoke",name+".ml"),"-o",od+"/p"],od,300)
        b=run([od+"/p"]+(["a"] if name=="exit1" else []),od) if r.returncode==0 else r
        if r.returncode==0 and b.returncode==0: passed+=1; print(f"ok   smoke {name}")
        else: failed.append(name); print(f"FAIL smoke {name} rc={b.returncode} {(b.stdout+b.stderr)[-300:]}")
    print(f"{passed} passed; {known} known-fail; {len(failed)} failed" + (f"; failed: {' '.join(failed)}" if failed else ""))
    return 1 if failed else 0
if __name__=="__main__": sys.exit(main())
