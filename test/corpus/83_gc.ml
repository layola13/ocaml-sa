(* The Gc surface with answers stock and ours must agree on. The
   readings themselves differ by design (one heap against two), so
   this checks shapes and invariants; test/run_gc.py holds the
   measured numbers. *)
let () =
  let xs = List.init 1000 (fun i -> (i, string_of_int i)) in
  Gc.full_major ();
  let s = Gc.stat () in
  Printf.printf "live>0 %b heap>=live %b major>0 %b coll>0 %b chunks>0 %b\n"
    (s.Gc.live_words > 0) (s.Gc.heap_words >= s.Gc.live_words)
    (s.Gc.major_words > 0.) (s.Gc.major_collections > 0) (s.Gc.heap_chunks > 0);
  Gc.minor (); Gc.major (); Gc.compact ();
  let n = Gc.major_slice 100 in
  let a, b, c = Gc.counters () in
  Printf.printf "slice>=0 %b counters %b %b %b alloc>0 %b\n" (n >= 0)
    (a >= 0.) (b >= 0.) (c > 0.) (Gc.allocated_bytes () > 0.);
  let q = Gc.quick_stat () in
  Printf.printf "quick %b kept %d %s\n" (q.Gc.heap_words > 0)
    (List.length xs) (snd (List.nth xs 999))
