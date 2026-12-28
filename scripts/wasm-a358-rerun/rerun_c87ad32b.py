#!/usr/bin/env python3
"""One-click rerun for the c87ad32b wasm test head.

Originally the a35817d3 kit (muse dispatch 103214); re-pinned to
c87ad32b / 319 by muse ruling 103244 (supersedes the a358 315 pin).

Two legs, both gated on MemAvailable >= 3 GiB (backend ococ compile
peaked at 2274 MiB RSS; test_wasm alone is lighter but the gate is the
agreed trigger, do not lower it silently):

1. test_wasm at c87ad32b (layola13/ocaml-sci, branch
   komodo-fs-extern-local; a35817d3 + a73542b9 free-list size
   classes + c87ad32b code-section structured/coalesce): clean
   detached worktree, dune build -j1 test/test_wasm.exe, run it
   with SA_WASM_NO_STRUCTURED and SA_WASM_NO_COALESCE explicitly
   removed from the environment (muse 103223), expect exactly
   "319 passed; 0 failed" and the eight checks added across
   a35817d3/a73542b9/c87ad32b present as ok.
2. alloc/reserve trace of ococ.wasm --version (existing wasm-v1 build,
   backend 614be22a + local patch, frontend feat/wasm-v1-20261228
   7b3f940, env GC_MAX_KB=65536 GC_HEAP_KB=8192): every host mmap /
   mprotect and every linear-memory grow is logged, then classified
   against the three 32 MiB-class frontend reservations (major marker
   stack 33558528, major ephemeron list 33558528, main stack
   33554432). This leg answers where those three land (host mmap vs
   in-wasm bump); it does NOT measure a35817d3's alloc/release reuse,
   which leg 1's churn checks cover. Rebuilding ococ.wasm with the
   c87ad32b backend (no NO_STRUCTURED/NO_COALESCE, code-section
   -22% extrapolation to verify) is a separate heavy step
   (frontend SA not kept).

Modes:
  --self-check   parsers/classifier/gate on synthetic fixtures only.
                 No build, no node, safe at any memory level.
  --check-only   report environment and gate state, run nothing heavy.
                 Exit 3 while the memory gate is unmet.
  (default)      run both legs, write logs + summary.md under --out.
                 Refuses (exit 3) below the memory gate; --force is
                 deliberately not offered.

Exit codes: 0 pass, 1 verdict mismatch, 2 environment/setup error,
3 memory gate unmet.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

TEST_HEAD = "c87ad32b477f2b700e62b5af72c9d0f64e0c22ce"
FROZEN = "614be22a67c98cf42d9ada2f0f32a2b034835e4f"
TEST_BRANCH = "komodo-fs-extern-local"
FROZEN_BRANCH = "xiaohuoche-sa-wasm"
EXPECTED_PASSED = 319
NEW_CHECKS = [
    "alloc release reuse pages bounded",
    "mem alloc release churn bounded",
    "mem alloc release reuse zeroed homeslot",
    "mem release nonroot noop",
    "mem sizeclass exact bucket preserves large",
    "mem sizeclass doublefree small rejected",
    "mega structured interval-coalesce runs",
    "mega counted structured",
]
# Frontend wasm-v1 profile at cap 64 MiB (evidence wasm-runtime-mem-20261228).
THREE_32MIB = {
    "major marker stack": 33558528,
    "major ephemeron list": 33558528,
    "main stack": 33554432,
}
FIRST5_MMAP_SUM = 71575976          # 68.260 MiB, run-version4.log
BASELINE_FINAL_BYTES = 214630400    # 204.6875 MiB after --version
BASELINE_INSTANTIATE_BYTES = 3014656  # 2.875 MiB
GATE_KB = 3 * 1024 * 1024
EXPECTED_WASM_SIZE = 115584545  # wasm-v1 ococ.wasm, leg-2 caliber pin


def mem_available_kb():
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    raise RuntimeError("MemAvailable not found in /proc/meminfo")


def gate_ok(avail_kb, gate_kb=GATE_KB):
    return avail_kb >= gate_kb


def parse_test_wasm(text):
    """Return (passed, failed, ok_names, fail_names) or raise ValueError."""
    m = list(re.finditer(r"^(\d+) passed; (\d+) failed\s*$", text, re.M))
    if not m:
        raise ValueError("no 'N passed; M failed' summary line")
    passed, failed = int(m[-1].group(1)), int(m[-1].group(2))
    ok = re.findall(r"^ok\s+(.+?)\s*$", text, re.M)
    bad = re.findall(r"^FAIL\s+(.+?)(?:\s+\(.*\))?\s*$", text, re.M)
    return passed, failed, ok, bad


def verdict_test_wasm(text):
    passed, failed, ok, bad = parse_test_wasm(text)
    problems = []
    if (passed, failed) != (EXPECTED_PASSED, 0):
        problems.append(f"expected {EXPECTED_PASSED} passed; 0 failed, "
                        f"got {passed} passed; {failed} failed")
    if bad:
        problems.append("FAIL lines: " + ", ".join(bad))
    if len(ok) != passed:
        problems.append(f"ok lines {len(ok)} != passed {passed}; "
                        "summary without matching ok lines is not a pass")
    dup = sorted({n for n in ok if ok.count(n) > 1})
    if dup:
        problems.append("duplicate ok lines: " + ", ".join(dup))
    for name in NEW_CHECKS:
        if name not in ok:
            problems.append(f"c87ad32b check missing/not ok: {name}")
    return problems


def classify_trace(summary):
    """summary: dict from trace-version.mjs final [trace-summary] line.

    Returns (lines, problems). The three 32 MiB reservations are
    expected NOT to appear as host mmap lens (revised split: static
    2.875 + mmap 68.3 + non-mmap bump 133.5 = 204.6875 MiB); if one
    does appear, that is a finding to report, not silently pass.
    """
    lines, problems = [], []
    mmaps = summary["mmap_calls"]
    lens = [c["len"] for c in mmaps]
    lines.append(f"mmap calls: {len(mmaps)}, lens={lens}")
    lines.append(f"first5 mmap sum: {sum(lens[:5])}B "
                 f"(baseline {FIRST5_MMAP_SUM}B)")
    extra_large = [n for n in lens[5:] if n >= 1048576]
    if extra_large:
        problems.append(f"mmap beyond first five with len>=1MiB: "
                        f"{extra_large}; caliber changed (README: "
                        "sixth large mmap must be reported loudly)")
    if sum(lens[:5]) != FIRST5_MMAP_SUM:
        problems.append("first five mmap lens diverge from v1 baseline; "
                        "caliber changed, do not compare totals directly")
    for label, size in THREE_32MIB.items():
        hit = [c for c in mmaps if c["len"] == size]
        lines.append(f"{label} {size}B: "
                     + (f"host mmap x{len(hit)}" if hit
                        else "no host mmap (in-wasm bump/reserve)"))
        if hit:
            problems.append(f"{label} arrived as host mmap; revised "
                            "68.3/133.5 split needs rework")
    inst, final = summary.get("instantiate_bytes"), summary.get("final_bytes")
    def mib(n):
        return f"{n/1048576:.4f}MiB" if isinstance(n, (int, float)) else "n/a"
    lines.append(f"linear: instantiate {inst}B ({mib(inst)}), "
                 f"final {final}B ({mib(final)}), "
                 f"heap_ptr {summary.get('heap_ptr')}, "
                 f"grows {summary.get('grows')}")
    if summary.get("instantiate_error"):
        problems.append("instantiate threw: "
                        f"{summary['instantiate_error']}; no guest ran, "
                        "mmap/grow lines above are partial evidence only")
    if summary.get("missing_hooks"):
        problems.append(f"host hooks missing, not traced: "
                        f"{summary['missing_hooks']}; mmap lens above "
                        "are incomplete, caliber broken")
    if summary.get("grow_failures"):
        problems.append(f"memory grow failures: "
                        f"{summary['grow_failures']}; linear-memory "
                        "caliber broken")
    mmap_errors = [c for c in mmaps if c.get("error")]
    if mmap_errors:
        problems.append(f"host mmap threw x{len(mmap_errors)}: "
                        f"{[c['error'] for c in mmap_errors]}")
    if summary.get("guest_out_truncated"):
        problems.append("guest_out truncated at 64KiB in trace runner; "
                        "--version output caliber changed")
    if inst != BASELINE_INSTANTIATE_BYTES:
        problems.append(f"instantiate byteLength {inst} != baseline "
                        f"{BASELINE_INSTANTIATE_BYTES}")
    if final != BASELINE_FINAL_BYTES:
        delta = (final - BASELINE_FINAL_BYTES
                 if isinstance(final, (int, float)) else "n/a")
        problems.append(f"final byteLength {final} != baseline "
                        f"{BASELINE_FINAL_BYTES} "
                        f"(delta {delta}B); "
                        "same-caliber rerun must match or explain")
    if summary.get("guest_out", "").find("opencode v2.6.6") < 0:
        problems.append("guest --version output lacks 'opencode v2.6.6': "
                        + repr(summary.get("guest_out", "")[:200]))
    if summary.get("threw"):
        problems.append(f"guest main threw: {summary['threw']}")
    if summary.get("exit_code") != 0:
        problems.append(f"guest exit_code={summary.get('exit_code')!r} "
                        "(must be exactly 0; None means main threw or "
                        "never returned a code)")
    if summary.get("heap_ptr", -1) in (-1, None):
        problems.append("heap_ptr missing (-1): sa_heap_ptr export "
                        "absent, trace caliber broken")
    return lines, problems


def run(cmd, log_path=None, timeout=None, env=None, cwd=None):
    print("+", " ".join(cmd), flush=True)
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, env=env, cwd=cwd)
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        rc = 124
        out = ((e.stdout or b"").decode("utf-8", "replace")
               if isinstance(e.stdout, bytes) else (e.stdout or ""))
        out += ((e.stderr or b"").decode("utf-8", "replace")
                if isinstance(e.stderr, bytes) else (e.stderr or ""))
        out += f"\n[rerun] TIMEOUT after {timeout}s\n"
    wall = time.time() - t0
    if log_path:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(out)
            f.write(f"\n[rerun] rc={rc} wall={wall:.1f}s\n")
    print(f"  rc={rc} wall={wall:.1f}s")
    return rc, out


def find_dune():
    for cand in (os.environ.get("DUNE"), shutil.which("dune"),
                 os.path.expanduser("~/workspace/toolchain/usr/bin/dune")):
        if cand and os.path.exists(cand):
            return cand
    return None


def self_check():
    fails = []

    def check(name, cond):
        print(("ok   " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    good = "\n".join([f"ok   check {i}" for i in range(311)]
                     + [f"ok   {n}" for n in NEW_CHECKS]
                     + ["319 passed; 0 failed"])
    check("319 fixture passes", verdict_test_wasm(good) == [])
    check("318 fixture rejected",
          verdict_test_wasm(good.replace("319 passed", "318 passed")) != [])
    check("315 (old a358 pin) fixture rejected",
          verdict_test_wasm(good.replace("319 passed", "315 passed")) != [])
    check("missing new check rejected",
          verdict_test_wasm(good.replace(NEW_CHECKS[0], "renamed")) != [])
    check("FAIL line rejected",
          verdict_test_wasm(good + "\nFAIL boom  (detail)") != [])
    try:
        parse_test_wasm("no summary here")
        check("missing summary raises", False)
    except ValueError:
        check("missing summary raises", True)

    base = {
        "mmap_calls": [{"len": n} for n in
                       (1313192, 4096, 67108864, 1052672, 2097152)],
        "instantiate_bytes": BASELINE_INSTANTIATE_BYTES,
        "final_bytes": BASELINE_FINAL_BYTES,
        "heap_ptr": 210096128, "grows": 9,
        "guest_out": "opencode v2.6.6\n", "exit_code": 0,
    }
    lines, problems = classify_trace(base)
    check("baseline trace fixture passes", problems == [])
    check("three 32MiB classified as bump",
          sum("in-wasm bump" in l for l in lines) == 3)
    bad = dict(base, mmap_calls=base["mmap_calls"] + [{"len": 33558528}])
    check("32MiB host mmap flagged", classify_trace(bad)[1] != [])
    bad2 = dict(base, final_bytes=BASELINE_FINAL_BYTES + 1048576)
    check("final byteLength drift flagged", classify_trace(bad2)[1] != [])
    check("ok-count mismatch rejected",
          verdict_test_wasm("\n".join(
              [f"ok   {n}" for n in NEW_CHECKS]
              + ["319 passed; 0 failed"])) != [])
    check("duplicate ok rejected",
          verdict_test_wasm(good.replace("ok   check 1", "ok   check 0")) != [])
    bad3 = dict(base, mmap_calls=base["mmap_calls"] + [{"len": 10485760}])
    check("sixth large mmap flagged", classify_trace(bad3)[1] != [])
    check("threw flagged even with version output",
          classify_trace(dict(base, threw="boom", exit_code=None))[1] != [])
    check("exit_code None flagged",
          classify_trace(dict(base, exit_code=None))[1] != [])
    check("heap_ptr -1 flagged",
          classify_trace(dict(base, heap_ptr=-1))[1] != [])
    check("missing host hook flagged",
          classify_trace(dict(base, missing_hooks=["mprotect"]))[1] != [])
    check("grow failure flagged",
          classify_trace(dict(base, grow_failures=1))[1] != [])
    check("mmap error record flagged",
          classify_trace(dict(base, mmap_calls=[
              dict(c, error="boom") if i == 0 else c
              for i, c in enumerate(base["mmap_calls"])]))[1] != [])
    check("instantiate error flagged, None bytes do not crash",
          classify_trace(dict(base, instantiate_error="boom-inst",
                              instantiate_bytes=None,
                              final_bytes=None))[1] != [])
    check("gate: 0.48GiB blocked", not gate_ok(480 * 1024))
    check("gate: 3GiB passes", gate_ok(GATE_KB))
    check("constants pinned",
          TEST_HEAD.startswith("c87ad32b") and len(TEST_HEAD) == 40
          and FROZEN.startswith("614be22a") and EXPECTED_PASSED == 319
          and len(NEW_CHECKS) == 8)
    print(f"self-check: {'PASS' if not fails else 'FAIL ' + str(fails)}")
    return 0 if not fails else 1


def check_only(args):
    avail = mem_available_kb()
    print(f"MemAvailable {avail}kB ({avail/1048576:.2f}GiB), "
          f"gate {GATE_KB/1048576:.0f}GiB: "
          f"{'OPEN' if gate_ok(avail) else 'BLOCKED'}")
    print("dune:", find_dune() or "NOT FOUND")
    print("node:", shutil.which("node") or "NOT FOUND")
    for label, path in (("backend repo", args.backend_repo),
                        ("evidence dir", args.evidence_dir)):
        print(label, path, "exists" if os.path.isdir(path) else "MISSING")
    wasm = os.path.join(args.evidence_dir, "ococ.wasm")
    size = os.path.getsize(wasm) if os.path.exists(wasm) else None
    print("ococ.wasm", size if size is not None else "MISSING",
          "" if size == EXPECTED_WASM_SIZE
          else f"!= pinned {EXPECTED_WASM_SIZE} (leg-2 caliber drift)")
    for name in ("ococ.wasm.glue.mjs", "host.mjs"):
        fp = os.path.join(args.evidence_dir, name)
        print(name, os.path.getsize(fp) if os.path.exists(fp) else "MISSING")
    if os.path.isdir(args.backend_repo):
        rc = subprocess.run(
            ["git", "-C", args.backend_repo, "cat-file", "-e",
             TEST_HEAD + "^{commit}"], capture_output=True).returncode
        print("c87ad32b object in backend repo:",
              "present" if rc == 0 else "MISSING (fetch before gate run)")
    return 0 if gate_ok(avail) else 3


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-check", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--backend-repo", default=os.path.expanduser(
        "~/workspace/projects/ocaml-sci-wasm-komodo"))
    ap.add_argument("--evidence-dir", default=os.path.expanduser(
        "~/workspace/projects/komodo-evidence/wasm-v1-20261228"))
    ap.add_argument("--out", default="c87ad32b-rerun-out")
    ap.add_argument("--skip-remote", action="store_true",
                    help="skip ls-remote head verification (offline)")
    ap.add_argument("--skip-trace", action="store_true")
    args = ap.parse_args()

    if args.self_check:
        return self_check()
    if args.check_only:
        return check_only(args)

    avail = mem_available_kb()
    if not gate_ok(avail):
        print(f"REFUSE: MemAvailable {avail/1048576:.2f}GiB < 3GiB gate; "
              "not hard-running. Rerun when the gate opens.",
              file=sys.stderr)
        return 3
    dune = find_dune()
    if not dune or not shutil.which("node"):
        print("REFUSE: dune or node not found", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)
    summary, problems = [], []

    if not args.skip_remote:
        rc, out = run(["git", "-C", args.backend_repo, "ls-remote",
                       "origin", f"refs/heads/{TEST_BRANCH}",
                       f"refs/heads/{FROZEN_BRANCH}"],
                      os.path.join(args.out, "ls-remote.log"), timeout=120)
        if rc != 0:
            problems.append(f"ls-remote failed rc={rc}; heads unverified, "
                            "not a head-moved verdict")
            return finish(args, summary, problems)
        heads = dict((l.split()[1].rsplit("/", 1)[-1], l.split()[0])
                     for l in out.splitlines() if len(l.split()) == 2)
        summary.append(f"remote {TEST_BRANCH}={heads.get(TEST_BRANCH)}")
        summary.append(f"remote {FROZEN_BRANCH}={heads.get(FROZEN_BRANCH)}")
        if heads.get(TEST_BRANCH) != TEST_HEAD:
            problems.append("remote test head moved off c87ad32b; "
                            "stop and re-dispatch, do not chase")
        if heads.get(FROZEN_BRANCH) != FROZEN:
            problems.append("frozen candidate 614be22a drifted")
        if problems:
            return finish(args, summary, problems)

    if args.skip_remote:
        summary.append("SKIPPED remote head verification (--skip-remote); "
                       "PASS here does not cover head pinning")
    if args.skip_trace:
        summary.append("SKIPPED trace leg (--skip-trace); PASS here "
                       "covers leg 1 only")
    wt = os.path.join(args.out, "ocaml-sci-c87ad32b")
    if os.path.exists(wt):
        print(f"REFUSE: {wt} already exists; inspect/remove by hand",
              file=sys.stderr)
        return 2
    rc, _ = run(["git", "-C", args.backend_repo, "worktree", "add",
                 "--detach", os.path.abspath(wt), TEST_HEAD],
                os.path.join(args.out, "worktree.log"), timeout=300)
    if rc != 0:
        return 2
    env = dict(os.environ)
    for var in ("SA_WASM_NO_STRUCTURED", "SA_WASM_NO_COALESCE"):
        env.pop(var, None)
    env["PATH"] = os.path.dirname(dune) + os.pathsep + env.get("PATH", "")
    rc, _ = run([dune, "build", "-j1", "test/test_wasm.exe"],
                os.path.join(args.out, "dune-build.log"),
                timeout=1800, env=env, cwd=wt)
    if rc != 0:
        problems.append("dune build test_wasm failed")
        return finish(args, summary, problems)
    exe = os.path.join(wt, "_build/default/test/test_wasm.exe")
    run_env = dict(env)
    for var in ("SA_WASM_NO_STRUCTURED", "SA_WASM_NO_COALESCE"):
        run_env.pop(var, None)
    summary.append("test_wasm env: SA_WASM_NO_STRUCTURED and "
                   "SA_WASM_NO_COALESCE removed")
    rc, out = run([exe], os.path.join(args.out, "test_wasm.log"),
                  timeout=1800, env=run_env, cwd=wt)
    try:
        problems += verdict_test_wasm(out)
        passed, failed, _, _ = parse_test_wasm(out)
        summary.append(f"test_wasm: {passed} passed; {failed} failed "
                       f"(rc={rc})")
    except ValueError as e:
        problems.append(f"test_wasm output unparsable: {e} (rc={rc})")
    if rc != 0:
        problems.append(f"test_wasm exit code {rc}")

    if not args.skip_trace:
        here = os.path.dirname(os.path.abspath(__file__))
        rc, out = run(["node", os.path.join(here, "trace-version.mjs"),
                       args.evidence_dir],
                      os.path.join(args.out, "trace-version.log"),
                      timeout=600)
        m = [l for l in out.splitlines()
             if l.startswith("[trace-summary] ")]
        if rc != 0 or not m:
            problems.append(f"trace runner failed rc={rc}, "
                            "see trace-version.log")
        else:
            trace = json.loads(m[-1][len("[trace-summary] "):])
            lines, tproblems = classify_trace(trace)
            summary += lines
            problems += tproblems
    return finish(args, summary, problems)


def finish(args, summary, problems):
    verdict = "PASS" if not problems else "FAIL"
    text = (f"# c87ad32b rerun verdict: {verdict}\n\n"
            + "\n".join("- " + s for s in summary)
            + ("\n\nProblems:\n" + "\n".join("- " + p for p in problems)
               if problems else "\n\nNo problems.\n"))
    with open(os.path.join(args.out, "summary.md"), "w",
              encoding="utf-8") as f:
        f.write(text)
    print(text)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
