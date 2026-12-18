(* The classic: contended increments must total exactly. Also a
   per-thread slot check (no lock needed, slots are disjoint) and
   try_lock under contention (only invariants print). *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let nthreads = 8 and per = 20000 * scale in
  let counter = ref 0 and m = Mutex.create () in
  let slots = Array.make nthreads 0 in
  let ts = List.init nthreads (fun i -> Thread.create (fun () ->
    for _ = 1 to per do
      Mutex.lock m; incr counter; Mutex.unlock m;
      slots.(i) <- slots.(i) + 1
    done) ()) in
  List.iter Thread.join ts;
  Printf.printf "counter=%d expected=%d slots_ok=%b\n" !counter
    (nthreads * per) (Array.for_all (fun s -> s = per) slots);
  (* critical sections never overlap: a flag inside the section *)
  let inside = ref 0 and violations = ref 0 and entries = ref 0 in
  let ts = List.init nthreads (fun _ -> Thread.create (fun () ->
    for _ = 1 to 5000 * scale do
      Mutex.lock m;
      if !inside <> 0 then incr violations;
      inside := 1; incr entries;
      (* allocate inside the section: a tick may switch here, and
         the other threads must park on the mutex, not barge in *)
      let junk = List.init 20 (fun i -> (i, string_of_int i)) in
      if !inside <> 1 then incr violations;
      ignore (Sys.opaque_identity junk);
      inside := 0;
      Mutex.unlock m
    done) ()) in
  List.iter Thread.join ts;
  Printf.printf "entries=%d violations=%d\n" !entries !violations;
  (* try_lock: exactly one winner per round *)
  let wins = ref 0 in
  for _ = 1 to 200 do
    let gate = Mutex.create () in
    let round_wins = ref 0 in
    let ts = List.init 4 (fun _ -> Thread.create (fun () ->
      if Mutex.try_lock gate then begin
        Mutex.lock m; incr round_wins; Mutex.unlock m;
        Thread.delay 0.001;
        Mutex.unlock gate
      end) ()) in
    List.iter Thread.join ts;
    if !round_wins >= 1 then incr wins
  done;
  Printf.printf "try_lock_rounds_with_winner=%d\n" !wins
