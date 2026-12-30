#!/usr/bin/env python3
"""The numeric contract of the incremental collector, probed.

These are the properties ococ's gc_policy closes its loop on, so each
probe asserts a number's behaviour rather than a program's output:
heap_words grows in increment-sized steps and really shrinks at a
compaction, space_overhead changes the pacing, max_overhead is an
emergency brake that never fires below its line, major_slice makes
bounded progress, stat collects nothing, and the seventeen fields
agree with each other. The exception probes ride along because they
share the capped-heap setup: a user-sized allocation and a shadow
stack overflow are catchable, and the program keeps running after
both.

  python3 test/gc_policy.py
"""
import os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent.parent
WORK = HERE / "test/_work/gc_policy"
WORK.mkdir(parents=True, exist_ok=True)
fails, notes = [], []
EXPECTED_PROBES = 10

def build(name, src):
    p = WORK / f"{name}.ml"; p.write_text(src)
    r = subprocess.run([str(HERE/"compile.sh"), str(p), "-o", str(WORK/name)],
                       capture_output=True, text=True)
    if r.returncode:
        fails.append(f"{name} build: {(r.stdout+r.stderr)[-400:]}"); return None
    return WORK/name

def run(exe, env=None, args=()):
    e = dict(os.environ); e.update(env or {})
    return subprocess.run([str(exe), *args], capture_output=True, text=True,
                          env=e, timeout=300)

def probe(name, src, env=None, args=()):
    exe = build(name, src)
    if not exe: return None
    r = run(exe, env, args)
    if r.returncode != 0 or "FAIL" in r.stdout:
        fails.append(f"{name}: exit {r.returncode}\n{r.stdout}{r.stderr[-500:]}")
    else:
        notes.append(f"{name}: " + " | ".join(r.stdout.strip().splitlines()))
    return r

# 1. Parameters are true values, and writing them back does nothing.
probe("params", r'''
let check n c = if not c then Printf.printf "FAIL %s\n" n
let () =
  let c = Gc.get () in
  check "minor" (c.Gc.minor_heap_size = 262144);
  check "inc" (c.Gc.major_heap_increment = 15);
  check "so" (c.Gc.space_overhead = 120);
  check "maxoh" (c.Gc.max_overhead = 500);
  check "stacklim" (c.Gc.stack_limit = 1048576);
  check "policy" (c.Gc.allocation_policy = 2);
  let m0 = (Gc.quick_stat ()).Gc.minor_collections in
  Gc.set (Gc.get ());
  check "writeback-no-minor" ((Gc.quick_stat ()).Gc.minor_collections = m0);
  Gc.set { (Gc.get ()) with Gc.minor_heap_size = 32768 };
  check "shrink" ((Gc.get ()).Gc.minor_heap_size = 32768);
  check "shrink-minor" ((Gc.quick_stat ()).Gc.minor_collections = m0 + 1);
  Gc.set { (Gc.get ()) with Gc.minor_heap_size = 1048576;
             Gc.space_overhead = 0; Gc.allocation_policy = 7 };
  let c = Gc.get () in
  check "grow" (c.Gc.minor_heap_size = 1048576);
  check "so-clamped" (c.Gc.space_overhead = 1);
  check "policy-kept-2" (c.Gc.allocation_policy = 2);
  Printf.printf "heap0=%d minor=%d\n" (Gc.quick_stat ()).Gc.heap_words
    c.Gc.minor_heap_size
''')

# 2/3/6. Compaction shrinks heap_words and RSS; growth is in small
# steps; quick and stat keep their different promises.
probe("compact", r'''
let check n c = if not c then Printf.printf "FAIL %s\n" n
let rss () =
  let ic = open_in "/proc/self/status" in
  let rec go () = let l = input_line ic in
    if String.length l > 6 && String.sub l 0 6 = "VmRSS:"
    then (close_in ic; Scanf.sscanf l "VmRSS: %d" (fun x -> x)) else go ()
  in go ()
let keep = Array.make 400 ""
let () =
  Gc.set { (Gc.get ()) with Gc.space_overhead = 40; Gc.max_overhead = 1000000 };
  for i = 0 to 399 do keep.(i) <- String.make 40000 'k' done;
  let junk = Array.init 800 (fun _ -> String.make 40000 'j') in
  ignore (String.length junk.(0));
  let before = Gc.quick_stat () in
  let rss0 = rss () in
  let junk = [||] in ignore junk;
  Gc.compact ();
  let s = Gc.stat () in
  let rss1 = rss () in
  let ratio = float s.Gc.heap_words /. float s.Gc.live_words in
  Printf.printf "before=%d heap=%d live=%d ratio=%.2f rss=%d->%d compact=%d forced=%d\n"
    before.Gc.heap_words s.Gc.heap_words s.Gc.live_words ratio rss0 rss1
    s.Gc.compactions s.Gc.forced_major_collections;
  check "shrank" (s.Gc.heap_words < before.Gc.heap_words * 3 / 4);
  check "ratio" (ratio > 1.1 && ratio < 2.2);
  check "rss-dropped" (rss1 < rss0 - 8192);
  check "compactions" (s.Gc.compactions = 1);
  check "forced" (s.Gc.forced_major_collections = 1);
  check "live+free=heap" (s.Gc.live_words + s.Gc.free_words = s.Gc.heap_words);
  check "content" (keep.(399).[39999] = 'k' && String.length keep.(0) = 40000);
  (* stat collects nothing, and quick gives the six walk fields as 0 *)
  let a = Gc.quick_stat () in
  let _ = Gc.stat () in
  let b = Gc.quick_stat () in
  check "stat-no-collect" (a.Gc.minor_collections = b.Gc.minor_collections
                            && a.Gc.major_collections = b.Gc.major_collections);
  check "quick-zeros" (b.Gc.live_words = 0 && b.Gc.live_blocks = 0
                       && b.Gc.free_words = 0 && b.Gc.free_blocks = 0
                       && b.Gc.largest_free = 0 && b.Gc.fragments = 0);
  check "top" (b.Gc.top_heap_words >= before.Gc.heap_words);
  (* growth steps after a compaction *)
  let steps = ref [] and last = ref b.Gc.heap_words in
  let more = Array.make 600 "" in
  for i = 0 to 599 do
    more.(i) <- String.make 40000 'm';
    let h = (Gc.quick_stat ()).Gc.heap_words in
    if h <> !last then (steps := (h - !last, !last) :: !steps; last := h)
  done;
  List.iter (fun (d, was) ->
    check "step" (d > 0 && d <= max (was / 4) 200000)) !steps;
  Printf.printf "growth steps=%d largest=%d final=%d keep=%c\n"
    (List.length !steps)
    (List.fold_left (fun a (d,_) -> max a d) 0 !steps) !last more.(599).[0]
''')

# 4. reclaim_gently, as ococ spells it, finishes two cycles in a
# handful of slices and the space is reusable afterwards.
probe("reclaim", r'''
let check n c = if not c then Printf.printf "FAIL %s\n" n
let keep = Array.make 300 ""
let () =
  Gc.set { (Gc.get ()) with Gc.space_overhead = 40; Gc.max_overhead = 1000 };
  for i = 0 to 299 do keep.(i) <- String.make 40000 'k' done;
  let junk = Array.init 300 (fun _ -> String.make 40000 'j') in
  ignore (String.length junk.(0));
  let junk = [||] in ignore junk;
  let start = (Gc.quick_stat ()).Gc.major_collections in
  let heap0 = (Gc.quick_stat ()).Gc.heap_words in
  let n = ref 0 and worst = ref 0. in
  while (Gc.quick_stat ()).Gc.major_collections < start + 2 && !n < 400 do
    let t = Unix.gettimeofday () in
    ignore (Gc.major_slice 0);
    worst := max !worst (Unix.gettimeofday () -. t);
    incr n
  done;
  let heap1 = (Gc.quick_stat ()).Gc.heap_words in
  let again = Array.init 200 (fun _ -> String.make 40000 'a') in
  let heap2 = (Gc.quick_stat ()).Gc.heap_words in
  Printf.printf "slices=%d worst=%.1fms heap %d->%d->%d %c%c\n" !n
    (!worst *. 1000.) heap0 heap1 heap2 keep.(0).[0] again.(199).[0];
  check "slices" (!n < 100);
  check "cycles" ((Gc.quick_stat ()).Gc.major_collections >= start + 2);
  check "reused" (heap2 <= heap1 + heap1 / 5)
''')

# 5. A tree the program is done with dies in the nursery.
probe("minor_tree", r'''
let check n c = if not c then Printf.printf "FAIL %s\n" n
type t = Leaf of string | Node of t * t
let rec build d = if d = 0 then Leaf (String.make 60 'x')
  else Node (build (d-1), build (d-1))
let rec size = function Leaf s -> String.length s | Node (a,b) -> size a + size b
let decode () =
  let value = build 13 in
  let small = size value mod 97 in
  Gc.minor ();
  small
let () =
  Gc.full_major ();
  let a = Gc.quick_stat () in
  let r = decode () in
  let b = Gc.quick_stat () in
  let promoted = int_of_float (b.Gc.promoted_words -. a.Gc.promoted_words) in
  let minor = int_of_float (b.Gc.minor_words -. a.Gc.minor_words) in
  Printf.printf "r=%d minor_words=%d promoted=%d\n" r minor promoted;
  check "tree-died-young" (promoted < minor / 4);
  let total = b.Gc.minor_words +. b.Gc.major_words -. b.Gc.promoted_words in
  check "identity" (total > 0.)
''')

# space_overhead really paces: the tight setting runs more cycles
# over the same allocation than the loose one.
churn = r'''
let ring = Array.make 512 ""
let () =
  let so = int_of_string Sys.argv.(1) in
  Gc.set { (Gc.get ()) with Gc.space_overhead = so; Gc.max_overhead = 1000000 };
  for i = 1 to 400000 do
    let xs = List.init 10 (fun j -> (j, String.make 60 'x')) in
    if i mod 50 = 0 then ring.(i / 50 mod 512) <- String.make 4000 'y';
    ignore (List.length xs)
  done;
  let s = Gc.quick_stat () in
  Printf.printf "%d %d %d\n" s.Gc.major_collections s.Gc.heap_words
    (String.length ring.(3))
'''
exe = build("pacing", churn)
if exe:
    tight = run(exe, args=("12",)); loose = run(exe, args=("400",))
    t = [int(x) for x in tight.stdout.split()]; l = [int(x) for x in loose.stdout.split()]
    notes.append(f"pacing: space_overhead 12 -> {t[0]} cycles heap {t[1]}; "
                 f"400 -> {l[0]} cycles heap {l[1]}")
    if not (t[0] > l[0] and t[2] == l[2] == 4000):
        fails.append(f"pacing: tight {t} loose {l}")

# max_overhead: 1000 never compacts this heap on its own, 0 compacts
# every cycle, and a low line does fire when waste is real.
brake = r'''
let keep = Array.make 100 ""
let () =
  let mo = int_of_string Sys.argv.(1) in
  Gc.set { (Gc.get ()) with Gc.space_overhead = 40; Gc.max_overhead = mo };
  for i = 0 to 99 do keep.(i) <- String.make 20000 'k' done;
  for round = 1 to 6 do
    let junk = Array.init 200 (fun _ -> String.make 20000 'j') in
    ignore (String.length junk.(0) + round)
  done;
  Gc.major ();
  let s = Gc.quick_stat () in
  Printf.printf "%d %d %d\n" s.Gc.compactions s.Gc.heap_words
    (String.length keep.(3))
'''
exe = build("brake", brake)
if exe:
    res = {}
    for mo in ("1000", "0", "50", "1000000"):
        r = run(exe, args=(mo,)); res[mo] = [int(x) for x in r.stdout.split()]
    notes.append("brake: " + "; ".join(f"max_overhead {k} -> {v[0]} compactions heap {v[1]}"
                                       for k, v in res.items()))
    if res["0"][0] == 0: fails.append("brake: max_overhead 0 never compacted")
    if res["1000000"][0] != 0: fails.append("brake: max_overhead 1000000 compacted")
    if res["50"][0] == 0: fails.append("brake: a low line with real waste never fired")

# 7. The 32MB tier closed loop, in miniature: parse, idle tick with
# ococ's own trigger, baseline back to clean, round after round.
probe("tier32", r'''
let check n c = if not c then Printf.printf "FAIL %s\n" n
let catalog = ref [||]
let () =
  Gc.set { (Gc.get ()) with Gc.space_overhead = 12; Gc.max_overhead = 1000;
             Gc.minor_heap_size = 32768 };
  let baseline = ref (Gc.quick_stat ()).Gc.heap_words in
  let compactions = ref 0 and peak = ref 0 in
  for round = 1 to 5 do
    (* a catalog parse: a big tree, a much smaller result *)
    let tree = Array.init 4000 (fun i ->
      (i, String.make 500 't', List.init 8 (fun j -> (j, String.make 40 'x')))) in
    catalog := Array.init 200 (fun i -> String.make 4000 'c');
    ignore (Array.length tree);
    let tree = [||] in ignore tree;
    peak := max !peak (Gc.quick_stat ()).Gc.heap_words;
    (* idle_tick: heap > base + base/16 + 2MB, the 32 tier's numbers *)
    let heap = (Gc.quick_stat ()).Gc.heap_words in
    if heap > !baseline + !baseline / 16 + 262144 then begin
      Gc.compact (); incr compactions;
      baseline := (Gc.quick_stat ()).Gc.heap_words
    end;
    ignore round
  done;
  let s = Gc.stat () in
  Printf.printf "compactions=%d baseline=%d heap=%d live=%d peak=%d %c\n"
    !compactions !baseline s.Gc.heap_words s.Gc.live_words !peak
    (!catalog).(0).[0];
  check "triggered" (!compactions >= 2);
  check "baseline-clean" (!baseline < s.Gc.live_words * 2);
  check "heap-tight" (s.Gc.heap_words < 4_000_000)
''')

# Catchable limits. A capped heap refuses a user-sized block with
# Out_of_memory and keeps running; deep recursion raises
# Stack_overflow with room for the handler to work in.
probe("oom", r'''
let keep = Array.make 20 ""
let () =
  for i = 0 to 19 do keep.(i) <- String.make 20000 'k' done;
  let a = (try ignore (Bytes.create 50_000_000); "no"
           with Out_of_memory -> "bytes") in
  let b = (try ignore (Array.make 10_000_000 0); "no"
           with Out_of_memory -> "array") in
  let c = (try ignore (Bytes.create (-1)); "no"
           with Invalid_argument _ -> "invalid") in
  let xs = List.init 1000 (fun i -> String.make 100 'x' ^ string_of_int i) in
  Printf.printf "%s %s %s alive=%d %c\n" a b c (List.length xs) keep.(0).[0];
  if a <> "bytes" || b <> "array" || c <> "invalid" then print_endline "FAIL oom"
''', env={"OCAML_SA_GC_HEAP_KB": "2048", "OCAML_SA_GC_MAX_KB": "4096"})

probe("stack", r'''
let rec deep n = if n = 0 then 0 else 1 + deep (n - 1) + (n mod 3)
let rec alloc_deep n =
  let s = String.make 64 'x' in
  if n = 0 then String.length s else alloc_deep (n - 1) + String.length s
let () =
  let a = (try ignore (deep 10_000_000); "no"
           with Stack_overflow -> "caught") in
  let b = (try ignore (alloc_deep 10_000_000); "no"
           with Stack_overflow -> "caught2") in
  (* the handler gets real room: ordinary recursion and allocation
     both work immediately afterwards *)
  let c = deep 5000 in
  let d = List.length (List.init 5000 (fun i -> String.make 50 'y')) in
  Printf.printf "%s %s after=%d/%d\n" a b c d;
  let f = ref (fun n -> n) in
  f := (fun n -> if n = 0 then 0 else 1 + !f (n - 1) + (n mod 3));
  let e = (try ignore (!f 10_000_000); "no"
           with Stack_overflow -> "trampoline") in
  Printf.printf "%s %d\n" e (!f 1000);
  if a <> "caught" || b <> "caught2" || e <> "trampoline"
  then print_endline "FAIL stack"
''')

# Finalisers, weak keys and alarms across a slow incremental cycle:
# the cycle-end order is the full collector's, and an alarm runs once
# a cycle rather than once a slice.
probe("cycle_end", r'''
let log = Buffer.create 256
let weak = Weak.create 4
let () =
  let alarm = Gc.create_alarm (fun () -> Buffer.add_char log 'a') in
  let v = ref (String.make 100 'v') in
  Weak.set weak 0 (Some !v);
  Gc.finalise (fun _ -> Buffer.add_char log 'f') !v;
  Gc.finalise_last (fun () -> Buffer.add_char log 'l') !v;
  v := "";
  let start = (Gc.quick_stat ()).Gc.major_collections in
  let n = ref 0 in
  while (Gc.quick_stat ()).Gc.major_collections < start + 2 && !n < 10000 do
    ignore (Gc.major_slice 0); incr n
  done;
  Gc.delete_alarm alarm;
  Printf.printf "slices=%d log=%s weak=%b\n" !n (Buffer.contents log)
    (Weak.check weak 0);
  if Weak.check weak 0 then print_endline "FAIL weak key kept";
  let s = Buffer.contents log in
  if not (String.contains s 'f') then print_endline "FAIL finaliser";
  if String.length s > 8 then print_endline "FAIL alarm per slice"
''', env={"OCAML_SA_GC_SLICE_WORDS": "1024", "OCAML_SA_GC_NURSERY_KB": "64"})

if len(notes) != EXPECTED_PROBES:
    fails.append(f"probe total {len(notes)} != {EXPECTED_PROBES}")
for n in notes: print("ok  ", n)
for f in fails: print("FAIL", f)
print(f"gc policy: {len(notes)} probes noted, {len(fails)} failures")
sys.exit(1 if fails else 0)
