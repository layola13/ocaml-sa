let () =
  at_exit (fun () -> prerr_endline "at_exit ran");
  Printexc.set_uncaught_exception_handler (fun e bt ->
    Printf.eprintf "HANDLED %s btlen=%d\n%!" (Printexc.to_string e)
      (Printexc.raw_backtrace_length bt));
  failwith "z"
