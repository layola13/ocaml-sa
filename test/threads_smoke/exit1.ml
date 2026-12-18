let () = match Sys.argv.(1) with
| "a" -> ignore (Thread.create (fun()->Thread.delay 5.0; print_endline "worker") ()); print_endline "main returning"
| "b" -> at_exit (fun()->print_endline "at_exit"); ignore (Thread.create (fun()->Thread.delay 0.2; print_endline "worker done") ()); Thread.exit (); print_endline "unreachable"
| _ -> at_exit (fun()->print_endline "at_exit ran"); ignore (Thread.create (fun()->Thread.delay 0.1; exit 7) ()); Thread.delay 5.0
