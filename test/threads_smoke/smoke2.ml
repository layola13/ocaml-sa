let () =
  (* condition prodcons *)
  let m = Mutex.create () and c = Condition.create () in
  let q = ref [] and sum = ref 0 in
  let cons = Thread.create (fun () ->
    for _ = 1 to 200 do
      Mutex.lock m;
      while !q = [] do Condition.wait c m done;
      (match !q with x::r -> q:=r; sum:=!sum+x | [] -> ());
      Mutex.unlock m
    done) () in
  for i = 1 to 200 do Mutex.lock m; q := !q @ [i]; Condition.signal c; Mutex.unlock m done;
  Thread.join cons;
  Printf.printf "prodcons sum=%d\n" !sum;
  (* non-allocating spin must be preempted *)
  let go = ref false in
  let t = Thread.create (fun () -> while not !go do () done) () in
  Thread.delay 0.2; go := true; Thread.join t; print_endline "spin released";
  let stop = ref false in
  let rec spin n = if !stop then n else spin (n+1) in
  let t = Thread.create (fun () -> ignore (spin 0)) () in
  Thread.delay 0.2; stop := true; Thread.join t; print_endline "tail spin released";
  (* parallel sleepers *)
  let t0 = Unix.gettimeofday () in
  let ts = List.init 10 (fun _ -> Thread.create (fun () -> Thread.delay 0.2) ()) in
  List.iter Thread.join ts;
  Printf.printf "sleepers parallel=%b\n" (Unix.gettimeofday () -. t0 < 1.0);
  (* event pipeline + choose + poll *)
  let ch = Event.new_channel () in
  Printf.printf "poll empty=%b always=%d\n" (Event.poll (Event.receive ch) = None)
    (match Event.poll (Event.always 7) with Some n -> n | None -> -1);
  let t = Thread.create (fun () -> for i=1 to 200 do Event.sync (Event.send ch i) done) () in
  let s = ref 0 in
  for _=1 to 200 do s := !s + Event.sync (Event.receive ch) done;
  Thread.join t; Printf.printf "event sum=%d\n" !s;
  (* semaphore *)
  let sem = Semaphore.Counting.make 2 in
  let inside=ref 0 and peak=ref 0 and dn=ref 0 and mm=Mutex.create() in
  let ts = List.init 6 (fun _ -> Thread.create (fun () ->
    for _=1 to 20 do Semaphore.Counting.acquire sem;
      Mutex.lock mm; incr inside; if !inside> !peak then peak:=!inside; Mutex.unlock mm;
      Thread.delay 0.001;
      Mutex.lock mm; decr inside; incr dn; Mutex.unlock mm;
      Semaphore.Counting.release sem done) ()) in
  List.iter Thread.join ts;
  Printf.printf "sem peak<=2:%b done=%d\n" (!peak<=2) !dn;
  (* exceptions: Exit finally, Thread.exit no finally, uncaught *)
  let log = ref [] in
  Thread.join (Thread.create (fun () ->
    Fun.protect ~finally:(fun()->log:="fin-Exit"::!log) (fun()->raise Thread.Exit)) ());
  Thread.join (Thread.create (fun () ->
    Fun.protect ~finally:(fun()->log:="fin-exit"::!log) (fun()->Thread.exit ())) ());
  Printf.printf "log=%s\n" (String.concat "," !log);
  Thread.join (Thread.create (fun () -> failwith "boom") ());
  (* atomic *)
  let a = Atomic.make 0 in
  let ts = List.init 4 (fun _ -> Thread.create (fun () ->
    for _=1 to 5000 do Atomic.incr a done) ()) in
  List.iter Thread.join ts;
  Printf.printf "atomic=%d\n" (Atomic.get a);
  print_endline "smoke2 done"
