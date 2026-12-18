let () =
  let m = Mutex.create () in
  let c = ref 0 in
  let ts = List.init 4 (fun i -> Thread.create (fun () ->
    for _ = 1 to 10000 do Mutex.lock m; incr c; Mutex.unlock m done;
    i) ()) in
  List.iter Thread.join ts;
  Printf.printf "counter=%d main=%d ids=" !c (Thread.id (Thread.self ()));
  List.iter (fun t -> Printf.printf "%d," (Thread.id t)) ts;
  print_newline ()
