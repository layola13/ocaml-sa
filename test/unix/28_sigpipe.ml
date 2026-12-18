(* SIGPIPE, both ways, now that the backend does not ignore it at
   startup. Plain, the signal kills the process at the write, exactly
   as stock dies; ignored on purpose, the write answers EPIPE. The
   harness compares the signal itself, since a negative exit code is
   part of the reading. *)
let () =
  (match Sys.argv.(1) with
   | "ignore" -> Sys.set_signal Sys.sigpipe Sys.Signal_ignore
   | _ -> ());
  let r, w = Unix.pipe () in
  Unix.close r;
  print_endline "about to write";
  (try
     ignore (Unix.write_substring w "x" 0 1);
     print_endline "wrote"
   with Unix.Unix_error (e, fn, _) ->
     Printf.printf "%s %s\n" fn (Unix.error_message e));
  print_endline "still alive"
