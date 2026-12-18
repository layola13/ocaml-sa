let () =
  (* blocking pipe read must not hold the runtime lock *)
  let (r,w) = Unix.pipe () in
  let got = ref "" in
  let t = Thread.create (fun () ->
    let ic = Unix.in_channel_of_descr r in got := input_line ic) () in
  Thread.delay 0.1;
  let x = ref 0 in for i=1 to 100000 do x:=!x+1 done;
  let oc = Unix.out_channel_of_descr w in
  output_string oc "hello-pipe\n"; flush oc;
  Thread.join t;
  Printf.printf "pipe=%s main_ran=%d\n" !got !x;
  (* GC pressure across threads, roots of parked threads *)
  let m=Mutex.create() and c=Condition.create() and go=ref false in
  let results = Array.make 4 0 in
  let ts = List.init 4 (fun i -> Thread.create (fun () ->
    let data = List.init 2000 (fun j -> (j, [j; j+1; j+2])) in
    Mutex.lock m; while not !go do Condition.wait c m done; Mutex.unlock m;
    results.(i) <- List.fold_left (fun a (j,l) -> a+j+List.length l) 0 data) ()) in
  Thread.delay 0.05;
  for _=1 to 50 do ignore (List.init 5000 (fun j -> (j, string_of_int j))) done;
  Gc.full_major ();
  Mutex.lock m; go:=true; Condition.broadcast c; Mutex.unlock m;
  List.iter Thread.join ts;
  Printf.printf "gc roots=%d,%d\n" results.(0) results.(3);
  (* concurrent channel output, whole lines *)
  let ts = List.init 4 (fun i -> Thread.create (fun () ->
    for j=1 to 50 do output_string stdout (Printf.sprintf "t%d-%d-xxxxxxxxxxxxxxxxxxxx\n" i j) done) ()) in
  List.iter Thread.join ts; flush stdout;
  print_endline "smoke3 done"
