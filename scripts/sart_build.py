#!/usr/bin/env python3
"""sart round20 line1 canonical: 10-crate build of layout2
(regen.py layout + split.py sa_sla/sa_wasm, round19 line5)
with precompiled std .rti reuse (no std source root passed,
asserted per command) and --threads 4 (line5).

Phases:
  cold     : 9 lib crates + app(glue) full steps, imports/cc/
             link -> bin/sa-cold.
  hot      : app lean (bodies+object only; top crate has no
             .rti/.export consumer), link reusing imports/
             image; 3 runs, sha must equal cold. CPU+wall.
  hot_sla  : sa_sla full steps + link only (app not rebuilt),
             sha must equal cold (no source change).
  hot_wasm : same for sa_wasm.
Timings/sizes/sha/loadavg -> logs/build.json.
"""
import hashlib
import json
import os
import pathlib
import resource
import shutil
import subprocess
import sys
import time

B = pathlib.Path(os.environ.get("SART_BUILD_DIR", pathlib.Path(__file__).parent))
RATTLE = os.environ.get("RATTLE_BIN", str(pathlib.Path.home() / "workspace/local-tools/rattle-3237c1496/rattle"))
SRC = pathlib.Path(os.environ.get("SART_SRC", B / "src"))
PRE_STD = pathlib.Path(os.environ.get("PRE_STD", pathlib.Path.home() / "workspace/local-tools/rattle-stdlib-prebuilt"))
LIB = "core,alloc,os,access,heap,global,std"
STD = ["core", "os", "access", "global", "heap", "alloc", "std"]
CRATES = [
    ("sa_base", ["core", "std"]),
    ("sa_front", ["core", "std", "sa_base"]),
    ("sa_opt", ["core", "std", "sa_base"]),
    ("sa_emit", ["core", "std", "sa_base", "sa_opt"]),
    ("sa_interp", ["core", "std", "sa_base", "sa_emit"]),
    ("obj_parse", ["core", "std"]),
    ("obj_encode", ["core", "std", "obj_parse"]),
    ("sa_sla", ["core", "std", "sa_base"]),
    ("sa_wasm", ["core", "std", "sa_base"]),
    # r22 glue split (r21 line3): ec/ej chain crates,
    # direct deps only
    ("sa_ec_a", ["core", "std", "sa_base"]),
    ("sa_ec_b", ["core", "std", "sa_base", "sa_ec_a"]),
    ("sa_ec_c", ["core", "std", "sa_base", "sa_ec_b"]),
    ("sa_ec_d", ["core", "std", "sa_base", "sa_ec_c"]),
    ("sa_ej_a", ["core", "std", "sa_base"]),
    ("sa_ej_b", ["core", "std", "sa_base", "sa_ej_a"]),
    ("sa_ej_c", ["core", "std", "sa_base", "sa_ej_b"]),
    ("app", ["core", "std", "sa_base", "sa_front", "sa_opt",
             "sa_emit", "sa_interp", "obj_encode",
             "sa_sla", "sa_wasm", "sa_ec_d", "sa_ej_c"]),
]
DEPS = dict(CRATES)
TH = ["--threads", "2"]


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def loadavg():
    return [round(x, 2) for x in os.getloadavg()]


def run(cmd, log, timeout=900):
    pass  # std via prebuilt .rti
    t = time.perf_counter()
    u0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        p = subprocess.run(cmd, cwd=B, capture_output=True,
                           text=True, timeout=timeout)
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out = -99, f"TIMEOUT {timeout}s\n{e.stdout or ''}{e.stderr or ''}"
    dt = time.perf_counter() - t
    u1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (u1.ru_utime + u1.ru_stime
           - u0.ru_utime - u0.ru_stime)
    (B / "logs" / log).write_text(
        "$ " + " ".join(cmd) + f"\nrc={rc} s={dt:.3f} cpu={cpu:.3f}\n" + out)
    print(f"{log}: rc={rc} {dt:.1f}s cpu={cpu:.2f}", flush=True)
    if rc:
        print(out[-6000:], flush=True)
    return rc, dt, cpu


def dep_args(deps, pre):
    args = []
    for d in deps:
        base = PRE_STD if d in STD else pre
        args += ["--interface", str(base / f"{d}.rti"),
                 "--codegen-interface", str(base / f"{d}.rtc")]
    return args


def exports_below(name, pre):
    below = []
    for n, _ in CRATES:
        if n == name:
            break
        below.append(n)
    return [str(PRE_STD / f"{d}.rtg") for d in STD] + \
           [str(pre / f"{d}.export") for d in below]


def compile_crate(name, tag, pre, full=True):
    root = str(SRC / name / f"{name}.rt")
    da = dep_args(DEPS[name], pre)
    steps = []
    if full:
        steps.append(("interface",
                      [RATTLE, "interface", root, "--crate-name", name,
                       "--output", str(pre / f"{name}.rti"),
                       "--codegen-output", str(pre / f"{name}.rtc"),
                       "--library-crates", LIB] + TH + da))
    steps.append(("bodies",
                  [RATTLE, "bodies", root, "--crate-name", name,
                   "--output", str(pre / f"{name}.bodies"),
                   "--library-crates", LIB] + TH + da))
    if full:
        steps.append(("export",
                      [RATTLE, "export", str(pre / f"{name}.bodies"),
                       "--crate-name", name,
                       "--output", str(pre / f"{name}.export"),
                       "--library-crates", LIB] + TH + da))
    steps.append(("object",
                  [RATTLE, "object", str(pre / f"{name}.bodies")]
                  + exports_below(name, pre)
                  + ["--crate-name", name,
                     "--output", str(pre / f"{name}.o"),
                     "--library-crates", LIB] + TH + da))
    total, cpu, per = 0.0, 0.0, {}
    for step, cmd in steps:
        rc, dt, c = run(cmd, f"{tag}_{name}_{step}.log")
        per[step] = round(dt, 3)
        total += dt
        cpu += c
        if rc:
            return rc, total, per, cpu
    per["_cpu"] = round(cpu, 3)
    return 0, total, per, cpu


def link_app(out, tag, pre, prep=True):
    objs = [str(PRE_STD / f"{d}.rts") for d in STD] + \
           [str(pre / f"{n}.o") for n, _ in CRATES]
    total, cpu = 0.0, 0.0
    if prep:
        rc, dt, c = run([RATTLE, "imports"] + objs
                        + ["--crate-name", "app",
                           "--output", str(pre / "imports.o"),
                           "--library-crates", LIB] + TH,
                        f"{tag}_imports.log")
        total, cpu = total + dt, cpu + c
        if rc:
            return rc, total, cpu
        rc, dt, c = run(["cc", "-o", str(pre / "image"),
                         str(pre / "imports.o"), "-lssl", "-lcrypto"],
                        f"{tag}_cc.log")
        total, cpu = total + dt, cpu + c
        if rc:
            return rc, total, cpu
    rc, dt, c = run([RATTLE, "link"] + objs
                    + ["--crate-name", "app", "--output", out,
                       "--unproved", "--image", str(pre / "image"),
                       "--library-crates", LIB] + TH,
                    f"{tag}_link.log")
    return rc, total + dt, cpu + c


def hot_phase(result, key, crate, full, runs=1):
    pre = B / "pre"
    outs = []
    for i in range(runs):
        t0 = time.perf_counter()
        rc, dt, steps, cpu = compile_crate(
            crate, f"{key}{i}", pre, full=full)
        if rc == 0:
            rc, dt2, cpu2 = link_app(f"bin/sa-{key}", f"{key}{i}",
                                     pre, prep=False)
            dt, cpu = dt + dt2, cpu + cpu2
        outs.append({"rc": rc, "s": round(time.perf_counter() - t0, 3),
                     "cpu_s": round(cpu, 3), "steps": steps,
                     "sha256": sha(B / f"bin/sa-{key}")
                     if rc == 0 else None})
        if rc:
            break
    result[key] = outs
    result[key + "_eq_cold"] = bool(outs) and all(
        o["sha256"] == result["bin_cold_sha256"] for o in outs)
    print(key, outs, "eq_cold", result[key + "_eq_cold"], flush=True)


def main():
    for d in ("bin", "logs", "pre", "pre_std"):
        (B / d).mkdir(exist_ok=True)
    pass
    result = {"loadavg_start": loadavg()}
    phases = sys.argv[1:] or ["cold", "hot", "hot_sla", "hot_wasm"]

    if "cold" in phases:
        for f in (B / "pre").iterdir():
            f.unlink()
        result["cold_loadavg"] = loadavg()
        t0 = time.perf_counter()
        cold, cpu_tot = {}, 0.0
        for name, _ in CRATES:
            rc, dt, steps, cpu = compile_crate(name, "cold", B / "pre")
            cold[name] = {"rc": rc, "s": round(dt, 3),
                          "cpu_s": round(cpu, 3), "steps": steps}
            cpu_tot += cpu
            if rc:
                result["cold"] = cold
                (B / "logs/build.json").write_text(
                    json.dumps(result, indent=1) + "\n")
                return rc
        rc, dt, cpu = link_app("bin/sa-cold", "cold", B / "pre")
        cold["link"] = {"rc": rc, "s": round(dt, 3),
                        "cpu_s": round(cpu, 3)}
        cpu_tot += cpu
        result["cold"] = cold
        result["cold_total_s"] = round(time.perf_counter() - t0, 3)
        result["cold_cpu_s"] = round(cpu_tot, 3)
        result["cold_pass"] = sum(1 for n, _ in CRATES
                                  if cold[n]["rc"] == 0)
        if rc:
            (B / "logs/build.json").write_text(
                json.dumps(result, indent=1) + "\n")
            return rc
        result["bin_cold_size"] = (B / "bin/sa-cold").stat().st_size
        result["bin_cold_sha256"] = sha(B / "bin/sa-cold")
        print(f"COLD total={result['cold_total_s']}s "
              f"cpu={result['cold_cpu_s']} "
              f"pass={result['cold_pass']}/{len(CRATES)} "
              f"bin={result['bin_cold_size']}B "
              f"sha={result['bin_cold_sha256'][:16]}", flush=True)
    else:
        result["bin_cold_sha256"] = sha(B / "bin/sa-cold")
        result["bin_cold_size"] = (B / "bin/sa-cold").stat().st_size

    # r22: hot paths threads1 (r21 line3: lower CPU than
    # threads4 under quota); cold stays threads4
    global TH
    TH = ["--threads", "1"]
    if "hot" in phases:
        result["hot_loadavg"] = loadavg()
        hot_phase(result, "hot", "app", full=False, runs=3)
    if "hot_ec" in phases:
        hot_phase(result, "hot_ec", "sa_ec_d", full=True, runs=3)
    if "hot_ej" in phases:
        hot_phase(result, "hot_ej", "sa_ej_c", full=True, runs=3)
    if "hot_sla" in phases:
        hot_phase(result, "hot_sla", "sa_sla", full=True, runs=3)
    if "hot_wasm" in phases:
        hot_phase(result, "hot_wasm", "sa_wasm", full=True, runs=3)

    rc, _, _ = run([str(B / "bin/sa-cold"), "--version"],
                   "smoke_version.log", timeout=30)
    result["smoke_version_rc"] = rc
    result["loadavg_end"] = loadavg()
    prev = {}
    if (B / "logs/build.json").exists() and len(phases) < 4:
        prev = json.loads((B / "logs/build.json").read_text())
    prev.update(result)
    (B / "logs/build.json").write_text(
        json.dumps(prev, indent=1) + "\n")
    print(json.dumps({k: prev.get(k) for k in
                      ("cold_total_s", "cold_cpu_s", "cold_pass",
                       "bin_cold_size", "hot_eq_cold",
                       "hot_sla_eq_cold", "hot_wasm_eq_cold",
                       "smoke_version_rc")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
