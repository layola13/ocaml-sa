(* Deep Thread.exit, probed from stock 4.14.1 first: exit 5000
   frames down, inside try/with and Fun.protect, runs no finally,
   is not caught, and join still returns; joining an exited thread
   twice is fine. The main variant exits deep from the main thread:
   workers are waited for, at_exit and finally are skipped. One
   variant per run, chosen by argv, like 21_exit_semantics. *)
let () = match Sys.argv.(1) with
| "worker" ->
  let log = ref [] in
  let m = Mutex.create () in
  let push s = Mutex.lock m; log := s :: !log; Mutex.unlock m in
  let rec deep n =
    if n = 0 then (Thread.exit (); 0) else (ignore (deep (n - 1)); n)
  in
  let t1 = Thread.create (fun () ->
    (try
       Fun.protect ~finally:(fun () -> push "finally-ran")
         (fun () -> ignore (deep 5000); push "after-deep")
     with e -> push ("caught:" ^ Printexc.to_string e));
    push "after-try") () in
  Thread.join t1;
  push "joined-t1";
  let t2 = Thread.create (fun () -> Thread.exit ()) () in
  Thread.join t2; Thread.join t2;
  push "joined-t2-twice";
  let slots = Array.make 4 (-1) in
  let ts = List.init 4 (fun i ->
    Thread.create (fun x -> slots.(x) <- x * 10) i) in
  List.iter Thread.join ts;
  push (String.concat "," (List.map string_of_int (Array.to_list slots)));
  push "joined-all";
  List.iter print_endline (List.rev !log)
| "main" ->
  at_exit (fun () -> print_endline "at_exit");
  ignore (Thread.create (fun () ->
    Thread.delay 0.2; print_endline "worker done") ());
  let rec deep n =
    if n = 0 then (Thread.exit (); 0) else deep (n - 1) + 1 in
  (try Fun.protect ~finally:(fun () -> print_endline "finally-ran")
         (fun () -> ignore (deep 5000))
   with e -> print_endline ("caught:" ^ Printexc.to_string e));
  print_endline "unreachable"
| _ -> print_endline "unknown variant"
