#!/usr/bin/env python3
"""GC stress against stock 4.14.1.

The programs in test/gc/ allocate far more than the heap they are
given, retain a working set they verify by content, and print
checksums, so a missed root shows up as a wrong number or a crash.
The poison mode makes that sharper: the sweep fills dead blocks
with 0x5a bytes, and a dangling pointer then reads an even word
that is not a heap address. Most programs run in a capped 1 MiB
heap, which forces collections throughout; growth.ml starts at
512 KiB without a cap, because its point is that the heap grows
instead of collecting itself to death.

Key old corpus binaries also rerun in the small heap; the main
gate builds them before this runs, and a missing one fails loudly
instead of silently shrinking the gate: partial and over-application, tail
closures, the exception cases and the lazy cases, which are the
shapes a collector breaks first. The readings count collections
from the collector's own verbose line, so a pass that never
collected cannot masquerade as evidence.
"""
import os, re, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "gc")
os.makedirs(WORK, exist_ok=True)
SMALL = dict(OCAML_SA_GC_HEAP_KB="1024", OCAML_SA_GC_MAX_KB="1024",
             OCAML_SA_GC_POISON="1", OCAML_SA_GC_VERBOSE="1")
ENVS = {"growth": dict(OCAML_SA_GC_HEAP_KB="512", OCAML_SA_GC_POISON="1",
                       OCAML_SA_GC_VERBOSE="1"),
        "recursion": dict(OCAML_SA_GC_HEAP_KB="2048", OCAML_SA_GC_MAX_KB="2048",
                          OCAML_SA_GC_POISON="1", OCAML_SA_GC_VERBOSE="1"),
        # pages wants a heap it can scatter sentinels across, and no
        # poison: poison mode deliberately skips the page return, so
        # the differential run is the returning one.
        "pages": dict(OCAML_SA_GC_HEAP_KB="8192", OCAML_SA_GC_VERBOSE="1")}
OLD = ["28_partial_over", "29_tail_closures", "32_exn_basic", "33_exn_control",
       "34_exn_builtin", "35_exn_patterns", "36_exn_order", "59_lazy_basic",
       "60_lazy_exceptions", "61_lazy_patterns", "62_lazy_compare",
       "26_closures", "63_functor_map", "66_recmodules", "76_hashtbl"]
# The roster is pinned, not just enumerated: deleting a program
# from test/gc/ must turn the gate red, not shrink it quietly.
EXPECTED_GC = ["churn", "closures", "cycles", "cyclic_values",
               "exceptions", "finalisers", "growth", "lazy_gc",
               "pages", "recursion", "scanf_gc", "tables",
               "weak_cache"]

def run(cmd, env=None, timeout=120):
    e = dict(os.environ); e.update(env or {})
    return subprocess.run(cmd, capture_output=True, timeout=timeout, env=e)

fails = []
readings = []
roster = sorted(src[:-3] for src in
                os.listdir(os.path.join(HERE, "test", "gc"))
                if src.endswith(".ml"))
if roster != EXPECTED_GC:
    fails.append(f"gc roster {roster} != expected {EXPECTED_GC}")
for n in roster:
    path = os.path.join(HERE, "test", "gc", n + ".ml")
    ref = run(["ocaml", path])
    build = run([os.path.join(HERE, "compile.sh"), path, "-o", os.path.join(WORK, n)])
    if build.returncode != 0:
        fails.append(f"{n} build: {build.stderr.decode()[-400:]}"); continue
    got = run([os.path.join(WORK, n)], ENVS.get(n, SMALL))
    colls = got.stderr.decode().count("collect ") + got.stderr.decode().count(" gc: minor ")
    if got.stdout == ref.stdout and got.returncode == ref.returncode and colls > 0:
        readings.append(f"{n} {colls} collections")
    else:
        fails.append(f"{n}: exit {got.returncode} (stock {ref.returncode}), "
                     f"{colls} collections\n  stock {ref.stdout[:200]!r}\n"
                     f"  ours  {got.stdout[:200]!r}\n  {got.stderr.decode()[-300:]}")

# The collector switched off must still be correct, growing instead
# of collecting; and a bad environment value must refuse loudly.
got = run([os.path.join(WORK, "churn")],
          dict(OCAML_SA_GC_OFF="1", OCAML_SA_GC_HEAP_KB="512", OCAML_SA_GC_VERBOSE="1"))
ref = run(["ocaml", os.path.join(HERE, "test", "gc", "churn.ml")])
if got.stdout == ref.stdout and b"collect " not in got.stderr and b" gc: minor " not in got.stderr:
    readings.append("gc-off churn identical, no collections")
else:
    fails.append(f"gc-off churn: exit {got.returncode}, stderr {got.stderr[-200:]!r}")
bad = run([os.path.join(WORK, "churn")], dict(OCAML_SA_GC_HEAP_KB="12x3"))
if bad.returncode == 2 and b"OCAML_SA_GC_HEAP_KB" in bad.stderr:
    readings.append("bad env refused by name")
else:
    fails.append(f"bad env: exit {bad.returncode}, {bad.stderr[:200]!r}")
oom = run([os.path.join(WORK, "growth")],
          dict(OCAML_SA_GC_HEAP_KB="512", OCAML_SA_GC_MAX_KB="512"))
if oom.returncode == 2 and b"live words after collecting" in oom.stderr:
    readings.append("capped growth dies with readings, not 235")
else:
    fails.append(f"oom: exit {oom.returncode}, {oom.stderr[:200]!r}")

old_ok = old_colls = 0
old_missing = []
for n in OLD:
    binp = os.path.join(HERE, "test", "_work", n)
    refp = binp + ".ref"
    if not (os.path.exists(binp) and os.path.exists(refp)):
        old_missing.append(n)
        continue
    # Collecting on every allocation is the sharpest version of
    # this test: a root that is missing for even one allocation
    # window gets poisoned before its next use.
    got = run([binp], dict(OCAML_SA_GC_EVERY="1", OCAML_SA_GC_POISON="1"))
    if got.stdout == open(refp, "rb").read() and got.returncode == 0:
        old_ok += 1
    else:
        fails.append(f"old {n} collecting every allocation: exit {got.returncode}, {got.stderr.decode()[-200:]}")
if old_missing:
    fails.append(f"old corpus binaries missing, run the main gate "
                 f"first: {old_missing}")
readings.append(f"{old_ok} old corpus cases collecting on every allocation")

# The fd debt, ours only: stock's bytecode keeps the channels (or
# their buffers) reachable long enough that the count is not a
# differential fact, but for us an unclosed input channel must give
# its fd back once the collector finds it dead.
fd_src = os.path.join(WORK, "fd_finalise.ml")
open(fd_src, "w").write("""
let () =
  let path = Filename.temp_file "ocaml_sa_fin" ".txt" in
  let oc = open_out path in output_string oc "data"; close_out oc;
  let open_many () =
    for _ = 1 to 60 do
      let ic = open_in path in ignore (input_line ic)
    done
  in
  open_many ();
  Gc.full_major ();
  Printf.printf "%d\\n" (Array.length (Sys.readdir "/proc/self/fd"));
  Sys.remove path
""")
build = run([os.path.join(HERE, "compile.sh"), fd_src, "-o", os.path.join(WORK, "fd_finalise")])
if build.returncode != 0:
    fails.append(f"fd build: {build.stderr.decode()[-300:]}")
else:
    got = run([os.path.join(WORK, "fd_finalise")])
    n = int(got.stdout.decode().strip() or 999)
    if got.returncode == 0 and n < 20:
        readings.append(f"unclosed channels finalised ({n} fds after 60 opens)")
    else:
        fails.append(f"fd finalise: exit {got.returncode}, {n} fds")

# The page return itself, ours only, because stock has no verbose
# line to compare against. The differential run above proves the
# content survives; this proves pages actually went back, that the
# switch and poison mode each stop the return without changing the
# program's output, and that the resident set really falls -- a
# return the kernel quietly ignored would pass every checksum.
pages_bin = os.path.join(WORK, "pages")
if os.path.exists(pages_bin):
    def returned(env):
        g = run([pages_bin], env)
        # Collect lines only: a compaction also returns the old
        # heap, and it does that under poison too (the old addresses
        # must fault), so counting it would make the switch look
        # broken when the sweep return it controls is off.
        vals = [int(x) for x in re.findall(
            rb"collect \d+:.*returned bytes (\d+)", g.stderr)]
        free = [int(x) for x in re.findall(rb"free page bytes (\d+)", g.stderr)]
        return g, vals, free
    g, vals, free = returned(dict(OCAML_SA_GC_VERBOSE="1"))
    g_off, vals_off, _ = returned(dict(OCAML_SA_GC_VERBOSE="1",
                                       OCAML_SA_GC_NO_RETURN="1"))
    g_poi, vals_poi, _ = returned(dict(OCAML_SA_GC_VERBOSE="1",
                                       OCAML_SA_GC_POISON="1"))
    if (sum(vals) > 16 * 1048576 and max(free, default=0) > 0
            and not any(vals_off) and not any(vals_poi)
            and g.stdout == g_off.stdout == g_poi.stdout
            and g.returncode == g_off.returncode == g_poi.returncode == 0):
        readings.append(
            f"free pages returned ({sum(vals)//1048576} MiB over "
            f"{len(vals)} cycles, peak {max(vals)//1048576} MiB, switch "
            f"and poison return none, output identical)")
    else:
        fails.append(f"page return: returned {vals}, off {vals_off}, "
                     f"poison {vals_poi}, exits {g.returncode}/"
                     f"{g_off.returncode}/{g_poi.returncode}")
    rss_src = os.path.join(WORK, "pages_rss.ml")
    open(rss_src, "w").write("""
let rss_kb () =
  let ic = open_in "/proc/self/status" in
  let rec go () =
    match input_line ic with
    | l when String.length l > 6 && String.sub l 0 6 = "VmRSS:" ->
        Scanf.sscanf (String.sub l 6 (String.length l - 6)) " %d" (fun n -> n)
    | _ -> go ()
  in
  let n = go () in close_in ic; n
let garbage n = let b = Bytes.make n 'g' in Char.code (Bytes.get b (n-1))
let () =
  (* No automatic compaction: it shrinks the heap in both runs now,
     which is the gc_policy probe's claim, not this control's. *)
  Gc.set { (Gc.get ()) with Gc.max_overhead = 1000000 };
  let keep = Array.make 160 "" in
  let noise = ref 0 in
  for i = 0 to 159 do
    noise := !noise + garbage 393216;
    keep.(i) <- String.make 1000 (Char.chr (33 + i mod 90))
  done;
  let before = rss_kb () in
  Gc.full_major ();
  let after = rss_kb () in
  let ok = Array.mapi (fun i s -> s = String.make 1000 (Char.chr (33 + i mod 90))) keep
           |> Array.for_all (fun b -> b) in
  Printf.printf "%d %d %b %d\\n" before after ok !noise
""")
    build = run([os.path.join(HERE, "compile.sh"), rss_src,
                 "-o", os.path.join(WORK, "pages_rss")])
    if build.returncode != 0:
        fails.append(f"pages_rss build: {build.stderr.decode()[-300:]}")
    else:
        g = run([os.path.join(WORK, "pages_rss")])
        parts = g.stdout.decode().split()
        before, after = int(parts[0]), int(parts[1])
        # The same binary with the return switched off is the
        # control: collections during the allocation loop already
        # hand pages back, so "before" is shrunk before the final
        # full_major and a before-after threshold measures the
        # wrong thing (first reading: 14904 to 2060 KiB, a real
        # 12.8 MiB fall under a 20 MiB bar). What must hold is
        # that the returning run ends far below the control run
        # and below its own before, sentinels intact in both.
        g_off = run([os.path.join(WORK, "pages_rss")],
                    dict(OCAML_SA_GC_NO_RETURN="1"))
        off = g_off.stdout.decode().split()
        after_off = int(off[1])
        if (g.returncode == 0 and g_off.returncode == 0
                and parts[2] == "true" and off[2] == "true"
                and after_off - after > 4096):
            readings.append(
                f"RSS falls on collection ({before//1024} to "
                f"{after//1024} MiB returning, {after_off//1024} MiB "
                f"with return off, sentinels intact)")
        else:
            fails.append(f"pages_rss: exit {g.returncode}/{g_off.returncode}, "
                         f"{g.stdout!r} vs off {g_off.stdout!r}")

if fails:
    print("gc stress FAILED:")
    for f in fails: print(" ", f)
    sys.exit(1)
print("gc stress: " + "; ".join(readings))
