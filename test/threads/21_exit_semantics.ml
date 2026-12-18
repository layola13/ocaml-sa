(* One variant per run, chosen by argv; the harness lists them with
   their exit codes. All four shapes were probed from stock first:
   main returning kills workers, Thread.exit in main waits for them
   and skips at_exit, exit in a thread ends the process with
   at_exit, and an uncaught exception in main stays fatal. *)
let () = match Sys.argv.(1) with
| "main-return" ->
  ignore (Thread.create (fun () ->
    Thread.delay 5.0; print_endline "worker done") ());
  print_endline "main returning"
| "main-thread-exit" ->
  at_exit (fun () -> print_endline "at_exit");
  ignore (Thread.create (fun () ->
    Thread.delay 0.2; print_endline "worker done") ());
  Thread.exit ();
  print_endline "unreachable"
| "exit-in-thread" ->
  at_exit (fun () -> print_endline "at_exit ran");
  ignore (Thread.create (fun () -> Thread.delay 0.1; exit 7) ());
  Thread.delay 5.0;
  print_endline "unreachable"
| "uncaught-main" ->
  ignore (Thread.create (fun () ->
    Thread.delay 5.0; print_endline "worker done") ());
  failwith "main boom"
| "flush-on-exit" ->
  (* buffered output from a worker that never flushed, then main
     exits normally: at_exit flush_all must still land it *)
  let t = Thread.create (fun () -> print_string "buffered-from-worker\n") () in
  Thread.join t
| _ -> print_endline "unknown variant"
