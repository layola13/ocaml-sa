#!/usr/bin/env python3
"""GC pressure: the same programs, collected far more often than any
real run would collect them, with the dead space poisoned.

This harness exists for the moving collector, and it was built and
stood up against the non-moving one on purpose. A missed write
barrier or a stale register does not crash a program; it lets the
program read an old object occasionally, and the only systematic
defence is to collect so often, and poison what was left behind so
thoroughly, that "occasionally" becomes "in this run, loudly". If
the harness itself were new on the day the minor collector lands,
every red would have two suspects.

The knobs are environment variables the runtime parses at startup,
and their names and meanings are the contract the collector lines
build against:

  OCAML_SA_GC_NURSERY_KB=n     a nursery of n KiB. Today, with one
                               non-moving heap, it collects whenever
                               n KiB have been allocated since the
                               last collection, which is the trigger
                               that nursery would produce. The
                               generational collector sizes the real
                               nursery from it and caps Gc.set
                               minor_heap_size at it, so a program
                               that tunes its own nursery cannot tune
                               its way out of the pressure.
  OCAML_SA_GC_MINOR_EVERY=n    a minor collection before every n-th
                               allocation. Today that is the one full
                               collection this heap has.
  OCAML_SA_GC_POISON=1         dead blocks filled with 0x5a. The
                               moving collector also poisons the
                               whole from-space after a minor and the
                               old reservation's successor after a
                               compact.
  OCAML_SA_GC_REMEMBERED_MAX=n remembered-set capacity in entries,
                               so the overflow path (a linear scan of
                               the major heap) can be forced with a
                               tiny number instead of trusted.
                               Generational only.
  OCAML_SA_GC_SLICE_WORDS=n    a cap on incremental major work per
                               slice, so a marking cycle can be made
                               to span many minors. Generational
                               only.
  OCAML_SA_GC_VERBOSE=1        one line per collection on stderr,
                               "ocaml-sa gc: collect ..." for a major
                               or full collection and "ocaml-sa gc:
                               minor ..." for a minor. The harness
                               counts these, so the prefixes matter.

Whether the binary under test is generational is probed, not assumed:
a small program churns, calls Gc.minor and prints minor_collections.
Modes that only mean something with generations are reported as
skipped on the non-moving heap -- loudly, in the summary -- and
--require-generational turns that skip into a failure, which is how
the minor collector's merge gate should run this.

Every mode is also calibrated before any suite runs. A probe program
with a known allocation volume runs under the mode's environment with
verbose on, and the harness counts collection lines; a switch the
runtime quietly stopped honouring fails there instead of producing a
green run that never collected. The per-program readings carry the
collection count too, where verbose is affordable.

Suites: pressure (test/gc_pressure/, written for moving hazards --
old-to-young writes, half-built blocks, fake pointers, Marshal,
handlers and closures, blocking IO under a collecting thread), gc
(the existing GC suite), corpus (the whole differential corpus), and
threads. Programs in the pressure suite take a scale argument, so the
every-allocation modes can shrink them instead of dropping them.

  python3 test/gc_pressure.py                     # tiny nursery, all but corpus
  python3 test/gc_pressure.py --mode tiny,every64 --suite corpus -j 4
  python3 test/gc_pressure.py --full              # the merge-gate shape, long
"""
import argparse, hashlib, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent.parent
MODES = {
    # name: (env, pressure-program scale, verbose affordable, generational only)
    "tiny":       ({"OCAML_SA_GC_NURSERY_KB": "64", "OCAML_SA_GC_POISON": "1"}, 4, True, False),
    "tiny16":     ({"OCAML_SA_GC_NURSERY_KB": "16", "OCAML_SA_GC_POISON": "1"}, 2, True, False),
    "every":      ({"OCAML_SA_GC_MINOR_EVERY": "1", "OCAML_SA_GC_POISON": "1"}, 1, False, False),
    "every64":    ({"OCAML_SA_GC_MINOR_EVERY": "64", "OCAML_SA_GC_POISON": "1"}, 4, False, False),
    "remembered": ({"OCAML_SA_GC_NURSERY_KB": "64", "OCAML_SA_GC_POISON": "1",
                    "OCAML_SA_GC_REMEMBERED_MAX": "16"}, 4, True, True),
    "slice":      ({"OCAML_SA_GC_NURSERY_KB": "64", "OCAML_SA_GC_POISON": "1",
                    "OCAML_SA_GC_SLICE_WORDS": "1024"}, 4, True, True),
}
SUITES = {"pressure": "test/gc_pressure", "gc": "test/gc",
          "corpus": "test/corpus", "threads": "test/threads"}
# 21 needs its exit variants and 13 has a descriptor race its own
# runner retries; both keep their home in test/threads/run.py rather
# than getting a second, weaker reading here.
SKIP = {"threads/21_exit_semantics", "threads/13_socket_server"}
# Per-suite case counts after SKIP, pinned so deleting a pressure,
# GC, corpus or threads program cannot shrink the gate silently
# (red probe 2026-12-31: a 7-case pressure subset had no expected
# count to trip and would have greened).  Adding a program means
# bumping its suite here in the same commit.  An explicit --only
# subset is exempt: that shrink is the operator's stated intent.
EXPECTED_SUITE_COUNTS = {"pressure": 8, "gc": 13, "corpus": 122, "threads": 23}
GC_LINE = re.compile(rb"^ocaml-sa gc: (?:collect|minor|major|compact)\b.*$", re.M)

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="tiny")
ap.add_argument("--suite", default="pressure,gc,threads")
ap.add_argument("--only", default="")
ap.add_argument("-j", "--jobs", type=int, default=2)
ap.add_argument("--timeout", type=int, default=300)
ap.add_argument("--full", action="store_true",
                help="tiny+every over every suite, plus the generational modes")
ap.add_argument("--require-generational", action="store_true")
ap.add_argument("--rebuild", action="store_true")
A = ap.parse_args()
if A.full:
    A.mode, A.suite = "tiny,every,remembered,slice", "pressure,gc,corpus,threads"

def run(cmd, env=None, timeout=300, cwd=None):
    e = dict(os.environ); e.update(env or {})
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, env=e, cwd=cwd, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as x:
        return subprocess.CompletedProcess(cmd, -99, x.stdout or b"", (x.stderr or b"") + b"\nTIMEOUT")

# Binaries are cached by the compiler that made them: a pressure run
# compiles the corpus once and then runs it under several modes, and
# a stale binary from yesterday's runtime would be worse than slow.
compiler = HERE / "_build/default/bin/main.exe"
if not compiler.exists():
    sys.exit("build first: dune build")
key = hashlib.sha256(compiler.read_bytes() + (HERE / "compile.sh").read_bytes()).hexdigest()[:12]
WORK = HERE / "test/_work/gc_pressure" / key
WORK.mkdir(parents=True, exist_ok=True)

def build(src, out):
    if out.exists() and not A.rebuild and out.stat().st_mtime >= src.stat().st_mtime:
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    r = run([str(HERE / "compile.sh"), str(src), "-o", str(out)], timeout=600)
    return None if r.returncode == 0 else (r.stdout + r.stderr).decode(errors="replace")[-400:]

def reference(src, name, args, cwd):
    """Stock 4.14.1, the same way each suite's own runner asks it."""
    text = src.read_text()
    cwd.mkdir(parents=True, exist_ok=True)
    if "Thread." in text or "Mutex." in text:
        exe = WORK / "ref" / (name.replace("/", "_"))
        if not exe.exists() or exe.stat().st_mtime < src.stat().st_mtime:
            exe.parent.mkdir(parents=True, exist_ok=True)
            r = run(["ocamlc", "-thread", "-o", str(exe), "unix.cma", "threads.cma", str(src)], timeout=180)
            if r.returncode: return r
        return run([str(exe)] + args, timeout=A.timeout, cwd=cwd)
    # -w -a because warnings are not output; run_tests.sh compares
    # stdout alone for the same reason.
    cmd = ["ocaml", "-w", "-a", "-alert", "-all"] + (["unix.cma"] if "Unix" in text else []) + [str(src)] + args
    return run(cmd, timeout=A.timeout, cwd=cwd)

# --- probe and calibration -------------------------------------------
probe = WORK / "probe.ml"
probe.write_text("""
let () =
  let ring = Array.make 64 "" in
  let n = try int_of_string Sys.argv.(1) with _ -> 20000 in
  for i = 1 to n do
    let xs = List.init 12 (fun j -> (j, String.make 24 (Char.chr (97 + (i+j) mod 26)))) in
    if i mod 97 = 0 then ring.(i / 97 mod 64) <- Printf.sprintf "keep-%d" i;
    ignore (List.length xs)
  done;
  Printf.printf "probe %s\\n" ring.(3)
""")
gen = WORK / "probe_gen.ml"
gen.write_text("""
let () =
  for i = 1 to 5000 do ignore (List.init 12 (fun j -> String.make 24 'x')) done;
  Gc.minor ();
  let s = Gc.quick_stat () in
  Printf.printf "%d %d\\n" s.Gc.minor_collections s.Gc.major_collections
""")
for src, out in ((probe, WORK / "probe"), (gen, WORK / "probe_gen")):
    err = build(src, out)
    if err: sys.exit(f"probe build failed:\n{err}")
r = run([str(WORK / "probe_gen")])
minor_colls = int(r.stdout.split()[0]) if r.returncode == 0 and r.stdout.split() else 0
GENERATIONAL = minor_colls > 0
print(f"collector: {'generational' if GENERATIONAL else 'non-moving (pressure triggers fire full collections)'}"
      f"  [Gc.minor probe: {r.stdout.decode().strip()}]")
if A.require_generational and not GENERATIONAL:
    sys.exit("FAILED: --require-generational, but Gc.minor collected nothing")

modes, skipped_modes = [], []
for m in A.mode.split(","):
    if m not in MODES: sys.exit(f"unknown mode {m} (have {', '.join(MODES)})")
    if MODES[m][3] and not GENERATIONAL:
        skipped_modes.append(m)
    else:
        modes.append(m)

fails, readings = [], []
for m in modes:
    env, _, _, _ = MODES[m]
    # The every-allocation modes would print a line per allocation on
    # the real suites; on the probe, scaled to a known volume, the
    # count is exactly the evidence wanted.
    every1 = env.get("OCAML_SA_GC_MINOR_EVERY") == "1"
    r = run([str(WORK / "probe"), "300" if every1 else "20000"],
            {**env, "OCAML_SA_GC_VERBOSE": "1"}, timeout=A.timeout)
    n = len(GC_LINE.findall(r.stderr))
    want = 1000 if every1 else 20
    if m == "slice" and r.returncode == 0:
        # The slice knob has to be seen cutting, not just collecting:
        # the ordinary probe promotes too little to open a major
        # cycle at all, so this one churns the major heap and the
        # verbose lines have to show many bounded slices in both
        # phases, with minor collections landing inside a cycle.
        sp = WORK / "probe_slice.ml"
        sp.write_text("""
let () =
  let ring = Array.make 256 "" in
  let graph = Array.init 200 (fun i -> ref (List.init 20 (fun j -> Printf.sprintf "g%d-%d" i j))) in
  for i = 1 to 60000 do
    let xs = List.init 12 (fun j -> (j, String.make 60 'x')) in
    if i mod 20 = 0 then ring.(i/20 mod 256) <- String.make 4000 'y';
    if i mod 500 = 0 then graph.(i/500 mod 200) := List.init 20 (fun j -> Printf.sprintf "h%d-%d" i j);
    ignore (List.length xs)
  done;
  Printf.printf "probe %d %s\\n" (String.length ring.(3)) (List.hd !(graph.(3)))
""")
        err = build(sp, WORK / "probe_slice")
        r2 = run([str(WORK / "probe_slice")], {**env, "OCAML_SA_GC_VERBOSE": "1"},
                 timeout=A.timeout) if not err else None
        lines = r2.stderr.decode(errors="replace").splitlines() if r2 else []
        slices = [(int(x.group(1)), int(x.group(2))) for x in
                  (re.search(r"major slice \d+: phase (\d), work words (\d+)", l)
                   for l in lines) if x]
        works = sorted(w for _, w in slices)
        phases = {p for p, _ in slices}
        # minor collections between the first and last slice of the
        # run: a cycle the knob cut properly spans a great many
        idx = [i for i, l in enumerate(lines) if "major slice" in l]
        inside = sum(1 for l in lines[idx[0]:idx[-1]] if ": minor " in l) if idx else 0
        cycles = sum(1 for l in lines if ": collect " in l)
        med = works[len(works)//2] if works else 0
        if (r2 and r2.returncode == 0 and r2.stdout.startswith(b"probe 4000")
                and len(slices) > 500 and med <= 2048 and {1, 2} <= phases
                and inside > 100 and cycles >= 3):
            readings.append(
                f"calibration slice: {len(slices)} slices over {cycles} cycles, "
                f"median work {med} words against a 1024 knob, phases {sorted(phases)}, "
                f"{inside} minor collections inside the sliced stretch")
        else:
            fails.append(
                f"calibration slice: {len(slices)} slices, median work {med}, "
                f"phases {sorted(phases)}, {inside} minors inside, {cycles} cycles "
                f"-- the knob is not cutting what the mode claims")
            modes.remove(m)
    elif r.returncode == 0 and n >= want and r.stdout.startswith(b"probe keep-"):
        readings.append(f"calibration {m}: {n} collections on the probe, output intact")
    else:
        fails.append(f"calibration {m}: exit {r.returncode}, {n} collections "
                     f"(wanted >= {want}), stdout {r.stdout[:120]!r} -- the switch is not "
                     f"doing what the mode claims, so no suite result under it would mean anything")
        modes.remove(m)

# --- suites ----------------------------------------------------------
cases = []
for suite in A.suite.split(","):
    mine = []
    for src in sorted((HERE / SUITES[suite]).glob("*.ml")):
        name = f"{suite}/{src.stem}"
        if name in SKIP or (A.only and A.only not in name): continue
        mine.append((suite, name, src))
    if not A.only and len(mine) != EXPECTED_SUITE_COUNTS[suite]:
        sys.exit(f"FAILED: suite {suite} has {len(mine)} cases, "
                 f"expected {EXPECTED_SUITE_COUNTS[suite]} -- a program was "
                 f"added or deleted without updating EXPECTED_SUITE_COUNTS")
    cases += mine

with ThreadPoolExecutor(A.jobs) as ex:
    builds = list(ex.map(lambda c: (c, build(c[2], WORK / c[1])), cases))
ready = []
for c, err in builds:
    if err: fails.append(f"{c[1]} build: {err}")
    else: ready.append(c)
print(f"{len(ready)}/{len(cases)} programs built, modes {','.join(modes) or 'none'}"
      + (f", skipped {','.join(skipped_modes)} (generational only)" if skipped_modes else ""))

refs = {}
def get_ref(suite, name, src, args):
    k = (name, tuple(args))
    if k not in refs:
        refs[k] = reference(src, name, args, WORK / "cwd" / (name.replace("/", "_") + "_ref"))
    return refs[k]

def one(job):
    mode, (suite, name, src) = job
    env, scale, verbose, _ = MODES[mode]
    args = [str(scale)] if suite == "pressure" else []
    # 19_churn_stack under a minor per allocation is quadratic by
    # construction: every minor scans every thread's whole shadow
    # stack (the design's root scan), and the case builds four
    # 20000-frame allocating stacks at once. At full scale that is
    # hours of root scanning and proves nothing the same shape at
    # depth 5000 (1000 allocating frames a thread, still a minor
    # per allocation with poison) does not; the other modes keep
    # the full 100000/20000. The stock reference takes the same
    # argv, so the comparison stays exact.
    if name == "threads/19_churn_stack" and mode == "every":
        args = ["5000"]
    ref = get_ref(suite, name, src, args)
    cwd = WORK / "cwd" / (name.replace("/", "_") + "_" + mode)
    cwd.mkdir(parents=True, exist_ok=True)
    e = dict(env)
    # Children inherit the environment, so a spawn or fork case with
    # verbose on captures collection lines as if the child had
    # printed them, in fragments when two processes write at once.
    # Those cases run quiet; the calibration probe is what proves
    # the mode collects.
    if verbose and name not in ("threads/23_concurrent_spawn_stdio", "threads/24_fork_threads"):
        e["OCAML_SA_GC_VERBOSE"] = "1"
    got = run([str(WORK / name)] + args, e, timeout=A.timeout, cwd=cwd)
    colls = len(GC_LINE.findall(got.stderr))
    err = GC_LINE.sub(b"", got.stderr).strip()
    if got.stdout == ref.stdout and got.returncode == ref.returncode and err == ref.stderr.strip():
        return (mode, name, colls, None)
    return (mode, name, colls,
            f"{mode} {name}: exit {got.returncode} (stock {ref.returncode}), {colls} collections\n"
            f"  stock {ref.stdout[:200]!r} {ref.stderr[:120]!r}\n"
            f"  ours  {got.stdout[:200]!r} {err[:200]!r}")

if not modes:
    sys.exit(f"FAILED: no runnable mode (skipped {','.join(skipped_modes)} as generational only); "
             f"a green run that ran nothing is the failure this harness exists to prevent")
jobs = [(m, c) for m in modes for c in ready]
# References first, serially per program through the pool: stock runs
# are the cheap half and sharing one across modes keeps them that way.
with ThreadPoolExecutor(A.jobs) as ex:
    list(ex.map(lambda c: [get_ref(c[0], c[1], c[2],
                 [str(MODES[m][1])] if c[0] == "pressure" else
             (["5000"] if c[1] == "threads/19_churn_stack" and m == "every" else [])) for m in modes], ready))
with ThreadPoolExecutor(A.jobs) as ex:
    results = list(ex.map(one, jobs))

for m in modes:
    mine = [r for r in results if r[0] == m]
    ok = [r for r in mine if r[3] is None]
    colls = sorted(r[2] for r in mine)
    readings.append(f"{m}: {len(ok)}/{len(mine)} identical to stock"
                    + (f", collections per program min {colls[0]} median {colls[len(colls)//2]} max {colls[-1]}"
                       if MODES[m][2] and colls else " (verbose off: a line per allocation is not evidence, it is a disk)"))
    fails += [r[3] for r in mine if r[3]]
if skipped_modes:
    readings.append(f"skipped, generational only: {', '.join(skipped_modes)} "
                    f"-- these have never run; the collector that makes them mean something owns the first run")
for line in readings: print(line)
if fails:
    print(f"\n{len(fails)} FAILED:")
    for f in fails: print(" ", f)
    sys.exit(1)
print("gc pressure: green")
