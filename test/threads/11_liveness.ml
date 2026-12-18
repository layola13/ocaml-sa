(* Scheduling liveness. Only loose booleans print -- timings are the
   scheduler's business, starvation is not. The spin cases are the
   ones an allocation-only tick would hang: stock preempts a
   non-allocating loop (probed, bytecode and native), so we have to
   as well. The harness timeout is the real judge here. *)
let () =
  (* a pure spin must not starve the thread that releases it *)
  let go = ref false in
  let t = Thread.create (fun () -> while not !go do () done; "saw") () in
  Thread.delay 0.2; go := true; Thread.join t;
  print_endline "spin released";
  (* a non-allocating counter loop, same question *)
  let stop = ref false in
  let t = Thread.create (fun () ->
    let x = ref 0 in while not !stop do x := !x + 1 done; !x) () in
  let ticks = ref 0 in
  for _ = 1 to 5 do Thread.delay 0.05; incr ticks done;
  stop := true; Thread.join t;
  Printf.printf "counter loop: main ticked %d times\n" !ticks;
  (* self tail recursion without allocation *)
  let stop = ref false in
  let rec spin n = if !stop then n else spin (n + 1) in
  let t = Thread.create (fun () -> spin 0) () in
  Thread.delay 0.2; stop := true; Thread.join t;
  print_endline "tail spin released";
  (* allocating CPU hog: delay still returns, roughly on time *)
  let stop = ref false in
  let t = Thread.create (fun () ->
    let a = ref [] in
    while not !stop do a := [1;2;3;4;5] done; ignore !a) () in
  let t0 = Unix.gettimeofday () in
  Thread.delay 0.1;
  let dt = Unix.gettimeofday () -. t0 in
  stop := true; Thread.join t;
  Printf.printf "delay under load: slept_enough=%b not_starved=%b\n"
    (dt >= 0.09) (dt < 2.0);
  (* yield ping-pong makes progress on both sides *)
  let n = ref 0 in
  let t = Thread.create (fun () ->
    while !n < 2000 do incr n; Thread.yield () done) () in
  let c = ref 0 in
  while !n < 2000 do incr c; Thread.yield () done;
  Thread.join t;
  Printf.printf "yield: n=%d main_ran=%b\n" !n (!c > 0);
  (* delay shapes *)
  let t0 = Unix.gettimeofday () in
  Thread.delay (-1.0); Thread.delay 0.0;
  Printf.printf "delay neg/zero immediate=%b\n" (Unix.gettimeofday () -. t0 < 0.5);
  let t0 = Unix.gettimeofday () in
  Thread.delay 0.15;
  let dt = Unix.gettimeofday () -. t0 in
  Printf.printf "delay .15 in range=%b\n" (dt >= 0.14 && dt < 1.0);
  (* many sleepers wake in roughly one delay, not serially *)
  let t0 = Unix.gettimeofday () in
  let ts = List.init 10 (fun _ -> Thread.create (fun () -> Thread.delay 0.2) ()) in
  List.iter Thread.join ts;
  let dt = Unix.gettimeofday () -. t0 in
  Printf.printf "10 sleepers parallel=%b\n" (dt >= 0.19 && dt < 1.0)
