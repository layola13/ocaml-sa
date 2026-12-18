(* A reusable barrier over broadcast, run for many generations.
   Invariant: no thread ever sees another more than one generation
   away, and everyone finishes every generation. Signal-before-wait
   is here too: the predicate, not the signal, carries the truth. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let n = 6 and gens = 300 * scale in
  let m = Mutex.create () and c = Condition.create () in
  let arrived = ref 0 and generation = ref 0 in
  let where = Array.make n 0 and violations = ref 0 in
  let barrier me gen =
    Mutex.lock m;
    where.(me) <- gen;
    Array.iter (fun g -> if abs (g - gen) > 1 then incr violations) where;
    incr arrived;
    if !arrived = n then begin
      arrived := 0; incr generation; Condition.broadcast c
    end else
      while !generation = gen do Condition.wait c m done;
    Mutex.unlock m in
  let ts = List.init n (fun me -> Thread.create (fun () ->
    for g = 0 to gens - 1 do
      (* uneven work per thread so arrival order varies *)
      let junk = List.init ((me * 37 + g) mod 50) (fun i -> i * i) in
      ignore (Sys.opaque_identity junk);
      barrier me g
    done) ()) in
  List.iter Thread.join ts;
  Printf.printf "gens=%d final_generation=%d violations=%d\n" gens !generation !violations;
  (* signal first, wait later: the predicate must not lose it *)
  let ready = ref false in
  let m2 = Mutex.create () and c2 = Condition.create () in
  Mutex.lock m2; ready := true; Condition.signal c2; Mutex.unlock m2;
  let t = Thread.create (fun () ->
    Mutex.lock m2;
    while not !ready do Condition.wait c2 m2 done;
    Mutex.unlock m2; "saw it") () in
  Thread.join t; print_endline "signal before wait: saw it";
  (* many waiters, one signal wakes one, broadcast wakes the rest *)
  let m3 = Mutex.create () and c3 = Condition.create () in
  let stage = ref 0 and woke = Array.make 5 0 in
  let ts = List.init 5 (fun i -> Thread.create (fun () ->
    Mutex.lock m3;
    while !stage = 0 do Condition.wait c3 m3 done;
    woke.(i) <- !stage;
    Mutex.unlock m3) ()) in
  Thread.delay 0.1;
  Mutex.lock m3; stage := 1; Condition.signal c3; Mutex.unlock m3;
  Thread.delay 0.1;
  let after_signal = Array.fold_left (fun a w -> if w = 1 then a + 1 else a) 0 woke in
  Mutex.lock m3; stage := 2; Condition.broadcast c3; Mutex.unlock m3;
  List.iter Thread.join ts;
  (* signal wakes at least one; how many then race in before the
     broadcast is the scheduler's business, so only bounds print *)
  Printf.printf "after_signal_in_1_5=%b all_woke=%b\n"
    (after_signal >= 1 && after_signal <= 5) (Array.for_all (fun w -> w >= 1) woke)
