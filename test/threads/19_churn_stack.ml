(* Descriptor lifecycle and stack depth. Thousands of short threads
   must not leak shadow stacks or OS threads, and a thread gets a
   real stack: stock does 100000 non-tail frames in a thread
   (probed), so the SA thread stack size is a number this case
   judges. Scale the depth down with argv if the backend stack is
   smaller, but record the reading, do not silently pass. *)
let depth = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 100000
let () =
  let n = 3000 in
  let done_ = ref 0 and m = Mutex.create () in
  for _ = 1 to n do
    let t = Thread.create (fun () ->
      let junk = List.init 50 (fun i -> (i, string_of_int i)) in
      ignore (Sys.opaque_identity junk);
      Mutex.lock m; incr done_; Mutex.unlock m) () in
    Thread.join t
  done;
  Printf.printf "sequential churn=%d\n" !done_;
  (* many live at once, all parked, then released together *)
  let go = ref false and c = Condition.create () in
  let ts = List.init 128 (fun i -> Thread.create (fun () ->
    Mutex.lock m;
    while not !go do Condition.wait c m done;
    Mutex.unlock m;
    i) ()) in
  Thread.delay 0.1;
  Mutex.lock m; go := true; Condition.broadcast c; Mutex.unlock m;
  List.iter Thread.join ts;
  print_endline "128 parked and released";
  let rec deep n = if n = 0 then 0 else 1 + deep (n - 1) in
  Printf.printf "main depth=%d\n" (deep depth);
  let r = ref 0 in
  let t = Thread.create (fun () -> r := deep depth) () in
  Thread.join t;
  Printf.printf "thread depth=%d\n" !r;
  (* deep and allocating per frame, several threads at once *)
  let rec deep2 n =
    if n = 0 then []
    else let mine = Printf.sprintf "f%d" n in mine :: deep2 (n - 1) in
  let lens = Array.make 4 0 in
  let ts = List.init 4 (fun i -> Thread.create (fun () ->
    lens.(i) <- List.length (deep2 (depth/5))) ()) in
  List.iter Thread.join ts;
  Printf.printf "deep allocating=%s\n"
    (String.concat "," (List.map string_of_int (Array.to_list lens)))
